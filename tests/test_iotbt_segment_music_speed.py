"""Segment scene preset speeds, IOTBT music sensitivity, E1 03 HSV rounding.

- A segment scene that is selected starts at its own preset speed (issue #139:
  in all 46 captures byte 8 of E1 01 is the app table's speed for that scene).
- The IOTBT music modes (E1 05, EC 03, E1 24) carry the mic sensitivity in the
  speed argument. Both apps keep that value apart from the effect speed, so it
  must not be taken from, or written back to, the effect speed.
- E1 03 rounds hue, saturation and value as Dazzle Bright's buildHEXMultiCmd
  does, instead of truncating them.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.const import IOTBT_SEGMENT_EFFECTS
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType
from test_iotbt_segment_scenes import APP_SCENE_PAYLOADS

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
# IOTBTC68, issue #114: segment family, product 0x00AA (170).
ADV_IOTBTC68 = bytes.fromhex("80070865F0065C6800AA210A0107")
# IOTBT812: Telink family, product 0x00C2 (194), flags2 0x05.
ADV_IOTBT812 = bytes.fromhex("80070865F017581200C20E030105")

APP_SCENE_SPEEDS = {
    row["id"]: row["speed"]
    for row in json.loads(
        (Path(__file__).parent / "data" / "iotbt_segment_app_scenes.json").read_text()
    )["scenes"]
}


def make(name: str, adv: bytes) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", name, product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: adv})
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet[8:]))
        return True

    d._send_command = fake_send
    return d


def make_segment() -> LEDNetWFDevice:
    d = make("IOTBTC68", ADV_IOTBTC68)
    assert d.effect_type == EffectType.IOTBT_SEGMENT
    return d


def make_telink() -> LEDNetWFDevice:
    d = make("IOTBT812", ADV_IOTBT812)
    assert d.effect_type == EffectType.IOTBT
    return d


# --- Segment scenes start at their preset speed ---------------------------------

@pytest.mark.parametrize("effect_id", sorted(APP_SCENE_PAYLOADS))
def test_scene_speed_matches_the_139_capture(effect_id):
    captured = bytes.fromhex(APP_SCENE_PAYLOADS[effect_id])[8]
    assert protocol.iotbt_segment_scene_speed(effect_id) == captured


def test_scene_speed_matches_the_app_table_for_every_scene():
    assert set(APP_SCENE_SPEEDS) == set(IOTBT_SEGMENT_EFFECTS)
    for eid, speed in APP_SCENE_SPEEDS.items():
        assert protocol.iotbt_segment_scene_speed(eid) == speed, eid
    assert protocol.iotbt_segment_scene_speed(71) == 1      # Tipsy
    assert protocol.iotbt_segment_scene_speed(0x100) is None  # a music mode
    assert protocol.iotbt_segment_scene_speed(999) is None


@pytest.mark.parametrize("effect_id", sorted(APP_SCENE_PAYLOADS))
def test_selecting_a_scene_sends_the_captured_payload(effect_id):
    d = make_segment()
    assert d.effect_speed == 50
    name = IOTBT_SEGMENT_EFFECTS[effect_id]
    assert asyncio.run(d.set_effect(name))
    # Byte for byte the app's write, speed byte included.
    assert d.sent[-1] == bytes.fromhex(APP_SCENE_PAYLOADS[effect_id])
    assert d.effect_speed == protocol.iotbt_segment_scene_speed(effect_id)


def test_speed_change_from_ha_still_applies():
    d = make_segment()
    asyncio.run(d.set_effect("Trend"))
    assert d.sent[-1][8] == 0x41 and d.effect_speed == 65
    # The Effect Speed entity re-sends the running scene with the new speed.
    asyncio.run(d.set_effect_speed(20))
    assert d.sent[-1][8] == 20 and d.effect_speed == 20
    # Re-selecting the running scene keeps the slider.
    asyncio.run(d.set_effect("Trend"))
    assert d.sent[-1][8] == 20
    # A brightness change passes the current speed (light.py), which is kept.
    asyncio.run(d.set_effect(d.effect, speed=d.effect_speed, brightness=128))
    assert (d.sent[-1][3], d.sent[-1][8]) == (50, 20)
    # An explicit speed wins over the preset.
    asyncio.run(d.set_effect("Birthday", speed=33))
    assert d.sent[-1][8] == 33
    # A different scene starts at its own preset speed again.
    asyncio.run(d.set_effect("Dinner"))
    assert d.sent[-1][8] == 80 and d.effect_speed == 80


def test_telink_effects_keep_the_slider_speed():
    # Blast radius: the preset speed applies to the segment family only.
    d = make_telink()
    asyncio.run(d.set_effect_speed(37))
    asyncio.run(d.set_effect("Effect 1"))
    assert d.sent[-1][:5] == bytes.fromhex("e0020001") + bytes([37])


# --- IOTBT music sensitivity is not the effect speed ----------------------------

def test_audit_repro_music_after_effect_at_speed_10():
    # Effect 1 at speed 10, then Music 1, used to send E1 05 .. 0A.
    d = make_telink()
    asyncio.run(d.set_effect("Effect 1", speed=10))
    asyncio.run(d.set_effect("Music 1"))
    p = d.sent[-1]
    assert p[:5] == bytes.fromhex("e105016401")
    assert p[7] == protocol.IOTBT_MUSIC_DEFAULT_SENSITIVITY == 80
    assert d.effect_speed == 80 and d.mic_sensitivity == 80
    assert d._effect_speed == 10


@pytest.mark.parametrize("maker,scene,music,back_speed", [
    # Segment: re-selecting the scene after music starts it at its preset (80).
    (make_segment, "Game", "Music 1", 80),
    # Telink: no presets, so the speed it had before the music.
    (make_telink, "Effect 2", "Music 13", 42),
])
def test_music_sensitivity_does_not_leak_into_scenes(maker, scene, music, back_speed):
    d = maker()
    asyncio.run(d.set_effect(scene, speed=42))
    asyncio.run(d.set_effect(music))
    assert d.sent[-1][7] == 80
    # The slider moves the sensitivity while music runs.
    asyncio.run(d.set_effect_speed(15))
    assert d.sent[-1][:2] == bytes.fromhex("e105") and d.sent[-1][7] == 15
    assert d.mic_sensitivity == 15 and d.effect_speed == 15
    assert d._effect_speed == 42
    # A brightness change during music re-sends the sensitivity, not the speed.
    asyncio.run(d.set_effect(d.effect, speed=d.effect_speed, brightness=128))
    assert d.sent[-1][7] == 15
    # Back to the scene: the speed it had, not the sensitivity.
    asyncio.run(d.set_effect(scene))
    assert d.effect_speed == d._effect_speed == back_speed
    # Music again: the stored sensitivity, not the scene speed.
    asyncio.run(d.set_effect(music))
    assert d.sent[-1][7] == 15


def test_default_sensitivity_per_command():
    f = protocol.iotbt_music_default_sensitivity
    assert f(EffectType.IOTBT, 0x100) == 80                 # E1 05
    assert f(EffectType.IOTBT_SEGMENT, 0x1A00) == 80        # E1 05
    assert f(EffectType.IOTBT_E0, 0x900) == 50              # EC 03
    assert f(EffectType.IOTBT_E0, 0x2401) == 100            # E1 24
    assert f(EffectType.IOTBT_E0, 0x2411) == 100            # E1 24
    # Scenes, markers and other families are not music.
    assert f(EffectType.IOTBT, 1) is None
    assert f(EffectType.IOTBT_SEGMENT, 46) is None
    assert f(EffectType.IOTBT_E0, 127) is None
    assert f(EffectType.IOTBT, 0xFFFF) is None
    assert f(EffectType.IOTBT_SEGMENT, 0xFFFE) is None
    for other in (EffectType.SIMPLE, EffectType.SYMPHONY, EffectType.ADDRESSABLE_0x53):
        assert f(other, 0x100) is None


def test_non_iotbt_speed_is_unchanged():
    # Blast radius: a SYMPHONY device stores the slider as the effect speed.
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF", product_id=0xA3)
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    effect = d.effect_list[0]
    asyncio.run(d.set_effect(effect, speed=64))
    assert d._effect_speed == 64 and d.effect_speed == 64
    asyncio.run(d.set_effect_speed(12))
    assert d._effect_speed == 12 and d.mic_sensitivity is None


# --- E1 03 rounds hue, saturation and value like Dazzle ------------------------

HEADER = bytes.fromhex("e1030014000014")


@pytest.mark.parametrize("rgb,brightness,entry", [
    # Hue 359.76 rounds to 360 and is masked, not wrapped (was hue 359: b3 e4).
    ((255, 0, 1), 100, "a1b46464"),
    # Value 50.98 rounds to 51 (was 50).
    ((130, 0, 0), 100, "a1006433"),
    # Saturation 49.8 rounds to 50 (was 49).
    ((255, 128, 128), 100, "a1003264"),
    # The #114 captures are unchanged.
    ((255, 0, 0), 85, "a1006455"),
    ((0, 255, 0), 100, "a13c6464"),
    ((0, 255, 133), 100, "a14be464"),
])
def test_segment_colour_rounds_like_the_app(rgb, brightness, entry):
    p = bytes(protocol.build_iotbt_segment_color_command(*rgb, brightness)[8:])
    assert p == HEADER + bytes.fromhex(entry) * 20


def test_rounding_is_local_to_the_segment_builder():
    # Blast radius: the shared helper and the other colour builders still truncate.
    assert protocol.rgb_to_hsv(255, 0, 1) == (359, 100, 100)
    assert protocol.rgb_to_hsv(255, 128, 128)[1] == 49
