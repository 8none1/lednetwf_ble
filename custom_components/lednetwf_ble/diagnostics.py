"""Diagnostics download for LEDnetWF BLE.

Settings, Devices, the light, "Download diagnostics". One file with what a bug
report usually needs from the debug log: the device identity, how it is routed,
its capabilities and the last known state.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    DOMAIN,
    IOTBT_WIRING_TYPE_NAMES,
    ColorOrder,
    LedType,
    SimpleColorOrder,
)
from .device import LEDNetWFDevice


def _hex(value: int | None) -> str | None:
    return None if value is None else f"0x{value:02X}"


def _bytes(value: bytes | bytearray | None) -> str | None:
    return " ".join(f"{b:02X}" for b in value) if value else None


def _enum_name(enum_cls: type, value: int | None) -> str | None:
    """Name of an enum member, or None when the value is unset or unknown."""
    if value is None:
        return None
    try:
        return enum_cls(value).name
    except ValueError:
        return None


def _color_order_name(device: LEDNetWFDevice) -> str | None:
    """Name of the stored colour order, in whichever encoding the light uses.

    Simple RGB controllers count 1=RGB, 2=GRB, 3=BRG (SimpleColorOrder) while
    addressable strips count from 0 (ColorOrder), and the device keeps whichever
    applies in one field. config_flow picks between the two the same way.
    """
    simple = device.has_color_order and not device.has_ic_config
    return _enum_name(SimpleColorOrder if simple else ColorOrder, device.color_order)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data: dict[str, Any] = {
        "entry": {
            "title": entry.title,
            "version": entry.version,
            "data": dict(entry.data),
            "options": dict(entry.options),
        }
    }

    device: LEDNetWFDevice | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if device is None:
        data["device"] = "not loaded"
        return data

    data["identity"] = {
        "address": device.address,
        "name": device.name,
        "product_id": _hex(device.product_id),
        "advertised_product_id": _hex(device.advertised_product_id),
        "iotbt_flags2": _hex(getattr(device, "_iotbt_flags2", None)),
        "ble_version": device.ble_version,
        "led_version": device.led_version,
        "firmware_ver": device.firmware_ver,
        "firmware_flag": _hex(device.firmware_flag),
        "app_firmware_version": device.app_firmware_version,
        "iotbt_protocol_override": device.iotbt_protocol_override or "auto",
        "effect_type": device.effect_type.name,
        "last_service_data": _bytes(getattr(device, "_last_service_data", None)),
    }
    data["capabilities"] = dict(device.capabilities)
    # What the light is configured to drive. On IOTBT segment lights the IC type
    # and wiring type come from the EA 81 state frame and stay None until one has
    # arrived; on the other addressable families the chip type and colour order
    # come from the light's own LED settings reply.
    data["led_config"] = {
        "led_count": device.led_count,
        "segments": device.segments,
        "total_leds": device.total_leds,
        "ic_type_id": device.ic_type_id,
        "wiring_type": device.wiring_type,
        "wiring_type_name": IOTBT_WIRING_TYPE_NAMES.get(device.wiring_type),
        "led_type": device.led_type,
        "led_type_name": _enum_name(LedType, device.led_type),
        "color_order": device.color_order,
        "color_order_name": _color_order_name(device),
    }
    data["state"] = {
        "available": device.available,
        "is_on": device.is_on,
        "brightness": device.brightness,
        "rgb_color": device.rgb_color,
        "effect": device.effect,
        "effect_speed": device.effect_speed,
        "led_count": device.led_count,
        "segments": device.segments,
    }

    last = bluetooth.async_last_service_info(hass, device.address, connectable=False)
    if last is not None:
        data["last_advert"] = {
            "source": last.source,
            "rssi": last.rssi,
            "connectable": last.connectable,
            "manufacturer_data": {
                f"0x{k:04X}": _bytes(v) for k, v in last.manufacturer_data.items()
            },
            "service_data": {k: _bytes(v) for k, v in last.service_data.items()},
        }
    return data
