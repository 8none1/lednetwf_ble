"""IOTBT segment detection from the advertised product ID (issue #114)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from lednetwf_ble.const import IOTBT_SEGMENT_PRODUCT_IDS, IOTBT_V3_PRODUCT_IDS
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"

# Real advertisements (14-byte service data under UUID 0x5A00).
# IOTBTC68, issue #114: product 0x00AA (170), flags2 0x07 (bit 0x08 clear).
ADV_IOTBTC68 = bytes.fromhex("80070865F0065C6800AA210A0107")
# IOTBT6BA, issue #83: product 0x00AD (173), flags2 0x0D (bit 0x08 set).
ADV_IOTBT6BA = bytes.fromhex("80070865F0BBB6BA00AD1F0A010D")
# IOTBT812: product 0x00C2 (194), flags2 0x05 (Telink).
ADV_IOTBT812 = bytes.fromhex("80070865F017581200C20E030105")
# IOTBTD0B, issue #141: product 0x0079 (121), flags2 0x0D, under UUID 0x5A02.
# MAC bytes redacted in the report, filled with placeholders here.
ADV_IOTBTD0B = bytes.fromhex("80070865F0AABBD00079240A010D")
SERVICE_UUID_5A02 = "00005a02-0000-1000-8000-00805f9b34fb"


def make_device(name: str = "IOTBTC68") -> LEDNetWFDevice:
    return LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", name, product_id=0x00)


def advertise(device: LEDNetWFDevice, service_data: bytes) -> None:
    device.update_from_advertisement({}, {SERVICE_UUID_5A00: service_data})


def with_product_and_flags2(adv: bytes, product_id: int, flags2: int) -> bytes:
    out = bytearray(adv)
    out[8] = (product_id >> 8) & 0xFF
    out[9] = product_id & 0xFF
    out[13] = flags2
    return bytes(out)


def test_product_170_is_segment_despite_flags2():
    device = make_device()
    advertise(device, ADV_IOTBTC68)
    assert device._advertised_product_id == 170
    assert device._iotbt_flags2 == 0x07
    assert device.is_iotbt_segment is True
    assert device.is_iotbt_v3 is False
    # effect_type reads the auto-detected flag directly, so it must follow too
    assert device.effect_type == EffectType.IOTBT_SEGMENT


def test_repeated_adverts_do_not_flip_170_back_to_telink():
    device = make_device()
    for _ in range(3):
        advertise(device, ADV_IOTBTC68)
        assert device.is_iotbt_segment is True
        assert device._is_iotbt_segment is True


def test_iotbt6ba_still_segment():
    device = make_device("IOTBT6BA")
    advertise(device, ADV_IOTBT6BA)
    assert device._advertised_product_id == 173
    assert device.is_iotbt_segment is True
    assert device.effect_type == EffectType.IOTBT_SEGMENT


def test_173_segment_even_with_flags2_bit_clear():
    device = make_device("IOTBT6BA")
    advertise(device, with_product_and_flags2(ADV_IOTBT6BA, 173, 0x05))
    assert device.is_iotbt_segment is True


def test_iotbt812_still_telink():
    device = make_device("IOTBT812")
    advertise(device, ADV_IOTBT812)
    assert device._advertised_product_id == 194
    assert device.is_iotbt_segment is False
    assert device.effect_type != EffectType.IOTBT_SEGMENT


def test_unlisted_product_still_uses_flags2():
    device = make_device("IOTBTXXX")
    advertise(device, with_product_and_flags2(ADV_IOTBTC68, 0x1234, 0x0D))
    assert device.is_iotbt_segment is True
    advertise(device, with_product_and_flags2(ADV_IOTBTC68, 0x1234, 0x05))
    assert device.is_iotbt_segment is False


@pytest.mark.parametrize("override", ["telink", "v3"])
def test_manual_override_beats_product_list(override):
    device = make_device()
    advertise(device, ADV_IOTBTC68)
    device.set_iotbt_protocol_override(override)
    assert device.is_iotbt_segment is False
    assert device.is_iotbt_v3 is (override == "v3")


def test_telink_override_also_drives_effect_type():
    device = make_device()
    advertise(device, ADV_IOTBTC68)
    device.set_iotbt_protocol_override("telink")
    assert device.effect_type != EffectType.IOTBT_SEGMENT


def test_auto_override_restores_product_detection():
    device = make_device()
    advertise(device, ADV_IOTBTC68)
    device.set_iotbt_protocol_override("telink")
    device.set_iotbt_protocol_override("auto")
    assert device.is_iotbt_segment is True


def test_v3_product_is_never_segment():
    device = make_device("IOTBTV3")
    # flags2 bit set, which on its own would say segment
    advertise(device, with_product_and_flags2(ADV_IOTBTC68, 62, 0x0D))
    assert device.is_iotbt_v3 is True
    assert device.is_iotbt_segment is False


def test_product_lists_do_not_overlap():
    assert not (IOTBT_SEGMENT_PRODUCT_IDS & IOTBT_V3_PRODUCT_IDS)


# --- White mode for product 170 (issue #114) ---

def test_segment_white_command_bytes():
    from lednetwf_ble.protocol import build_iotbt_segment_white_command

    packet = build_iotbt_segment_white_command(100)
    # Payload from the btsnoop capture: e0 01 00 b1 00 00 00 00 <bri> 00 00 14 00 00
    assert bytes(packet).endswith(bytes.fromhex("e00100b10000000064000014 0000".replace(" ", "")))
    assert bytes(build_iotbt_segment_white_command(0))[-6] == 0x00
    assert bytes(build_iotbt_segment_white_command(250))[-6] == 0x64  # clamped


def test_only_product_170_has_segment_white():
    device = make_device()
    advertise(device, ADV_IOTBTC68)
    assert device.has_segment_white is True
    assert device.advertised_product_id == 170

    other = make_device("IOTBT6BA")
    advertise(other, ADV_IOTBT6BA)
    assert other.is_iotbt_segment is True
    assert other.has_segment_white is False


def test_set_white_sends_command_and_sets_mode():
    import asyncio

    device = make_device()
    advertise(device, ADV_IOTBTC68)
    sent = []

    async def fake_send(packet):
        sent.append(bytes(packet))
        return True

    device._send_command = fake_send
    assert asyncio.run(device.set_white(128)) is True
    assert sent[0][-6] == 50  # 128/255 -> 50%
    assert device.white_mode is True
    assert device.rgb_color is None


# IOTBT549, issue #137: product 0x0086 (134), flags2 0x2C (bit 0x08 set), but
# E0 02 effects were ignored on beta32, so it moved to the E0 01 family (E1 21
# scenes), like product 253. Advertised on 0x5A02.
ADV_IOTBT549 = bytes.fromhex("5b070865f067c54900865008012c")
SERVICE_UUID_5A02 = "00005a02-0000-1000-8000-00805f9b34fb"


def test_iotbt549_auto_detects_as_e0():
    device = make_device("IOTBT549")
    device.update_from_advertisement({}, {SERVICE_UUID_5A02: ADV_IOTBT549})
    assert device.is_iotbt_e0 is True
    assert device.is_iotbt_v3 is False
    assert device.is_iotbt_segment is False
    assert device.effect_type == EffectType.IOTBT_E0


def test_v3_override_drives_effect_type():
    # An unlisted product with the flags2 bit set auto-detects as segment; the
    # v3 override must move effects off the segment 0xE1 0x01 path too.
    device = make_device("IOTBTXXX")
    advertise(device, with_product_and_flags2(ADV_IOTBTC68, 0x1234, 0x0D))
    assert device.effect_type == EffectType.IOTBT_SEGMENT
    device.set_iotbt_protocol_override("v3")
    assert device.effect_type == EffectType.IOTBT


def test_non_iotbt_device_never_gets_iotbt_family():
    # Symphony_Line (0xAA) shares product ID 170 with IOTBT_SEGMENT_PRODUCT_IDS.
    # Without an is_iotbt check it got segment colour while its effects stayed
    # Symphony. Same for the v3 and E0 tables. 83, 86 and 87 joined the tables
    # with the vendor launcher groups; every listed ID is covered in
    # test_iotbt_product_families.py.
    for pid in (170, 62, 100, 83, 86, 87):
        device = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02AA", product_id=pid)
        advertise(device, with_product_and_flags2(ADV_IOTBTC68, pid, 0x0D))
        assert device.is_iotbt is False
        assert device.is_iotbt_segment is False
        assert device.is_iotbt_v3 is False
        assert device.is_iotbt_e0 is False
        assert device.has_segment_white is False


def test_no_generic_sound_reactive_on_iotbt():
    for adv in (ADV_IOTBT6BA, ADV_IOTBT812):
        device = make_device()
        advertise(device, adv)
        assert "Sound Reactive" not in device.effect_list


def test_override_switch_clears_effect_from_old_family():
    device = make_device("IOTBT6BA")
    advertise(device, ADV_IOTBT6BA)
    assert device.effect_type == EffectType.IOTBT_SEGMENT
    device._effect = device.effect_list[0]
    device.set_iotbt_protocol_override("telink")
    assert device.effect is None


def test_override_switch_keeps_effect_still_listed():
    device = make_device("IOTBT812")
    advertise(device, ADV_IOTBT812)
    device._effect = device.effect_list[0]
    device.set_iotbt_protocol_override("v3")
    # Telink and v3 share the 0xE0 0x02 effect list
    assert device.effect == device.effect_list[0]


@pytest.mark.parametrize("flags2", [0x0D, 0x05])
def test_product_121_chromabright_is_segment(flags2):
    # Issue #141: Philips Chromabright string lights. Advertised under 0x5A02.
    device = make_device("IOTBTD0B")
    adv = with_product_and_flags2(ADV_IOTBTD0B, 121, flags2)
    device.update_from_advertisement({}, {SERVICE_UUID_5A02: adv})
    assert device._advertised_product_id == 121
    assert device.is_iotbt_segment
    assert device.effect_type == EffectType.IOTBT_SEGMENT
