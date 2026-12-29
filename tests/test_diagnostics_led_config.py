"""The led_config block of the diagnostics download.

A bug report about wrong colours or a miscounted strip needs the light's own
LED configuration, so the download carries it in one place instead of asking
the reporter to read attributes out of Developer Tools.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import diagnostics
from lednetwf_ble.const import DOMAIN, ColorOrder, LedType, SimpleColorOrder
from lednetwf_ble.device import LEDNetWFDevice

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
ADV_IOTBTC68 = bytes.fromhex("80070865F0065C6800AA210A0107")
# Bytes 16-26 of the issue #114 state frame: IC type 5, 60 LEDs, 1 segment,
# wiring type 0.
STATE2 = bytes.fromhex("ea 81 01 00 aa 0a 23 25 6f 32 f0 70 e4 64 00 64"
                       "05 00 3c ff ff ff ff 01 00 00 00".replace(" ", ""))


def _diagnostics(device: LEDNetWFDevice | None) -> dict:
    hass = MagicMock()
    hass.data = {DOMAIN: {"entry-1": device}} if device else {DOMAIN: {}}
    entry = MagicMock()
    entry.entry_id = "entry-1"
    entry.title, entry.version = "A light", 1
    entry.data, entry.options = {}, {}
    with pytest.MonkeyPatch.context() as mp:
        # conftest stubs homeassistant.components.bluetooth as a bare MagicMock.
        # monkeypatch's existence check does not go through MagicMock's
        # __getattr__ on every Python version (it passes on 3.14 and fails on
        # the 3.13 CI runs), so the patch says raising=False.
        mp.setattr(
            diagnostics.bluetooth,
            "async_last_service_info",
            lambda *a, **k: None,
            raising=False,
        )
        return asyncio.run(diagnostics.async_get_config_entry_diagnostics(hass, entry))


@pytest.fixture
def lamp() -> LEDNetWFDevice:
    device = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBTC68", product_id=0x00)
    device.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_IOTBTC68})
    assert device.is_iotbt_segment
    return device


def test_led_config_is_present_before_any_state_frame(lamp):
    led = _diagnostics(lamp)["led_config"]
    assert led["ic_type_id"] is None
    assert led["wiring_type"] is None
    assert led["wiring_type_name"] is None


def test_led_config_carries_the_state_frame_values(lamp):
    lamp._parse_device_state2_response(STATE2)
    led = _diagnostics(lamp)["led_config"]
    assert led["ic_type_id"] == 5
    assert led["led_count"] == 60
    assert led["segments"] == 1
    assert led["total_leds"] == 60
    assert led["wiring_type"] == 0
    assert led["wiring_type_name"] == "none"


def test_wiring_type_name_for_each_known_value(lamp):
    for value, name in [(1, "rgb"), (2, "rgbw"), (4, "rgbcw"), (8, "cct")]:
        data = bytearray(STATE2)
        data[26] = value
        lamp._parse_device_state2_response(bytes(data))
        led = _diagnostics(lamp)["led_config"]
        assert (led["wiring_type"], led["wiring_type_name"]) == (value, name)


def test_unknown_wiring_type_keeps_the_number_without_a_name(lamp):
    data = bytearray(STATE2)
    data[26] = 0x7F
    lamp._parse_device_state2_response(bytes(data))
    led = _diagnostics(lamp)["led_config"]
    assert led["wiring_type"] == 0x7F
    assert led["wiring_type_name"] is None


def test_addressable_colour_order_is_named_with_ColorOrder(lamp):
    lamp._led_type = LedType.WS2812B.value
    lamp._color_order = ColorOrder.GRB.value
    lamp._capabilities = {**lamp._capabilities, "has_color_order": True, "has_ic_config": True}
    led = _diagnostics(lamp)["led_config"]
    assert led["led_type_name"] == "WS2812B"
    assert led["color_order_name"] == "GRB"


def test_simple_colour_order_is_named_with_SimpleColorOrder(lamp):
    # Simple RGB controllers count 1=RGB, 2=GRB, 3=BRG, so value 2 must not be
    # read as ColorOrder.GRB's 2 by luck: value 1 is RGB here and RBG there.
    lamp._color_order = SimpleColorOrder.RGB.value
    lamp._capabilities = {**lamp._capabilities, "has_color_order": True, "has_ic_config": False}
    led = _diagnostics(lamp)["led_config"]
    assert led["color_order_name"] == "RGB"
    assert ColorOrder(SimpleColorOrder.RGB.value).name == "RBG"


def test_device_not_loaded_still_returns_the_entry(lamp):
    data = _diagnostics(None)
    assert data["device"] == "not loaded"
    assert "led_config" not in data
