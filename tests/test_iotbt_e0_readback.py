"""EA 81 read-back for the E0 01 string-light family (issue #126).

Layout: both vendor apps (Dazzle Bright analysis/C_state_parsing.md 3.1-3.3).
Mode byte values: 197 and 253 0x24 static / 0x25 scene, 100 0xA3 / 0x71
(captures, issues #126 and #130, and direct writes on product 100).
Stale-reply rule: issue #114 capture, the frame straight after a colour command
carries the colour from before it.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble import device as device_mod
from lednetwf_ble import protocol
from lednetwf_ble.device import (
    OWN_COMMAND_REPLY_IGNORE_SECONDS,
    STATE_SETTLE_SECONDS,
    LEDNetWFDevice,
)

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"

STATIC = {197: 0x24, 253: 0x24, 100: 0xA3}
SCENE = {197: 0x25, 253: 0x25, 100: 0x71}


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


def make_device(product_id: int) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "E4:98:BB:00:00:01", "IOTBT0001", product_id=0x00)
    adv = bytes.fromhex("5B07E498BB000001") + product_id.to_bytes(2, "big") + bytes.fromhex("26070105")
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: adv})
    assert d.advertised_product_id == product_id
    assert d.is_iotbt_e0
    return d


def frame(product_id: int, mode: int, fx: int = 0x14, speed: int = 0x50,
          hue: int = 0, sat: int = 100, val: int = 100, power: int = 0x23) -> bytes:
    hs = ((hue & 0x1FF) << 7) | (sat & 0x7F)
    body = bytes([0xEA, 0x81, 0x01]) + product_id.to_bytes(2, "big") + bytes([
        0x08, power, mode, fx, speed, 0x00, hs >> 8, hs & 0xFF, val, 0x00, 0x00,
    ])
    return body + bytes(27 - len(body))


# ----- parsing -----

@pytest.mark.parametrize("pid", [197, 253, 100])
def test_static_colour_applies(clock, pid):
    d = make_device(pid)
    d._effect = "Christmas 1"
    d._handle_state_frame(frame(pid, STATIC[pid], hue=240, sat=100, val=50))
    assert d.is_on
    assert d.rgb_color == (0, 0, 255)
    assert d.brightness == 128
    assert d.effect is None


@pytest.mark.parametrize("pid", [197, 253, 100])
def test_odd_hue_uses_low_byte_bit(clock, pid):
    d = make_device(pid)
    # hue 1: 0x00 0xE4 (sat 100 | 0x80)
    d._handle_state_frame(frame(pid, STATIC[pid], hue=1, sat=100, val=100))
    assert d.rgb_color == protocol.hsv_to_rgb(1, 100, 100)
    assert d.brightness == 255


@pytest.mark.parametrize("pid", [197, 253, 100])
def test_scene_keeps_matching_effect_and_reads_speed(clock, pid):
    d = make_device(pid)
    name = d.effect_list[0]
    fx = d._iotbt_e0_scene_fx(name)
    d._effect = name
    d._brightness = 77
    d._handle_state_frame(frame(pid, SCENE[pid], fx=fx, speed=0x30))
    assert d.effect == name
    assert d.effect_speed == 0x30
    # Scene brightness is not readable
    assert d.brightness == 77


@pytest.mark.parametrize("pid", [197, 253, 100])
def test_scene_with_other_fx_clears_effect(clock, pid):
    d = make_device(pid)
    name = d.effect_list[0]
    fx = d._iotbt_e0_scene_fx(name)
    d._effect = name
    d._handle_state_frame(frame(pid, SCENE[pid], fx=(fx + 1) & 0xFF))
    assert d.effect is None


@pytest.mark.parametrize("pid", [197, 253, 100])
@pytest.mark.parametrize("kind", ["static", "scene"])
def test_running_music_effect_is_left_alone(clock, pid, kind):
    # What a music mode reports in bytes 7-8 is not captured, so the delayed
    # query reply must not clear the effect or overwrite the colour.
    d = make_device(pid)
    music = next(e for e in d.effect_list if e.startswith("Music:"))
    d._effect = music
    d._rgb = (10, 20, 30)
    mode = STATIC[pid] if kind == "static" else SCENE[pid]
    d._handle_state_frame(frame(pid, mode, hue=240, sat=100, val=50))
    assert d.effect == music
    assert d.rgb_color == (10, 20, 30)


def test_scene_speed_above_100_is_clamped(clock):
    d = make_device(197)
    d._handle_state_frame(frame(197, 0x25, fx=0x0A, speed=0xC8))
    assert d.effect_speed == 100


def test_product_134_zone_mode_leaves_state_alone(clock):
    d = make_device(134)
    assert not d.has_e0_readback
    d._rgb = (1, 2, 3)
    d._effect = "Christmas 1"
    d._handle_state_frame(frame(134, 0x66, fx=0x1A, speed=0x4B, hue=240))
    assert d.rgb_color == (1, 2, 3)
    assert d.effect == "Christmas 1"


@pytest.mark.parametrize("pid", [87, 195])
def test_other_products_read_power_only(clock, pid):
    d = make_device(pid)
    assert not d.has_e0_readback
    d._rgb = (1, 2, 3)
    d._effect = None
    d._handle_state_frame(frame(pid, 0x24, hue=240, power=0x24))
    assert d.is_on is False
    assert d.rgb_color == (1, 2, 3)


def test_unknown_mode_leaves_state_alone(clock):
    d = make_device(197)
    d._rgb = (1, 2, 3)
    d._effect = "Christmas 1"
    d._handle_state_frame(frame(197, 0x66, hue=240))
    assert d.rgb_color == (1, 2, 3)
    assert d.effect == "Christmas 1"


# ----- reply to our own command is dropped -----

def test_frame_within_window_after_command_is_dropped_whole(clock):
    d = make_device(197)
    d._rgb = (255, 0, 0)
    d._brightness = 255
    d._is_on = True
    d._last_command_time = clock.now
    clock.now += OWN_COMMAND_REPLY_IGNORE_SECONDS - 0.1
    d._handle_state_frame(frame(197, 0x24, hue=240, val=50, power=0x24))
    # Nothing applies, power included: HA keeps what it sent
    assert d.rgb_color == (255, 0, 0)
    assert d.brightness == 255
    assert d.is_on is True
    assert d._held_state_frame is None


def test_frame_inside_settle_window_is_dropped_not_held(clock):
    d = make_device(197)
    d._rgb = (255, 0, 0)
    d._last_command_time = clock.now
    clock.now += 0.05
    d._handle_state_frame(frame(197, 0x24, hue=240))
    assert d._held_state_frame is None
    assert d.rgb_color == (255, 0, 0)


def test_scene_fields_dropped_too(clock):
    d = make_device(197)
    d._effect = "Christmas 1"
    d._effect_speed = 40
    d._last_command_time = clock.now
    clock.now += 1.0
    d._handle_state_frame(frame(197, 0x25, fx=0x7F, speed=0x10))
    assert d.effect == "Christmas 1"
    assert d.effect_speed == 40


def test_frame_after_window_applies(clock):
    d = make_device(197)
    d._rgb = (255, 0, 0)
    d._last_command_time = clock.now
    clock.now += OWN_COMMAND_REPLY_IGNORE_SECONDS + 0.1
    d._handle_state_frame(frame(197, 0x24, hue=240, power=0x24))
    assert d.rgb_color == (0, 0, 255)
    assert d.is_on is False


def test_query_reply_inside_window_applies(clock):
    d = make_device(197)
    d._rgb = (255, 0, 0)
    d._last_command_time = clock.now
    clock.now += 0.1
    d._pending_state_response = asyncio.Event()
    d._handle_state_frame(frame(197, 0x24, hue=240))
    assert d.rgb_color == (0, 0, 255)


def test_unsolicited_frame_applies_at_once(clock):
    d = make_device(197)
    d._rgb = (255, 0, 0)
    d._last_command_time = clock.now - 60
    d._handle_state_frame(frame(197, 0x24, hue=120))
    assert d.rgb_color == (0, 255, 0)


@pytest.mark.parametrize("pid", [87, 134, 195, 514])
def test_other_products_keep_the_settle_hold(clock, pid):
    # The drop rule covers the read-back products only; others are held and
    # applied as before.
    d = make_device(pid)
    d._last_command_time = clock.now
    clock.now += 0.05
    payload = frame(pid, 0x24)
    d._handle_state_frame(payload)
    assert d._held_state_frame == payload


def test_no_query_is_sent_after_a_command(clock):
    d = make_device(197)
    client = MagicMock()
    client.is_connected = True
    client.write_gatt_char = AsyncMock()
    d._client = client

    async def ensure(*a, **k):
        return client
    d._ensure_connected = ensure
    asyncio.run(d._send_command(protocol.build_iotbt_e0_power_command(True)))
    assert client.write_gatt_char.await_count == 1
    d._hass.loop.call_later.assert_not_called()


def test_window_is_longer_than_settle():
    assert OWN_COMMAND_REPLY_IGNORE_SECONDS > STATE_SETTLE_SECONDS


# ----- Tail fields: point count and fixture shape (issue #126) -----

# gthrift's product 197 frame, a scene running on a 25-bulb string
GTHRIFT_FRAME = bytes.fromhex("EA810000C50823251432001801640000000019000000013B010019")


def test_point_count_and_shape_mask_parsed():
    tail = protocol.parse_iotbt_e0_tail(GTHRIFT_FRAME)
    assert tail["point_count"] == 25
    assert tail["shape_mask"] == 1  # 1 << 0, light strip


def test_tail_needs_a_full_frame():
    assert protocol.parse_iotbt_e0_tail(GTHRIFT_FRAME[:26]) is None


def test_point_count_fills_the_led_count():
    d = make_device(197)
    d._parse_device_state2_response(GTHRIFT_FRAME)
    assert d.led_count == 25


def test_absurd_point_count_left_alone():
    frame = bytearray(GTHRIFT_FRAME)
    frame[25], frame[26] = 0xFF, 0xFF
    d = make_device(197)
    d._parse_device_state2_response(bytes(frame))
    assert d.led_count is None
