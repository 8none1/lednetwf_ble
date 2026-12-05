"""Colour and state fixes from the command audit (COMMAND_AUDIT.md, colour-state group).

M19 (colour_white_cct-3): single-white SIMPLE products with no warm_value
    template (0x04, 0x20, 0x26) got the kelvin split, so 6500 K put the whole
    level on a cool byte they lack and the light went dark.
state_parsing-v1_1-cct-lamps: CCT lamps 9 and 28 report brightness in byte 11
    and the cool share in byte 9 (ZENGGE StandardCCTDeviceInfo, Dazzle Bright
    DeviceLampsV2), whatever byte 4 holds.
M18 (state_parsing-a1-u16-mode): parsing for 0xA1 is unchanged; a debug line
    records bytes 3-4 so a user log can settle the 16-bit mode question.

No device captures exist for these products, so the frames below are built
from the app sources' byte layouts.
"""
from __future__ import annotations

import asyncio
import logging
from unittest.mock import MagicMock

import pytest

from lednetwf_ble.const import MAX_KELVIN, MIN_KELVIN
from lednetwf_ble.device import LEDNetWFDevice


def make_device(product_id: int, led_version: int | None = 0, ble_version: int = 5):
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=product_id)
    d._ble_version = ble_version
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


def state_81(product_id: int, mode: int, sub_mode: int, value1: int = 0,
             rgb: tuple[int, int, int] = (0, 0, 0), b9: int = 0,
             led_version: int = 0x03, b11: int = 0, b12: int = 0) -> bytes:
    """A 14-byte 0x81 reply with a valid checksum."""
    body = bytes([0x81, product_id, 0x23, mode, sub_mode, value1, *rgb,
                  b9, led_version, b11, b12])
    return body + bytes([sum(body) & 0xFF])


# ----- M19: single white channel, no warm_value template -----

@pytest.mark.parametrize("product_id", [0x04, 0x20, 0x26])
@pytest.mark.parametrize("ble_version", [4, 5])
@pytest.mark.parametrize("kelvin", [MIN_KELVIN, 4000, MAX_KELVIN])
def test_single_white_without_template_puts_level_on_warm_byte(product_id, ble_version, kelvin):
    d = make_device(product_id, 0, ble_version)
    assert d.has_color_temp
    asyncio.run(d.set_color_temp(kelvin, 128))
    # 9-byte 0x31 white: WW = level, CW = 0, at every temperature
    assert last_payload(d) == cks("31 00 00 00 80 00 0f 0f")


@pytest.mark.parametrize("product_id", [0x04, 0x20, 0x26])
def test_single_white_without_template_at_6500k_is_not_dark(product_id):
    """The old kelvin split sent WW=0, CW=255 here, a channel these lack."""
    d = make_device(product_id)
    asyncio.run(d.set_color_temp(MAX_KELVIN, 255))
    payload = last_payload(d)
    assert payload[4] == 0xFF and payload[5] == 0x00


@pytest.mark.parametrize("product_id", [0x06, 0x48, 0x44, 0x54])
def test_single_white_with_template_still_uses_warm_value(product_id):
    """Blast radius: products with their own warm_value keep the 8-byte form."""
    d = make_device(product_id)
    asyncio.run(d.set_color_temp(MAX_KELVIN, 128))
    assert last_payload(d) == cks("31 00 00 00 80 0f 0f")


@pytest.mark.parametrize("product_id", [0x07, 0x25, 0x35])
def test_two_white_products_keep_the_kelvin_split(product_id):
    """Blast radius: products with a cool channel still split by temperature."""
    d = make_device(product_id)
    asyncio.run(d.set_color_temp(MAX_KELVIN, 255))
    payload = last_payload(d)
    assert payload[:4] == bytes.fromhex("31 00 00 00")
    assert payload[4] == 0x00 and payload[5] == 0xFF


# ----- state_parsing-v1_1-cct-lamps: products 9 and 28 -----

@pytest.mark.parametrize("product_id", [0x09, 0x1C])
@pytest.mark.parametrize("sub_mode", [0x0F, 0xF0, 0x23, 0x00])
def test_cct_lamp_reads_brightness_byte_11_and_cool_byte_9(product_id, sub_mode):
    d = make_device(product_id)
    # byte 5 = 0x10 and RGB = (0xFF, 0, 0) would give other answers through
    # the old white-mode (byte 5) and unknown-mode (HSV) branches.
    d._parse_state_response(state_81(product_id, 0x61, sub_mode, value1=0x10,
                                     rgb=(0xFF, 0, 0), b9=100, b11=50))
    assert d.is_on
    assert d.brightness == round(50 * 255 / 100)
    assert d.color_temp_kelvin == MAX_KELVIN
    assert d.rgb_color is None
    assert d.effect is None


@pytest.mark.parametrize("product_id", [0x09, 0x1C])
def test_cct_lamp_warm_end_and_full_brightness(product_id):
    d = make_device(product_id)
    d._parse_state_response(state_81(product_id, 0x61, 0x0F, b9=0, b11=100))
    assert d.brightness == 255
    assert d.color_temp_kelvin == MIN_KELVIN


@pytest.mark.parametrize("product_id", [0x09, 0x1C])
def test_cct_lamp_mid_temperature(product_id):
    d = make_device(product_id)
    d._parse_state_response(state_81(product_id, 0x61, 0x0F, b9=50, b11=25))
    assert d.brightness == round(25 * 255 / 100)
    assert d.color_temp_kelvin == int(MIN_KELVIN + 50 * (MAX_KELVIN - MIN_KELVIN) / 100)


@pytest.mark.parametrize("product_id", [0x16, 0x52, 0x62])
def test_other_cct_products_keep_the_byte_5_white_read(product_id):
    """Blast radius: other CCT products still read white from byte 5 when byte 4 is 0F."""
    d = make_device(product_id)
    d._parse_state_response(state_81(product_id, 0x61, 0x0F, value1=0x32, b9=0, b11=100))
    assert d.brightness == int(0x32 * 255 / 100)
    assert d.color_temp_kelvin == MIN_KELVIN


# ----- M18: 0xA1 mode debug line, parsing unchanged -----

def test_a1_state_logs_mode_bytes(caplog):
    d = make_device(0xA1)
    frame = state_81(0xA1, 0x61, 0x23, rgb=(0x10, 0x20, 0x30))
    with caplog.at_level(logging.DEBUG):
        d._parse_state_response(frame)
    lines = [r.getMessage() for r in caplog.records if "0xA1 state mode bytes" in r.getMessage()]
    assert len(lines) == 1
    assert "byte3=0x61 byte4=0x23 (u16=0x6123)" in lines[0]
    assert "derived mode_type=0x61 sub_mode=0x23" in lines[0]
    assert frame.hex(" ") in lines[0]


def test_a1_state_parse_is_unchanged():
    """Static 0xA1 frame `81 A1 23 61 23 ..` still lands in the unknown branch."""
    d = make_device(0xA1)
    d._parse_state_response(state_81(0xA1, 0x61, 0x23, rgb=(0x00, 0x80, 0x00)))
    assert d.rgb_color == (0, 255, 0)
    assert d.brightness == int(50 * 255 / 100)


def test_no_a1_debug_line_for_other_products(caplog):
    d = make_device(0xA3)
    with caplog.at_level(logging.DEBUG):
        d._parse_state_response(state_81(0xA3, 0x61, 0xF0, rgb=(0x10, 0x20, 0x30)))
    assert not [r for r in caplog.records if "0xA1 state mode bytes" in r.getMessage()]
