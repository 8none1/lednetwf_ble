"""Candle mode (0x39) bytes, from the vendor app capture in issue #24.

The device is product 0x08 (its info reply gives lver 62_0008_25_05; the v1
integration called it "model 0x54" after manufacturer data byte 0). Payload
after the 8-byte transport header (cmdId 0x0B):

    39 d1 ff 00 00 01 64 01 6f   candle "low", fastest, 100%
    39 d1 ff 00 00 01 64 03 71   candle "high", fastest, 100%
    39 d1 ff 00 00 01 2e 03 3b   candle "high", fastest, 46%

Byte 1 is the app's exeType (D1 = colour) and byte 7 the flicker amplitude
(the app's "extent", 1-3).
"""
from __future__ import annotations

import pytest

from lednetwf_ble import protocol


def payload(packet: bytes) -> bytes:
    return bytes(packet[8:])


@pytest.mark.parametrize(
    ("brightness", "extent", "expected"),
    [
        (100, 1, "39 d1 ff 00 00 01 64 01 6f"),
        (100, 3, "39 d1 ff 00 00 01 64 03 71"),
        (46, 3, "39 d1 ff 00 00 01 2e 03 3b"),
    ],
)
def test_candle_matches_capture(brightness, extent, expected):
    packet = protocol.build_candle_command(255, 0, 0, speed=100, brightness=brightness, extent=extent)
    assert packet[7] == 0x0B
    assert payload(packet) == bytes.fromhex(expected)


def test_candle_default_extent_is_high():
    """The default is 3, the value the v1 integration sent."""
    assert payload(protocol.build_candle_command(255, 0, 0, 100, 100))[7] == 0x03


@pytest.mark.parametrize(("extent", "sent"), [(0, 1), (2, 2), (9, 3)])
def test_candle_extent_is_kept_in_the_app_range(extent, sent):
    assert payload(protocol.build_candle_command(1, 2, 3, extent=extent))[7] == sent
