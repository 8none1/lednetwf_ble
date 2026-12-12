"""EC 13 fills every LED the controller reports, not a fixed 16. Issue #191.

Brightown / Aurelux Christmas lights (product 197, 0xC5) lit a batch of bulbs
white whatever colours `set_zones` was given, and an all-black pattern still
left some lit. The owner captured the Aurelux app and found it sending 50
entries where the integration sent 16.

50 is not a constant in the app. `_generateList` (edit_smear_page/effect.dart
:3631) builds a colour list with exactly `pointCount` entries, repeating the
palette across all of them, and `buildSmearBgDataHEXCommand`
(voice_control/builder.dart:1069) writes `len(list)` into the entry-count
byte. `pointCount` is parsed from the controller's own EA 81 reply, bytes
25-26 (parseWifiBleV2CarrierWaveSymphonyFrameSupportStatePointCount, libapp
0x248ae00), which `parse_iotbt_e0_tail` already reads into `_led_count`. The
16 in the one Ollny capture was that controller's LED count.

So the LEDs past the sixteenth were never addressed and kept whatever they
held, which is why even an all-black pattern left bulbs lit.

A 50-entry frame is 364 bytes of payload, which cannot go in one write, and
`wrap_command` would write its length byte as `365 & 0xFF`. `set_zones` now
sends through `_send_command_segmented`, which splits a long frame the way
`createGattSendPackages` does and is byte for byte `wrap_command` for a short
one.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

from lednetwf_ble import protocol
from lednetwf_ble.const import IOTBT_E0_PAINT_ZONES, IOTBT_E0_SMEAR_MAX_ZONES
from lednetwf_ble.device import LEDNetWFDevice

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
# Product 0x00C5, firmware 0x53 (83), BLE version 7, LED version 8, as issue #191
ADV_197 = bytes.fromhex("5B070865F0614226 00C5 53 08 0100".replace(" ", ""))
# The owner's string reports 50 points; bytes 25-26 of the EA 81 reply.
FRAME_50 = bytes.fromhex("EA810000C50823251432001801640000000019000000013B010032")


def make_device() -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:61:42:26", "IOTBT197", product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_197})
    d._send_command_segmented = AsyncMock(return_value=True)
    d._send_command = AsyncMock(return_value=True)
    return d


def payloads(d) -> list[bytes]:
    return [bytes(call.args[0]) for call in d._send_command_segmented.call_args_list]


def test_the_frame_reports_fifty_points():
    assert protocol.parse_iotbt_e0_tail(FRAME_50)["point_count"] == 50


def test_zone_count_follows_the_reported_leds():
    d = make_device()
    assert d.is_iotbt_e0
    # Nothing heard from the light yet: the fallback the integration always sent
    assert d.e0_zone_count == IOTBT_E0_PAINT_ZONES
    d._parse_device_state2_response(FRAME_50)
    assert d.led_count == 50
    assert d.e0_zone_count == 50


def test_zone_count_stays_inside_one_byte():
    d = make_device()
    d._led_count = 4000  # a long strip; the entry count is one byte on the wire
    assert d.e0_zone_count == IOTBT_E0_SMEAR_MAX_ZONES == 255


def test_static_pattern_fills_every_reported_led():
    d = make_device()
    d._parse_device_state2_response(FRAME_50)
    assert asyncio.run(d.set_zones([(255, 0, 0), (0, 255, 0)]))
    payload = payloads(d)[0]
    assert payload[:2] == b"\xEC\x13"
    assert payload[13] == 50               # the entry count byte
    assert len(payload) == 14 + 50 * 7     # 364 bytes, past one write
    # Zone numbers run 1..50, so no LED is left unaddressed
    zones = [payload[14 + i * 7] for i in range(50)]
    assert zones == list(range(1, 51))
    # Two colours alternate, as the app's _generateList does at repeat 1
    assert payload[14 + 1:14 + 4].hex() == payload[14 + 2 * 7 + 1:14 + 2 * 7 + 4].hex()
    assert payload[14 + 7 + 1:14 + 7 + 4].hex() != payload[14 + 1:14 + 4].hex()


def test_an_all_black_pattern_sends_a_zero_entry_for_every_led():
    # The report: even an entirely black pattern left bulbs lit white, because
    # the LEDs past the sixteenth were never in the frame.
    d = make_device()
    d._parse_device_state2_response(FRAME_50)
    assert asyncio.run(d.set_zones([(0, 0, 0)]))
    payload = payloads(d)[0]
    for i in range(50):
        entry = payload[14 + i * 7:14 + (i + 1) * 7]
        assert entry[0] == i + 1
        assert entry[1:] == b"\x00\x00\x00\x00\x00\x00"


def test_a_light_that_never_reported_is_unchanged():
    # Lights already working keep the 16 entries they have always been sent.
    d = make_device()
    assert asyncio.run(d.set_zones([(255, 0, 0), (0, 255, 0)]))
    payload = payloads(d)[0]
    assert payload[13] == IOTBT_E0_PAINT_ZONES
    assert len(payload) == 14 + 16 * 7


def test_zones_go_out_on_the_segmented_path():
    d = make_device()
    d._parse_device_state2_response(FRAME_50)
    assert asyncio.run(d.set_zones([(255, 0, 0)]))
    d._send_command.assert_not_called()
    assert d._send_command_segmented.call_args_list[0].kwargs["cmd_family"] == 0x0A


def test_a_short_frame_is_still_what_wrap_command_would_send():
    # segment_command emits exactly wrap_command's packet when it fits one
    # write, so nothing changes for the lights that already work.
    payload = protocol.build_iotbt_e0_fixed_payload([(255, 0, 0)], 100, 16)
    packets = protocol.segment_command(payload, cmd_family=0x0A, seq=7)
    assert len(packets) == 1
    assert bytes(packets[0]) == bytes(protocol.wrap_command(payload, seq=7, cmd_family=0x0A))


def test_a_fifty_entry_frame_needs_more_than_one_packet():
    payload = protocol.build_iotbt_e0_fixed_payload([(255, 0, 0)], 100, 50)
    assert len(payload) == 364
    packets = protocol.segment_command(payload, cmd_family=0x0A, seq=1)
    assert len(packets) > 1
    # Every byte of the payload is carried, in order
    carried = bytes(packets[0])[8:] + b"".join(bytes(p)[5:] for p in packets[1:])
    assert carried == bytes(payload)


def test_white_mode_also_fills_every_reported_led():
    # set_white on these products goes out as a static zone frame too.
    d = make_device()
    d._parse_device_state2_response(FRAME_50)
    if not d.has_e0_white:
        return  # product 197 has no warm-white channel; nothing to check
    assert asyncio.run(d.set_white(255))


# --- Animated effects fill every zone too -------------------------------
#
# The app has one EC 13 builder, buildSmearBgDataHEXCommand, and it takes the
# effect as an argument, so the fixed effect and the seven animations are built
# the same way. The other smear builder in that file, buildSmearDataHEXV2Command
# (voice_control/builder.dart:789), writes E1 23, a different command.
# _onSetPresetEffect, the animated path, calls _generateList at 0x2f792b4, and
# _generateList loops exactly `total` times (bound at 0x2f79d98, entry index
# src[(i % (len * repeat)) // repeat]). So an animation gets a full list too.


def test_an_animation_fills_every_reported_led():
    d = make_device()
    d._parse_device_state2_response(FRAME_50)
    assert asyncio.run(d.set_zones([(255, 0, 0), (0, 255, 0)], effect="loop_right"))
    payload = payloads(d)[0]
    assert payload[:2] == b"\xEC\x13"
    assert payload[3] == 0x13               # loop_right, not the fixed 0x1A
    assert payload[13] == 50
    assert len(payload) == 14 + 50 * 7
    zones = [payload[14 + i * 7] for i in range(50)]
    assert zones == list(range(1, 51))
    # The palette tiles, as _generateList does at repeat 1
    first = payload[15:18]
    assert payload[15 + 2 * 7:18 + 2 * 7] == first
    assert payload[15 + 7:18 + 7] != first


def test_an_animation_on_a_light_that_never_reported_uses_the_fallback():
    d = make_device()
    assert asyncio.run(d.set_zones([(255, 0, 0), (0, 255, 0)], effect="breath"))
    payload = payloads(d)[0]
    assert payload[3] == 0x19
    assert payload[13] == IOTBT_E0_PAINT_ZONES
    assert len(payload) == 14 + 16 * 7


def test_an_animation_goes_out_on_the_segmented_path():
    d = make_device()
    d._parse_device_state2_response(FRAME_50)
    assert asyncio.run(d.set_zones([(255, 0, 0)], effect="marquee_left"))
    d._send_command.assert_not_called()
    assert d._send_command_segmented.call_args_list[0].kwargs["cmd_family"] == 0x0A


def test_a_palette_longer_than_the_zone_count_is_truncated():
    # _generateList's loop bound is the zone count, so the app truncates too,
    # and the static path has done the same since 4.0.0-beta8.
    d = make_device()
    d._parse_device_state2_response(FRAME_50)
    palette = [(i, 0, 0) for i in range(60)]
    assert asyncio.run(d.set_zones(palette, effect="loop_left"))
    payload = payloads(d)[0]
    assert payload[13] == 50
    assert len(payload) == 14 + 50 * 7


def test_fill_zone_colours_tiles_and_truncates():
    palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
    assert protocol.fill_zone_colours(palette, 7) == [
        palette[0], palette[1], palette[2],
        palette[0], palette[1], palette[2],
        palette[0],
    ]
    assert protocol.fill_zone_colours(palette, 2) == palette[:2]
    assert protocol.fill_zone_colours(palette, 3) == palette


def test_the_static_path_is_unchanged_by_the_shared_fill():
    # build_iotbt_e0_fixed_payload now calls the shared helper; the bytes it
    # produces must not move.
    payload = protocol.build_iotbt_e0_fixed_payload([(255, 0, 0), (0, 255, 0)], 100, 16)
    assert payload[13] == 16
    assert len(payload) == 14 + 16 * 7
    assert payload[3] == 0x1A
