"""Segment-family paint (0xE1 0x0D), the vendor app's Smear page.

Frames are from an HCI capture of Magic Home Pro 1.6.5 painting single LEDs
on an IOTBTB6D lamp (product 170, 200 LEDs): LEDs 1-4 red, then 5-8 green,
then 9-12 yellow. Each red and green frame also carries LEDs of that colour
that the app remembered from an earlier session.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble import paint, protocol
from lednetwf_ble.device import LEDNetWFDevice

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
ADV_PRODUCT_170 = bytes.fromhex("80070865F0065C6800AA210A0107")

# (hue, captured frame). Sequence bytes as captured.
CAPTURED = [
    (0, "00 27 80 00 00 24 25 0a e1 0d 00 01 50 64 00 00 64 64 64 80 00 00 00 00 00 00 00 00"
        " 01 00 70 80 06 80 01 6c 40 32 c4 03 00 00 00 0f"),
    (0, "00 2a 80 00 00 24 25 0a e1 0d 00 01 50 64 00 00 64 64 64 f0 00 00 00 00 00 00 00 00"
        " 01 00 70 80 06 80 01 6c 40 32 c4 03 00 00 00 0f"),
    (120, "00 2e 80 00 00 24 25 0a e1 0d 00 01 50 64 00 3c 64 64 64 0f 00 00 00 00 00 00 00 00"
          " 00 60 00 28 00 0d 94 02 24 c0 12 68 03 00 40 00"),
    (60, "00 32 80 00 00 24 25 0a e1 0d 00 01 50 64 00 1e 64 64 64 00 f0 00 00 00 00 00 00 00"
         " 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00"),
]
# State reply while the lamp showed the painted LEDs (byte 7 = 0x66)
STATE_PAINT = bytes.fromhex(
    "ea 81 01 00 aa 09 23 66 01 64 f0 00 64 64 00 00 01 00 c8 ff ff ff ff 01 00 00 01"
)
# State reply after an E1 01 scene (byte 7 = 0x25, scene byte 0x03)
STATE_SCENE = bytes.fromhex(
    "ea 81 01 00 aa 09 23 25 03 50 f0 00 64 64 00 00 01 00 c8 ff ff ff ff 01 00 00 01"
)

# Motion settings changed on the app's "Efekt dynamiczny" sheet: (motion, direction,
# density, speed, hue, frame). The first frame is accumulation at speed 74; the
# second twinkling stars, option 04, density 27, speed 17, after a direction change.
CAPTURED_MOTION = [
    (8, 1, 80, 74, 0,
     "00 09 80 00 00 24 25 0a e1 0d 08 01 50 4a 00 00 64 64 64 00 04 83 a0 fc 3f 8f c3 f1"
     " fc 1f 8c 00 00 00 00 00 00 00 00 00 00 00 00 00"),
    (4, 2, 27, 17, 120,
     "00 1a 80 00 00 24 25 0a e1 0d 04 02 1b 11 00 3c 64 64 64 00 00 00 00 00 00 00 00 e1"
     " f8 3f 07 c0 00 00 00 00 00 00 00 00 00 00 00 00"),
]

RED, GREEN, YELLOW = (0, 100, 100), (120, 100, 100), (60, 100, 100)


def leds_in(mask: bytes) -> list[int]:
    return [i * 8 + bit + 1 for i, byte in enumerate(mask) for bit in range(8) if byte & (0x80 >> bit)]


def body(packet: bytes) -> bytes:
    """Payload after the 8-byte wrapper."""
    return bytes(packet[8:])


# ----- protocol.build_iotbt_segment_paint_command -----

@pytest.mark.parametrize("hue, captured", CAPTURED)
def test_paint_matches_capture(hue, captured):
    frame = bytes.fromhex(captured)
    packet = protocol.build_iotbt_segment_paint_command(leds_in(frame[19:]), 200, hue, 100, 100)
    assert packet[0] == frame[0] and packet[2:] == frame[2:]  # byte 1 is the sequence number


@pytest.mark.parametrize("motion, direction, density, speed, hue, captured", CAPTURED_MOTION)
def test_paint_motion_matches_capture(motion, direction, density, speed, hue, captured):
    frame = bytes.fromhex(captured)
    packet = protocol.build_iotbt_segment_paint_command(
        leds_in(frame[19:]), 200, hue, 100, 100,
        motion=motion, direction=direction, density=density, speed=speed,
    )
    assert packet[0] == frame[0] and packet[2:] == frame[2:]


def test_paint_value_zero_turns_off():
    packet = protocol.build_iotbt_segment_paint_command([1, 2], 200, 0, 100, 0)
    assert body(packet)[7:11] == bytes([0x00, 0x64, 0x00, 0x64])


def test_paint_packs_odd_hue_and_low_saturation():
    # (121 << 7) | 30 = 0x3C9E: the odd-hue bit lands in the saturation byte
    packet = protocol.build_iotbt_segment_paint_command([1], 8, 121, 30, 50)
    assert body(packet)[7:10] == bytes([0x3C, 0x9E, 0x32])


def test_paint_mask_length_follows_led_count():
    assert len(body(protocol.build_iotbt_segment_paint_command([1], 8, 0, 100, 100))) == 12
    assert len(body(protocol.build_iotbt_segment_paint_command([9], 9, 0, 100, 100))) == 13
    # LEDs past the count are left out
    assert body(protocol.build_iotbt_segment_paint_command([9], 8, 0, 100, 100))[11:] == b"\x00"


@pytest.mark.parametrize("led_count", [0, protocol.IOTBT_SEGMENT_PAINT_MAX_LEDS + 1])
def test_paint_rejects_led_count(led_count):
    with pytest.raises(ValueError):
        protocol.build_iotbt_segment_paint_command([1], led_count, 0, 100, 100)


def test_paint_largest_frame_fits_the_wrapper():
    packet = protocol.build_iotbt_segment_paint_command(
        [1], protocol.IOTBT_SEGMENT_PAINT_MAX_LEDS, 0, 100, 100
    )
    assert packet[6] == 255 and len(packet) == 8 + 254


def test_state_reports_paint_mode():
    assert protocol.parse_iotbt_segment_state2(STATE_PAINT)["is_paint_mode"]
    assert not protocol.parse_iotbt_segment_state2(STATE_SCENE)["is_paint_mode"]


# ----- paint helpers -----

@pytest.mark.parametrize("spec, expected", [
    (None, set(range(1, 11))),
    # The action's text field sends "" once cleared: every LED, not none
    ("", set(range(1, 11))),
    ("  ", set(range(1, 11))),
    ([], set(range(1, 11))),
    ("all", set(range(1, 11))),
    (3, {3}),
    ("1-4, 9", {1, 2, 3, 4, 9}),
    ("6-4", {4, 5, 6}),
    ([1, "8-10"], {1, 8, 9, 10}),
])
def test_parse_leds(spec, expected):
    assert paint.parse_leds(spec, 10) == expected


@pytest.mark.parametrize("spec", ["0", "11", "1-11", "x", "1-", True, 2.5, [None]])
def test_parse_leds_rejects(spec):
    with pytest.raises(ValueError):
        paint.parse_leds(spec, 10)


def test_colour_conversions():
    assert paint.colour_from_rgb((255, 0, 0)) == RED
    assert paint.colour_from_rgb((255, 255, 0), 128) == (60, 100, 50)
    assert paint.colour_from_rgb((255, 255, 255)) == (0, 0, 100)
    assert paint.colour_from_rgb((0, 0, 0)) is None
    assert paint.colour_from_hs((120, 50), 255) == (120, 50, 100)
    assert paint.colour_from_hs((360, 100), 255) == RED
    assert paint.colour_from_hs((120, 100), 0) is None


def test_plan_sends_only_the_changed_colour_with_all_its_leds():
    pixels = {1: RED, 2: RED, 5: GREEN}
    new, changes = paint.apply_changes(pixels, {3: RED, 1: RED})
    assert changes == {3: RED}  # LED 1 was red already
    assert paint.plan_commands(new, changes, 10) == [(RED, [1, 2, 3])]


def test_plan_turns_off_cleared_leds_first():
    new, changes = paint.apply_changes({1: RED, 2: GREEN}, {1: None, 3: GREEN})
    assert paint.plan_commands(new, changes, 10) == [
        (paint.OFF_COLOUR, [1]),
        (GREEN, [2, 3]),
    ]


def test_full_plan_sends_every_colour_and_turns_off_the_rest():
    plan = paint.plan_commands({1: RED, 3: GREEN, 4: RED}, {}, 5, full=True)
    assert plan == [(paint.OFF_COLOUR, [2, 5]), (RED, [1, 4]), (GREEN, [3])]


def test_pixels_round_trip_and_bad_entries():
    pixels = {7: (359, 0, 1), 2: RED}
    assert paint.pixels_to_list(pixels) == [[2, 0, 100, 100], [7, 359, 0, 1]]
    assert paint.pixels_from_list([[2, 0, 100, 100], [7, 359, 0, 1], ["x"], [9, 0, 0, 0]]) == pixels
    assert paint.pixels_from_list([[2, 0, 100, 100], [7, 359, 0, 1]], led_count=5) == {2: RED}
    assert paint.changes_from_list([[2, 0, 100, 0], [3, 60, 100, 100]], 5) == {2: None, 3: YELLOW}
    with pytest.raises(ValueError):
        paint.changes_from_list([[6, 0, 100, 100]], 5)
    with pytest.raises(ValueError):
        paint.changes_from_list([[1, 0]], 5)


# ----- LEDNetWFDevice.paint_leds -----

@pytest.fixture
def lamp(monkeypatch) -> LEDNetWFDevice:
    monkeypatch.setattr(paint, "COMMAND_GAP_SECONDS", 0)
    device = LEDNetWFDevice(MagicMock(), "08:65:F0:4E:4B:6D", "IOTBTB6D", product_id=0x00)
    device.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_PRODUCT_170})
    assert device.supports_paint
    device._parse_device_state2_response(STATE_PAINT)  # LED count 200
    device._send_command = AsyncMock(return_value=True)
    return device


def sent(device: LEDNetWFDevice, header: bytes = bytes([0x00, 0x01, 0x50, 0x64, 0x00])):
    """(colour bytes hs_hi hs_lo V, LEDs) of each paint command sent.

    Checks every command's motion bytes (2-6) against header.
    """
    out = []
    for call in device._send_command.call_args_list:
        payload = body(call.args[0])
        assert payload[:2] == protocol.IOTBT_SEGMENT_PAINT_COMMAND
        assert payload[2:7] == header
        out.append((payload[7:10], leds_in(payload[11:])))
    device._send_command.reset_mock()
    return out


def test_first_paint_sends_the_whole_picture(lamp):
    assert lamp.led_count == 200
    assert asyncio.run(lamp.paint_leds({n: RED for n in range(1, 5)}))
    assert sent(lamp) == [
        (bytes([0x00, 0x64, 0x00]), list(range(5, 201))),
        (bytes([0x00, 0x64, 0x64]), [1, 2, 3, 4]),
    ]
    assert lamp.is_on


def test_later_paints_send_only_their_colour(lamp):
    asyncio.run(lamp.paint_leds({n: RED for n in range(1, 5)}))
    sent(lamp)
    assert asyncio.run(lamp.paint_leds({n: GREEN for n in range(5, 9)}))
    assert sent(lamp) == [(bytes([0x3C, 0x64, 0x64]), [5, 6, 7, 8])]
    assert asyncio.run(lamp.paint_leds({2: None}))
    assert sent(lamp) == [(bytes([0x00, 0x64, 0x00]), [2])]
    assert asyncio.run(lamp.paint_leds({3: RED}))  # no change
    assert sent(lamp) == []
    assert lamp.paint_pixels == {1: RED, 3: RED, 4: RED, 5: GREEN, 6: GREEN, 7: GREEN, 8: GREEN}


def test_another_output_mode_makes_the_next_paint_send_all(lamp):
    asyncio.run(lamp.paint_leds({1: RED}))
    sent(lamp)
    lamp._parse_device_state2_response(STATE_SCENE)
    asyncio.run(lamp.paint_leds({2: GREEN}))
    assert [leds for _, leds in sent(lamp)] == [list(range(3, 201)), [1], [2]]
    lamp._parse_device_state2_response(STATE_PAINT)
    asyncio.run(lamp.paint_leds({3: GREEN}))
    assert [leds for _, leds in sent(lamp)] == [[2, 3]]


def test_failed_send_makes_the_next_paint_send_all(lamp):
    asyncio.run(lamp.paint_leds({1: RED}))
    sent(lamp)
    lamp._send_command.return_value = False
    assert not asyncio.run(lamp.paint_leds({2: RED}))
    lamp._send_command.return_value = True
    sent(lamp)
    asyncio.run(lamp.paint_leds({3: RED}))
    assert [leds for _, leds in sent(lamp)] == [list(range(4, 201)), [1, 2, 3]]


def test_replace_and_full(lamp):
    asyncio.run(lamp.paint_leds({1: RED, 2: GREEN}))
    sent(lamp)
    assert asyncio.run(lamp.paint_leds({5: YELLOW}, replace=True))
    assert sent(lamp) == [(bytes([0x00, 0x64, 0x00]), [1, 2]), (bytes([0x1E, 0x64, 0x64]), [5])]
    assert lamp.paint_pixels == {5: YELLOW}
    assert asyncio.run(lamp.paint_leds({}, full=True))
    assert [leds for _, leds in sent(lamp)] == [[n for n in range(1, 201) if n != 5], [5]]


def test_listener_sees_changes_only(lamp):
    listener = MagicMock()
    remove = lamp.add_paint_listener(listener)
    asyncio.run(lamp.paint_leds({1: RED}))
    asyncio.run(lamp.paint_leds({1: RED}))
    assert listener.call_count == 1
    remove()
    asyncio.run(lamp.paint_leds({1: GREEN}))
    assert listener.call_count == 1


def test_restored_picture_goes_out_whole(lamp):
    lamp.restore_paint({1: RED, 250: GREEN})  # 250 is past the lamp's 200 LEDs
    asyncio.run(lamp.paint_leds({2: RED}))
    assert sent(lamp)[-1] == (bytes([0x00, 0x64, 0x64]), [1, 2])
    assert lamp.paint_pixels == {1: RED, 2: RED}


def test_paint_refused_without_support_or_led_count(lamp):
    other = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF", product_id=0x53)
    other._send_command = AsyncMock(return_value=True)
    assert not other.supports_paint
    assert not asyncio.run(other.paint_leds({1: RED}))
    other._send_command.assert_not_called()

    lamp._led_count = None
    lamp.query_state_and_wait = AsyncMock(return_value=None)
    assert not asyncio.run(lamp.paint_leds({1: RED}))
    lamp.query_state_and_wait.assert_awaited_once()
    lamp._send_command.assert_not_called()


# ----- motion -----

def test_motion_settings():
    motion = paint.Motion()
    assert motion.command_args() == {"motion": 0, "direction": 1, "density": 80, "speed": 100}
    moved = motion.updated({"name": "accumulation", "reverse": True, "speed": 150, "density": None})
    assert moved == paint.Motion("accumulation", True, 80, 100)
    assert moved.command_args() == {"motion": 8, "direction": 2, "density": 80, "speed": 100}
    assert paint.Motion.from_dict(moved.to_dict()) == moved
    assert paint.Motion.from_dict({"name": "nope", "speed": "x", "density": 27}) == paint.Motion(density=27)
    assert paint.Motion.from_dict(None) == motion
    for bad in ({"name": "nope"}, {"speed": "fast"}, {"colour": 1}):
        with pytest.raises(ValueError):
            motion.updated(bad)


def test_motion_numbers():
    # Checked on the lamp against the app: 3 flicker, 4 breathe; 5 by elimination
    assert paint.MOTIONS == {
        "still": 0, "flowing_water": 1, "twinkling_stars_strobe": 5,
        "twinkling_stars_flicker": 3, "twinkling_stars_breathe": 4,
        "stars_appear": 6, "stars_fade": 7, "accumulation": 8,
    }


def test_motion_command_picks_the_largest_colour():
    assert paint.motion_command({1: RED, 2: GREEN, 3: GREEN}, 5) == (GREEN, [2, 3])
    assert paint.motion_command({}, 3) == (paint.OFF_COLOUR, [1, 2, 3])


def test_motion_change_sends_one_command(lamp):
    asyncio.run(lamp.paint_leds({1: RED, 2: GREEN, 3: GREEN}))
    sent(lamp)
    listener = MagicMock()
    lamp.add_paint_listener(listener)
    water = lamp.paint_motion.updated({"name": "flowing_water", "speed": 17})
    assert asyncio.run(lamp.paint_leds({}, motion=water))
    assert sent(lamp, bytes([1, 1, 80, 17, 0])) == [(bytes([0x3C, 0x64, 0x64]), [2, 3])]
    listener.assert_called_once()
    # Painting keeps the motion; the same motion again sends nothing
    asyncio.run(lamp.paint_leds({4: RED}, motion=water))
    assert sent(lamp, bytes([1, 1, 80, 17, 0])) == [(bytes([0x00, 0x64, 0x64]), [1, 4])]
    assert lamp.paint_motion == water
    reverse = water.updated({"reverse": True})
    asyncio.run(lamp.paint_leds({}, motion=reverse))
    # Two red and two green LEDs: a tie goes to the first colour
    assert sent(lamp, bytes([1, 2, 80, 17, 0])) == [(bytes([0x00, 0x64, 0x64]), [1, 4])]


def test_motion_on_an_empty_picture_and_after_another_mode(lamp):
    stars = paint.Motion("stars_appear", density=27)
    asyncio.run(lamp.paint_leds({}, motion=stars))
    # Not known to be painting yet: the whole picture, here the off command
    assert sent(lamp, bytes([6, 1, 27, 100, 0])) == [(bytes([0x00, 0x64, 0x00]), list(range(1, 201)))]
    asyncio.run(lamp.paint_leds({}, motion=paint.Motion()))
    assert sent(lamp) == [(bytes([0x00, 0x64, 0x00]), list(range(1, 201)))]


def test_restored_motion_goes_out_with_the_picture(lamp):
    lamp.restore_paint({1: RED}, paint.Motion("accumulation", reverse=True))
    asyncio.run(lamp.paint_leds({2: RED}))
    assert sent(lamp, bytes([8, 2, 80, 100, 0]))[-1] == (bytes([0x00, 0x64, 0x64]), [1, 2])
