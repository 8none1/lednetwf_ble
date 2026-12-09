"""EC 07 multi-colour presets for the E0 01 family (products 134 and 197).

Builder: buildP3StaticColorfulRandomCmd in both vendor apps. Preset colours:
getDefaultMultiColorList (static_color_internal_data.dart:6, both apps).
Hardware capture on 197 (issue #126): EC 07 00 64 02 05 64 64 00 00 87 64 64 00 00.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import device as device_mod
from lednetwf_ble import protocol
from lednetwf_ble.const import (
    IOTBT_E0_MULTICOLOUR_EFFECTS,
    IOTBT_E0_MULTICOLOUR_PRESETS,
    get_effect_id,
)
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"


def make_device(product_id: int) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "E4:98:BB:00:00:02", "IOTBT0002", product_id=0x00)
    adv = bytes.fromhex("5B07E498BB000002") + product_id.to_bytes(2, "big") + bytes.fromhex("26070105")
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: adv})
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    return d


# Expected payloads: EC 07 00 <bri> <n> then n x [hs_hi hs_lo V 00 00]
RED, GREEN, BLUE = "0064640000", "3c64640000", "7864640000"
WHITE = "0000640000"          # sat 0
YELLOW = "1e64640000"         # hue 60
CYAN = "5a64640000"           # hue 180
PURPLE = "87e4640000"         # 8500FF, hue 271
ORANGE_RED = "0464640000"     # FF2300, hue 8

EXPECTED = {
    "Multi-colour: Red / Green": "ec07006402" + RED + GREEN,
    "Multi-colour: Red / White / Blue": "ec07006403" + RED + WHITE + BLUE,
    "Multi-colour: Yellow / Red": "ec07006402" + YELLOW + RED,
    "Multi-colour: Purple / Orange-Red": "ec07006402" + PURPLE + ORANGE_RED,
    "Multi-colour: Rainbow": (
        "ec07006407" + RED + GREEN + BLUE + CYAN + PURPLE + YELLOW + ORANGE_RED
    ),
}


def test_names_and_presets_line_up():
    assert set(IOTBT_E0_MULTICOLOUR_EFFECTS) == set(IOTBT_E0_MULTICOLOUR_PRESETS)
    assert set(IOTBT_E0_MULTICOLOUR_EFFECTS.values()) == set(EXPECTED)


@pytest.mark.parametrize("name", list(EXPECTED))
def test_preset_bytes(name):
    eid = get_effect_id(name, EffectType.IOTBT_E0)
    packet = protocol.build_effect_command(EffectType.IOTBT_E0, eid, 50, 100)
    assert bytes(packet[8:]).hex() == EXPECTED[name]
    assert packet[7] == 0x0A


def test_issue_126_capture_via_custom_colours():
    # hue 10 and 270 at sat 100: (255, 43, 0) and (128, 0, 255)
    packet = protocol.build_iotbt_e0_multicolour_command([(255, 43, 0), (128, 0, 255)], 100)
    assert bytes(packet[8:]) == bytes.fromhex("EC 07 00 64 02 05 64 64 00 00 87 64 64 00 00")


def test_brightness_goes_in_byte_3_and_is_clamped():
    colours = IOTBT_E0_MULTICOLOUR_PRESETS[0xE701]
    assert protocol.build_iotbt_e0_multicolour_command(colours, 30)[8 + 3] == 30
    assert protocol.build_iotbt_e0_multicolour_command(colours, 0)[8 + 3] == 1
    assert protocol.build_iotbt_e0_multicolour_command(colours, 150)[8 + 3] == 100


def test_ids_do_not_collide():
    from lednetwf_ble.const import (
        CANDLE_MODE_MARKER, IOTBT_E0_EFFECTS, IOTBT_E0_MUSIC_EFFECTS,
        IOTBT_E0_MUSIC_V2_EFFECTS, SOUND_REACTIVE_MARKER,
    )
    others = (
        set(IOTBT_E0_EFFECTS) | set(IOTBT_E0_MUSIC_EFFECTS)
        | set(IOTBT_E0_MUSIC_V2_EFFECTS) | {SOUND_REACTIVE_MARKER, CANDLE_MODE_MARKER}
    )
    assert not others & set(IOTBT_E0_MULTICOLOUR_EFFECTS)
    for eid in IOTBT_E0_MULTICOLOUR_EFFECTS:
        # Not treated as a music mode, so the speed slider is not the mic sensitivity
        assert protocol.iotbt_music_default_sensitivity(EffectType.IOTBT_E0, eid) is None


@pytest.mark.parametrize("pid", [134, 197])
def test_offered_on_134_and_197(pid):
    d = make_device(pid)
    for name in IOTBT_E0_MULTICOLOUR_EFFECTS.values():
        assert name in d.effect_list


@pytest.mark.parametrize("pid", [87, 100, 132, 195, 203, 231, 253, 514])
def test_not_offered_elsewhere(pid):
    d = make_device(pid)
    for name in IOTBT_E0_MULTICOLOUR_EFFECTS.values():
        assert name not in d.effect_list
    assert not asyncio.run(d.set_effect("Multi-colour: Red / Green"))
    assert d.sent == []


def test_set_effect_sends_ec07_with_ha_brightness():
    d = make_device(197)
    assert asyncio.run(d.set_effect("Multi-colour: Red / Green", brightness=128))
    assert d.sent[-1][8:].hex() == "ec07003202" + RED + GREEN  # 128/255 -> 50
    assert d.effect == "Multi-colour: Red / Green"
    assert d.brightness == 128


def test_brightness_change_resends_at_new_level():
    # light.py re-sends the running effect with the new brightness
    d = make_device(197)
    asyncio.run(d.set_effect("Multi-colour: Rainbow", brightness=255))
    asyncio.run(d.set_effect(d.effect, speed=d.effect_speed, brightness=64))
    assert d.sent[-1][8 + 3] == 25
    assert d.sent[-1][8:10].hex() == "ec07"


def test_effect_name_from_id():
    d = make_device(197)
    assert d._effect_id_to_name(0xE704) == "Multi-colour: Purple / Orange-Red"


# ----- read-back: mode 0x24 with byte 8 0x01 -----

def frame(fx: int) -> bytes:
    body = bytes.fromhex("EA 81 01 00 C5 08 23 24") + bytes([fx, 0x50, 0x00, 0x87, 0x64, 0x64, 0, 0])
    return body + bytes(27 - len(body))


@pytest.fixture
def quiet(monkeypatch):
    # No recent command, so frames apply at once
    monkeypatch.setattr(device_mod.time, "monotonic", lambda: 1e6)


def test_readback_keeps_multicolour_name(quiet):
    d = make_device(197)
    d._effect = "Multi-colour: Yellow / Red"
    d._rgb = (1, 2, 3)
    d._handle_state_frame(frame(0x01))
    assert d.effect == "Multi-colour: Yellow / Red"
    # Bytes 11-13 hold only the last palette colour: not applied
    assert d.rgb_color == (1, 2, 3)


def test_readback_clears_non_multicolour_effect(quiet):
    d = make_device(197)
    d._effect = "Christmas 1"
    d._handle_state_frame(frame(0x01))
    assert d.effect is None


def test_readback_solid_colour_clears_multicolour(quiet):
    d = make_device(197)
    d._effect = "Multi-colour: Rainbow"
    d._handle_state_frame(frame(0x14))
    assert d.effect is None
    assert d.rgb_color == protocol.hsv_to_rgb(270, 100, 100)  # 87 64
