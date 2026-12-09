"""Whole-picture paint (0x59) on the FillLight 0x1D and the 0xA3 family.

FillLight: ZENGGE Flutter SmearFillLightCommand
(flutter_control_pages/command/comman_for_fill_light.dart:2663-3312).
0xA3 family: ZENGGE Java COMM/Protocol/e.java:15-55.
Both frames were tried on the maintainer's lights on 9 Dec 2026: FillLight
59 + 60 x RGB + 01 32 64 01 + cks, and 0xA3 with N = 90 (279 bytes) through
_send_command_segmented.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble import paint, protocol
from lednetwf_ble.device import LEDNetWFDevice

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
ADV_PRODUCT_170 = bytes.fromhex("80070865F0065C6800AA210A0107")

RED, GREEN, BLUE = (0, 100, 100), (120, 100, 100), (240, 100, 100)


# ----- builders -----

def test_filllight_frame_as_verified_on_the_light():
    # The tested frame: 60 LEDs, mode 1, speed 0x32, brightness 0x64, clockwise
    frame = protocol.build_filllight_paint_command(
        [(255, 0, 0)] * 60, mode=1, speed=50, brightness=100, clockwise=1
    )
    assert frame.hex() == "59" + "ff0000" * 60 + "01326401b5"
    assert len(frame) == 1 + 3 * 60 + 5
    assert frame[-1] == sum(frame[:-1]) & 0xFF


def test_filllight_frame_small():
    frame = protocol.build_filllight_paint_command(
        [(1, 2, 3), (0x10, 0x20, 0x30)], mode=2, speed=100, brightness=100, clockwise=0
    )
    # 59 + 0x6C (RGB) + 02 64 64 00 = 0x59 + 0x66 + 0x02 + 0xC8 = 0x189
    assert frame.hex() == "59" "010203" "102030" "02646400" "89"


def test_filllight_frame_clamps():
    frame = protocol.build_filllight_paint_command(
        [(300, -1, 7)], mode=4, speed=0, brightness=150, clockwise=5
    )
    assert frame[1:4] == bytes([255, 0, 7])
    assert frame[4:8] == bytes([4, 1, 100, 1])


def test_symphony_frame_three_leds():
    frame = protocol.build_symphony_static_colourful_command(
        [(255, 0, 0), (0, 255, 0), (0, 0, 255)], mode=1, speed=100, direction=1
    )
    assert frame.hex() == "590012" "ff0000" "00ff00" "0000ff" "0003" "016401" "d1"


def test_symphony_frame_as_verified_on_the_light():
    # 90 LEDs in three bands, the size tested on the maintainer's 0xA3
    colours = [(255, 0, 0)] * 30 + [(0, 255, 0)] * 30 + [(0, 0, 255)] * 30
    frame = protocol.build_symphony_static_colourful_command(colours)
    assert len(frame) == 279 == 3 * 90 + 9
    assert frame.hex() == (
        "590117" + "ff0000" * 30 + "00ff00" * 30 + "0000ff" * 30 + "005a" "016401" "d7"
    )
    # Too long for one write: the segmented transport splits it
    packets = protocol.segment_command(frame, cmd_family=0x0B, max_segment=182)
    assert len(packets) == 2
    assert packets[0][:8] == bytes([0x40, 0, 0, 0, 0x01, 0x17, 182 - 7, 0x0B])


def test_short_frame_is_one_wrap_command_packet():
    frame = protocol.build_symphony_static_colourful_command([(1, 2, 3)])
    assert protocol.segment_command(frame, cmd_family=0x0B) == [
        protocol.wrap_command(frame, cmd_family=0x0B)
    ]


# ----- paint protocols -----

def test_all_motion_names():
    assert paint.ALL_MOTION_NAMES == [
        "still", "flowing_water", "twinkling_stars_strobe", "twinkling_stars_flicker",
        "twinkling_stars_breathe", "stars_appear", "stars_fade", "accumulation",
        "stream", "strobe", "jump", "running", "twinkly",
    ]
    assert paint.FILLLIGHT_MOTIONS == {"still": 1, "stream": 2, "strobe": 3, "jump": 4}
    assert paint.SYMPHONY_MOTIONS == {"still": 1, "running": 2, "strobe": 3, "jump": 4}
    assert paint.SYMPHONY_A9_MOTIONS["twinkly"] == 6


def test_motion_validation_per_protocol():
    motion = paint.Motion()
    # Without a protocol: any known name (the action schema's list)
    assert motion.updated({"name": "stream"}).name == "stream"
    with pytest.raises(ValueError):
        motion.updated({"name": "nope"})
    # With one: that protocol's names only
    assert motion.updated({"name": "stream"}, paint.FILLLIGHT_59).name == "stream"
    with pytest.raises(ValueError):
        motion.updated({"name": "stream"}, paint.SEGMENT_E1_0D)
    with pytest.raises(ValueError):
        motion.updated({"name": "flowing_water"}, paint.SYMPHONY_59)
    with pytest.raises(ValueError):
        motion.updated({"name": "twinkly"}, paint.SYMPHONY_59)
    assert motion.updated({"name": "twinkly"}, paint.SYMPHONY_59_A9).name == "twinkly"
    assert paint.Motion.from_dict({"name": "running"}, paint.FILLLIGHT_59) == paint.Motion()


def test_frame_args():
    stream = paint.Motion("stream", reverse=True, speed=40)
    assert stream.frame_args(paint.FILLLIGHT_59) == {
        "mode": 2, "speed": 40, "brightness": 100, "clockwise": 0,
    }
    # Reverse does nothing to a mode without a direction
    assert paint.Motion("jump", reverse=True).frame_args(paint.FILLLIGHT_59)["clockwise"] == 1
    running = paint.Motion("running", reverse=True, speed=7)
    # The symphony motions offer no reverse yet (direction 0 untested on a light)
    assert running.frame_args(paint.SYMPHONY_59) == {"mode": 2, "speed": 7, "direction": 1}
    assert paint.Motion().frame_args(paint.SYMPHONY_59) == {"mode": 1, "speed": 100, "direction": 1}


def test_colour_to_rgb():
    assert paint.colour_to_rgb(None) == (0, 0, 0)
    assert paint.colour_to_rgb((0, 100, 100)) == (255, 0, 0)
    assert paint.colour_to_rgb((120, 100, 50)) == (0, 128, 0)
    assert paint.colour_to_rgb((0, 0, 100)) == (255, 255, 255)
    assert paint.frame_colours({2: (240, 100, 100)}, 3) == [(0, 0, 0), (0, 0, 255), (0, 0, 0)]


# ----- supports_paint per product -----

def _device(product_id: int, name: str = "LEDnetWF") -> LEDNetWFDevice:
    return LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", name, product_id=product_id)


@pytest.mark.parametrize("product_id, expected", [
    (0x1D, paint.FILLLIGHT_59),
    (0xA3, paint.SYMPHONY_59),
    (0xA4, paint.SYMPHONY_59),
    (0xA7, paint.SYMPHONY_59),
    (0xA9, paint.SYMPHONY_59_A9),
    (0xA2, None),
    (0xA1, None),
    (0xA6, None),
    (0x53, None),
    (0x33, None),
])
def test_paint_protocol_per_product(product_id, expected):
    device = _device(product_id)
    assert device.paint_protocol is expected
    assert device.supports_paint is (expected is not None)
    if expected is None:
        assert device.paint_motion_names == []
        assert device.paint_directional_motions == frozenset()
        assert not device.paint_uses_density


def test_segment_lamp_keeps_its_protocol():
    lamp = _device(0x00, "IOTBTB6D")
    lamp.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_PRODUCT_170})
    assert lamp.paint_protocol is paint.SEGMENT_E1_0D
    assert lamp.paint_motion_names == list(paint.MOTIONS)
    assert lamp.paint_directional_motions == paint.DIRECTIONAL_MOTIONS
    assert lamp.paint_uses_density
    lamp._segments = 2
    assert not lamp.supports_paint


def test_interface_on_59_lights():
    fill = _device(0x1D)
    assert fill.paint_motion_names == ["still", "stream", "strobe", "jump"]
    assert fill.paint_directional_motions == frozenset({"stream"})
    assert not fill.paint_uses_density
    a9 = _device(0xA9)
    assert a9.paint_motion_names == ["still", "running", "strobe", "jump", "twinkly"]
    with pytest.raises(ValueError):
        fill.updated_paint_motion({"name": "running"})
    assert fill.updated_paint_motion({"name": "stream", "speed": 20}) == paint.Motion("stream", speed=20)


def test_paint_led_count():
    fill = _device(0x1D)
    fill._led_count, fill._segments = 48, None
    assert fill.paint_led_count == 48
    a3 = _device(0xA3)
    a3._led_count, a3._segments = 30, 3
    assert a3.paint_led_count == 90  # points x segments, the app's count
    a7 = _device(0xA7)
    a7._led_count, a7._segments = 60, 1
    assert a7.paint_led_count == 150


# ----- paint_leds -----

def _painter(product_id: int, led_count: int) -> LEDNetWFDevice:
    device = _device(product_id)
    device._led_count = led_count
    device._segments = 1
    device._send_command = AsyncMock(return_value=True)
    device._send_command_segmented = AsyncMock(return_value=True)
    return device


def _frames(device: LEDNetWFDevice) -> list[bytes]:
    out = []
    for call in device._send_command_segmented.call_args_list:
        assert call.kwargs.get("cmd_family", 0x0B) == 0x0B
        out.append(bytes(call.args[0]))
    device._send_command_segmented.reset_mock()
    return out


def test_filllight_paint_sends_one_whole_frame():
    light = _painter(0x1D, 4)
    assert asyncio.run(light.paint_leds({1: RED, 3: (0, 100, 50)}))
    frames = _frames(light)
    expected = protocol.build_filllight_paint_command(
        [(255, 0, 0), (0, 0, 0), (128, 0, 0), (0, 0, 0)],
        mode=1, speed=100, brightness=100, clockwise=1,
    )
    assert frames == [expected]
    assert light.is_on
    light._send_command.assert_not_called()
    # A later change sends the whole picture again
    assert asyncio.run(light.paint_leds({2: GREEN}))
    assert _frames(light)[0][1:13] == bytes.fromhex("ff0000" "00ff00" "800000" "000000")
    # No change, lamp known to show it: nothing
    assert asyncio.run(light.paint_leds({2: GREEN}))
    assert _frames(light) == []
    # full: sent anyway
    assert asyncio.run(light.paint_leds({}, full=True))
    assert len(_frames(light)) == 1


def test_filllight_motion_change_and_reverse():
    light = _painter(0x1D, 2)
    asyncio.run(light.paint_leds({1: RED}))
    _frames(light)
    stream = light.updated_paint_motion({"name": "stream", "reverse": True, "speed": 30})
    assert asyncio.run(light.paint_leds({}, motion=stream))
    assert _frames(light)[0][-5:-1] == bytes([2, 30, 100, 0])
    assert light.paint_motion == stream


def test_symphony_paint_90_leds():
    light = _painter(0xA3, 90)
    changes = {n: RED for n in range(1, 31)}
    changes.update({n: GREEN for n in range(31, 61)})
    changes.update({n: BLUE for n in range(61, 91)})
    assert asyncio.run(light.paint_leds(changes))
    colours = [(255, 0, 0)] * 30 + [(0, 255, 0)] * 30 + [(0, 0, 255)] * 30
    assert _frames(light) == [protocol.build_symphony_static_colourful_command(colours)]
    running = paint.Motion("running", reverse=True, speed=55)
    assert asyncio.run(light.paint_leds({}, motion=running))
    assert _frames(light)[0][-6:-1] == bytes([0x00, 0x5A, 2, 55, 1])


def test_a7_paints_150_leds():
    light = _painter(0xA7, 60)
    assert asyncio.run(light.paint_leds({150: RED}))
    frame = _frames(light)[0]
    assert len(frame) == 3 * 150 + 9
    assert frame[3 + 149 * 3:3 + 150 * 3] == bytes([255, 0, 0])


def test_wrong_motion_refused():
    light = _painter(0x1D, 4)
    assert not asyncio.run(light.paint_leds({1: RED}, motion=paint.Motion("flowing_water")))
    assert _frames(light) == []
    assert light.paint_pixels == {}


def test_empty_picture_sends_nothing_and_failed_send_retries():
    light = _painter(0xA3, 3)
    assert asyncio.run(light.paint_leds({}))
    assert _frames(light) == []
    light._send_command_segmented.return_value = False
    assert not asyncio.run(light.paint_leds({1: RED}))
    _frames(light)
    light._send_command_segmented.return_value = True
    # Not known to show the picture after the failure: sends although unchanged
    assert asyncio.run(light.paint_leds({1: RED}))
    assert len(_frames(light)) == 1


def test_other_command_makes_unchanged_paint_send_again():
    light = _painter(0x1D, 2)
    asyncio.run(light.paint_leds({1: RED}))
    _frames(light)
    light._paint_active = False  # what _send_command does for any other command
    assert asyncio.run(light.paint_leds({1: RED}))
    assert len(_frames(light)) == 1


def test_stopping_sends_nothing():
    light = _painter(0x1D, 2)
    light._stopping = True
    assert not asyncio.run(light.paint_leds({1: RED}))
    assert _frames(light) == []


def test_unknown_led_count_queries_led_settings():
    light = _painter(0x1D, 2)
    light._led_count = None
    light.query_led_settings_and_wait = AsyncMock(return_value=None)
    assert not asyncio.run(light.paint_leds({1: RED}))
    light.query_led_settings_and_wait.assert_awaited_once()
    assert _frames(light) == []


def test_restore_drops_a_motion_of_another_light():
    light = _painter(0xA3, 3)
    light.restore_paint({1: RED}, paint.Motion("flowing_water", reverse=True, speed=12))
    assert light.paint_motion == paint.Motion("still", speed=12)
    assert asyncio.run(light.paint_leds({2: RED}))
    assert _frames(light)[0][-4:-1] == bytes([1, 12, 1])
