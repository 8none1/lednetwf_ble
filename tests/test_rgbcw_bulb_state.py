"""RGBCW bulb state decode (issue #106).

Products 0x35, 0x0E, 0x1E, 0x29 and 0x3B decode state the way ZENGGE
RGBCWBulbDeviceInfo does: white/CCT when the mode byte is 0x61/0x62/0x63/
0xA1/0xA2 and WW (byte 9) or CW (byte 11) is above zero, else RGB from bytes
6-8. Brightness is WW + CW (capped at 255), colour temperature CW / (WW + CW)
from 2700 K to 6500 K.

Frames from issue #106 (Bulb_RGBCW_R120, product 0x35, LED version 9):

    81 35 23 61 17 01 00 00 00 FF 09 00 0F 69   on, warm white, full
    81 35 24 61 17 01 00 00 00 FF 09 00 0F 6A   off

Byte 9 took 0x74, 0x47 and 0x78 in replies about 0.3 s after a command (the
fade); those frames are rebuilt here with the same layout.
"""
from __future__ import annotations

import asyncio

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.const import EffectType

from test_app_command_choice import cks, last_payload, make_device

ISSUE_106_ON = bytes.fromhex("813523611701000000FF09000F69")
ISSUE_106_OFF = bytes.fromhex("813524611701000000FF09000F6A")

RGBCW_BULBS = [0x35, 0x0E, 0x1E, 0x29, 0x3B]


def state_81(product_id, ww, cw, rgb=(0, 0, 0), power=0x23, mode=0x61,
             sub_mode=0x17, led_version=0x09, b12=0x0F) -> bytes:
    r, g, b = rgb
    return cks(
        f"81 {product_id:02x} {power:02x} {mode:02x} {sub_mode:02x} 01 "
        f"{r:02x} {g:02x} {b:02x} {ww:02x} {led_version:02x} {cw:02x} {b12:02x}"
    )


def advert(product_id, ww, cw, rgb=(0, 0, 0), power=0x23, mode=0x61,
           sub_mode=0x17) -> dict[int, bytes]:
    """Format B manufacturer data: 14 identity bytes then the state block,
    which mirrors the 0x81 reply from byte 2 (WW at 21, CW at 23)."""
    r, g, b = rgb
    identity = f"5b 05 2c 65 2f 00 00 00 00 {product_id:02x} 62 09 01 02"
    state = (
        f"{power:02x} {mode:02x} {sub_mode:02x} 01 {r:02x} {g:02x} {b:02x} "
        f"{ww:02x} 09 {cw:02x} 0f 00 00"
    )
    return {0x5A00: bytes.fromhex(identity + state)}


# ----- 0x81 reply -----

def test_issue_106_frame_is_warm_white_full_brightness():
    d = make_device(0x35, 9)
    d._parse_state_response(ISSUE_106_ON)
    assert d.is_on is True
    assert d.rgb_color is None
    assert d.color_temp_kelvin == 2700
    assert d.brightness == 255
    assert round(d.brightness * 100 / 255) == 100


def test_issue_106_off_frame():
    d = make_device(0x35, 9)
    d._parse_state_response(ISSUE_106_OFF)
    assert d.is_on is False
    assert d.rgb_color is None
    assert d.color_temp_kelvin == 2700
    assert d.brightness == 255


@pytest.mark.parametrize("ww", [0x74, 0x47, 0x78])
def test_fade_frames_are_warm_white_at_the_fade_level(ww):
    d = make_device(0x35, 9)
    d._parse_state_response(state_81(0x35, ww, 0))
    assert d.color_temp_kelvin == 2700
    assert d.brightness == ww
    assert d.rgb_color is None


def test_cool_white_is_6500k():
    d = make_device(0x35, 9)
    d._parse_state_response(state_81(0x35, 0x00, 0xFF))
    assert d.color_temp_kelvin == 6500
    assert d.brightness == 255


def test_mixed_white():
    d = make_device(0x35, 9)
    d._parse_state_response(state_81(0x35, 0x40, 0x40))  # half and half
    assert d.color_temp_kelvin == 4600
    assert d.brightness == 0x80


def test_ww_plus_cw_over_255_is_capped():
    d = make_device(0x35, 9)
    d._parse_state_response(state_81(0x35, 0xC0, 0xC0))
    assert d.brightness == 255
    assert d.color_temp_kelvin == 4600


@pytest.mark.parametrize("product_id", RGBCW_BULBS)
@pytest.mark.parametrize("mode", [0x61, 0x62, 0x63, 0xA1, 0xA2])
def test_white_modes_for_every_rgbcw_bulb(product_id, mode):
    d = make_device(product_id, 9)
    d._parse_state_response(state_81(product_id, 0x00, 0xFF, mode=mode))
    assert d.color_temp_kelvin == 6500
    assert d.brightness == 255
    assert d.rgb_color is None


def test_no_white_is_rgb_and_never_divides_by_zero():
    assert protocol.decode_rgbcw_bulb_white(0x35, 0x61, 0, 0) is None
    d = make_device(0x35, 9)
    d._parse_state_response(state_81(0x35, 0, 0, rgb=(0, 0, 0)))
    assert d.color_temp_kelvin is None
    assert d.rgb_color == (0, 0, 0)


def test_rgb_frame_for_0x35():
    d = make_device(0x35, 9)
    d._parse_state_response(state_81(0x35, 0, 0, rgb=(0x80, 0x00, 0x40)))
    assert d.color_temp_kelvin is None
    assert d.rgb_color == (255, 0, 128)
    assert d.brightness == 128


def test_white_then_rgb_then_white():
    d = make_device(0x35, 9)
    d._parse_state_response(ISSUE_106_ON)
    d._parse_state_response(state_81(0x35, 0, 0, rgb=(0xFF, 0, 0)))
    assert d.color_temp_kelvin is None and d.rgb_color == (255, 0, 0)
    d._parse_state_response(state_81(0x35, 0x00, 0xFF))
    assert d.color_temp_kelvin == 6500 and d.rgb_color is None


# ----- advert -----

def test_advert_matches_the_0x81_decode():
    result = protocol.parse_manufacturer_data(
        advert(0x35, 0xFF, 0x00), "LEDnetWF0200352C652F", simple_effects=True
    )
    assert result["color_mode"] == "cct"
    assert result["white_brightness"] == 255
    assert result["white_kelvin"] == 2700


@pytest.mark.parametrize(("ww", "cw"), [(0xFF, 0), (0, 0xFF), (0x40, 0x40), (0x47, 0)])
def test_advert_and_reply_agree_on_the_device(ww, cw):
    by_reply = make_device(0x35, 9)
    by_reply._parse_state_response(state_81(0x35, ww, cw))
    by_advert = make_device(0x35, 9)
    by_advert.update_from_advertisement(advert(0x35, ww, cw), {})
    assert by_advert.color_temp_kelvin == by_reply.color_temp_kelvin
    assert by_advert.brightness == by_reply.brightness
    assert by_advert.rgb_color is None


def test_advert_rgb_for_0x35():
    result = protocol.parse_manufacturer_data(
        advert(0x35, 0, 0, rgb=(0x10, 0x20, 0x30)), "LEDnetWF0200352C652F",
        simple_effects=True,
    )
    assert result["color_mode"] == "rgb"
    assert result["rgb"] == (0x10, 0x20, 0x30)
    assert result.get("white_kelvin") is None


# ----- brightness slider in white mode -----

def test_brightness_slider_in_white_mode_sends_white():
    """light.py's brightness-only path for 0x35: no fixed white, no
    has_brightness_cmd, no effect, so a colour temperature and has_color_temp
    lead to set_color_temp(current kelvin, new brightness). Before the fix the
    kelvin was None and the rgb (0, 0, 0), so black was sent."""
    d = make_device(0x35, 9)
    d._parse_state_response(ISSUE_106_ON)
    assert not d.white_mode
    assert not d.has_brightness_cmd
    assert not d.effect
    assert d.color_temp_kelvin and d.has_color_temp
    assert d.effect_type == EffectType.SIMPLE and not d.uses_color_v2

    asyncio.run(d.set_color_temp(d.color_temp_kelvin, 122))
    # Legacy 0x31 white: WW 122, CW 0, white-only mode 0x0F
    assert last_payload(d) == cks("31 00 00 00 7a 00 0f 0f")


def test_colour_temperature_change_sends_both_channels():
    d = make_device(0x35, 9)
    d._parse_state_response(ISSUE_106_ON)
    asyncio.run(d.set_color_temp(6500, 255))
    assert last_payload(d) == cks("31 00 00 00 00 ff 0f 0f")


# ----- other products unchanged -----

def test_0x08_with_white_bytes_stays_rgb():
    # 0x08 is an RGB controller: bytes 9/11 do not make it white
    d = make_device(0x08, 5)
    d._parse_state_response(bytes.fromhex("810823612310FFF1FF000300F022"))
    assert d.color_temp_kelvin is None
    assert d.rgb_color is not None and any(d.rgb_color)
    d._parse_state_response(state_81(0x08, 0x80, 0x40, rgb=(0xFF, 0, 0), sub_mode=0x23, b12=0xF0))
    assert d.color_temp_kelvin is None
    assert d.rgb_color == (255, 0, 0)
    assert d.brightness == 255


def test_0x08_advert_is_unchanged():
    result = protocol.parse_manufacturer_data(
        advert(0x08, 0x80, 0x40, rgb=(0xFF, 0, 0), sub_mode=0x23), "LEDnetWF02",
        simple_effects=True,
    )
    assert result["color_mode"] == "rgb"
    assert result["rgb"] == (0xFF, 0, 0)
    assert result.get("white_kelvin") is None


def test_0x27_unified_white_is_unchanged():
    # Product 0x27 on BLE v5: single white channel, level in byte 9, flag in
    # byte 12. The 0x35 decode must not apply.
    d = make_device(0x27, 9)
    assert d.uses_color_v2
    d._parse_state_response(state_81(0x27, 0x80, 0x00, sub_mode=0x16, b12=0x0F))
    assert d.rgb_color is None
    assert d.brightness == int(round(0x80 * 100 / 255) * 255 / 100)
    assert d.color_temp_kelvin is None  # fixed white: no colour temperature


def test_0x27_unified_rgb_is_unchanged():
    d = make_device(0x27, 9)
    d._parse_state_response(state_81(0x27, 0x80, 0x00, rgb=(0, 0xFF, 0), sub_mode=0x16, b12=0xF0))
    assert d.rgb_color == (0, 255, 0)
    assert d.color_temp_kelvin is None


def test_0x06_white_frame_is_unchanged():
    # Legacy white layout (sub_mode 0x0F, brightness in byte 5)
    d = make_device(0x06, 5)
    d._parse_state_response(cks("81 06 23 61 0f 32 00 00 00 ff 05 00 00"))
    assert d.brightness == int(0x32 * 255 / 100)
    assert d.rgb_color is None
