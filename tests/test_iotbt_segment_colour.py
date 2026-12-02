"""Segment-family static colour (E1 03): hue and saturation are packed.

Vectors are TX frames from the issue #114 capture (IOTBTC68, Surplife app):

    e1 03 00 14 00 00 14 a1 00 64 55 ... (x20)   red at 85%
    e1 03 00 14 00 00 14 a1 4b e4 64 ... (x20)   hue 151, saturation 100
    e1 03 00 14 00 00 14 a1 3c 64 64 ... (x20)   hue 120, saturation 100

The second one separates the packed form, (hue << 7) | sat, from a plain
"hue // 2, saturation" pair: the hue is odd, so the saturation byte carries
+128 (0x64 + 0x80 = 0xE4).
"""
from __future__ import annotations

import pytest

from lednetwf_ble import protocol

HEADER = "e1 03 00 14 00 00 14"


def payload(packet: bytes) -> bytes:
    return bytes(packet[8:])


@pytest.mark.parametrize(
    ("rgb", "brightness", "entry"),
    [
        ((255, 0, 0), 85, "a1 00 64 55"),      # even hue: both readings agree
        ((0, 255, 0), 100, "a1 3c 64 64"),     # hue 120
        ((0, 255, 133), 100, "a1 4b e4 64"),   # hue 151: needs the odd-hue bit
    ],
)
def test_segment_colour_matches_capture(rgb, brightness, entry):
    assert protocol.rgb_to_hsv(*rgb)[1] == 100
    packet = protocol.build_iotbt_segment_color_command(*rgb, brightness, segment_count=20)
    assert packet[7] == 0x0B
    assert payload(packet) == bytes.fromhex(HEADER + (" " + entry) * 20)


def test_odd_hue_round_trips_through_the_state_parser_packing():
    """The entry bytes decode back to the hue that went in."""
    h, s, _ = protocol.rgb_to_hsv(0, 255, 133)
    assert h == 151
    entry = payload(protocol.build_iotbt_segment_color_command(0, 255, 133))[7:11]
    packed = (entry[1] << 8) | entry[2]
    assert (packed >> 7, packed & 0x7F) == (h, s)
