"""Light platform for LEDnetWF BLE v2 integration."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_TRANSITION,
    ATTR_WHITE,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback
import voluptuous as vol

from . import paint, pattern
from .const import DOMAIN, IOTBT_E0_SMEAR_MAX_ZONES, IOTBT_E0_ZONE_EFFECTS
from .device import LEDNetWFDevice
from .protocol import CEILING_CHANNEL_BYTES

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the light platform."""
    device: LEDNetWFDevice = hass.data[DOMAIN][entry.entry_id]

    entities: list[LightEntity] = [LEDNetWFLight(device, entry)]

    # Add background light entity for devices that support it (0x56, 0x80)
    if device.has_bg_color:
        _LOGGER.info(
            "Adding background light entity for %s (product_id=0x%02X)",
            device.name,
            device.product_id or 0,
        )
        entities.append(LEDNetWFBackgroundLight(device, entry))

    async_add_entities(entities)

    # lednetwf_ble.set_zones: a colour per zone on E0 01 string lights
    # (EC 13) and IOTBT segment lights (E1 03 static, up to 20 entries).
    # Documented in README.md.
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_SET_ZONES,
        {
            vol.Required("colors"): vol.All(
                cv.ensure_list,
                vol.Length(min=1, max=IOTBT_E0_SMEAR_MAX_ZONES),
                [vol.All(
                    cv.ensure_list,
                    vol.Length(min=3, max=4),
                    [cv.byte],
                    vol.Coerce(tuple),
                )],
            ),
            vol.Optional("effect", default="static"): vol.In(
                list(IOTBT_E0_ZONE_EFFECTS)
            ),
            vol.Optional("speed", default=75): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=100)
            ),
            vol.Optional(ATTR_BRIGHTNESS, default=255): vol.All(
                vol.Coerce(int), vol.Range(min=0, max=255)
            ),
        },
        _async_set_zones,
    )

    # lednetwf_ble.paint_leds: one colour on chosen LEDs of a segment lamp
    # (E1 0D, the vendor app's Smear page). The paint card uses the
    # websocket commands in paint_api.py instead. Documented in README.md.
    platform.async_register_entity_service(
        SERVICE_PAINT_LEDS, PAINT_LEDS_FIELDS, _async_paint_leds
    )
    # lednetwf_ble.set_paint_motion: how the lamp animates the painted picture
    platform.async_register_entity_service(
        SERVICE_SET_PAINT_MOTION, SET_PAINT_MOTION_FIELDS, _async_set_paint_motion
    )
    # lednetwf_ble.set_paint_pattern: a whole picture from a pattern string
    # (pattern.py), such as one copied from the paint card
    platform.async_register_entity_service(
        SERVICE_SET_PAINT_PATTERN, SET_PAINT_PATTERN_FIELDS, _async_set_paint_pattern
    )
    # lednetwf_ble.set_channel_power: the two halves of a ceiling lamp, on or
    # off on their own (E0 1A). Documented in README.md.
    platform.async_register_entity_service(
        SERVICE_SET_CHANNEL_POWER, SET_CHANNEL_POWER_FIELDS, _async_set_channel_power
    )


SERVICE_SET_ZONES = "set_zones"
SERVICE_PAINT_LEDS = "paint_leds"
SERVICE_SET_PAINT_MOTION = "set_paint_motion"
SERVICE_SET_PAINT_PATTERN = "set_paint_pattern"
SERVICE_SET_CHANNEL_POWER = "set_channel_power"

SET_CHANNEL_POWER_FIELDS = {
    vol.Optional("main", default="unchanged"): vol.In(CEILING_CHANNEL_BYTES),
    vol.Optional("secondary", default="unchanged"): vol.In(CEILING_CHANNEL_BYTES),
}

PAINT_LEDS_FIELDS = {
    # Checked against the LED count in the handler (paint.parse_leds).
    vol.Optional("leds"): vol.Any(int, str, list),
    vol.Exclusive(ATTR_RGB_COLOR, "colour"): vol.All(
        cv.ensure_list, vol.Length(min=3, max=3), [cv.byte], vol.Coerce(tuple)
    ),
    vol.Exclusive(ATTR_HS_COLOR, "colour"): vol.All(
        cv.ensure_list,
        vol.ExactSequence((
            vol.All(vol.Coerce(float), vol.Range(min=0, max=360)),
            vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
        )),
        vol.Coerce(tuple),
    ),
    vol.Optional(ATTR_BRIGHTNESS, default=255): vol.All(
        vol.Coerce(int), vol.Range(min=0, max=255)
    ),
    vol.Optional("erase", default=False): cv.boolean,
    vol.Optional("replace", default=False): cv.boolean,
}

SET_PAINT_MOTION_FIELDS = {
    vol.Optional("motion"): vol.In(paint.ALL_MOTION_NAMES),
    vol.Optional("reverse"): cv.boolean,
    vol.Optional("density"): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
    vol.Optional("speed"): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
}

SET_PAINT_PATTERN_FIELDS = {
    # Checked against the LED count in the handler (pattern.parse_pattern).
    # An empty pattern turns every LED off.
    vol.Required("pattern"): vol.Any(
        None, vol.All(cv.string, vol.Length(max=pattern.MAX_PATTERN_LENGTH))
    ),
}


def _paint_device(entity: LightEntity, service: str) -> LEDNetWFDevice:
    """The device behind a paint service target, or ServiceValidationError."""
    device = getattr(entity, "_device", None)
    if not isinstance(entity, LEDNetWFLight) or device is None or not device.supports_paint:
        raise ServiceValidationError(
            f"{entity.entity_id} does not support painting LEDs: {service} only "
            "works on IOTBT segment lamps"
        )
    return device


async def _async_need_led_count(entity: LightEntity, device: LEDNetWFDevice) -> int:
    """The LED count, asking the light if it is not known. Call under command_lock."""
    led_count = await device.async_ensure_paint_led_count()
    if not led_count:
        raise HomeAssistantError(
            f"The LED count of {entity.entity_id} is not known yet; try again "
            "when the light is connected"
        )
    return led_count


async def _async_paint_leds(entity: LightEntity, call: ServiceCall) -> None:
    """Handle lednetwf_ble.paint_leds for one targeted light."""
    device = _paint_device(entity, SERVICE_PAINT_LEDS)
    data = call.data
    if data["erase"]:
        colour = None
    elif ATTR_RGB_COLOR in data:
        colour = paint.colour_from_rgb(data[ATTR_RGB_COLOR], data[ATTR_BRIGHTNESS])
    elif ATTR_HS_COLOR in data:
        colour = paint.colour_from_hs(data[ATTR_HS_COLOR], data[ATTR_BRIGHTNESS])
    else:
        raise ServiceValidationError("paint_leds needs rgb_color or hs_color, or erase: true")
    async with device.command_lock:
        led_count = await _async_need_led_count(entity, device)
        try:
            leds = paint.parse_leds(data.get("leds"), led_count)
        except ValueError as err:
            raise ServiceValidationError(f"leds: {err}") from err
        ok = await device.paint_leds(
            {led: colour for led in leds}, replace=data["replace"]
        )
    if not ok:
        raise HomeAssistantError(f"Painting LEDs on {entity.entity_id} failed")
    entity.async_write_ha_state()


async def _async_set_paint_motion(entity: LightEntity, call: ServiceCall) -> None:
    """Handle lednetwf_ble.set_paint_motion for one targeted light."""
    device = _paint_device(entity, SERVICE_SET_PAINT_MOTION)
    data = call.data
    try:
        motion = device.updated_paint_motion({
            "name": data.get("motion"),
            "reverse": data.get("reverse"),
            "density": data.get("density"),
            "speed": data.get("speed"),
        })
    except ValueError as err:
        # For example a motion this kind of light does not have
        raise ServiceValidationError(f"{entity.entity_id}: {err}") from err
    async with device.command_lock:
        await _async_need_led_count(entity, device)
        ok = await device.paint_leds({}, motion=motion)
    if not ok:
        raise HomeAssistantError(f"Setting the paint motion on {entity.entity_id} failed")
    entity.async_write_ha_state()


async def _async_set_paint_pattern(entity: LightEntity, call: ServiceCall) -> None:
    """Handle lednetwf_ble.set_paint_pattern for one targeted light."""
    device = _paint_device(entity, SERVICE_SET_PAINT_PATTERN)
    text = call.data.get("pattern") or ""
    async with device.command_lock:
        led_count = await _async_need_led_count(entity, device)
        try:
            changes = pattern.parse_pattern(text, led_count)
        except ValueError as err:
            raise ServiceValidationError(f"pattern: {err}") from err
        ok = await device.paint_leds(changes, replace=True)
    if not ok:
        raise HomeAssistantError(f"Painting the pattern on {entity.entity_id} failed")
    entity.async_write_ha_state()


async def _async_set_channel_power(entity: LightEntity, call: ServiceCall) -> None:
    """Handle lednetwf_ble.set_channel_power for one targeted light."""
    device = getattr(entity, "_device", None)
    if (
        not isinstance(entity, LEDNetWFLight)
        or device is None
        or not device.has_ceiling_channels
    ):
        raise ServiceValidationError(
            f"{entity.entity_id} has no separate channels: set_channel_power only "
            "works on ceiling lamps with a main and a secondary light"
        )
    main = call.data["main"]
    secondary = call.data["secondary"]
    if main == "unchanged" and secondary == "unchanged":
        raise ServiceValidationError(
            "set_channel_power was given nothing to change: set main, secondary, "
            "or both to on or off"
        )
    async with device.command_lock:
        ok = await device.set_channel_power(main, secondary)
    if not ok:
        raise HomeAssistantError(f"Switching the channels of {entity.entity_id} failed")
    entity.async_write_ha_state()


async def _async_set_zones(entity: LightEntity, call: ServiceCall) -> None:
    """Handle lednetwf_ble.set_zones for one targeted light."""
    device = getattr(entity, "_device", None)
    if (
        not isinstance(entity, LEDNetWFLight)
        or device is None
        or not (device.is_iotbt_e0 or device.is_iotbt_segment)
    ):
        raise ServiceValidationError(
            f"{entity.entity_id} does not support zone colours: set_zones only "
            "works on E0 01 string lights and segment-family lights"
        )
    effect = call.data["effect"]
    if device.is_iotbt_segment and effect != "static":
        raise ServiceValidationError(
            f"{entity.entity_id} only supports effect 'static' in set_zones "
            f"(got {effect!r})"
        )
    async with device.command_lock:
        ok = await device.set_zones(
            list(call.data["colors"]),
            effect,
            call.data["speed"],
            call.data[ATTR_BRIGHTNESS],
        )
    if not ok:
        raise HomeAssistantError(f"Sending zone colours to {entity.entity_id} failed")
    entity.async_write_ha_state()


class LEDNetWFLight(LightEntity):
    """Representation of a LEDnetWF light."""

    _attr_has_entity_name = True
    _attr_name = None  # Use device name

    def __init__(self, device: LEDNetWFDevice, entry: ConfigEntry) -> None:
        """Initialize the light."""
        self._device = device
        self._entry = entry

        # Set up unique ID
        self._attr_unique_id = device.address

        # Determine supported color modes
        color_modes: set[ColorMode] = set()

        if device.has_rgb:
            color_modes.add(ColorMode.RGB)
        if device.has_color_temp:
            color_modes.add(ColorMode.COLOR_TEMP)
        if device.has_segment_white or device.has_fixed_white or device.has_e0_white:
            # Fixed warm-white channel, brightness only (issues #114, #121;
            # E0 01 string lights with the app's temp_warm function)
            color_modes.add(ColorMode.WHITE)

        # If no color modes, at least support brightness
        if not color_modes:
            color_modes.add(ColorMode.BRIGHTNESS)

        self._attr_supported_color_modes = color_modes

        # Set up features
        features = LightEntityFeature(0)
        if device.has_effects:
            features |= LightEntityFeature.EFFECT
        if device.supports_transition:
            features |= LightEntityFeature.TRANSITION
        self._attr_supported_features = features

        # Color temp range
        if device.has_color_temp:
            self._attr_min_color_temp_kelvin = device.min_color_temp_kelvin
            self._attr_max_color_temp_kelvin = device.max_color_temp_kelvin

    @property
    def should_poll(self) -> bool:
        """Poll only while the light's state is unknown.

        State and availability are pushed by the device callbacks. Until the
        first state is known, the 30 s poll backstops a presence change that
        Home Assistant did not dispatch (LEDNetWFDevice.update_availability).
        """
        return self._device.is_on is None

    async def async_added_to_hass(self) -> None:
        """Listen for device state once HA has added the entity.

        Registering here, not in __init__, matters for disabled entities: HA
        builds them but never adds them, so a callback registered at
        construction was never removed and wrote state with hass unset.
        """
        self._device.register_callback(self._handle_state_update)
        self.async_on_remove(
            lambda: self._device.unregister_callback(self._handle_state_update)
        )

    @callback
    def _handle_state_update(self) -> None:
        """Handle state updates from the device."""
        self._update_device_registry()
        self.async_write_ha_state()

    def _registry_model(self) -> tuple[str, str | None]:
        """Return the model and firmware strings for the device registry."""
        # Model string: capability name from product ID mapping
        model_str = self._device.capabilities.get("name", "Unknown")
        # Software version: app-style firmware string
        # Format: "{product_id:02X}.{firmware_ver:04d}.{ble_version:02d},V{led_version}"
        # Example: "62.0008.05,V3" matching the LEDnetWF Android app display
        return model_str, self._device.app_firmware_version

    @callback
    def _update_device_registry(self) -> None:
        """Push a model or firmware learnt after setup to the device registry.

        HA reads device_info only when the entity is added. The product ID
        and firmware often arrive later, from an advert or the first state
        reply, and the device page then kept "Unknown" and no firmware until
        the next restart.
        """
        if self.registry_entry is None or self.registry_entry.device_id is None:
            return
        model, sw_version = self._registry_model()
        if (model, sw_version) == getattr(self, "_registry_pushed", None):
            return
        self._registry_pushed = (model, sw_version)
        # Never blank a firmware the registry already holds
        updates: dict[str, str] = {"model": model}
        if sw_version is not None:
            updates["sw_version"] = sw_version
        dr.async_get(self.hass).async_update_device(
            self.registry_entry.device_id, **updates
        )

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        model_str, sw_version = self._registry_model()

        return DeviceInfo(
            identifiers={(DOMAIN, self._device.address)},
            # Lets HA's Bluetooth map and other Bluetooth integrations find
            # this device by its address (issue #168)
            connections={(CONNECTION_BLUETOOTH, self._device.address)},
            name=self._device.name,
            manufacturer="LEDnetWF",
            model=model_str,
            sw_version=sw_version,
        )

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return self._device.available

    @property
    def is_on(self) -> bool | None:
        """Return True if light is on."""
        return self._device.is_on

    @property
    def brightness(self) -> int | None:
        """Return the brightness."""
        return self._device.brightness

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        """Return RGB color."""
        return self._device.rgb_color

    @property
    def color_temp_kelvin(self) -> int | None:
        """Return color temperature in Kelvin."""
        return self._device.color_temp_kelvin

    @property
    def effect_list(self) -> list[str] | None:
        """Return list of effects."""
        effects = self._device.effect_list
        return effects if effects else None

    @property
    def effect(self) -> str | None:
        """Return current effect."""
        return self._device.effect

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes for diagnostics."""
        attrs: dict[str, Any] = {}

        # Product ID (hex format for easy lookup in docs)
        if self._device.product_id is not None:
            attrs["product_id"] = f"0x{self._device.product_id:02X}"
        # IOTBT lamps all report product 0x00; the real ID is in the advertisement
        advertised = self._device.advertised_product_id
        if advertised is not None and advertised != self._device.product_id:
            attrs["advertised_product_id"] = f"0x{advertised:02X} ({advertised})"

        # Effect type (command format used by device)
        attrs["effect_type"] = self._device.effect_type.name

        # Effect speed (when effect is active)
        if self._device.effect:
            attrs["effect_speed"] = self._device.effect_speed

        # LED configuration (for addressable strips)
        if self._device.led_count:
            attrs["led_count"] = self._device.led_count
        if self._device.segments:
            attrs["segments"] = self._device.segments
        if self._device.total_leds:
            attrs["total_leds"] = self._device.total_leds
        # IOTBT segment family: IC chip type id from the state frame (diagnostic)
        if getattr(self._device, "_ic_type_id", None) is not None:
            attrs["ic_type_id"] = self._device._ic_type_id

        # Ceiling lamps: which half is lit, so an automation can read it
        # back. Both stay absent until a state frame has been read.
        if self._device.ceiling_main_on is not None:
            attrs["main_light_on"] = self._device.ceiling_main_on
        if self._device.ceiling_secondary_on is not None:
            attrs["secondary_light_on"] = self._device.ceiling_secondary_on

        # Capabilities (useful for debugging)
        attrs["has_rgb"] = self._device.has_rgb
        attrs["has_color_temp"] = self._device.has_color_temp
        if self._device.has_builtin_mic:
            attrs["has_builtin_mic"] = True

        # Device info from service data (protocol_docs/17_device_configuration.md)
        if self._device.ble_version is not None:
            attrs["ble_version"] = self._device.ble_version
        if self._device.led_version is not None:
            attrs["led_version"] = self._device.led_version
        if self._device.firmware_ver is not None:
            attrs["firmware_ver"] = self._device.firmware_ver
        if self._device.firmware_flag is not None:
            attrs["firmware_flag"] = f"0x{self._device.firmware_flag:02X}"

        # Data-driven capabilities (from JSON database)
        json_caps = self._device.json_capabilities
        if json_caps:
            attrs["json_device_version"] = self._device.device_version
            attrs["json_state_protocol"] = json_caps.get_state_protocol(
                self._device.device_version
            )
            # Show which effect functions are supported
            attrs["supports_scene_data_v2"] = self._device.supports_datadriven_function(
                "scene_data_v2"
            )

        return attrs

    @property
    def color_mode(self) -> ColorMode:
        """Return current color mode."""
        if self._device.effect:
            # For Settled Mode effects, allow RGB color changes
            # so user can adjust foreground color while staying in the effect
            if self._device.is_in_settled_effect():
                return ColorMode.RGB
            # For other effects there is no meaningful colour to report.
            # Only claim BRIGHTNESS if we actually declared it as supported:
            # HA rejects a color_mode that is not in supported_color_modes,
            # which leaves the entity with no colour picker at all. RGB-only
            # devices fall through to the normal handling below.
            if ColorMode.BRIGHTNESS in self._attr_supported_color_modes:
                return ColorMode.BRIGHTNESS
        if self._device.white_mode and ColorMode.WHITE in self._attr_supported_color_modes:
            return ColorMode.WHITE
        if self._device.color_temp_kelvin and self._device.has_color_temp:
            return ColorMode.COLOR_TEMP
        if self._device.rgb_color and self._device.has_rgb:
            return ColorMode.RGB
        if ColorMode.BRIGHTNESS in self._attr_supported_color_modes:
            return ColorMode.BRIGHTNESS
        # Fallback
        return next(iter(self._attr_supported_color_modes))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on, one command at a time (see device.command_lock)."""
        async with self._device.command_lock:
            await self._async_turn_on(**kwargs)

    async def _async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on."""
        _LOGGER.debug("turn_on called with kwargs: %s", kwargs)

        # None falls back to the device's default_transition (ignored if unsupported)
        transition = kwargs.get(ATTR_TRANSITION)

        # Ensure light is on
        if not self._device.is_on:
            power_transition = transition
            # When a colour/CCT/brightness command follows and carries the fade
            # itself, keep the power-on at the standard 0.5 s soft-on. Passing the
            # fade to both would fade in, then fade a second time.
            follow_up_fades = not kwargs.get(ATTR_EFFECT) and any(
                k in kwargs
                for k in (ATTR_COLOR_TEMP_KELVIN, ATTR_RGB_COLOR, ATTR_BRIGHTNESS)
            )
            if follow_up_fades and self._device.supports_transition:
                power_transition = 0.5
            await self._device.turn_on(power_transition)

        # Determine brightness
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if brightness is None:
            brightness = self._device.brightness or 255

        # Handle effect
        # Pass brightness through: HA scenes send effect and brightness in the
        # same call, and previously the brightness was silently dropped, so
        # applying a scene did not reproduce the state it captured.
        if ATTR_EFFECT in kwargs:
            effect = kwargs[ATTR_EFFECT]
            if effect:
                await self._device.set_effect(effect, brightness=brightness)
                return

        # Fixed white channel: ATTR_WHITE carries the brightness
        if ATTR_WHITE in kwargs:
            await self._device.set_white(kwargs[ATTR_WHITE])
            return

        # Handle color temperature
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            await self._device.set_color_temp(
                kwargs[ATTR_COLOR_TEMP_KELVIN], brightness, transition
            )
            return

        # Handle RGB color
        if ATTR_RGB_COLOR in kwargs:
            await self._device.set_rgb_color(kwargs[ATTR_RGB_COLOR], brightness, transition)
            return

        # Just brightness change - resend current color/mode
        # IMPORTANT: Check effect FIRST since it takes priority over stored color values
        if ATTR_BRIGHTNESS in kwargs:
            if self._device.white_mode:
                await self._device.set_white(brightness)
            elif self._device.has_brightness_cmd:
                # Device has a standalone brightness command (bright_value_v2),
                # so brightness can be changed without disturbing the current
                # colour or effect. Avoids re-sending the effect, which is what
                # made brightness changes jump into an effect on 0x08/0x3C.
                await self._device.set_brightness(brightness, transition)
            elif self._device.effect:
                # Re-send effect with new brightness
                await self._device.set_effect(
                    self._device.effect,
                    speed=self._device.effect_speed,
                    brightness=brightness
                )
            elif self._device.color_temp_kelvin and self._device.has_color_temp:
                await self._device.set_color_temp(
                    self._device.color_temp_kelvin, brightness, transition
                )
            elif (
                self._device.rgb_color
                and any(self._device.rgb_color)
                and self._device.has_rgb
            ):
                # any(): (0, 0, 0) is a non-empty tuple and so truthy, but there
                # is nothing to scale. Re-sending black at a new brightness is
                # still black, and on some bulbs it switches the light off.
                await self._device.set_rgb_color(
                    self._device.rgb_color, brightness, transition
                )
            elif self._device.has_dim:
                await self._device.set_brightness(brightness, transition)
            elif self._device.is_iotbt_dual_color:
                # No colour command: brightness goes out as effect 1 (warm white)
                await self._device.set_dual_color_brightness(brightness)
            else:
                _LOGGER.debug(
                    "Brightness change not sent: no colour, colour temperature or "
                    "effect to apply it to (rgb_color=%s)",
                    self._device.rgb_color,
                )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off."""
        async with self._device.command_lock:
            await self._device.turn_off(kwargs.get(ATTR_TRANSITION))


class LEDNetWFBackgroundLight(LightEntity):
    """Background light entity for devices that support background color (0x56, 0x80).

    This entity allows setting the background color for static effects (2-10).
    The background color is only visible when running a compatible static effect.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "background"
    _attr_icon = "mdi:layers-triple"

    def __init__(self, device: LEDNetWFDevice, entry: ConfigEntry) -> None:
        """Initialize the background light entity."""
        self._device = device
        self._entry = entry

        # Set up unique ID
        self._attr_unique_id = f"{device.address}_background"

        # Background light only supports RGB
        self._attr_supported_color_modes = {ColorMode.RGB}
        self._attr_color_mode = ColorMode.RGB

        # No effects for background light
        self._attr_supported_features = LightEntityFeature(0)

        # Track independent on/off state (brightness 0 = off)
        self._is_on = True

    @property
    def should_poll(self) -> bool:
        """Poll only while the light's state is unknown.

        State and availability are pushed by the device callbacks. Until the
        first state is known, the 30 s poll backstops a presence change that
        Home Assistant did not dispatch (LEDNetWFDevice.update_availability).
        """
        return self._device.is_on is None

    async def async_added_to_hass(self) -> None:
        """Listen for device state once HA has added the entity.

        Registering here, not in __init__, matters for disabled entities: HA
        builds them but never adds them, so a callback registered at
        construction was never removed and wrote state with hass unset.
        """
        self._device.register_callback(self._handle_state_update)
        self.async_on_remove(
            lambda: self._device.unregister_callback(self._handle_state_update)
        )

    @callback
    def _handle_state_update(self) -> None:
        """Handle state updates from the device."""
        self.async_write_ha_state()

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info - links to same device as main light."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._device.address)},
            connections={(CONNECTION_BLUETOOTH, self._device.address)},
            # Don't set name here - it will link to existing device with same identifiers
        )

    @property
    def available(self) -> bool:
        """Return True if entity is available.

        Background light is only available when running a static effect (2-10).
        Not available for: color mode, solid color, dynamic effects, or sound reactive.
        Never available while the light itself is not (issue #176).
        """
        if not self._device.available or self._device.is_on is None:
            return False

        # Must be running a static effect
        return self._device.is_bg_color_available()

    @property
    def is_on(self) -> bool | None:
        """Return True if background light is on.

        Background light has its own on/off state, independent of brightness value.
        """
        return self._device.is_on and self._is_on

    @property
    def brightness(self) -> int | None:
        """Return the background brightness."""
        return self._device.bg_brightness

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        """Return background RGB color."""
        return self._device.bg_rgb_color

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the background light on."""
        _LOGGER.debug("Background light turn_on called with kwargs: %s", kwargs)

        # Ensure main light is on
        if not self._device.is_on:
            await self._device.turn_on()

        # Mark as on
        self._is_on = True

        # Determine brightness
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if brightness is None:
            # Preserve current brightness if reasonable
            if self._device.bg_brightness >= 10:
                brightness = self._device.bg_brightness
            else:
                # Default to foreground brightness (user expectation: BG matches FG)
                brightness = self._device.brightness or 255

        # Handle RGB color
        if ATTR_RGB_COLOR in kwargs:
            rgb = kwargs[ATTR_RGB_COLOR]
        else:
            # Use current background color or default to white
            rgb = self._device.bg_rgb_color or (255, 255, 255)

        await self._device.set_bg_color(rgb, brightness)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the background light off.

        Sets brightness to 0 to hide the background color.
        """
        _LOGGER.debug("Background light turn_off called")

        # Mark as off
        self._is_on = False

        # Set background to black (brightness 0)
        rgb = self._device.bg_rgb_color or (255, 255, 255)
        await self._device.set_bg_color(rgb, 0)
