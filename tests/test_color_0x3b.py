"""0x3B colour command bytes 7-9 are a fade time, never RGB (Dazzle Bright decompile)."""
import pytest

from lednetwf_ble import protocol


def _payload(packet: bytearray) -> bytes:
    # wrap_command adds an 8-byte header; the 13-byte 0x3B command follows.
    return bytes(packet[-13:])


@pytest.mark.parametrize("rgb", [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 126, 0)])
def test_fade_and_delay_bytes_are_zero(rgb):
    p = _payload(protocol.build_color_command_0x3B(*rgb, 50))
    assert p[0:2] == b"\x3b\xa1"
    assert p[7:12] == b"\x00\x00\x00\x00\x00"


def test_matches_colour_data_v2_with_no_delay():
    # Same command the app sends: identical to build_color_command_v2(delay=0).
    for rgb in [(255, 0, 0), (12, 200, 99), (0, 0, 255)]:
        assert protocol.build_color_command_0x3B(*rgb, 70)[-13:] == \
            protocol.build_color_command_v2(*rgb, 70, delay=0)[-13:]
