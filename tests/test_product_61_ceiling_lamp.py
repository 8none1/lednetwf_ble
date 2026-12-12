"""Product 61 (0x3D) Briturn ceiling lamp sends segment E1 01 scenes. Issue #184.

The owner's two lamps advertise product 61 and had working power, RGB and
colour temperature, but effects did nothing: 61 was absent from
PRODUCT_CAPABILITIES, so it took the unknown-product fallback
(EffectType.SYMPHONY with neither has_ic_config nor has_bg_color) and its
effects went out as the legacy 0x38 scene command.

The vendor database row for 61 is categoryCode hc3, protocol symphonyE1,
state protocol wifibleSymphonyCeilingLamp, functions custom_data_hc3,
static_colorful_hc3, music_data_hc3 and smear_hc3. The Dazzle Bright app
routes 61 to ceilingLampHomePage, whose scenes component calls
createSymphonyCustomCommandCommand; that builder writes `E1 01 <isPreview>
...` with no channel prefix, the same wire format as the IOTBT segment
family, so the existing segment scene table drives the lamp unchanged.

Only the effect family changes. The lamp is not an IOTBT device, and the
colour, colour temperature and power paths stay where they were.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

from lednetwf_ble.const import (
    IOTBT_SEGMENT_EFFECTS,
    IOTBT_SEGMENT_MUSIC_EFFECTS,
    get_device_capabilities,
)
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

CEILING_LAMP = 61  # 0x3D


def make_device(product_id: int = CEILING_LAMP) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTWF3C4", product_id=product_id)
    d._ble_version = 7
    d._led_version = 1
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    return d


def payloads(d) -> list[str]:
    # Header is 8 bytes (00 seq 80 00 len_hi len_lo len+1 cmd); payload follows.
    return [p[8:].hex() for p in d.sent]


def test_product_61_is_a_known_segment_ceiling_lamp():
    caps = get_device_capabilities(CEILING_LAMP)
    assert caps["effect_type"] == EffectType.IOTBT_SEGMENT
    assert caps["has_rgb"] and caps["has_ww"] and caps["has_cw"]
    # No longer the unknown-product fallback, so no capability probing at setup
    assert not caps["needs_probing"]
    assert not caps.get("has_ic_config")
    assert not caps.get("has_bg_color")


def test_product_61_is_not_an_iotbt_device():
    # The 0x5A00 IOTBT families force product_id 0x00 and get the protocol
    # override option. 61 is a real product ID and keeps its own commands.
    d = make_device()
    assert not d.is_iotbt
    assert not d.is_iotbt_segment
    assert not d.is_iotbt_e0
    assert d.effect_type == EffectType.IOTBT_SEGMENT


def test_product_61_effect_list_is_the_segment_scenes_and_music_modes():
    d = make_device()
    effects = d.effect_list
    assert len(effects) == len(IOTBT_SEGMENT_EFFECTS) + len(IOTBT_SEGMENT_MUSIC_EFFECTS)
    assert effects[0] == IOTBT_SEGMENT_EFFECTS[1]
    # The 0x38 fallback offered the 44 named Scene Effects instead
    assert "Sound Reactive" not in effects


def test_product_61_effect_sends_an_e1_01_scene():
    d = make_device()
    asyncio.run(d.set_effect(IOTBT_SEGMENT_EFFECTS[1], speed=50, brightness=255))
    assert payloads(d), "no command sent"
    scene = payloads(d)[-1]
    assert scene.startswith("e101"), scene


def test_product_61_music_effect_sends_an_e1_05_mode():
    d = make_device()
    music_name = next(iter(IOTBT_SEGMENT_MUSIC_EFFECTS.values()))
    asyncio.run(d.set_effect(music_name))
    assert payloads(d), "no command sent"
    assert payloads(d)[-1].startswith("e105"), payloads(d)[-1]


def test_product_61_colour_is_unchanged_by_the_effect_family():
    # Colour and colour temperature were already working through the shared
    # 0x3B path; typing the effects must not move them onto E1 03.
    rgb = make_device()
    asyncio.run(rgb.set_rgb_color((255, 0, 0)))
    assert payloads(rgb), "no colour command sent"
    assert not payloads(rgb)[-1].startswith("e103"), payloads(rgb)[-1]

    cct = make_device()
    asyncio.run(cct.set_color_temp(4000, 255))
    assert payloads(cct), "no colour temperature command sent"
    assert not payloads(cct)[-1].startswith("e1"), payloads(cct)[-1]


# --- Two-channel power (E0 1A) -------------------------------------------
#
# The lamp's two halves have their own power bits, and the vendor app's
# ceiling lamp page switches them with createCeilingLampPowerCommand:
# `E0 1A 00 02 <main> <secondary>`, each channel byte 0x23 on, 0x24 off or
# 0x00 to leave the channel alone. Offered as lednetwf_ble.set_channel_power.
# Decoded from asm; not confirmed on hardware.


def test_ceiling_power_command_bytes():
    from lednetwf_ble.protocol import build_ceiling_lamp_power_command

    assert build_ceiling_lamp_power_command("on", "off")[8:].hex() == "e01a00022324"
    assert build_ceiling_lamp_power_command("off", "on")[8:].hex() == "e01a00022423"
    # A channel left alone reads 0x00
    assert build_ceiling_lamp_power_command("off")[8:].hex() == "e01a00022400"
    assert build_ceiling_lamp_power_command(secondary="on")[8:].hex() == "e01a00020023"
    # Default is no change at all, which the device method refuses to send
    assert build_ceiling_lamp_power_command()[8:].hex() == "e01a00020000"


def test_ceiling_power_header_asks_for_no_response():
    from lednetwf_ble.protocol import build_ceiling_lamp_power_command

    packet = build_ceiling_lamp_power_command("on", "on")
    assert packet[7] == 0x0B
    assert packet[5] == 6 and packet[6] == 7


def test_set_channel_power_sends_the_command():
    d = make_device()
    assert d.has_ceiling_channels
    assert asyncio.run(d.set_channel_power("on", "off"))
    assert payloads(d) == ["e01a00022324"]
    # Either channel on means the lamp is on
    assert d.is_on


def test_set_channel_power_both_off_turns_the_lamp_off():
    d = make_device()
    d._is_on = True
    assert asyncio.run(d.set_channel_power("off", "off"))
    assert payloads(d) == ["e01a00022424"]
    assert not d.is_on


def test_set_channel_power_refuses_a_no_op_and_bad_values():
    d = make_device()
    assert not asyncio.run(d.set_channel_power())
    assert not asyncio.run(d.set_channel_power("sideways", "off"))
    assert not asyncio.run(d.set_channel_power("on", "sideways"))
    assert payloads(d) == []


def test_set_channel_power_refuses_a_light_without_two_channels():
    # Product 86 is a segment ring light with one channel
    d = make_device(product_id=86)
    assert not d.has_ceiling_channels
    assert not asyncio.run(d.set_channel_power("on", "off"))
    assert payloads(d) == []


def test_ordinary_power_is_unchanged_on_the_ceiling_lamp():
    # turn_on / turn_off keep sending 3B 23 / 3B 24, which work on the owner's
    # lamps. E0 1A is offered as an action, not as a replacement.
    d = make_device()
    asyncio.run(d.turn_on())
    assert payloads(d)[-1].startswith("3b23"), payloads(d)[-1]


# --- State read-back (EA 81) ---------------------------------------------
#
# Frames from the issue #184 owner's log of two lamps on 4.0.0-beta6, each
# paired with the command that produced it. Layout in
# protocol.parse_ceiling_lamp_state2.

from lednetwf_ble.protocol import parse_ceiling_lamp_state2  # noqa: E402

# 3B 24 (off), straight after connecting
OFF = bytes.fromhex("ea8101003d01246171500fb46401640100002701000000")
# 3B 23 (on): the ring was lit, so channels = 0x02 and colour type 0xF0
ON_RING = bytes.fromhex("ea8101003d0123617150f0b46401640102002701000000")
# E0 1A 00 02 23 23: both halves on, channels = 0x03, colour type 0x5A
BOTH = bytes.fromhex("ea8101003d01236171505ab46401640103002701000000")
# E0 1A 00 02 24 23: centre panel off, ring on
MAIN_OFF = bytes.fromhex("ea8101003d0123617150f00000004f0102002701000000")
# 3B B1 00 00 00 22 01: colour temperature 0x22, brightness 0x01, panel only
PANEL_CCT = bytes.fromhex("ea8101003d012361615 00f0064642201 01002701000000".replace(" ", ""))
# 3B A1 00 64 64: red at full value on the ring
RING_RED = bytes.fromhex("ea8101003d0123616150f00064646401 02002701000000".replace(" ", ""))


def test_state_reads_the_two_channels():
    assert parse_ceiling_lamp_state2(OFF)["channels"] == 0x00
    assert not parse_ceiling_lamp_state2(OFF)["is_on"]

    on_ring = parse_ceiling_lamp_state2(ON_RING)
    assert on_ring["is_on"]
    assert on_ring["secondary_on"] and not on_ring["main_on"]

    both = parse_ceiling_lamp_state2(BOTH)
    assert both["main_on"] and both["secondary_on"]

    main_off = parse_ceiling_lamp_state2(MAIN_OFF)
    assert main_off["secondary_on"] and not main_off["main_on"]


def test_colour_type_byte_agrees_with_the_channel_bits():
    # Byte 10 tracks the same thing: 0x0F panel, 0xF0 ring, 0x5A both
    for frame, colour_type in (
        (ON_RING, 0xF0), (BOTH, 0x5A), (PANEL_CCT, 0x0F), (RING_RED, 0xF0)
    ):
        assert parse_ceiling_lamp_state2(frame)["colour_type"] == colour_type


def test_state_reads_the_panel_and_the_ring():
    panel = parse_ceiling_lamp_state2(PANEL_CCT)
    assert panel["main_on"] and not panel["secondary_on"]
    assert panel["cct_percent"] == 0x22 and panel["white_brightness"] == 0x01

    ring = parse_ceiling_lamp_state2(RING_RED)
    # 3B A1 00 64 64 is hue 0, saturation 100, value 100
    assert (ring["hue"], ring["saturation"], ring["value"]) == (0, 100, 100)


def test_state_needs_a_long_enough_frame():
    assert parse_ceiling_lamp_state2(OFF[:16]) is None
    assert parse_ceiling_lamp_state2(b"\xEA\x82" + OFF[2:]) is None


def test_ring_frame_gives_the_light_a_colour():
    d = make_device()
    d._parse_device_state2_response(RING_RED)
    assert d.ceiling_secondary_on and not d.ceiling_main_on
    assert d.rgb_color == (255, 0, 0)
    assert d.color_temp_kelvin is None


def test_panel_frame_gives_the_light_a_colour_temperature():
    d = make_device()
    d._parse_device_state2_response(PANEL_CCT)
    assert d.ceiling_main_on and not d.ceiling_secondary_on
    # 0x22 of 100 across 2700-6500K
    assert d.color_temp_kelvin == 3992  # 2700 + 3800 * 34/100
    assert d.rgb_color is None
    assert d.brightness == 3  # 1% of 255


def test_both_on_reports_the_ring_colour():
    d = make_device()
    d._parse_device_state2_response(BOTH)
    assert d.ceiling_main_on and d.ceiling_secondary_on
    assert d.rgb_color is not None and d.color_temp_kelvin is None


def test_set_channel_power_updates_the_cached_channels():
    d = make_device()
    asyncio.run(d.set_channel_power("off", "on"))
    assert d.ceiling_main_on is False and d.ceiling_secondary_on is True
    # A channel left alone keeps whatever was last known
    asyncio.run(d.set_channel_power(main="on"))
    assert d.ceiling_main_on is True and d.ceiling_secondary_on is True


def test_other_products_do_not_get_ceiling_channels():
    d = make_device(product_id=86)
    d._parse_device_state2_response(BOTH)
    assert d.ceiling_main_on is None and d.ceiling_secondary_on is None


# 3B B1 00 00 00 22 64 settling: the lamp briefly reports both halves on with
# the ring's value at 0, which must not drag the UI off the colour temperature
# the user just picked.
BOTH_RING_DARK = bytes.fromhex("ea8101003d01236161505ab464002264030027 01000000".replace(" ", ""))


def test_off_frame_still_gives_the_light_something_to_dim():
    # The reported bug: straight after connecting the lamp is off, so neither
    # channel bit is set, and a brightness-only turn_on had no colour or
    # colour temperature to apply itself to. Byte 10 carries the answer.
    d = make_device()
    d._parse_device_state2_response(OFF)
    assert not d.is_on
    assert d.ceiling_main_on is False and d.ceiling_secondary_on is False
    assert d.color_temp_kelvin == 6500  # cct byte 0x64
    assert d.rgb_color is None


def test_both_on_with_a_dark_ring_keeps_the_colour_temperature():
    d = make_device()
    d._parse_device_state2_response(BOTH_RING_DARK)
    assert d.ceiling_main_on and d.ceiling_secondary_on
    assert d.color_temp_kelvin == 3992 and d.rgb_color is None


# A scene running on the ring with the centre panel lit too: the second beta7
# report on issue #184. The scene zeroes the ring's own colour bytes, so the
# frame looks like a panel-only lamp and used to hand Home Assistant the
# panel's brightness (1%, so 3 of 255) over the brightness the scene is
# running at. Byte 8 is what tells the two apart: 0x71 scene, 0x61 colour.
#
# E1 01 00 01 06 ... then E0 1A: ring in scene mode, both halves lit,
# ring value 0, panel cct 0x22 at 1%.
SCENE_BOTH = bytes.fromhex("ea8101003d01236171505a000000220103002701000000")
# The same lamp with the ring showing a static colour instead (byte 8 0x61)
SCENE_RING_ONLY = bytes.fromhex("ea8101003d0123617150f00000004f0102002701000000")


def test_state_reads_the_ring_mode():
    assert parse_ceiling_lamp_state2(SCENE_BOTH)["ring_mode"] == 0x71
    assert parse_ceiling_lamp_state2(SCENE_BOTH)["ring_scene"] is True
    # 3B A1 and 3B B1 leave the ring in colour mode
    assert parse_ceiling_lamp_state2(RING_RED)["ring_mode"] == 0x61
    assert parse_ceiling_lamp_state2(RING_RED)["ring_scene"] is False
    assert parse_ceiling_lamp_state2(BOTH_RING_DARK)["ring_scene"] is False


def test_a_running_scene_keeps_the_brightness_it_was_sent():
    d = make_device()
    d._brightness = 77  # light.turn_on brightness_pct: 30, resent with the scene
    d._parse_device_state2_response(SCENE_BOTH)
    assert d.ceiling_main_on and d.ceiling_secondary_on
    assert d.brightness == 77  # not the panel's 1%, which used to win


def test_a_running_scene_on_the_ring_alone_keeps_its_brightness():
    d = make_device()
    d._brightness = 128
    d._parse_device_state2_response(SCENE_RING_ONLY)
    assert d.ceiling_secondary_on and not d.ceiling_main_on
    assert d.brightness == 128


def test_a_static_colour_still_reports_the_frames_brightness():
    # Only a scene hides the brightness: with the ring in colour mode the
    # frame's own bytes are still what the lamp is showing.
    d = make_device()
    d._brightness = 77
    d._parse_device_state2_response(BOTH_RING_DARK)
    assert d.brightness == 255  # the panel's 0x64, as before
    d._parse_device_state2_response(RING_RED)
    assert d.brightness == 255  # the ring's value 0x64
    d._parse_device_state2_response(PANEL_CCT)
    assert d.brightness == 3  # the panel's 0x01, set by the user
