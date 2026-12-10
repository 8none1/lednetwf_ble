"""Curtain-light family state read-back (issue #181).

Product 172 (0xAC), a 20x20 IOTBT curtain, broadcasts what it is showing:
byte 7 is 0x66 for a plain colour, 0x67 for a running 0xE0 0x02 effect and
0x69 for a music mode, byte 8 the effect or music mode and byte 9 the speed.
Only the power byte used to be read, so an effect started from the vendor app
or a remote never reached Home Assistant.

Bytes from the issue: identity 80 07 08 65 F0 43 1B 95 00 AC 13 03 01 02
(flags2 0x02, so not a segment lamp) and state 80 23 66 01 32 F0 00 ... with
the mode byte reading 0x67 while an effect was running.

The colour and brightness bytes are zero on this product whatever colour it
shows, so no colour is read.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from lednetwf_ble import device as device_mod
from lednetwf_ble import protocol
from lednetwf_ble.device import LEDNetWFDevice

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
# Product 172 curtain (issue #181)
ADV_CURTAIN_172 = bytes.fromhex("80070865F0431B9500AC13030102")
# Product 170 segment lamp (issue #114), flags2 0x0A
ADV_SEGMENT_170 = bytes.fromhex("80070865F0065C6800AA210A0107")
# Product 73 dual-colour string light
ADV_DUAL_73 = bytes.fromhex("21070865F088BDEF0049090901 00".replace(" ", ""))


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(device_mod.time, "monotonic", c)
    return c


def state_bytes(mode: int = 0x66, effect: int = 0x01, speed: int = 0x32) -> bytes:
    """His advert payload with the mode, effect and speed bytes substituted."""
    data = bytearray(bytes.fromhex(
        "8023660132F000000000000101900000010CAC02000000000000"
    ))
    data[2], data[3], data[4] = mode, effect, speed
    assert len(data) == 26
    return bytes(data)


def manu(mode: int = 0x66, effect: int = 0x01, speed: int = 0x32) -> dict[int, bytes]:
    return {0x5A02: state_bytes(mode, effect, speed)}


def frame(mode: int = 0x66, effect: int = 0x01, speed: int = 0x32) -> bytes:
    """The EA 81 frame the advert path builds from that payload."""
    return protocol.build_advert_state_frame(state_bytes(mode, effect, speed)[1:], 0xAC, 3)


def make_curtain(advert: bytes = ADV_CURTAIN_172) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:43:1B:95", "IOTBT195", product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: advert})
    return d


# ----- The parser -----

def test_effect_frame():
    state = protocol.parse_iotbt_curtain_state2(frame(0x67, 0x02, 0x32))
    assert state["is_on"] is True
    assert state["is_effect"] is True
    assert state["is_static_colour"] is False
    assert state["effect_id"] == 2
    assert state["speed"] == 50


def test_static_colour_frame():
    state = protocol.parse_iotbt_curtain_state2(frame(0x66, 0x01, 0x32))
    assert state["is_static_colour"] is True
    assert state["is_effect"] is False


def test_music_mode_is_shifted_for_the_effect_list():
    state = protocol.parse_iotbt_curtain_state2(frame(0x69, 0x01, 0x40))
    assert state["is_music"] is True
    assert state["effect_id"] == 0x100


@pytest.mark.parametrize("mode", [0x24, 0x25, 0x70, 0x00])
def test_other_families_mode_bytes_rejected(mode):
    assert protocol.parse_iotbt_curtain_state2(frame(mode)) is None


def test_short_frame_rejected():
    assert protocol.parse_iotbt_curtain_state2(frame()[:9]) is None


# ----- Which devices it applies to -----

def test_curtain_172_is_curtain_not_segment():
    d = make_curtain()
    assert d.advertised_product_id == 0xAC
    assert d.is_iotbt_curtain is True
    assert d.is_iotbt_segment is False


def test_segment_lamp_is_not_curtain():
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:06:5C:68", "IOTBTC68", product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_SEGMENT_170})
    assert d.is_iotbt_segment is True
    assert d.is_iotbt_curtain is False


def test_dual_colour_73_is_not_curtain():
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:88:BD:EF", "IOTBTDEF", product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_DUAL_73})
    assert d.is_iotbt_dual_color is True
    assert d.is_iotbt_curtain is False


# ----- Through an advert -----

def test_advert_effect_and_speed_applied(clock):
    d = make_curtain()
    clock.now += 1000
    assert d.update_from_advertisement(manu(0x67, 0x02, 0x32), {SERVICE_UUID_5A00: ADV_CURTAIN_172})
    assert d.effect == "Effect 2"
    assert d.effect_speed == 50
    assert d.is_on is True


def test_advert_plain_colour_clears_the_effect(clock):
    d = make_curtain()
    clock.now += 1000
    d.update_from_advertisement(manu(0x67, 0x02, 0x32), {SERVICE_UUID_5A00: ADV_CURTAIN_172})
    assert d.effect == "Effect 2"
    d.update_from_advertisement(manu(0x66, 0x01, 0x32), {SERVICE_UUID_5A00: ADV_CURTAIN_172})
    assert d.effect is None


def test_advert_speed_change_follows(clock):
    d = make_curtain()
    clock.now += 1000
    d.update_from_advertisement(manu(0x67, 0x02, 0x22), {SERVICE_UUID_5A00: ADV_CURTAIN_172})
    assert d.effect_speed == 34
    d.update_from_advertisement(manu(0x67, 0x02, 0x2B), {SERVICE_UUID_5A00: ADV_CURTAIN_172})
    assert d.effect_speed == 43


def test_advert_colour_bytes_are_not_read(clock):
    """They are zero on this product whatever colour the curtain shows."""
    d = make_curtain()
    clock.now += 1000
    before = d.brightness
    d.update_from_advertisement(manu(0x67, 0x02, 0x32), {SERVICE_UUID_5A00: ADV_CURTAIN_172})
    assert d.rgb_color is None
    assert d.brightness == before


# ----- Our own commands -----

def test_reply_to_our_own_command_is_dropped(clock):
    d = make_curtain()
    clock.now += 1000
    d.update_from_advertisement(manu(0x67, 0x05, 0x32), {SERVICE_UUID_5A00: ADV_CURTAIN_172})
    assert d.effect == "Effect 5"
    # HA sends a command, the light answers with the state from before it
    d._last_command_time = clock.now
    d._handle_state_frame(frame(0x67, 0x02, 0x32))
    assert d.effect == "Effect 5"
