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

from .const import DOMAIN
from .device import LEDNetWFDevice


def _hex(value: int | None) -> str | None:
    return None if value is None else f"0x{value:02X}"


def _bytes(value: bytes | bytearray | None) -> str | None:
    return " ".join(f"{b:02X}" for b in value) if value else None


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
