"""Effects and speed fixes from the command audit (COMMAND_AUDIT.md).

- classic_effects-01: SIMPLE effect speed in an advert uses the same scale as
  the effect command (inverted 1-31 unless scene_data_v3).
- classic_effects-10: 0x42 and the 0x53 ring command send speed 1-100, never 0.
- classic_effects-11: re-selecting an effect (or candle) keeps a stored speed
  of 0 instead of replacing it with 50.
- music-01 / classic_effects-03: 0x56/0x80 no longer list 'Sound Reactive N'.
- iotbt_telink_v3-music-on-v3: v3 devices are not offered E1 05 'Music N'.
- iotbt_e0-music195: product 195 is not offered E1 24 Relax and Brisk.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.const import (
    IOTBT_MUSIC_EFFECTS,
    convert_speed_to_inverted_31,
    get_effect_id,
    get_effect_list,
    get_iotbt_effects,
)
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"


def body(packet: bytearray) -> bytes:
    """Payload after the 8-byte transport header."""
    return bytes(packet[8:])


def capture_sends(d: LEDNetWFDevice) -> list[bytes]:
    sent: list[bytes] = []

    async def fake_send(packet, *args, **kwargs):
        sent.append(body(packet))
        return True

    d._send_command = fake_send
    return sent


# --- classic_effects-01: SIMPLE advert speed ----------------------------------

# The issue #99 advert layout (tests/test_simple_effect_advert.py), with the
# product changed to 0x06. The identity bytes carry BLE version 5 and LED
# version 2, where 0x06 sends scene_data_v2 (38 id <inverted 1-31> bri).
# The state block is effect 41 at speed byte 0x07, which is what 80% encodes to.
IDENTITY_0x06_V2 = "5b 05 08 65 f0 16 de 07 00 06 25 02 01 02"
NAME_0x06 = "LEDnetWF02000616DE07"


def advert_0x06(speed_byte: int, identity: str = IDENTITY_0x06_V2) -> bytes:
    return bytes.fromhex(identity + f"23 29 23 {speed_byte:02x} ff 00 00 00 03 00 f0 00 00")


def make_0x06() -> LEDNetWFDevice:
    return LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", NAME_0x06, product_id=0x06)


def test_0x06_v2_advert_reads_80_percent_not_7():
    d = make_0x06()
    d.update_from_advertisement({0x5A00: advert_0x06(0x07)}, {})
    assert d.led_version == 2
    assert d.simple_effect_speed_inverted
    assert d.effect_speed == 80


@pytest.mark.parametrize("speed", [1, 10, 24, 50, 80, 100])
def test_0x06_v2_advert_speed_round_trips(speed):
    sent = convert_speed_to_inverted_31(speed)
    d = make_0x06()
    d.update_from_advertisement({0x5A00: advert_0x06(sent)}, {})
    # Re-sending the effect must not move the speed the device already has
    assert convert_speed_to_inverted_31(d.effect_speed) == sent


def test_0x06_v4_advert_still_reads_percent():
    # 0x06 from LED v4 sends E0 02 (scene_data_v3, speed 0-100), so the
    # advert byte stays a percentage.
    d = make_0x06()
    d.update_from_advertisement(
        {0x5A00: advert_0x06(80, "5b 05 08 65 f0 16 de 07 00 06 25 04 01 02")}, {}
    )
    assert d.led_version == 4
    assert not d.simple_effect_speed_inverted
    assert d.effect_speed == 80


# --- classic_effects-10: 0x42 / 0x53 speed floor ------------------------------

def test_0x42_speed_floor_is_1():
    assert body(protocol.build_effect_command_0x42(5, 0, 100))[:4] == bytes([0x42, 5, 1, 100])
    # In-range speeds unchanged
    assert body(protocol.build_effect_command_0x42(5, 50, 100))[:4] == bytes([0x42, 5, 50, 100])
    assert body(protocol.build_effect_command_0x42(5, 150, 100))[:4] == bytes([0x42, 5, 100, 100])


def test_0x53_speed_floor_is_1():
    assert body(protocol.build_effect_command_0x53(7, 0, 80)) == bytes([0x38, 7, 1, 80])
    assert body(protocol.build_effect_command_0x53(7, 50, 80)) == bytes([0x38, 7, 50, 80])


def test_0x41_speed_0_still_sent():
    # symp_fixed_data declares speed 0-100, so the 0x41 floor stays at 0.
    assert body(protocol.build_static_effect_command_0x41(2, (1, 2, 3), (4, 5, 6), 0))[8] == 0


# --- classic_effects-11: stored speed 0 survives re-selecting an effect -------

def test_reselecting_effect_keeps_speed_0_on_0x42():
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF", product_id=0xA3)
    sent = capture_sends(d)
    asyncio.run(d.set_effect("Effect 12", speed=0))
    assert d.effect_speed == 0
    asyncio.run(d.set_effect("Effect 12"))  # effect re-select or scene apply
    assert d.effect_speed == 0
    assert sent[-1][:3] == bytes([0x42, 12, 1])  # 1, not 50


def test_reselecting_effect_keeps_speed_0_on_inverted_simple():
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF", product_id=0x08)
    sent = capture_sends(d)
    d._effect_speed = 0
    asyncio.run(d.set_effect(d.effect_list[0]))
    assert d.effect_speed == 0
    assert sent[-1][2] == 0x1F  # slowest inverted byte, not 0x10 (50%)


def test_candle_keeps_speed_0():
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF", product_id=0x08)
    sent = capture_sends(d)
    d._effect_speed = 0
    asyncio.run(d.set_effect("Candle Mode"))
    assert d.effect_speed == 0
    assert sent[-1][0] == 0x39 and sent[-1][5] == 0x1F


def test_default_speed_unchanged_when_never_set():
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF", product_id=0xA3)
    sent = capture_sends(d)
    asyncio.run(d.set_effect("Effect 12"))
    assert sent[-1][:3] == bytes([0x42, 12, 50])


# --- music-01 / classic_effects-03: no 'Sound Reactive N' on 0x56/0x80 ---------

@pytest.mark.parametrize("pid", [0x56, 0x80])
def test_0x56_0x80_have_no_sound_reactive_n(pid):
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF", product_id=pid)
    effects = d.effect_list
    assert not [e for e in effects if e.startswith("Sound Reactive ")]
    # The effects that do send something are still there
    assert "Static Effect 2" in effects and "Effect 99" in effects and "Cycle Modes" in effects
    assert get_effect_id(
        "Sound Reactive 1", EffectType.SYMPHONY, has_bg_color=True
    ) is None


# --- iotbt_telink_v3-music-on-v3: no E1 05 music on v3 ------------------------

# IOTBTC68 advert (issue #114) with the product set to 62 (v3).
ADV_V3 = bytes.fromhex("80070865F0065C68003E210A010D")


def make_iotbt(override: str | None = None, adv: bytes = ADV_V3) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBTC68", product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: adv})
    if override:
        d.set_iotbt_protocol_override(override)
    return d


@pytest.mark.parametrize("override", [None, "v3"])
def test_v3_device_not_offered_e1_05_music(override):
    d = make_iotbt(override)
    assert d.is_iotbt_v3
    assert d.effect_type == EffectType.IOTBT
    effects = d.effect_list
    assert not set(IOTBT_MUSIC_EFFECTS.values()) & set(effects)
    # The E0 02 scenes remain
    assert effects == list(get_iotbt_effects(d.iotbt_effect_count).values())
    sent = capture_sends(d)
    assert asyncio.run(d.set_effect(next(iter(IOTBT_MUSIC_EFFECTS.values())))) is False
    assert sent == []


def test_telink_override_still_offered_e1_05_music():
    d = make_iotbt("telink")
    assert not d.is_iotbt_v3
    assert set(IOTBT_MUSIC_EFFECTS.values()) <= set(d.effect_list)


def test_iotbt_list_default_still_has_music():
    assert set(IOTBT_MUSIC_EFFECTS.values()) <= set(get_effect_list(EffectType.IOTBT))


# --- iotbt_e0-music195: Relax and Brisk hidden on 195 --------------------------

def test_195_hides_relax_and_brisk_only():
    hidden_195 = protocol.iotbt_e0_hidden_scenes(195)
    assert {0x2406, 0x2407} <= hidden_195
    hidden_87 = protocol.iotbt_e0_hidden_scenes(87)
    assert not {0x2406, 0x2407} & hidden_87
    names_195 = get_effect_list(EffectType.IOTBT_E0, iotbt_e0_hidden_scenes=hidden_195)
    assert "Music: Relax" not in names_195 and "Music: Brisk" not in names_195
    assert "Music: Passion" in names_195
    assert get_effect_id(
        "Music: Relax", EffectType.IOTBT_E0, iotbt_e0_hidden_scenes=hidden_195
    ) is None
