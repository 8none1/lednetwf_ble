"""Segment-family 0xEA 0x81 (DeviceState2) parsing, from the issue #114 capture.

Frames are copied from the IOTBTC68 Surplife capture (TX command, then the RX
state frame the lamp sent back).
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import device as device_mod
from lednetwf_ble import protocol
from lednetwf_ble.const import DEFAULT_EFFECT_SPEED
from lednetwf_ble.device import LEDNetWFDevice, OWN_COMMAND_REPLY_IGNORE_SECONDS

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
ADV_IOTBTC68 = bytes.fromhex("80070865F0065C6800AA210A0107")
ADV_IOTBT812 = bytes.fromhex("80070865F017581200C20E030105")

TAIL = "05 00 3c ff ff ff ff 01 00 00 00"


def frame(body: str) -> bytes:
    """Build an RX frame from bytes 6-15 (power .. white brightness)."""
    return bytes.fromhex(f"ea 81 01 00 aa 0a {body} {TAIL}")


# After E0 01 ... 64 (white mode, 100%)
WHITE_100 = frame("23 25 6f 32 f0 70 e4 64 00 64")
# After E0 01 ... 00 (white mode, 0%)
WHITE_0 = frame("23 25 6f 32 f0 70 e4 64 00 00")
# After E0 01 ... 19 (white mode, 25%): the lamp reports 0x18
WHITE_25 = frame("23 25 6f 32 f0 70 e4 64 00 18")
# After E0 01 ... 1e (white mode, 30%): the lamp reports 0x1d
WHITE_30 = frame("23 25 6f 32 f0 75 64 3e 00 1d")
# After E1 03 ... H=4b S=e4 V=64: still carries the previous colour (45 e4 64)
STATIC_LAGGED = frame("23 24 01 32 f0 45 e4 64 00 64")
# After E1 01 scene 0x01 speed 80
SCENE_01_SPEED_80 = frame("23 25 01 50 f0 3c 64 64 00 64")
# After E1 01 scene 0x06 at speeds 34, 1, 100, 95
SCENE_06 = {
    34: frame("23 25 06 22 f0 23 64 64 00 64"),
    1: frame("23 25 06 01 f0 23 64 64 00 64"),
    100: frame("23 25 06 64 f0 23 64 64 00 64"),
    95: frame("23 25 06 5f f0 23 64 64 00 64"),
}
# After 71 24 (power off), lamp in white mode
WHITE_OFF = frame("24 25 6f 32 f0 75 64 3e 00 1d")


def make_device(adv: bytes, name: str) -> LEDNetWFDevice:
    device = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", name, product_id=0x00)
    device.update_from_advertisement({}, {SERVICE_UUID_5A00: adv})
    return device


@pytest.fixture
def lamp() -> LEDNetWFDevice:
    device = make_device(ADV_IOTBTC68, "IOTBTC68")
    assert device.is_iotbt_segment
    return device


# ----- protocol.parse_iotbt_segment_state2 -----

def test_parse_white_mode():
    state = protocol.parse_iotbt_segment_state2(WHITE_100)
    assert state["is_on"] is True
    assert state["is_white_mode"] is True
    assert state["is_static_colour"] is False
    assert state["is_scene_mode"] is False
    assert state["white_brightness"] == 100


def test_parse_static_colour_packed_hue():
    state = protocol.parse_iotbt_segment_state2(STATIC_LAGGED)
    assert state["is_static_colour"] is True
    assert state["is_white_mode"] is False
    assert state["is_scene_mode"] is False
    # 0x45 0xE4 packed = (0x45E4 >> 7, 0xE4 & 0x7F)
    assert state["hue"] == 139
    assert state["saturation"] == 100
    assert state["value"] == 100


def test_scene_byte_01_is_not_static_colour():
    state = protocol.parse_iotbt_segment_state2(SCENE_01_SPEED_80)
    assert state["is_scene_mode"] is True
    assert state["is_static_colour"] is False
    assert state["scene"] == 0x01
    assert state["speed"] == 80


def test_parse_power_off():
    assert protocol.parse_iotbt_segment_state2(WHITE_OFF)["is_on"] is False


def test_parse_rejects_short_or_foreign_frames():
    assert protocol.parse_iotbt_segment_state2(WHITE_100[:15]) is None
    assert protocol.parse_iotbt_segment_state2(b"\x81" + WHITE_100[1:]) is None


# ----- LEDNetWFDevice._parse_device_state2_response -----

def test_led_config_still_parsed(lamp):
    # Byte 16 (0x05) is the IC type id, byte 23 (0x01) the segment count.
    lamp._parse_device_state2_response(WHITE_100)
    assert lamp._segments == 1
    assert lamp._led_count == 60
    assert lamp._ic_type_id == 5


def test_segment_count_from_byte_23(lamp):
    # Issue #160: IC type id 52 at byte 16, app shows 1 segment of 60 LEDs.
    data = bytearray(WHITE_100)
    data[16] = 0x34
    lamp._parse_device_state2_response(bytes(data))
    assert lamp._segments == 1
    assert lamp._ic_type_id == 52
    data[23] = 0x03
    lamp._parse_device_state2_response(bytes(data))
    assert lamp._segments == 3


def test_short_frame_defaults_to_one_segment(lamp):
    # The app uses 1 segment when the frame has no byte 23.
    lamp._parse_device_state2_response(WHITE_100[:23])
    assert lamp._segments == 1
    assert lamp._led_count == 60


def test_issue_83_curtain_frame():
    # Product 173 (IOTBT6BA) capture: IC id 1, 57 LEDs, 1 segment.
    device = make_device(ADV_IOTBTC68, "IOTBT6BA")
    data = bytes.fromhex("EA810100AD0A24256E31F00EDF380000010039FFFFFFFF01000001")
    device._parse_device_state2_response(data)
    assert device._segments == 1
    assert device._led_count == 57


@pytest.mark.parametrize(
    "data,expected",
    [(WHITE_100, 255), (WHITE_0, 0), (WHITE_25, 61), (WHITE_30, 74)],
)
def test_white_mode_brightness(lamp, data, expected):
    lamp._parse_device_state2_response(data)
    assert lamp.brightness == expected


@pytest.mark.parametrize("speed", sorted(SCENE_06))
def test_scene_speed(lamp, speed):
    lamp._parse_device_state2_response(SCENE_06[speed])
    assert lamp.effect_speed == speed


def test_scene_does_not_touch_brightness_or_effect(lamp):
    lamp._brightness = 128
    lamp._effect = "Summer Wind"
    lamp._parse_device_state2_response(SCENE_06[34])
    assert lamp.brightness == 128
    assert lamp.effect == "Summer Wind"


def test_static_colour_frame_within_window_is_dropped(lamp, monkeypatch):
    # HA just sent a colour; the reply arriving within 2 s carries the colour
    # from the command before and is dropped whole by _handle_state_frame.
    now = 1000.0
    monkeypatch.setattr(device_mod.time, "monotonic", lambda: now)
    lamp._rgb = (255, 0, 0)
    lamp._brightness = 200
    lamp._effect_speed = 42
    lamp._last_command_time = now
    now += OWN_COMMAND_REPLY_IGNORE_SECONDS - 0.1
    lamp._handle_state_frame(STATIC_LAGGED)
    assert lamp.rgb_color == (255, 0, 0)
    assert lamp.brightness == 200
    assert lamp.effect_speed == 42
    assert lamp._held_state_frame is None


def test_static_colour_frame_after_window_applies(lamp, monkeypatch):
    # After OWN_COMMAND_REPLY_IGNORE_SECONDS (or with no recent command), the
    # static colour in STATIC_LAGGED (hue 139, sat 100, val 100) applies.
    now = 1000.0
    monkeypatch.setattr(device_mod.time, "monotonic", lambda: now)
    lamp._rgb = (255, 0, 0)
    lamp._brightness = 128
    lamp._effect = "Summer Wind"
    lamp._last_command_time = now
    now += OWN_COMMAND_REPLY_IGNORE_SECONDS + 0.1
    lamp._handle_state_frame(STATIC_LAGGED)
    assert lamp.is_on is True
    assert lamp.rgb_color == protocol.hsv_to_rgb(139, 100, 100)
    assert lamp.brightness == 255
    assert lamp.effect is None


def test_static_colour_query_reply_inside_window_applies(lamp, monkeypatch):
    now = 1000.0
    monkeypatch.setattr(device_mod.time, "monotonic", lambda: now)
    lamp._last_command_time = now
    now += 0.1
    lamp._pending_state_response = asyncio.Event()
    lamp._handle_state_frame(frame("23 24 01 32 f0 78 64 32 00 00"))  # blue at 50%
    assert lamp.rgb_color == (0, 0, 255)
    assert lamp.brightness == 128


def test_static_colour_value_zero_does_not_overwrite_rgb(lamp):
    lamp._rgb = (10, 20, 30)
    lamp._brightness = 150
    lamp._parse_device_state2_response(frame("23 24 01 32 f0 00 00 00 00 00"))
    assert lamp.rgb_color == (10, 20, 30)
    assert lamp.brightness == 150


def test_static_colour_readback_undoes_grb_order(monkeypatch):
    # Product 173 fw 0x22 (IOTBTF65) defaults to GRB: wire green (hue 120)
    # on the lamp corresponds to requested red (255, 0, 0) in HA.
    now = 1000.0
    monkeypatch.setattr(device_mod.time, "monotonic", lambda: now)
    adv_f65 = bytes.fromhex("80070865f0de4f6500ad220a010d")
    f65 = make_device(adv_f65, "IOTBTF65")
    f65.set_iotbt_color_order_override("GRB")
    assert f65.iotbt_color_order == "GRB"

    # Wire hue 120 (3c 64 64) -> wire RGB (0, 255, 0) -> HA RGB (255, 0, 0)
    f65._handle_state_frame(frame("23 24 01 32 f0 3c 64 64 00 00"))
    assert f65.rgb_color == (255, 0, 0)
    assert f65.brightness == 255

    # Wire hue 0 (00 64 32) -> wire RGB (255, 0, 0) at 50% -> HA RGB (0, 255, 0)
    f65._handle_state_frame(frame("23 24 01 32 f0 00 64 32 00 00"))
    assert f65.rgb_color == (0, 255, 0)
    assert f65.brightness == 128

    # Wire blue (78 64 64) -> unchanged under GRB
    f65._handle_state_frame(frame("23 24 01 32 f0 78 64 64 00 00"))
    assert f65.rgb_color == (0, 0, 255)


def test_segment_advert_reads_static_colour_with_reverse_order(monkeypatch):
    now = 1000.0
    monkeypatch.setattr(device_mod.time, "monotonic", lambda: now)
    adv_f65 = bytes.fromhex("80070865f0de4f6500ad220a010d")
    f65 = make_device(adv_f65, "IOTBTF65")
    f65.set_iotbt_color_order_override("GRB")
    # V2 state bytes: power=0x23, mode=0x24 (static), fx=0x01, speed=0x32,
    # type=0xF0, hs=0x3C64 (hue 120, sat 100), val=0x32 (50%), cct=0, cctV=0,
    # plus 15 zero tail bytes to make 25 bytes total.
    state = bytes.fromhex("23240132f03c64320000") + bytes(15)
    assert f65.update_from_advertisement(
        {0x5A5B: bytes([0x80]) + state + b"\x00"},
        {SERVICE_UUID_5A00: adv_f65},
    ) is True
    assert f65.is_on is True
    assert f65.rgb_color == (255, 0, 0)
    assert f65.brightness == 128


def test_white_mode_power_off(lamp):
    lamp._parse_device_state2_response(WHITE_OFF)
    assert lamp.is_on is False


def test_telink_device_ignores_segment_fields():
    device = make_device(ADV_IOTBT812, "IOTBT812")
    assert not device.is_iotbt_segment
    device._brightness = 128
    device._parse_device_state2_response(WHITE_0)
    device._parse_device_state2_response(SCENE_06[34])
    assert device.brightness == 128
    assert device.effect_speed == DEFAULT_EFFECT_SPEED
    assert device._segments is None
