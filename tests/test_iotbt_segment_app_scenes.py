"""IOTBT segment scenes and music modes against the vendor app's own tables.

tests/data/iotbt_segment_app_scenes.json is the scene preset table of the Zengge
"Dazzle Bright" app (SymphonySceneFunctionDao.getMap), extracted from the app's
asm. This file regenerates each E1 01 payload from that data, with the app's own
colour conversion, and compares the result with what the integration sends:

- 44 of the 46 captured scenes (issue #139) regenerate byte for byte, which is the
  evidence that the app table and the conversion are right;
- Game and Volcanic Eruption differ from the app table and keep the captured bytes;
- scenes 47 onwards exist only in the app table (no capture), so the generated
  payload is the reference.

The E1 05 music modes are pinned here too.
"""
from __future__ import annotations

import colorsys
import json
import math
from pathlib import Path

import pytest

from lednetwf_ble.const import (
    IOTBT_MUSIC_EFFECTS,
    IOTBT_SEGMENT_EFFECTS,
    IOTBT_SEGMENT_MUSIC_EFFECTS,
    IOTBT_SEGMENT_MUSIC_MODE_NAMES,
    EffectType,
    get_effect_id,
    get_effect_list,
)
from lednetwf_ble.protocol import (
    IOTBT_SEGMENT_EFFECT_SCENES,
    build_effect_command,
    build_iotbt_music_command,
    build_iotbt_segment_effect_command,
)
from test_iotbt_segment_scenes import APP_SCENE_PAYLOADS

# Header is 8 bytes (00 seq 80 00 len_hi len_lo len+1 cmd); payload follows.
HEADER_LEN = 8

APP_SCENES = {
    row["id"]: row
    for row in json.loads(
        (Path(__file__).parent / "data" / "iotbt_segment_app_scenes.json").read_text()
    )["scenes"]
}

# The two captured scenes whose bytes differ from the app table.
CAPTURE_DIFFERS = {1: "Game", 20: "Volcanic Eruption"}
CAPTURED_IDS = range(1, 47)
NEW_IDS = sorted(eid for eid in APP_SCENES if eid > 46)

# Names of 1-46 as released. Automations select effects by name, so these are frozen.
RELEASED_SCENE_NAMES = [
    "Game", "Party", "Trend", "Sports", "Holiday", "Dating", "Meditation", "Work",
    "Birthday", "Dinner", "Iceland Blue", "Glacier Express", "Firefly Night",
    "Green Grass", "Northern Lights", "Dream Meteor", "Early Spring", "Late Autumn",
    "Midnight City", "Volcanic Eruption", "Starry Night Sky", "Lightning And Thunder",
    "Meteor Shower", "Dream Fireworks", "Christmas 1", "Christmas 2", "Halloween 1",
    "Halloween 2", "Valentines Day", "Thanksgiving", "Mothers Day", "Forest Day",
    "Fathers Day", "New Year", "Childrens Day", "Easter", "Summer Idyll", "Sea Dream",
    "Love And Dreams", "Spring Fishing", "Neon World", "Dreamland", "Summer Wind",
    "Planet Journey", "Warning", "Color Collision",
]


def app_colour(rgb_hex: str) -> bytes:
    """One `A1 hs_hi hs_lo v` palette entry, converted the way the app does it.

    HSVColor.fromColor, then hs = (round(hue) << 7) | round(sat * 100) and
    v = trunc(value * 100).
    """
    rgb = int(rgb_hex, 16)
    r, g, b = (rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    hue = math.floor(h * 360 + 0.5) % 360
    sat = math.floor(s * 100 + 0.5)
    val = int(v * 100 + 1e-9)
    hs = (hue << 7) | sat
    return bytes([0xA1, hs >> 8, hs & 0xFF, val])


def app_payload(row: dict) -> bytes:
    """The app's E1 01 payload for one preset row (brightness 100, app speed)."""
    payload = bytes([
        0xE1, 0x01, 0x00, 0x64,
        row["performMode"], row["otherMode"], row["direction"], row["density"],
        row["speed"], 0x00,
        0xA1, 0x00, 0x00, 0x00, len(row["colors"]),
    ])
    return payload + b"".join(app_colour(c) for c in row["colors"])


def our_payload(effect_id: int, speed: int) -> bytes:
    packet = build_iotbt_segment_effect_command(effect_id, speed=speed)
    assert packet[7] == 0x0B
    return bytes(packet[HEADER_LEN:])


# --- scenes ---------------------------------------------------------------


def test_tables_cover_the_same_ids():
    assert set(IOTBT_SEGMENT_EFFECTS) == set(IOTBT_SEGMENT_EFFECT_SCENES) == set(APP_SCENES)
    assert list(IOTBT_SEGMENT_EFFECTS) == list(range(1, len(IOTBT_SEGMENT_EFFECTS) + 1))
    # Scene ids share the effect id space with music modes, which start at 0x100.
    assert max(IOTBT_SEGMENT_EFFECTS) < 0x100
    for eid, row in APP_SCENES.items():
        assert IOTBT_SEGMENT_EFFECTS[eid] == row["name"]


def test_released_names_are_unchanged():
    assert [IOTBT_SEGMENT_EFFECTS[eid] for eid in CAPTURED_IDS] == RELEASED_SCENE_NAMES


def test_effect_names_are_unique():
    names = get_effect_list(EffectType.IOTBT_SEGMENT)
    assert len(names) == len(set(names))
    for name in names:
        assert get_effect_id(name, EffectType.IOTBT_SEGMENT) is not None


@pytest.mark.parametrize("effect_id", [eid for eid in CAPTURED_IDS if eid not in CAPTURE_DIFFERS])
def test_shared_scene_regenerates_from_app_data(effect_id):
    row = APP_SCENES[effect_id]
    generated = app_payload(row)
    # App table -> the issue #139 capture -> what the integration sends.
    assert generated == bytes.fromhex(APP_SCENE_PAYLOADS[effect_id])
    assert generated == our_payload(effect_id, row["speed"])


def test_44_scenes_are_shared():
    assert len([eid for eid in CAPTURED_IDS if eid not in CAPTURE_DIFFERS]) == 44


@pytest.mark.parametrize("effect_id", sorted(CAPTURE_DIFFERS))
def test_capture_wins_where_it_differs_from_the_app(effect_id):
    row = APP_SCENES[effect_id]
    assert IOTBT_SEGMENT_EFFECTS[effect_id] == CAPTURE_DIFFERS[effect_id]
    captured = bytes.fromhex(APP_SCENE_PAYLOADS[effect_id])
    assert app_payload(row) != captured
    assert our_payload(effect_id, row["speed"]) == captured


@pytest.mark.parametrize("effect_id", NEW_IDS)
def test_new_scene_matches_app_data(effect_id):
    row = APP_SCENES[effect_id]
    assert our_payload(effect_id, row["speed"]) == app_payload(row)


# A sample of the new scenes, spelled out, so a mistake shared by the generator
# above and the template table would still show. The hex is the payload_hex the
# asm analysis produced for each preset (speed is the app default), apart from
# the density byte of Pitchfork Music 2, read from the asm by hand.
NEW_SCENE_SAMPLES = {
    # Coffee Around: staticFill
    47: (80, "e1010064660001645000a100000003a10b5f64a10b5264a1125264"),
    # Star Of Ocean: gradientMeteor, direction 4 (close)
    50: (50, "e1010064120004643200a100000007a1786464a1785a64a1785064a1784664a10f6464a10f5a64a10f5064"),
    # Turkey Party: meteor, direction 6 (fOpenClose)
    55: (80, "e1010064020006645000a100000007a10ade64a168d015a10ade64a168d015a168d015a10ade64a10ade64"),
    # Pitchfork Music 2: flash, density 15
    57: (58, "e10100640b00010f3a00a100000004a1006464a1000064a10b5f64a12d6464"),
    # St Patricks Day: wave
    58: (80, "e1010064010001645000a100000006a13c6464a1383264a1000064a13c6464a1385064a1383c64"),
    # Tipsy: blink, one colour, speed 1
    71: (1, "e10100640d0001640100a100000001a10b5f64"),
    # Graffiti Wall: wave, orange and black
    77: (80, "e1010064010001645000a100000004a10b5f64a1000000a10b5f64a1000000"),
}


@pytest.mark.parametrize("effect_id", sorted(NEW_SCENE_SAMPLES))
def test_new_scene_sample_bytes(effect_id):
    speed, expected = NEW_SCENE_SAMPLES[effect_id]
    assert our_payload(effect_id, speed).hex() == expected


def test_density_defaults_to_100():
    # Every captured scene has 0x64 in byte 7; only Pitchfork Music 2 differs.
    for effect_id in IOTBT_SEGMENT_EFFECT_SCENES:
        expected = 0x0F if IOTBT_SEGMENT_EFFECTS[effect_id] == "Pitchfork Music 2" else 0x64
        assert our_payload(effect_id, 50)[7] == expected


def test_new_scenes_reuse_captured_perform_modes():
    # No new scene needs an animation type that a real device has not been sent.
    captured = {IOTBT_SEGMENT_EFFECT_SCENES[eid]["perform_mode"] for eid in CAPTURED_IDS}
    assert {IOTBT_SEGMENT_EFFECT_SCENES[eid]["perform_mode"] for eid in NEW_IDS} <= captured


def test_new_scene_through_build_effect_command():
    effect_id = get_effect_id("Candy Cane", EffectType.IOTBT_SEGMENT)
    assert effect_id == 64
    packet = build_effect_command(EffectType.IOTBT_SEGMENT, effect_id, 80, 40)
    payload = bytes(packet[HEADER_LEN:])
    assert payload[:10].hex() == "e1010028060001645000"
    assert payload[3] == 40  # scene brightness, as for the captured scenes


# --- music (E1 05) --------------------------------------------------------

# 54-byte payload: 8-byte header, 17 zero bytes, black background and the
# six-colour palette. {bri}, {mode} and {sens} are the only variable bytes.
MUSIC_TEMPLATE = (
    "e10501{bri:02x}{mode:02x}0000{sens:02x}"
    "0000000000000000000000000000000000"
    "a100000006a1006464a1966464a1786464a15a6464a13c6464a11e6464"
)

RELEASED_MUSIC_EFFECTS = {
    0x100: "Music 1", 0x200: "Music 2", 0x300: "Music 3", 0x400: "Music 4",
    0x700: "Music 7", 0x800: "Music 8", 0xC00: "Music 12", 0xD00: "Music 13",
}

SEGMENT_MUSIC_NAMES = {
    1: "Music 1", 2: "Music 2", 3: "Music 3", 4: "Music 4",
    5: "Music 5 (Star Burst)", 6: "Music 6 (Stroboscopic)",
    7: "Music 7", 8: "Music 8",
    9: "Music 9 (Brightness Change)", 10: "Music 10 (Drums)", 11: "Music 11 (Flicker)",
    12: "Music 12", 13: "Music 13",
    14: "Music 14 (Change Color)", 15: "Music 15 (Meteor Fireworks)",
    16: "Music 16 (Gradient Meteor Fireworks)", 17: "Music 17 (Bridge Fireworks)",
    18: "Music 18 (Monkey Fireworks)", 19: "Music 19 (Colorful Flashes)",
    20: "Music 20 (Static Colorful Strobe)", 21: "Music 21 (Colorful Twinkling Stars)",
    22: "Music 22 (Flowing Color Strobe)", 23: "Music 23 (Flowing Between)",
    24: "Music 24 (Single Color Flashes)", 25: "Music 25 (Flowing Color Strobe Fixed)",
    26: "Music 26 (Colorful Twinkling Stars Fixed)",
}


def test_music_modes_cover_1_to_26():
    assert list(IOTBT_SEGMENT_MUSIC_MODE_NAMES) == list(range(1, 27))
    assert IOTBT_SEGMENT_MUSIC_EFFECTS == {
        mode << 8: name for mode, name in SEGMENT_MUSIC_NAMES.items()
    }


def test_released_music_names_and_ids_are_unchanged():
    # The Telink family's list is untouched, and the same names resolve to the
    # same ids for the segment family.
    assert dict(IOTBT_MUSIC_EFFECTS) == RELEASED_MUSIC_EFFECTS
    for effect_id, name in RELEASED_MUSIC_EFFECTS.items():
        assert IOTBT_SEGMENT_MUSIC_EFFECTS[effect_id] == name
        assert get_effect_id(name, EffectType.IOTBT_SEGMENT) == effect_id
        assert get_effect_id(name, EffectType.IOTBT) == effect_id


def test_telink_family_keeps_its_eight_music_effects():
    names = get_effect_list(EffectType.IOTBT)
    assert [n for n in names if n.startswith("Music")] == list(RELEASED_MUSIC_EFFECTS.values())
    assert get_effect_id("Music 5 (Star Burst)", EffectType.IOTBT) is None


@pytest.mark.parametrize("mode", range(1, 27))
def test_music_mode_payload(mode):
    name = SEGMENT_MUSIC_NAMES[mode]
    assert name in get_effect_list(EffectType.IOTBT_SEGMENT)
    effect_id = get_effect_id(name, EffectType.IOTBT_SEGMENT)
    assert effect_id == mode << 8
    # build_effect_command passes speed through as the mic sensitivity.
    packet = build_effect_command(EffectType.IOTBT_SEGMENT, effect_id, 70, 85)
    assert packet[7] == 0x0A
    payload = bytes(packet[HEADER_LEN:])
    assert payload.hex() == MUSIC_TEMPLATE.format(bri=85, mode=mode, sens=70)
    assert len(payload) == 54 and payload[4] == mode


def test_music_mode_is_clamped_to_26():
    assert bytes(build_iotbt_music_command(27))[HEADER_LEN + 4] == 26
    assert bytes(build_iotbt_music_command(0))[HEADER_LEN + 4] == 1
