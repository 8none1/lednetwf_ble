"""Curtain-light (default IOTBT family) colour: E2 0B with a packed HSV word.

Source: buildHEXColorFulSingleColorCmd, blutter asm
magichome2_send_command/src/curtain_light/builder.dart:6952-7210:

    H7 = toInt(hue * 120 / 360), S4 = toInt(sat * 15 / 100), V5 = toInt(val * 31 / 100)
    word = ((H7 & 0x7F) << 9) | ((S4 & 0x0F) << 5) | (V5 & 0x1F), big-endian after E2 0B

Captures: pcap/surplife.pcapng, the Surplife app driving IOTBT812 (product 194).
"""
from __future__ import annotations

import asyncio
import colorsys
import math
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.device import LEDNetWFDevice


def payload(packet) -> bytes:
    return bytes(packet)[8:]


def app_word(r: int, g: int, b: int, value_pct: float) -> int:
    """The app's formula, written out with Flutter's HSVColor arithmetic."""
    red, green, blue = r / 255, g / 255, b / 255
    high, low = max(red, green, blue), min(red, green, blue)
    delta = high - low
    if delta == 0:
        hue = 0.0
    elif high == red:
        hue = 60.0 * (((green - blue) / delta) % 6)
    elif high == green:
        hue = 60.0 * (((blue - red) / delta) + 2)
    else:
        hue = 60.0 * (((red - green) / delta) + 4)
    sat = 0.0 if high == 0 else delta / high
    # A hair of slack so that float noise cannot land just under an integer
    h7 = math.floor(hue * 120 / 360 + 1e-9)
    s4 = math.floor(sat * 100 * 15 / 100 + 1e-9)
    v5 = math.floor(value_pct * 31 / 100 + 1e-9)
    return ((h7 & 0x7F) << 9) | ((s4 & 0x0F) << 5) | (v5 & 0x1F)


def unpack(word: int) -> tuple[int, int, int]:
    return (word >> 9) & 0x7F, (word >> 5) & 0x0F, word & 0x1F


# ----- the captured commands -----

@pytest.mark.parametrize(
    ("rgb", "brightness", "expected"),
    [
        ((0, 255, 0), 100, "e20b51ff"),   # green: H7 40, S4 15, V5 31
        ((0, 0, 255), 100, "e20ba1ff"),   # blue: H7 80
        ((255, 0, 0), 100, "e20b01ff"),   # red: H7 0
    ],
)
def test_captured_colours(rgb, brightness, expected):
    assert payload(protocol.build_iotbt_color_command(*rgb, brightness)).hex() == expected


# Every `e2 0b 01 xx` in the capture: red, with the brightness slider moving
CAPTURED_RED_LEVELS = [
    0xE0, 0xE2, 0xE4, 0xE5, 0xE7, 0xEA, 0xEB, 0xEE, 0xEF, 0xF1, 0xF4, 0xF6, 0xF8, 0xFA, 0xFF,
]


@pytest.mark.parametrize("low_byte", CAPTURED_RED_LEVELS)
def test_captured_red_brightness_bytes_decode_as_packed_words(low_byte):
    """Each captured pair is hue 0, saturation 15 and a 5-bit value."""
    assert unpack(0x0100 | low_byte) == (0, 15, low_byte & 0x1F)


@pytest.mark.parametrize("low_byte", [b for b in CAPTURED_RED_LEVELS if b != 0xE0])
def test_captured_red_brightness_bytes_can_be_sent(low_byte):
    """Some brightness percentage gives each captured pair (V5 = 0 excepted)."""
    v5 = low_byte & 0x1F
    pct = math.ceil(v5 * 100 / 31)
    assert payload(protocol.build_iotbt_color_command(255, 0, 0, pct)) == bytes([0xE2, 0x0B, 0x01, low_byte])


# ----- the app's formula -----

@pytest.mark.parametrize("rgb", [
    (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255), (255, 0, 255),
    (255, 128, 0), (255, 64, 0), (128, 0, 255), (255, 200, 200), (200, 255, 220),
    (255, 255, 255), (128, 128, 128), (10, 20, 30), (255, 254, 253), (1, 0, 0),
    (255, 0, 1), (254, 255, 0), (17, 99, 201), (201, 99, 17),
])
@pytest.mark.parametrize("brightness", [1, 3, 4, 10, 33, 50, 67, 99, 100])
def test_matches_the_app_formula(rgb, brightness):
    word = protocol.iotbt_pack_hsv(*rgb, brightness)
    expected = app_word(*rgb, brightness)
    h7, s4, v5 = unpack(expected)
    # The one difference from the app: brightness above 0 is never V5 = 0
    assert unpack(word) == (h7, s4, max(1, v5))


def test_matches_the_app_formula_over_the_hue_wheel():
    for degrees in range(0, 360):
        r, g, b = (round(c * 255) for c in colorsys.hsv_to_rgb(degrees / 360, 1, 1))
        assert protocol.iotbt_pack_hsv(r, g, b, 100) == app_word(r, g, b, 100), degrees


def test_hue_has_3_degree_steps_and_stays_in_7_bits():
    seen = set()
    for degrees in range(0, 360):
        r, g, b = (round(c * 255) for c in colorsys.hsv_to_rgb(degrees / 360, 1, 1))
        h7, s4, v5 = unpack(protocol.iotbt_pack_hsv(r, g, b, 100))
        assert 0 <= h7 <= 119 and s4 == 15 and v5 == 31
        assert abs(h7 * 3 - degrees) <= 3
        seen.add(h7)
    assert len(seen) > 100   # the old builder had 24 hues


# ----- what was wrong before -----

def test_white_is_saturation_zero_not_pink():
    """Was e2 0b 00 ff: hue 0 at saturation 7/15."""
    assert payload(protocol.build_iotbt_color_command(255, 255, 255, 100)).hex() == "e20b001f"
    assert payload(protocol.build_iotbt_color_command(128, 128, 128, 50)).hex() == "e20b000f"
    assert payload(protocol.build_iotbt_white_command(100)).hex() == "e20b001f"


def test_pastels_keep_their_saturation():
    # Pale red: saturation 55 / 255 -> S4 = 3
    h7, s4, v5 = unpack(protocol.iotbt_pack_hsv(255, 200, 200, 100))
    assert (h7, s4, v5) == (0, 3, 31)
    assert payload(protocol.build_iotbt_color_command(255, 200, 200, 100)).hex() == "e20b007f"


def test_brightness_is_linear():
    """Was gamma 2.2: 50% sent level 7 and anything below about 15% sent 0."""
    assert unpack(protocol.iotbt_pack_hsv(255, 0, 0, 50))[2] == 15
    assert unpack(protocol.iotbt_pack_hsv(255, 0, 0, 25))[2] == 7
    assert unpack(protocol.iotbt_pack_hsv(255, 0, 0, 10))[2] == 3
    assert unpack(protocol.iotbt_pack_hsv(255, 0, 0, 1))[2] == 1    # app: 0
    assert unpack(protocol.iotbt_pack_hsv(255, 0, 0, 0))[2] == 0


@pytest.mark.parametrize("hue_bin", range(24))
def test_saturated_colours_stay_within_one_step_of_the_old_bytes(hue_bin):
    """The old builder sent <bin * 10 + 1> <0xFF> at full brightness.

    The six primary and secondary colours (every fourth bin) are byte-identical.
    The others can land one 3 degree step lower, because an 8-bit RGB colour
    sits a fraction under the 15 degree mark and the app truncates.
    """
    r, g, b = (round(c * 255) for c in colorsys.hsv_to_rgb(hue_bin / 24, 1, 1))
    sent = payload(protocol.build_iotbt_color_command(r, g, b, 100))
    old = bytes([0xE2, 0x0B, hue_bin * 10 + 1, 0xFF])
    if hue_bin % 4 == 0:
        assert sent == old
    else:
        assert sent[:2] == old[:2] and sent[3] == 0xFF
        assert sent[2] in (old[2], old[2] - 2)


# ----- through the device -----

def make_device(name: str = "IOTBT812", product_id: int = 194):
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", name, product_id=0)
    d._iotbt_product_id = product_id
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    return d


def test_device_sends_packed_colour_with_cmd_family_0x0a():
    d = make_device()
    if d.is_iotbt_segment or d.is_iotbt_e0 or d.is_iotbt_v3:
        pytest.skip("product 194 is not on the default family in this build")
    asyncio.run(d.set_rgb_color((0, 255, 0), 255))
    assert d.sent[-1][7] == 0x0A
    assert d.sent[-1][8:].hex() == "e20b51ff"
    asyncio.run(d.set_rgb_color((255, 255, 255), 128))
    assert d.sent[-1][8:].hex() == "e20b000f"
