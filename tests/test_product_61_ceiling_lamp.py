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
