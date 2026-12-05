"""IOTBT product 73 (0x49): warm white plus fixed-colour LEDs, no settable colour.

IOTBTDEF (Starway SW-LSL-80-800) on hardware: every colour and white command
tried is ignored, E0 02 00 <id> <speed> <brightness> runs the effects, and the
EA 81 state reply carries mode 0x70 with the effect, speed and brightness.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

from lednetwf_ble import protocol
from lednetwf_ble.const import (
    IOTBT_DUAL_COLOR_PRODUCT_IDS,
    IOTBT_EFFECT_COUNT_BY_PRODUCT,
    IOTBT_NAMED_EFFECTS_BY_PRODUCT,
    get_effect_id,
)
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
# IOTBTDEF service data as advertised (product 0x0049, flags2 0x00)
IOTBTDEF_ADVERT = bytes.fromhex("21070865F088BDEF0049090901 00")
# State reply after E0 02 00 01 32 64 (effect 1, speed 50, brightness 100)
STATE_EFFECT_1 = bytes.fromhex("EA8101004909237001326464")
# State reply seen on connect: effect 6, speed 10, brightness 100
STATE_EFFECT_6 = bytes.fromhex("EA81010049092370060A6464")

# The vendor app's list for 71/73, in its order (Dazzle Bright
# christmas_cc/bean/dynamic_effect.dart:1206 getDefaultList).
EXPECTED_NAMES = {
    0xA0: "Auto", 1: "C1 Steady on", 2: "C2 Steady on", 4: "C1 Breath",
    5: "C2 Breath", 13: "C1 Twinkle", 14: "C2 Twinkle",
    3: "Mix (C1&C2 Steady on)", 8: "C1&C2 Breath", 9: "C1&C2 Gradation",
    15: "C1&C2 Flash", 10: "C1&C2 Shift flash", 11: "C1&C2 Chase twinkle",
    16: "C1&C2 Gradation wave", 6: "C1 Shift twinkle", 7: "C2 Shift twinkle",
    12: "C1&C2 Shift gradation wave",
}
# The app's device-mic music modes (christmas_cc music_effect_mode.dart:543), mode << 8
EXPECTED_MUSIC = {
    0x600: "Music C1 Twinkle", 0x700: "Music C2 Twinkle",
    0x800: "Music C1 Steady on C2 Twinkle", 0x900: "Music C1 Twinkle C2 Steady on",
    0xA00: "Music C1&C2 Flash", 0xB00: "Music C1 Breath", 0xC00: "Music C2 Breath",
    0xD00: "Music C1 Steady on C2 Breath", 0xE00: "Music C1 Breath C2 Steady on",
    0xF00: "Music C1&C2 Breath",
}


def make_device(advert: bytes = IOTBTDEF_ADVERT) -> LEDNetWFDevice:
    device = LEDNetWFDevice(MagicMock(), "08:65:F0:88:BD:EF", "IOTBTDEF", product_id=0x00)
    device.update_from_advertisement({}, {SERVICE_UUID_5A00: advert})
    return device


def capture_sends(d: LEDNetWFDevice) -> LEDNetWFDevice:
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet[8:]).hex())
        return True

    d._send_command = fake_send
    return d


# --- Detection ---------------------------------------------------------------------

def test_iotbtdef_is_dual_color_on_the_curtain_family():
    d = make_device()
    assert d.advertised_product_id == 73
    assert d.is_iotbt_dual_color is True
    assert d.is_iotbt_segment is False
    assert d.is_iotbt_e0 is False
    assert d.is_iotbt_v3 is False
    assert d.effect_type == EffectType.IOTBT


def test_dual_color_has_no_rgb():
    d = make_device()
    assert d.has_rgb is False
    assert d.has_color_temp is False


def test_other_curtain_family_products_keep_rgb():
    advert = bytearray(IOTBTDEF_ADVERT)
    advert[9] = 194  # product 0x00C2, LED curtain light
    d = make_device(bytes(advert))
    assert d.is_iotbt_dual_color is False
    assert d.has_rgb is True


def test_manual_override_turns_dual_color_off():
    d = make_device()
    d.set_iotbt_protocol_override("segment")
    assert d.is_iotbt_dual_color is False
    d.set_iotbt_protocol_override("telink")
    assert d.is_iotbt_dual_color is True


def test_product_id_from_state_reply_without_advert():
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:88:BD:EF", "IOTBTDEF", product_id=0x00)
    d._parse_device_state2_response(STATE_EFFECT_1)
    assert d.advertised_product_id == 73
    assert d.is_iotbt_dual_color is True


def test_sets_hold_product_73():
    assert IOTBT_DUAL_COLOR_PRODUCT_IDS == frozenset({73})
    assert 73 not in IOTBT_EFFECT_COUNT_BY_PRODUCT
    assert IOTBT_EFFECT_COUNT_BY_PRODUCT[194] == 17
    assert IOTBT_NAMED_EFFECTS_BY_PRODUCT[73] == EXPECTED_NAMES


# --- Effects ------------------------------------------------------------------------

def test_device_effect_list_is_the_app_effects_then_its_music_modes():
    d = make_device()
    assert d.effect_list == list(EXPECTED_NAMES.values()) + list(EXPECTED_MUSIC.values())
    # The E1 05 "Music N" effects of the other curtain products are not offered
    assert not asyncio.run(capture_sends(d).set_effect("Music 1"))


def test_music_mode_sends_e010_with_default_sensitivity_100():
    d = capture_sends(make_device())
    assert asyncio.run(d.set_effect("Music C1&C2 Flash"))
    # E0 10 <on> <mode 10> <sensitivity 100> 00 x7
    assert d.sent == ["e010010a6400000000000000"]
    assert d.effect == "Music C1&C2 Flash"
    assert d.effect_speed == 100


def test_music_sensitivity_from_the_speed_slider():
    d = capture_sends(make_device())
    asyncio.run(d.set_effect("Music C1 Breath"))
    d.sent.clear()
    asyncio.run(d.set_effect_speed(40))
    assert d.sent == ["e010010b2800000000000000"]
    assert d.effect_speed == 40


def test_leaving_music_turns_the_mic_off_first():
    d = capture_sends(make_device())
    asyncio.run(d.set_effect("Music C1 Breath"))
    d.sent.clear()
    asyncio.run(d.set_effect("C1 Steady on", speed=50, brightness=255))
    assert d.sent[0].startswith("e01000")
    assert d.sent[1] == "e00200013264"


def test_music_ids_round_trip():
    d = make_device()
    for eid, name in EXPECTED_MUSIC.items():
        assert get_effect_id(name, EffectType.IOTBT, iotbt_product_id=73) == eid
        assert d._effect_id_to_name(eid) == name


def test_mic_e010_builder_clamps_sensitivity():
    assert protocol.build_iotbt_mic_e010_command(6, 250)[8:].hex() == "e0100106c800000000000000"
    assert protocol.build_iotbt_mic_e010_command(6, 50, mic_on=False)[8:].hex() == "e010000632" + "00" * 7


def test_names_round_trip_to_ids():
    d = make_device()
    for eid, name in EXPECTED_NAMES.items():
        assert get_effect_id(name, EffectType.IOTBT, iotbt_product_id=73) == eid
        assert d._effect_id_to_name(eid) == name


def test_effect_command_for_effect_7():
    d = capture_sends(make_device())
    assert asyncio.run(d.set_effect("C2 Shift twinkle", speed=50, brightness=255))
    assert d.sent == ["e00200073264"]
    assert d.effect == "C2 Shift twinkle"


def test_auto_sends_id_0xa0():
    d = capture_sends(make_device())
    assert asyncio.run(d.set_effect("Auto", speed=50, brightness=255))
    assert d.sent == ["e00200a03264"]


def test_other_curtain_products_keep_numbered_effects_and_music():
    d = make_device(bytes.fromhex("80070865F017581200C20E030105"))  # 194
    assert d.effect_list[:17] == [f"Effect {i}" for i in range(1, 18)]
    assert "Music 1" in d.effect_list


# --- Brightness with no effect running ------------------------------------------

def test_brightness_only_sends_effect_1():
    d = capture_sends(make_device())
    assert d.effect is None
    assert asyncio.run(d.set_dual_color_brightness(51))  # 20 %
    assert d.sent == ["e00200013214"]  # E0 02 00 01 <speed 50> <brightness 20>
    assert d.effect == "C1 Steady on"
    assert d.brightness == 51


def test_brightness_only_keeps_the_stored_speed():
    d = capture_sends(make_device())
    d._parse_device_state2_response(STATE_EFFECT_6)  # speed 10
    d._effect = None
    assert asyncio.run(d.set_dual_color_brightness(255))
    assert d.sent == ["e00200010a64"]


def test_brightness_helper_is_only_for_dual_color():
    advert = bytearray(IOTBTDEF_ADVERT)
    advert[9] = 194
    d = capture_sends(make_device(bytes(advert)))
    assert asyncio.run(d.set_dual_color_brightness(128)) is False
    assert d.sent == []


# --- State reply ---------------------------------------------------------------------

def test_parse_dual_color_state():
    assert protocol.parse_iotbt_dual_color_state2(STATE_EFFECT_1) == {
        "is_on": True, "effect_id": 1, "speed": 50, "brightness": 100,
    }
    assert protocol.parse_iotbt_dual_color_state2(STATE_EFFECT_6)["speed"] == 10


def test_parse_dual_color_state_rejects_other_modes():
    curtain = bytearray(STATE_EFFECT_1)
    curtain[7] = 0x67  # curtain-light effect mode
    assert protocol.parse_iotbt_dual_color_state2(bytes(curtain)) is None
    assert protocol.parse_iotbt_dual_color_state2(STATE_EFFECT_1[:10]) is None


def test_state_reply_sets_effect_speed_and_brightness():
    d = make_device()
    d._parse_device_state2_response(STATE_EFFECT_6)
    assert d.is_on is True
    assert d.effect == "C1 Shift twinkle"
    assert d.effect_speed == 10
    assert d.brightness == 255


def test_state_reply_brightness_is_scaled():
    d = make_device()
    frame = bytearray(STATE_EFFECT_1)
    frame[10] = 20
    d._parse_device_state2_response(bytes(frame))
    assert d.effect == "C1 Steady on"
    assert d.brightness == 51


def test_state_reply_power_off():
    d = make_device()
    frame = bytearray(STATE_EFFECT_1)
    frame[6] = 0x24
    d._parse_device_state2_response(bytes(frame))
    assert d.is_on is False


def test_other_curtain_products_ignore_mode_0x70():
    advert = bytearray(IOTBTDEF_ADVERT)
    advert[9] = 194
    d = make_device(bytes(advert))
    d._parse_device_state2_response(bytes.fromhex("EA810100C2092370013264 64"))
    assert d.effect is None
