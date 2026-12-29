"""LEDnetWF BLE v2 integration for Home Assistant."""
from __future__ import annotations

import logging

from homeassistant.components.bluetooth import (
    BluetoothCallbackMatcher,
    BluetoothChange,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
    async_last_service_info,
    async_register_callback,
    async_track_unavailable,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_MAC, CONF_NAME, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .const import (
    DOMAIN,
    CONF_MODEL,
    CONF_PRODUCT_ID,
    CONF_DISCONNECT_DELAY,
    CONF_LED_COUNT,
    CONF_SEGMENTS,
    CONF_LED_TYPE,
    CONF_COLOR_ORDER,
    CONF_IOTBT_PROTOCOL,
    CONF_IOTBT_COLOR_ORDER,
    CONF_DEFAULT_TRANSITION,
    CONF_ALWAYS_AVAILABLE,
    IOTBT_PROTOCOL_AUTO,
    DEFAULT_DISCONNECT_DELAY,
    DEFAULT_LED_COUNT,
    DEFAULT_SEGMENTS,
    LedType,
    RingLedType,
    ColorOrder,
    EffectType,
    SYMPHONY_A1_PRODUCT_ID,
    get_device_capabilities,
)
from .device import LEDNetWFDevice
from .capabilities import CAPABILITIES
from . import paint_api, protocol

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.LIGHT, Platform.NUMBER]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up what all lights share: the paint card and its stored pictures."""
    await paint_api.async_setup_paint(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up LEDnetWF BLE v2 from a config entry."""
    # Pre-load capabilities data asynchronously to avoid blocking I/O in event loop
    await CAPABILITIES.async_load(hass)

    address = entry.data[CONF_MAC]
    name = entry.data.get(CONF_NAME, address)
    product_id = entry.data.get(CONF_PRODUCT_ID)
    disconnect_delay = entry.options.get(CONF_DISCONNECT_DELAY, DEFAULT_DISCONNECT_DELAY)

    _report_legacy_1x_entry(hass, entry, name)

    _LOGGER.debug(
        "Setting up LEDnetWF device: %s (%s), product_id=0x%02X",
        name,
        address,
        product_id or 0,
    )

    # Create the device instance
    device = LEDNetWFDevice(
        hass,
        address,
        name,
        product_id,
        disconnect_delay,
    )

    # Apply probed capabilities if available (from config flow probing)
    probed_caps = entry.data.get("probed_capabilities")
    if probed_caps:
        _LOGGER.debug("Applying probed capabilities: %s", probed_caps)
        device._capabilities.update(probed_caps)
        device._capabilities["needs_probing"] = False

    # Store LED settings from options in device state
    # These will be sent to the device when needed
    caps = get_device_capabilities(product_id)
    if caps.get("has_ic_config"):
        device._led_count = entry.options.get(CONF_LED_COUNT, DEFAULT_LED_COUNT)
        device._segments = entry.options.get(CONF_SEGMENTS, DEFAULT_SEGMENTS)
        device._led_type = entry.options.get(CONF_LED_TYPE, LedType.WS2812B.value)
        device._color_order = entry.options.get(CONF_COLOR_ORDER, ColorOrder.GRB.value)
        _LOGGER.debug(
            "Initialized LED settings: count=%d, segments=%d, type=%d, order=%d",
            device._led_count, device._segments, device._led_type, device._color_order
        )
    elif device.effect_type == EffectType.ADDRESSABLE_0x53:
        # Ring / FillLight: saved options are the baseline for change detection
        _seed_ring_led_settings(device, entry.options)


    # Apply any IOTBT protocol override (Telink vs segment) from options.
    device.set_iotbt_protocol_override(
        entry.options.get(CONF_IOTBT_PROTOCOL, IOTBT_PROTOCOL_AUTO)
    )
    device.set_iotbt_color_order_override(entry.options.get(CONF_IOTBT_COLOR_ORDER))

    # Learn the device's identity (product ID, firmware, IOTBT flags) from the
    # last advert HA has stored, before the entities are created. Product-0x00
    # (IOTBT) devices are saved without their real product, and the light
    # entity fixes its colour modes and effect support when it is created. On a
    # first setup the advert callback below has not run yet, so without this a
    # product 134 string light came up with on/off and brightness only (issue
    # #155). Service data only: it carries identity, not state, so an old
    # stored copy cannot set a stale power state or colour.
    last_info = async_last_service_info(hass, address, connectable=False)
    if last_info is None and product_id == 0x00:
        # No advert stored, so the real product is unknown and the light entity
        # would be built with the wrong colour modes and effects, and keep them
        # until a reload. Let HA retry: it also reloads a retrying entry as soon
        # as Bluetooth discovery sees the light again.
        raise ConfigEntryNotReady(
            f"{name} ({address}) has not been seen over Bluetooth yet, so its "
            "product type is not known"
        )
    if last_info is not None and last_info.service_data:
        device.update_from_advertisement({}, dict(last_info.service_data))

    # Default fade for native-transition devices (unset keeps the device default)
    device.default_transition = entry.options.get(CONF_DEFAULT_TRANSITION)
    device.always_available = bool(entry.options.get(CONF_ALWAYS_AVAILABLE, False))

    # For devices that don't report power state in advertisements (like IOTBT),
    # query state on startup to ensure proper availability
    # Source: protocol_docs/17_device_configuration.md - IOTBT uses DeviceState2 format
    if device.is_on is None and product_id == 0x00:
        _LOGGER.info(
            "Device %s (product_id=0x00) has no power state from advertisement, "
            "querying device state...", name
        )
        try:
            await device.query_state_and_wait(timeout=5.0)
            _LOGGER.debug("Initial state query result: is_on=%s", device.is_on)
        except Exception as ex:
            _LOGGER.warning("Failed to query initial state for %s: %s", name, ex)
            # Device will show as unavailable until first command or advertisement update

    # Store device instance
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = device
    # Stored paint picture (segment lamps; the lamp cannot report it)
    entry.async_on_unload(paint_api.async_attach_device(hass, device))

    # An unplugged light sends nothing, so only this callback can mark it
    # unavailable. The advert callback below marks it available again (issue #176).
    @callback
    def _async_unavailable(_service_info: BluetoothServiceInfoBleak) -> None:
        device.update_availability()

    entry.async_on_unload(
        async_track_unavailable(hass, _async_unavailable, address, connectable=True)
    )

    # Register Bluetooth callback for advertisement updates
    @callback
    def _async_update_ble(
        service_info: BluetoothServiceInfoBleak,
        change: BluetoothChange,
    ) -> None:
        """Handle Bluetooth advertisement updates."""
        # Any advert, a name-only one included, proves the light is on air again.
        device.update_availability()
        if service_info.manufacturer_data or service_info.service_data:
            # Home Assistant gives the scanner's merged view: this packet's
            # fields plus the scanner's previous, possibly hours-old copy of
            # every field the packet did not carry. Apply only what the packet
            # itself can vouch for: see protocol.fresh_advert_data.
            raw = getattr(service_info, "raw", None)
            fresh = protocol.fresh_advert_data(
                raw, service_info.manufacturer_data, service_info.service_data
            )
            if fresh is None:
                _LOGGER.debug(
                    "[%s] Advert via %s has no state of its own (name-only packet), "
                    "ignoring the stored copy",
                    device.name, service_info.source,
                )
                return
            manufacturer_data, service_data = fresh
            if service_info.manufacturer_data and not manufacturer_data:
                _LOGGER.debug(
                    "[%s] Advert via %s has service data only, ignoring the stored "
                    "manufacturer data",
                    device.name, service_info.source,
                )
            # Source and RSSI show which scanner or proxy relayed the advert,
            # for tracking down stale states (0xA3, 30 Nov 2026). The device
            # writes the "Advert via ..." debug line with the decoded state and
            # whether it was applied (issue #166).
            device.update_from_advertisement(
                manufacturer_data, service_data,
                source=service_info.source, rssi=service_info.rssi, raw=raw,
            )

    # connectable=False: adverts relayed by passive or non-connectable scanners
    # carry the same state, and the matcher's default (True) dropped them.
    # ACTIVE asks for scan responses, which carry the manufacturer data.
    entry.async_on_unload(
        async_register_callback(
            hass,
            _async_update_ble,
            BluetoothCallbackMatcher(address=address, connectable=False),
            BluetoothScanningMode.ACTIVE,
        )
    )

    # HA does not unload config entries when it stops, so close the link here.
    # Otherwise a held link (disconnect delay 0) on a local adapter can stay
    # open after HA has gone, and the light will not advertise or accept a new
    # connection until it is power-cycled.
    async def _async_stop(_event: Event) -> None:
        await device.stop()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_stop)
    )

    # Handle options updates
    entry.async_on_unload(entry.add_update_listener(async_options_updated))

    # Set up platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Hold the link open if configured (disconnect_delay 0)
    device.start_keepalive()

    return True


def _is_legacy_1x_entry(entry: ConfigEntry) -> bool:
    """True for an entry made by a 1.x release.

    1.x saved a "model" key (the first manufacturer-data byte, not a product
    ID) and never a product ID. Every 2.x and 3.x entry has the product ID key,
    even when its value is None, and none has "model".
    """
    return CONF_MODEL in entry.data and CONF_PRODUCT_ID not in entry.data


def _legacy_issue_id(entry: ConfigEntry) -> str:
    return f"legacy_1x_entry_{entry.entry_id}"


def _report_legacy_1x_entry(hass: HomeAssistant, entry: ConfigEntry, name: str) -> None:
    """Raise a Repairs notice for a 1.x entry, which cannot be migrated.

    The 1.x data does not say which product the light is, so the light is set
    up as an unknown device. The light still loads; the notice tells the user
    to delete the device and add it again.
    """
    if not _is_legacy_1x_entry(entry):
        return
    _LOGGER.warning(
        "%s (%s) was added by version 1.x of this integration and must be "
        "deleted and added again", name, entry.data[CONF_MAC],
    )
    ir.async_create_issue(
        hass,
        DOMAIN,
        _legacy_issue_id(entry),
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="legacy_1x_entry",
        translation_placeholders={"name": name},
        learn_more_url=(
            "https://github.com/8none1/lednetwf_ble"
            "#upgrading-from-1x-you-must-re-add-your-lights"
        ),
    )


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clear what a deleted entry leaves behind: the 1.x notice, the paint picture."""
    ir.async_delete_issue(hass, DOMAIN, _legacy_issue_id(entry))
    paint_api.async_forget_device(hass, entry.data[CONF_MAC])


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        device: LEDNetWFDevice = hass.data[DOMAIN].pop(entry.entry_id)
        await device.stop()

    return unload_ok


def _seed_ring_led_settings(device: LEDNetWFDevice, options) -> None:
    """Take the saved ring / FillLight LED options as the known device state.

    The ring is not asked for its LED settings at runtime, so without this the
    device values stay None and every options save looks like a change. With
    the saved options (or the form defaults) as the baseline, only a value the
    user actually changed in the options form is written to the device.
    """
    device._led_count = options.get(CONF_LED_COUNT, DEFAULT_LED_COUNT)
    device._led_type = options.get(CONF_LED_TYPE, RingLedType.WS2812B.value)
    device._color_order = options.get(CONF_COLOR_ORDER, ColorOrder.GRB.value)


async def async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle options update."""
    _LOGGER.debug("Options update triggered for entry %s", entry.entry_id)

    device: LEDNetWFDevice = hass.data[DOMAIN].get(entry.entry_id)
    if device is None:
        _LOGGER.warning("Device not found for options update")
        await hass.config_entries.async_reload(entry.entry_id)
        return

    # Update disconnect delay
    new_delay = entry.options.get(CONF_DISCONNECT_DELAY, DEFAULT_DISCONNECT_DELAY)
    device.set_disconnect_delay(new_delay)

    # Apply IOTBT protocol override (Telink vs segment)
    old_override = device.iotbt_protocol_override
    device.set_iotbt_protocol_override(
        entry.options.get(CONF_IOTBT_PROTOCOL, IOTBT_PROTOCOL_AUTO)
    )
    # Colour order only changes what the next colour command carries: no reload.
    device.set_iotbt_color_order_override(entry.options.get(CONF_IOTBT_COLOR_ORDER))
    if device.iotbt_protocol_override != old_override:
        # A family change alters the colour modes and effect list, which the
        # light entity builds once at setup, so reload. The LED fields in this
        # form were built for the old family; skip them rather than writing
        # defaults to the device.
        _LOGGER.info("IOTBT protocol changed, reloading entry %s", entry.entry_id)
        hass.async_create_task(hass.config_entries.async_reload(entry.entry_id))
        return

    device.default_transition = entry.options.get(CONF_DEFAULT_TRANSITION)
    device.always_available = bool(entry.options.get(CONF_ALWAYS_AVAILABLE, False))
    device.update_availability()

    # Check if LED settings need to be applied
    product_id = entry.data.get(CONF_PRODUCT_ID)
    caps = get_device_capabilities(product_id)

    if device.is_iotbt_segment:
        # IOTBT segment lamps: only LEDs-per-segment and segment count apply,
        # written via the 0xE1 0x08 command (no LED type / colour order).
        # Only write when the form carried LED fields and the device has
        # reported its live values; otherwise the defaults (60 LEDs, 1 segment)
        # would be committed with E0 14 on an unrelated options save.
        if CONF_LED_COUNT not in entry.options or device._led_count is None:
            _LOGGER.debug("IOTBT segment LED settings not known yet, not applying")
            return
        new_led_count = entry.options.get(CONF_LED_COUNT, DEFAULT_LED_COUNT)
        new_segments = entry.options.get(CONF_SEGMENTS, DEFAULT_SEGMENTS)

        if device._led_count != new_led_count or device._segments != new_segments:
            _LOGGER.info(
                "IOTBT segment LED settings changed, applying: leds_per_segment=%d, segments=%d",
                new_led_count, new_segments
            )
            # led_type / color_order are ignored by the IOTBT branch of set_led_settings
            success = await device.set_led_settings(new_led_count, 0, 0, new_segments)
            if success:
                device._led_count = new_led_count
                device._segments = new_segments
                _LOGGER.debug("IOTBT segment LED settings applied")
            else:
                _LOGGER.warning("Failed to apply IOTBT segment LED settings to device")
        else:
            _LOGGER.debug("IOTBT segment LED settings unchanged, no update needed")
    elif device.effect_type == EffectType.ADDRESSABLE_0x53:
        # Ring / FillLight: count + chip type + colour order (single segment),
        # written via the short 0x62 ring command.
        # Same rule as the IOTBT segment branch: only write when the form
        # carried LED fields and the current values are known. Otherwise the
        # defaults (60 LEDs, WS2812B, GRB) would be written over the device's
        # own configuration on an unrelated options save.
        if CONF_LED_COUNT not in entry.options or device._led_count is None:
            _LOGGER.debug("Ring LED settings not known yet, not applying")
            return
        new_led_count = entry.options.get(CONF_LED_COUNT, DEFAULT_LED_COUNT)
        new_led_type = entry.options.get(CONF_LED_TYPE, RingLedType.WS2812B.value)
        new_color_order = entry.options.get(CONF_COLOR_ORDER, ColorOrder.GRB.value)

        if (device._led_count != new_led_count or
            device._led_type != new_led_type or
            device._color_order != new_color_order):
            _LOGGER.info(
                "Ring LED settings changed, applying: count=%d, chip=%d, order=%d",
                new_led_count, new_led_type, new_color_order
            )
            success = await device.set_led_settings(
                new_led_count, new_led_type, new_color_order, 1
            )
            if success:
                device._led_count = new_led_count
                device._led_type = new_led_type
                device._color_order = new_color_order
                _LOGGER.debug("Ring LED settings applied")
            else:
                _LOGGER.warning("Failed to apply ring LED settings to device")
        else:
            _LOGGER.debug("Ring LED settings unchanged, no update needed")
    elif caps.get("has_ic_config") and product_id == SYMPHONY_A1_PRODUCT_ID:
        # 0xA1 needs a 13-byte 0x62 with IC timing that is not implemented; the
        # options form does not offer LED settings for it, so write nothing.
        _LOGGER.debug("LED settings are not written to product 0xA1")
    elif caps.get("has_ic_config"):
        new_led_count = entry.options.get(CONF_LED_COUNT, DEFAULT_LED_COUNT)
        new_segments = entry.options.get(CONF_SEGMENTS, DEFAULT_SEGMENTS)
        new_led_type = entry.options.get(CONF_LED_TYPE, LedType.WS2812B.value)
        new_color_order = entry.options.get(CONF_COLOR_ORDER, ColorOrder.GRB.value)

        _LOGGER.debug(
            "LED settings comparison - Current: count=%s, segments=%s, type=%s, order=%s; "
            "New: count=%s, segments=%s, type=%s, order=%s",
            device._led_count, device._segments, device._led_type, device._color_order,
            new_led_count, new_segments, new_led_type, new_color_order
        )

        # Check if settings changed
        if (device._led_count != new_led_count or
            device._segments != new_segments or
            device._led_type != new_led_type or
            device._color_order != new_color_order):

            _LOGGER.info(
                "LED settings changed, applying: count=%d, segments=%d, type=%d, order=%d",
                new_led_count, new_segments, new_led_type, new_color_order
            )

            # Apply new settings to device
            success = await device.set_led_settings(
                new_led_count, new_led_type, new_color_order, new_segments
            )
            if success:
                # Update device's internal state to match new values
                device._led_count = new_led_count
                device._segments = new_segments
                device._led_type = new_led_type
                device._color_order = new_color_order
                _LOGGER.debug("LED settings applied and device state updated")
            else:
                _LOGGER.warning("Failed to apply LED settings to device")
        else:
            _LOGGER.debug("LED settings unchanged, no update needed")
    elif caps.get("has_color_order"):
        # SIMPLE devices with a colour order option (0x33): 62 00 <order> 0F.
        # Only write when the saved order differs from the one the device
        # reports (state byte 4, high nibble), so an unrelated options save
        # writes nothing.
        if CONF_COLOR_ORDER not in entry.options:
            return
        new_color_order = entry.options[CONF_COLOR_ORDER]
        if device.color_order is None:
            try:
                await device.query_state_and_wait(timeout=3.0)
            except Exception:  # noqa: BLE001 - an options save must not fail on a BLE read
                _LOGGER.debug("Could not read the colour order of %s", device.name)
        if device.color_order is None:
            _LOGGER.warning(
                "Colour order of %s could not be read (the light may be running an "
                "effect), so the new order was not sent. Set a static colour and "
                "save the options again.", device.name,
            )
        elif device.color_order != new_color_order:
            _LOGGER.info("Colour order changed, applying: order=%d", new_color_order)
            if not await device.set_color_order(new_color_order):
                _LOGGER.warning("Failed to apply colour order to device")
        else:
            _LOGGER.debug("Colour order unchanged, no update needed")
