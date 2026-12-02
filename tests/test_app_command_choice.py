"""Commands chosen per product and version the way the vendor app chooses them.

Sources: the app's ble_devices.json (function lists with deviceMinVer, and
product templates in hexCmdForms), its shared templates (wifi_dp_cmd.json),
and the capture in issue #24 of the app driving a product 0x08.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.const import (
    COLOUR_0x31_9BYTE_FIELD_CONFIRMED_PRODUCT_IDS,
    POWER_3B_FIELD_CONFIRMED_PRODUCT_IDS,
)
from lednetwf_ble.device import LEDNetWFDevice


def make_device(product_id: int, led_version: int | None = None, name: str = "LEDnetWF02"):
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", name, product_id=product_id)
    d._ble_version = 5
    d._led_version = led_version
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    return d


def last_payload(d) -> bytes:
    """Payload of the last command, after the 8-byte transport header."""
    return d.sent[-1][8:]


def cks(hex_body: str) -> bytes:
    body = bytes.fromhex(hex_body)
    return body + bytes([sum(body) & 0xFF])


# ----- power: switch_led (71) where the product has no switch_led_v2 -----

@pytest.mark.parametrize("product_id", [0x44, 0x54, 0xA1, 0xA2])
@pytest.mark.parametrize("led_version", [0, 5, 30])
def test_products_with_no_switch_led_v2_get_0x71(product_id, led_version):
    d = make_device(product_id, led_version)
    asyncio.run(d.turn_on())
    assert last_payload(d) == bytes.fromhex("71 23 0f a3")
    asyncio.run(d.turn_off())
    assert last_payload(d) == bytes.fromhex("71 24 0f a4")


@pytest.mark.parametrize(
    ("product_id", "led_version", "opcode"),
    [
        (0x08, 0, 0x71), (0x08, 1, 0x3B), (0x08, 3, 0x3B),   # switch_led_v2 from 1
        (0x06, 1, 0x71), (0x06, 2, 0x3B),                    # from 2
        (0x07, 7, 0x71), (0x07, 8, 0x3B),                    # from 8
        (0x09, 1, 0x71), (0x09, 2, 0x3B),                    # from 2
        (0x1C, 0, 0x71), (0x1C, 1, 0x3B),                    # from 1
        (0x52, 2, 0x71), (0x52, 3, 0x3B),                    # from 3
        (0xA3, 0, 0x3B), (0xA3, 1, 0x3B),                    # from 0 (Dazzle Bright DB v43)
        (0xA4, 0, 0x71), (0xA4, 1, 0x3B),                    # from 1
        (0xAA, 0, 0x3B), (0x53, 0, 0x3B),                    # from 0
    ],
)
def test_power_follows_switch_led_v2_min_version(product_id, led_version, opcode):
    d = make_device(product_id, led_version)
    asyncio.run(d.turn_on())
    assert last_payload(d)[0] == opcode


# Products whose switch_led_v2 starts above version 0, with that version
_SWITCH_LED_V2_FROM = {
    0x08: 1, 0x3C: 1, 0x10: 1, 0x1A: 1, 0x1C: 1, 0xA4: 1, 0xA6: 1,
    0x06: 2, 0x48: 2, 0x09: 2,
    0x52: 3, 0x62: 3,
    0x07: 8, 0x0E: 8, 0x1E: 8, 0x29: 8, 0x21: 8,
}


@pytest.mark.parametrize("product_id", sorted(_SWITCH_LED_V2_FROM))
@pytest.mark.parametrize("ble_version", [None, 0, 5, 7, 12])
def test_power_is_0x3b_until_an_led_version_is_seen(product_id, ble_version):
    """No LED version: 0x3B, as up to 2.0.1-beta34. The BLE version does not decide."""
    d = make_device(product_id, None)
    d._ble_version = ble_version
    asyncio.run(d.turn_on())
    assert last_payload(d) == bytes.fromhex("3b 23 00 00 00 00 00 00 00 32 00 00 90")
    asyncio.run(d.turn_off())
    assert last_payload(d) == bytes.fromhex("3b 24 00 00 00 00 00 00 00 32 00 00 91")


@pytest.mark.parametrize("product_id", sorted(_SWITCH_LED_V2_FROM))
def test_power_follows_the_database_once_the_led_version_is_known(product_id):
    first = _SWITCH_LED_V2_FROM[product_id]
    d = make_device(product_id, first - 1)
    d._ble_version = 12   # a high BLE version must not override the LED version
    asyncio.run(d.turn_on())
    assert last_payload(d) == bytes.fromhex("71 23 0f a3")
    d = make_device(product_id, first)
    d._ble_version = 0
    asyncio.run(d.turn_on())
    assert last_payload(d)[0] == 0x3B


@pytest.mark.parametrize("product_id", [0x44, 0x54, 0xA1, 0xA2])
def test_products_with_no_switch_led_v2_get_0x71_without_a_version(product_id):
    """These have no switch_led_v2 at any version, so the version is not needed."""
    d = make_device(product_id, None)
    d._ble_version = None
    asyncio.run(d.turn_on())
    assert last_payload(d) == bytes.fromhex("71 23 0f a3")


@pytest.mark.parametrize("led_version", [None, 0, 1, 5, 30])
@pytest.mark.parametrize("product_id", [0xA3, 0x1D])
def test_0xa3_and_0x1d_power_is_0x3b_at_every_version(product_id, led_version):
    """0xA3 has switch_led_v2 from version 0 in the Dazzle Bright database (v43).

    The bundled JSON said 1, which made 2.0.1-beta35 send 0x71 at LED version 0.
    0x1D is not in the database and keeps 0x3B.
    """
    d = make_device(product_id, led_version)
    asyncio.run(d.turn_on())
    assert last_payload(d) == bytes.fromhex("3b 23 00 00 00 00 00 00 00 32 00 00 90")


def test_issue_99_device_keeps_0x3b_power():
    """Product 0x08, BLE 5, LED version 3 (issue #99)."""
    d = make_device(0x08)
    d._parse_state_response(bytes.fromhex("810823612310FFF1FF000300F022"))
    asyncio.run(d.turn_on())
    assert last_payload(d)[:2] == bytes.fromhex("3b 23")


@pytest.mark.parametrize("product_id", sorted(POWER_3B_FIELD_CONFIRMED_PRODUCT_IDS))
def test_field_confirmed_products_keep_0x3b_power(product_id):
    # 0x33 (#86), 0x35 (#71), 0x41 (#119, LED version 4 with switch_led_v2 from 8)
    d = make_device(product_id, 4)
    asyncio.run(d.turn_on())
    assert last_payload(d)[:2] == bytes.fromhex("3b 23")


@pytest.mark.parametrize("product_id", [0x27, 0x1D, 0x80, 0xD1])
def test_products_outside_the_app_database_keep_0x3b_power(product_id):
    d = make_device(product_id, 0)
    asyncio.run(d.turn_on())
    assert last_payload(d)[:2] == bytes.fromhex("3b 23")


def test_iotbt_devices_are_not_affected():
    d = make_device(0x00, 0, name="IOTBT812")
    assert not d.uses_switch_led_power
    assert not d.uses_colour_data
    assert not d.uses_symp_scene


# ----- 0x31 colour: the product's own colour_data form -----

@pytest.mark.parametrize(
    ("rgb", "brightness", "expected"),
    [
        # App capture, issue #24, product 0x08
        ((255, 0, 0), 255, "31 ff 00 00 00 00 0f 3f"),
        ((0, 255, 0), 255, "31 00 ff 00 00 00 0f 3f"),
        ((0, 0, 255), 255, "31 00 00 ff 00 00 0f 3f"),
    ],
)
def test_rgb_only_colour_matches_issue_24_capture(rgb, brightness, expected):
    d = make_device(0x08, 5)
    asyncio.run(d.set_rgb_color(rgb, brightness))
    assert last_payload(d) == bytes.fromhex(expected)


def test_0x3c_uses_the_same_rgb_only_form():
    d = make_device(0x3C, 3)
    asyncio.run(d.set_rgb_color((1, 2, 3), 255))
    assert last_payload(d) == cks("31 01 02 03 00 00 0f")


@pytest.mark.parametrize("product_id", [0x06, 0x48, 0x44, 0x54])
def test_rgbw_colour_is_8_bytes_with_f0(product_id):
    d = make_device(product_id, 0)
    asyncio.run(d.set_rgb_color((1, 2, 3), 255))
    assert last_payload(d) == cks("31 01 02 03 00 f0 0f")


@pytest.mark.parametrize("product_id", [0x07, 0x0E, 0x1E, 0x29, 0x35])
def test_rgbcw_colour_stays_9_bytes(product_id):
    d = make_device(product_id, 0)
    asyncio.run(d.set_rgb_color((1, 2, 3), 255))
    assert last_payload(d) == cks("31 01 02 03 00 00 f0 0f")


@pytest.mark.parametrize("product_id", sorted(COLOUR_0x31_9BYTE_FIELD_CONFIRMED_PRODUCT_IDS))
def test_field_confirmed_products_keep_the_9_byte_colour(product_id):
    d = make_device(product_id, 5)  # 0x33, issue #86
    asyncio.run(d.set_rgb_color((1, 2, 3), 255))
    assert last_payload(d) == cks("31 01 02 03 00 00 f0 0f")


@pytest.mark.parametrize("product_id", [0x1B, 0x20, 0x26])
def test_simple_products_outside_the_database_keep_the_9_byte_colour(product_id):
    d = make_device(product_id, 0)
    asyncio.run(d.set_rgb_color((1, 2, 3), 255))
    assert last_payload(d) == cks("31 01 02 03 00 00 f0 0f")


# ----- white on RGBW products: warm_value, 8 bytes -----

@pytest.mark.parametrize("product_id", [0x06, 0x48, 0x44, 0x54])
def test_single_white_channel_uses_warm_value(product_id):
    d = make_device(product_id, 0)
    assert d.has_color_temp
    asyncio.run(d.set_color_temp(2700, 128))
    assert last_payload(d) == cks("31 00 00 00 80 0f 0f")


def test_rgbcw_white_keeps_two_white_bytes():
    d = make_device(0x35, 0)
    asyncio.run(d.set_color_temp(2700, 255))
    payload = last_payload(d)
    assert len(payload) == 9
    assert payload[:4] == bytes.fromhex("31 00 00 00") and payload[6:8] == bytes.fromhex("0f 0f")


# ----- CCT lamps 9 and 28: 3B B1, as the app's CCT pages send -----

@pytest.mark.parametrize(
    ("product_id", "led_version"),
    [(9, None), (9, 0), (9, 5), (28, None), (28, 0), (28, 5)],
)
def test_cct_lamps_use_0x3b_b1(product_id, led_version):
    """device_cct / device_cct_lamp -> _onSendCCTCommand -> buildCCTHEXCommand.

    The products' own temp_value_v2 template (35 B1) is not what the control
    page sends, and no Dart builder emits opcode 0x35.
    """
    d = make_device(product_id, led_version)
    asyncio.run(d.set_color_temp(2700, 255))
    assert last_payload(d) == cks("3b b1 00 00 00 00 64 00 00 00 00 00")
    asyncio.run(d.set_color_temp(6500, 128))
    assert last_payload(d) == cks("3b b1 00 00 00 64 32 00 00 00 00 00")
    # 2.0.1-beta32 bytes for 3000 K at brightness 128
    asyncio.run(d.set_color_temp(3000, 128))
    assert last_payload(d) == bytes.fromhex("3b b1 00 00 00 07 32 00 00 00 00 00 25")


def test_0x35_builder_documents_the_template_only():
    assert bytes(protocol.build_cct_command_0x35(100, 50))[8:] == cks("35 b1 64 32 00 00 00 01")


@pytest.mark.parametrize("product_id", [0x52, 0x16, 0x62])
def test_other_cct_products_keep_0x3b_b1(product_id):
    d = make_device(product_id, 3)
    asyncio.run(d.set_color_temp(6500, 255))
    assert last_payload(d)[:2] == bytes.fromhex("3b b1")


# ----- 0xA1: old Symphony -----

def test_a1_colour_is_the_legacy_0x31_form():
    d = make_device(0xA1, 0)
    asyncio.run(d.set_rgb_color((255, 128, 0), 255))
    assert last_payload(d) == cks("31 ff 80 00 00 00 0f")


def test_a1_colour_is_scaled_by_brightness():
    d = make_device(0xA1, 0)
    asyncio.run(d.set_rgb_color((255, 0, 0), 128))
    assert last_payload(d) == cks("31 80 00 00 00 00 0f")


def test_a1_effects_use_0x61_with_a_16_bit_effect_number():
    d = make_device(0xA1, 0)
    effects = d.effect_list
    assert "Effect 1" in effects and "Effect 300" in effects and "Effect 301" not in effects
    asyncio.run(d.set_effect("Effect 1", speed=50))
    assert last_payload(d) == cks("61 00 64 32 0f")      # effect number 100
    asyncio.run(d.set_effect("Effect 300", speed=100))
    assert last_payload(d) == cks("61 01 8f 64 0f")      # effect number 399
    asyncio.run(d.set_effect("Effect 157", speed=1))
    assert last_payload(d) == cks("61 01 00 01 0f")      # effect number 256


def test_a1_led_settings_query():
    d = make_device(0xA1, 0)
    asyncio.run(d.query_led_settings())
    assert last_payload(d) == bytes.fromhex("63 12 23 36")
    other = make_device(0xA3, 1)
    asyncio.run(other.query_led_settings())
    assert last_payload(other) == cks("63 12 21 f0")


# ----- 0xA2 -----

def test_a2_colour_is_0x46():
    d = make_device(0xA2, 0)
    asyncio.run(d.set_rgb_color((255, 128, 0), 255))
    assert last_payload(d) == cks("46 ff 80 00 00 00")


def test_a2_effects_stay_0x42():
    d = make_device(0xA2, 0)
    asyncio.run(d.set_effect("Effect 5", speed=50, brightness=255))
    assert last_payload(d)[:4] == bytes.fromhex("42 05 32 64")


@pytest.mark.parametrize("product_id", [0xA3, 0xA4, 0xA6])
def test_newer_symphony_keeps_0x3b_colour_and_0x42_effects(product_id):
    d = make_device(product_id, 1)
    asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert last_payload(d)[:2] == bytes.fromhex("3b a1")
    asyncio.run(d.set_effect("Effect 5", speed=50, brightness=255))
    assert last_payload(d)[:2] == bytes.fromhex("42 05")
    assert "Effect 100" in d.effect_list and "Effect 101" not in d.effect_list
