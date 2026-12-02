"""Config flow for LEDnetWF BLE v2 integration."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.const import CONF_MAC, CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from bleak_retry_connector import BleakNotFoundError

from .const import (
    DOMAIN,
    CONF_PRODUCT_ID,
    CONF_DISCONNECT_DELAY,
    CONF_LED_COUNT,
    CONF_SEGMENTS,
    CONF_LED_TYPE,
    CONF_COLOR_ORDER,
    CONF_IOTBT_PROTOCOL,
    CONF_DEFAULT_TRANSITION,
    IOTBT_PROTOCOL_AUTO,
    IOTBT_PROTOCOL_CHOICES,
    DEFAULT_DISCONNECT_DELAY,
    DEFAULT_LED_COUNT,
    DEFAULT_SEGMENTS,
    LedType,
    RingLedType,
    ColorOrder,
    SimpleColorOrder,
    EffectType,
    is_supported_device,
    get_device_capabilities,
    needs_capability_probing,
)
from .device import LEDNetWFDevice
from . import protocol

_LOGGER = logging.getLogger(__name__)


def _is_valid_device_name(name: str) -> bool:
    """Check if device name matches supported patterns.

    Source: protocol_docs/02_ble_scanning_device_discovery.md
    Accepts: LEDnetWF*, IOTWF*, IOTB*
    """
    if not name:
        return False
    name_lower = name.lower()
    return (
        name_lower.startswith("lednetwf") or
        name_lower.startswith("iotwf") or
        name_lower.startswith("iotb")
    )


def _parse_discovery(discovery: BluetoothServiceInfoBleak) -> dict | None:
    """Parse discovery info and extract product ID."""
    name = discovery.name or ""

    # Check device name matches supported patterns
    if not _is_valid_device_name(name):
        return None

    # Parse manufacturer data
    manu_data = protocol.parse_manufacturer_data(
        discovery.manufacturer_data, name,
        has_service_data=bool(discovery.service_data),
    )
    if manu_data and manu_data.get("format") == "v7_state":
        # BLE v7+ state-only manufacturer data has no product_id; read it from
        # service data instead (issue #119).
        sd_bytes = protocol.get_service_data_from_advertisement(discovery.service_data)
        sd_parsed = protocol.parse_service_data(sd_bytes) if sd_bytes else None
        product_id = sd_parsed.get("advertised_product_id") if sd_parsed else None
        fw_version = sd_parsed.get("firmware_ver_str") if sd_parsed else None
    elif manu_data:
        product_id = manu_data.get("product_id")
        fw_version = manu_data.get("fw_version")
    else:
        # No manufacturer data in this advertisement. This happens under passive
        # scanning (the manu data sits in a scan response we never see) and for
        # IOTBT devices that advertise via service data only. Fall back to the
        # device name, which is in the primary advert and carries the product_id.
        product_id = protocol.product_id_from_name(name)
        fw_version = None

        # Only trust a *name-derived* LEDnetWF product_id if it maps to a known
        # device; otherwise leave it as None so the flow probes capabilities
        # rather than risk acting on a misparsed id. IOTBT (0x00) is always valid.
        if product_id not in (None, 0x00):
            caps = get_device_capabilities(product_id)
            if not caps or str(caps.get("name", "")).startswith("Unknown"):
                _LOGGER.debug(
                    "Device %s: name-derived product 0x%02X is unknown, will probe",
                    name, product_id,
                )
                product_id = None

        _LOGGER.debug(
            "Device %s has no manufacturer data; identified by name as product %s",
            name, f"0x{product_id:02X}" if product_id is not None else "unknown (probe)",
        )

    if not is_supported_device(product_id):
        _LOGGER.debug("Device %s (product 0x%02X) not supported", name, product_id or 0)
        return None

    return {
        "address": discovery.address,
        "name": name,
        "product_id": product_id,
        "fw_version": fw_version,
        "rssi": discovery.rssi,
    }


class LEDNetWFConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle config flow for LEDnetWF BLE v2."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._discovery_info: dict | None = None
        self._discovered_devices: dict[str, dict] = {}

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> FlowResult:
        """Handle Bluetooth discovery."""
        _LOGGER.debug("Bluetooth discovery: %s", discovery_info.address)

        parsed = _parse_discovery(discovery_info)
        if not parsed:
            return self.async_abort(reason="not_supported")

        address = parsed["address"]
        await self.async_set_unique_id(format_mac(address))
        self._abort_if_unique_id_configured()

        self._discovery_info = parsed
        self.context["title_placeholders"] = {"name": parsed["name"]}

        return await self.async_step_confirm()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle user-initiated setup (manual selection)."""
        errors: dict[str, str] = {}

        if user_input is not None:
            address = user_input[CONF_MAC]
            if address in self._discovered_devices:
                self._discovery_info = self._discovered_devices[address]
                await self.async_set_unique_id(format_mac(address))
                self._abort_if_unique_id_configured()
                return await self.async_step_confirm()

        # Scan for devices
        self._discovered_devices = {}
        configured_addresses = {
            entry.unique_id for entry in self._async_current_entries()
        }

        for discovery in async_discovered_service_info(self.hass):
            parsed = _parse_discovery(discovery)
            if parsed and format_mac(parsed["address"]) not in configured_addresses:
                self._discovered_devices[parsed["address"]] = parsed

        if not self._discovered_devices:
            return self.async_abort(reason="no_devices_found")

        # Build device selection
        device_options = {
            addr: f"{info['name']} ({addr})"
            for addr, info in self._discovered_devices.items()
        }

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_MAC): vol.In(device_options)}
            ),
            errors=errors,
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle confirmation step with device validation."""
        errors: dict[str, str] = {}

        if self._discovery_info is None:
            return self.async_abort(reason="no_discovery_info")

        # First visit - just show the form, don't connect yet
        if user_input is None:
            # Build description placeholders with device info
            product_id = self._discovery_info.get("product_id")
            placeholders = {
                "name": self._discovery_info["name"],
                "address": self._discovery_info["address"],
                "product_id": f"0x{product_id:02X}" if product_id is not None else "Unknown",
            }
            # Add firmware version if available
            fw_version = self._discovery_info.get("fw_version")
            if fw_version:
                placeholders["fw_version"] = str(fw_version)
            else:
                placeholders["fw_version"] = "Unknown"

            return self.async_show_form(
                step_id="confirm",
                data_schema=vol.Schema({
                    vol.Required("test_device", default=True): bool,
                }),
                description_placeholders=placeholders,
            )

        # User wants to skip testing and just add
        if not user_input.get("test_device"):
            return self._create_entry({})

        # User wants to test - flash the device and probe if needed
        # Use setup_mode=True for single connection attempt (no retries)
        # and wrap in overall timeout so UI doesn't hang
        device = None
        try:
            product_id = self._discovery_info.get("product_id")
            device = LEDNetWFDevice(
                self.hass,
                self._discovery_info["address"],
                self._discovery_info["name"],
                product_id,
                setup_mode=True,  # Single connection attempt, fast failure
            )

            # Overall timeout for the entire test operation (15 seconds)
            async def _test_device():
                # If device needs capability probing (unknown product ID), probe first
                if needs_capability_probing(product_id):
                    _LOGGER.info(
                        "Unknown product ID 0x%02X - probing capabilities",
                        product_id or 0
                    )
                    probed_caps = await device.probe_capabilities()
                    # Store probed capabilities for later use
                    self._discovery_info["probed_capabilities"] = probed_caps
                    _LOGGER.info("Probed capabilities: %s", probed_caps)

                # Test pattern based on device capabilities
                await device.turn_on()
                await asyncio.sleep(0.3)

                if device.has_rgb:
                    # RGB devices: Show R-G-B test pattern at full brightness
                    # Easily distinguishable from effects and confirms color control
                    for color in [(255, 0, 0), (0, 255, 0), (0, 0, 255)]:
                        await device.set_rgb_color(color, brightness=255)
                        await asyncio.sleep(0.7)
                elif device.has_color_temp:
                    # CCT devices: Sweep from warm to cool
                    for kelvin in [2700, 4600, 6500]:
                        await device.set_color_temp(kelvin, brightness=255)
                        await asyncio.sleep(0.7)
                else:
                    # Dimmer-only: Just flash on/off
                    for _ in range(3):
                        await asyncio.sleep(0.4)
                        await device.turn_off()
                        await asyncio.sleep(0.3)
                        await device.turn_on()

                await device.turn_off()

                # Query LED settings if device supports it
                caps = device.capabilities  # Use device's capabilities (may be probed)
                _LOGGER.debug(
                    "Device capabilities after flash test: has_ic_config=%s, has_color_order=%s, effect_type=%s",
                    caps.get("has_ic_config"), caps.get("has_color_order"), caps.get("effect_type")
                )
                if (caps.get("has_ic_config")
                        or caps.get("effect_type") == EffectType.ADDRESSABLE_0x53):
                    # Ring / FillLight devices answer the same 0x63 query (parsed in
                    # the ring-specific branch); if they don't, this times out and we
                    # fall back to defaults, so it is safe to attempt.
                    led_settings = await device.query_led_settings_and_wait(timeout=3.0)
                    if led_settings:
                        _LOGGER.info(
                            "Queried LED settings: count=%s, type=%s, order=%s",
                            led_settings.get("led_count"),
                            led_settings.get("ic_type"),
                            led_settings.get("color_order"),
                        )
                        # Store for use in options step
                        self._discovery_info["queried_led_settings"] = led_settings

                # For SIMPLE devices with color order support, explicitly query state
                # to get current color order (can't rely on turn_on/off notifications)
                if caps.get("has_color_order"):
                    _LOGGER.info("Querying state for color order...")
                    await device.query_state_and_wait(timeout=3.0)
                    if device.color_order:
                        _LOGGER.info("Queried color order: %d", device.color_order)
                        self._discovery_info["queried_color_order"] = device.color_order

            try:
                await asyncio.wait_for(_test_device(), timeout=15.0)
            except asyncio.TimeoutError:
                _LOGGER.warning("Device test timed out after 15 seconds")
                raise BleakNotFoundError("Connection timed out")

            await device.stop()

        except BleakNotFoundError:
            # Clean up the device on failure
            if device:
                await device.stop()
            errors["base"] = "cannot_connect"
            # Re-use the same placeholders
            product_id = self._discovery_info.get("product_id")
            placeholders = {
                "name": self._discovery_info["name"],
                "address": self._discovery_info["address"],
                "product_id": f"0x{product_id:02X}" if product_id is not None else "Unknown",
                "fw_version": str(self._discovery_info.get("fw_version") or "Unknown"),
            }
            return self.async_show_form(
                step_id="confirm",
                data_schema=vol.Schema({vol.Required("test_device", default=True): bool}),
                errors=errors,
                description_placeholders=placeholders,
            )
        except Exception as ex:
            # Clean up the device on failure
            if device:
                await device.stop()
            _LOGGER.exception("Validation error: %s", ex)
            errors["base"] = "unknown"
            # Re-use the same placeholders
            product_id = self._discovery_info.get("product_id")
            placeholders = {
                "name": self._discovery_info["name"],
                "address": self._discovery_info["address"],
                "product_id": f"0x{product_id:02X}" if product_id is not None else "Unknown",
                "fw_version": str(self._discovery_info.get("fw_version") or "Unknown"),
            }
            return self.async_show_form(
                step_id="confirm",
                data_schema=vol.Schema({vol.Required("test_device", default=True): bool}),
                errors=errors,
                description_placeholders=placeholders,
            )

        # Device flashed successfully - create entry with defaults
        return self._create_entry({})

    async def async_step_options(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle LED configuration options."""
        if user_input is not None:
            return self._create_entry(user_input)

        caps = get_device_capabilities(self._discovery_info.get("product_id"))

        # Get queried LED settings if available (from device test step)
        queried = self._discovery_info.get("queried_led_settings", {})

        # Build options schema based on device capabilities
        schema_dict: dict[vol.Marker, Any] = {
            vol.Optional(
                CONF_DISCONNECT_DELAY,
                default=DEFAULT_DISCONNECT_DELAY,
            ): vol.All(vol.Coerce(int), vol.Range(min=0, max=300)),
        }

        # Only show LED config for addressable strips
        if caps.get("has_ic_config"):
            # Use queried values as defaults if available, otherwise use hardcoded defaults
            default_led_count = queried.get("led_count") or DEFAULT_LED_COUNT
            default_segments = queried.get("segments") or DEFAULT_SEGMENTS

            # Map IC type value to enum name
            queried_ic_type = queried.get("ic_type")
            default_led_type = LedType.WS2812B.name
            if queried_ic_type is not None:
                for lt in LedType:
                    if lt.value == queried_ic_type:
                        default_led_type = lt.name
                        break

            # Map color order value to enum name
            queried_color_order = queried.get("color_order")
            default_color_order = ColorOrder.GRB.name
            if queried_color_order is not None:
                for co in ColorOrder:
                    if co.value == queried_color_order:
                        default_color_order = co.name
                        break

            schema_dict.update({
                vol.Optional(CONF_LED_COUNT, default=default_led_count): NumberSelector(
                    NumberSelectorConfig(min=1, max=1000, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_SEGMENTS, default=default_segments): NumberSelector(
                    NumberSelectorConfig(min=1, max=100, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_LED_TYPE, default=default_led_type): vol.In(
                    [t.name for t in LedType]
                ),
                vol.Optional(CONF_COLOR_ORDER, default=default_color_order): vol.In(
                    [o.name for o in ColorOrder]
                ),
            })

        # Ring / FillLight (ADDRESSABLE_0x53): LED count + chip type + colour order,
        # single segment, ring-specific chip-type numbering.
        elif caps.get("effect_type") == EffectType.ADDRESSABLE_0x53:
            default_led_count = queried.get("led_count") or DEFAULT_LED_COUNT

            queried_ic_type = queried.get("ic_type")
            default_led_type = RingLedType.WS2812B.name
            if queried_ic_type is not None:
                for lt in RingLedType:
                    if lt.value == queried_ic_type:
                        default_led_type = lt.name
                        break

            queried_color_order = queried.get("color_order")
            default_color_order = ColorOrder.GRB.name
            if queried_color_order is not None:
                for co in ColorOrder:
                    if co.value == queried_color_order:
                        default_color_order = co.name
                        break

            schema_dict.update({
                vol.Optional(CONF_LED_COUNT, default=default_led_count): NumberSelector(
                    NumberSelectorConfig(min=1, max=255, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_LED_TYPE, default=default_led_type): vol.In(
                    [t.name for t in RingLedType]
                ),
                vol.Optional(CONF_COLOR_ORDER, default=default_color_order): vol.In(
                    [o.name for o in ColorOrder]
                ),
            })

        # Color order for SIMPLE devices (0x33, etc.) - only RGB, GRB, BRG
        elif caps.get("has_color_order"):
            queried_color_order = self._discovery_info.get("queried_color_order")
            default_color_order = SimpleColorOrder.GRB.name
            if queried_color_order is not None:
                for co in SimpleColorOrder:
                    if co.value == queried_color_order:
                        default_color_order = co.name
                        break

            schema_dict.update({
                vol.Optional(CONF_COLOR_ORDER, default=default_color_order): vol.In(
                    [o.name for o in SimpleColorOrder]
                ),
            })

        # Calculate total LEDs for display in description
        placeholders = {"name": self._discovery_info["name"]}
        if caps.get("has_ic_config"):
            total_leds = default_led_count * default_segments
            placeholders["total_leds"] = str(total_leds)
        elif caps.get("effect_type") == EffectType.ADDRESSABLE_0x53:
            placeholders["total_leds"] = str(default_led_count)

        return self.async_show_form(
            step_id="options",
            data_schema=vol.Schema(schema_dict),
            description_placeholders=placeholders,
        )

    def _create_entry(self, options: dict[str, Any]) -> FlowResult:
        """Create the config entry."""
        data = {
            CONF_MAC: self._discovery_info["address"],
            CONF_NAME: self._discovery_info["name"],
            CONF_PRODUCT_ID: self._discovery_info.get("product_id"),
        }

        # Store probed capabilities if available
        if "probed_capabilities" in self._discovery_info:
            data["probed_capabilities"] = self._discovery_info["probed_capabilities"]

        # Get queried LED settings (from device test step) to use as defaults
        queried = self._discovery_info.get("queried_led_settings", {})
        queried_color_order = self._discovery_info.get("queried_color_order")
        caps = get_device_capabilities(self._discovery_info.get("product_id"))

        # Process options
        processed_options = {
            CONF_DISCONNECT_DELAY: options.get(
                CONF_DISCONNECT_DELAY, DEFAULT_DISCONNECT_DELAY
            ),
        }

        # Use user-provided options first, then queried values, then defaults
        if CONF_LED_COUNT in options:
            processed_options[CONF_LED_COUNT] = int(options[CONF_LED_COUNT])
        elif queried.get("led_count"):
            processed_options[CONF_LED_COUNT] = queried["led_count"]

        if CONF_SEGMENTS in options:
            processed_options[CONF_SEGMENTS] = int(options[CONF_SEGMENTS])
        elif queried.get("segments"):
            processed_options[CONF_SEGMENTS] = queried["segments"]

        if CONF_LED_TYPE in options:
            # Ring / FillLight devices use the ring-specific chip-type numbering.
            led_type_enum = (
                RingLedType
                if caps.get("effect_type") == EffectType.ADDRESSABLE_0x53
                else LedType
            )
            processed_options[CONF_LED_TYPE] = led_type_enum[options[CONF_LED_TYPE]].value
        elif queried.get("ic_type") is not None:
            processed_options[CONF_LED_TYPE] = queried["ic_type"]

        if CONF_COLOR_ORDER in options:
            color_order_name = options[CONF_COLOR_ORDER]
            # Check if it's a SimpleColorOrder (for SIMPLE devices) or ColorOrder (for addressable)
            if caps.get("has_color_order") and not caps.get("has_ic_config"):
                # SIMPLE device - use SimpleColorOrder
                processed_options[CONF_COLOR_ORDER] = SimpleColorOrder[color_order_name].value
            else:
                # Addressable/Symphony device - use ColorOrder
                processed_options[CONF_COLOR_ORDER] = ColorOrder[color_order_name].value
        elif queried.get("color_order") is not None:
            processed_options[CONF_COLOR_ORDER] = queried["color_order"]
        elif queried_color_order is not None:
            # For SIMPLE devices, color_order comes from state query
            processed_options[CONF_COLOR_ORDER] = queried_color_order

        return self.async_create_entry(
            title=self._discovery_info["name"],
            data=data,
            options=processed_options,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> OptionsFlowHandler:
        """Get the options flow handler."""
        return OptionsFlowHandler(config_entry)


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options flow for the integration."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Initialize options flow."""
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle options."""
        if user_input is not None:
            return self._save_options(user_input)

        product_id = self._config_entry.data.get(CONF_PRODUCT_ID)
        caps = get_device_capabilities(product_id)
        options = self._config_entry.options

        # IOTBT segment devices are detected at runtime (not via product caps),
        # so look at the live device to decide whether to offer LED/segment config.
        device = self.hass.data.get(DOMAIN, {}).get(self._config_entry.entry_id)
        is_iotbt_segment = bool(device and device.is_iotbt_segment)
        # ADDRESSABLE_0x53 ring / FillLight devices use a ring-specific LED command.
        # Prefer the live device's resolved effect type (robust if the entry predates
        # CONF_PRODUCT_ID being stored), falling back to product capabilities.
        is_ring = (
            (device is not None and device.effect_type == EffectType.ADDRESSABLE_0x53)
            or caps.get("effect_type") == EffectType.ADDRESSABLE_0x53
        )

        schema_dict: dict[vol.Marker, Any] = {
            vol.Optional(
                CONF_DISCONNECT_DELAY,
                default=options.get(CONF_DISCONNECT_DELAY, DEFAULT_DISCONNECT_DELAY),
            ): vol.All(vol.Coerce(int), vol.Range(min=0, max=300)),
        }

        if is_iotbt_segment:
            # IOTBT segment lamps only configure LEDs-per-segment and segment count
            # (LED type / colour order are not exposed by these devices).
            # Read the device's actual config from its 0xEA 0x81 state response so the
            # form shows real values rather than the stored/default; the parser fills
            # device.led_count / device.segments. Falls back if the device is silent.
            try:
                await device.query_state_and_wait(timeout=3.0)
            except Exception:  # noqa: BLE001 - never block the options form on a BLE read
                _LOGGER.debug("Could not read live LED config for %s", device.name)
            current_led_count = (
                device.led_count or options.get(CONF_LED_COUNT, DEFAULT_LED_COUNT)
            )
            current_segments = (
                device.segments or options.get(CONF_SEGMENTS, DEFAULT_SEGMENTS)
            )

            schema_dict.update({
                # The LED count is 16-bit on the wire (E1 08 / E0 14) and in the
                # EA 81 state, so a device can report more than 255. With a 255
                # limit the form could not be saved for such a device.
                vol.Optional(CONF_LED_COUNT, default=current_led_count): NumberSelector(
                    NumberSelectorConfig(min=1, max=1000, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_SEGMENTS, default=current_segments): NumberSelector(
                    NumberSelectorConfig(min=1, max=255, mode=NumberSelectorMode.BOX)
                ),
            })
        elif caps.get("has_ic_config"):
            current_led_count = options.get(CONF_LED_COUNT, DEFAULT_LED_COUNT)
            current_segments = options.get(CONF_SEGMENTS, DEFAULT_SEGMENTS)
            current_led_type = options.get(CONF_LED_TYPE, LedType.WS2812B.value)
            current_color_order = options.get(CONF_COLOR_ORDER, ColorOrder.GRB.value)

            # Convert values back to names for display
            led_type_name = next(
                (t.name for t in LedType if t.value == current_led_type),
                LedType.WS2812B.name,
            )
            color_order_name = next(
                (o.name for o in ColorOrder if o.value == current_color_order),
                ColorOrder.GRB.name,
            )

            schema_dict.update({
                vol.Optional(CONF_LED_COUNT, default=current_led_count): NumberSelector(
                    NumberSelectorConfig(min=1, max=1000, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_SEGMENTS, default=current_segments): NumberSelector(
                    NumberSelectorConfig(min=1, max=100, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_LED_TYPE, default=led_type_name): vol.In(
                    [t.name for t in LedType]
                ),
                vol.Optional(CONF_COLOR_ORDER, default=color_order_name): vol.In(
                    [o.name for o in ColorOrder]
                ),
            })

        # Ring / FillLight (ADDRESSABLE_0x53): LED count + chip type + colour order.
        # These devices support a single segment only, so no segments field, and the
        # chip type uses the ring-specific RingLedType numbering.
        elif is_ring:
            current_led_count = options.get(CONF_LED_COUNT, DEFAULT_LED_COUNT)
            current_led_type = options.get(CONF_LED_TYPE, RingLedType.WS2812B.value)
            current_color_order = options.get(CONF_COLOR_ORDER, ColorOrder.GRB.value)

            led_type_name = next(
                (t.name for t in RingLedType if t.value == current_led_type),
                RingLedType.WS2812B.name,
            )
            color_order_name = next(
                (o.name for o in ColorOrder if o.value == current_color_order),
                ColorOrder.GRB.name,
            )

            schema_dict.update({
                vol.Optional(CONF_LED_COUNT, default=current_led_count): NumberSelector(
                    NumberSelectorConfig(min=1, max=255, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_LED_TYPE, default=led_type_name): vol.In(
                    [t.name for t in RingLedType]
                ),
                vol.Optional(CONF_COLOR_ORDER, default=color_order_name): vol.In(
                    [o.name for o in ColorOrder]
                ),
            })

        # Color order for SIMPLE devices (0x33, etc.)
        elif caps.get("has_color_order"):
            current_color_order = options.get(CONF_COLOR_ORDER, SimpleColorOrder.GRB.value)

            # Convert value back to name for display
            color_order_name = next(
                (o.name for o in SimpleColorOrder if o.value == current_color_order),
                SimpleColorOrder.GRB.name,
            )

            schema_dict.update({
                vol.Optional(CONF_COLOR_ORDER, default=color_order_name): vol.In(
                    [o.name for o in SimpleColorOrder]
                ),
            })

        # IOTBT devices: protocol override (Auto/Telink/Segment). The 0x5A00 family
        # cannot be auto-detected reliably across firmware, so let the user force it.
        if device is not None and device.is_iotbt:
            current_protocol = options.get(CONF_IOTBT_PROTOCOL, IOTBT_PROTOCOL_AUTO)
            schema_dict[
                vol.Optional(CONF_IOTBT_PROTOCOL, default=current_protocol)
            ] = SelectSelector(
                SelectSelectorConfig(
                    options=list(IOTBT_PROTOCOL_CHOICES),
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )

        # Native-transition devices: default fade for calls without a transition
        # (Alexa/emulated Hue, dashboard toggles). Unset keeps the device default.
        if device is not None and device.supports_transition:
            current_transition = options.get(CONF_DEFAULT_TRANSITION)
            schema_dict[
                vol.Optional(
                    CONF_DEFAULT_TRANSITION,
                    description={"suggested_value": current_transition},
                )
            ] = NumberSelector(
                NumberSelectorConfig(
                    min=0, max=60, step=0.1, unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            )

        # Calculate total LEDs for display in description
        placeholders = {}
        if caps.get("has_ic_config") or is_iotbt_segment:
            total_leds = current_led_count * current_segments
            placeholders["total_leds"] = str(total_leds)
        elif is_ring:
            placeholders["total_leds"] = str(current_led_count)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(schema_dict),
            description_placeholders=placeholders if placeholders else None,
        )

    def _save_options(self, user_input: dict[str, Any]) -> FlowResult:
        """Save options."""
        product_id = self._config_entry.data.get(CONF_PRODUCT_ID)
        caps = get_device_capabilities(product_id)
        device = self.hass.data.get(DOMAIN, {}).get(self._config_entry.entry_id)
        is_ring = (
            (device is not None and device.effect_type == EffectType.ADDRESSABLE_0x53)
            or caps.get("effect_type") == EffectType.ADDRESSABLE_0x53
        )

        new_options = {
            CONF_DISCONNECT_DELAY: user_input.get(
                CONF_DISCONNECT_DELAY, DEFAULT_DISCONNECT_DELAY
            ),
        }

        if CONF_LED_COUNT in user_input:
            new_options[CONF_LED_COUNT] = int(user_input[CONF_LED_COUNT])
        if CONF_SEGMENTS in user_input:
            new_options[CONF_SEGMENTS] = int(user_input[CONF_SEGMENTS])
        if CONF_LED_TYPE in user_input:
            # Ring / FillLight devices use the ring-specific chip-type numbering.
            led_type_enum = RingLedType if is_ring else LedType
            new_options[CONF_LED_TYPE] = led_type_enum[user_input[CONF_LED_TYPE]].value
        if CONF_COLOR_ORDER in user_input:
            color_order_name = user_input[CONF_COLOR_ORDER]
            # Check if it's a SimpleColorOrder (for SIMPLE devices) or ColorOrder (for addressable)
            if caps.get("has_color_order") and not caps.get("has_ic_config"):
                # SIMPLE device - use SimpleColorOrder
                new_options[CONF_COLOR_ORDER] = SimpleColorOrder[color_order_name].value
            else:
                # Addressable/Symphony device - use ColorOrder
                new_options[CONF_COLOR_ORDER] = ColorOrder[color_order_name].value

        if CONF_IOTBT_PROTOCOL in user_input:
            new_options[CONF_IOTBT_PROTOCOL] = user_input[CONF_IOTBT_PROTOCOL]
        if user_input.get(CONF_DEFAULT_TRANSITION) is not None:
            new_options[CONF_DEFAULT_TRANSITION] = float(user_input[CONF_DEFAULT_TRANSITION])

        return self.async_create_entry(title="", data=new_options)
