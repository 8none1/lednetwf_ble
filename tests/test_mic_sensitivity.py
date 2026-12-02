"""Sound Reactive sensitivity on 0x08 / 0x3C (Ctrl_Mini_RGB_Mic).

Sensitivity is a raw 0-100 value on the wire: the app sends and reads it with no
inversion or rescale, and ble_devices.json declares the field as 0-100. It must
not go through the inverted 1-31 effect-speed decode, and it must not share
storage with the effect speed.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.device import LEDNetWFDevice


def make_mic(product_id: int = 0x08) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=product_id)
    d._ble_version = 5
    d.sent = []

    async def fake_send(packet):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    return d


def sound_reactive_advert(product_id: int, sensitivity: int) -> dict[int, bytes]:
    """Format B manufacturer data: state block (0x81 reply bytes 2-12) at 14-24."""
    data = bytearray(27)
    data[0] = 0x5A
    data[1] = 0x05                      # BLE version
    data[2:8] = bytes.fromhex("AABBCCDDEEFF")
    data[8:10] = bytes([0x00, product_id])
    data[14] = 0x23                     # power on
    data[15] = 0x5D                     # sound reactive (SIMPLE mic devices)
    data[16] = 0x01
    data[17] = sensitivity
    return {0x5A00 | product_id: bytes(data)}


def simple_cmd(packet: bytes) -> bytes:
    """Strip the transport header: the 73 command is the last 5 bytes."""
    return packet[-5:]


@pytest.mark.parametrize("product_id", [0x08, 0x3C])
@pytest.mark.parametrize("sensitivity", [1, 20, 31, 33, 50, 80, 100])
def test_advert_sensitivity_is_read_raw(product_id, sensitivity):
    # 1-31 used to be multiplied by 100/31 ("IR remote scale"): 20 read as 64
    d = make_mic(product_id)
    d.update_from_advertisement(sound_reactive_advert(product_id, sensitivity))
    assert d.effect == "Sound Reactive"
    assert d.mic_sensitivity == sensitivity
    # The speed slider shows the sensitivity while Sound Reactive is running
    assert d.effect_speed == sensitivity


def test_advert_sensitivity_leaves_effect_speed_alone():
    d = make_mic()
    d._effect_speed = 70
    d.update_from_advertisement(sound_reactive_advert(0x08, 80))
    assert d._effect_speed == 70
    assert d.mic_sensitivity == 80


def test_enable_after_advert_resends_the_same_sensitivity():
    d = make_mic()
    d.update_from_advertisement(sound_reactive_advert(0x08, 80))
    asyncio.run(d.set_sound_reactive(enable=True))
    # Before the fix this was 73 01 01 0F (80 decoded as 1%)
    assert simple_cmd(d.sent[-1])[:4].hex() == "7301500f"


def test_effect_speed_is_not_sent_as_sensitivity():
    d = make_mic()
    d._effect_speed = 80
    asyncio.run(d.set_effect("Sound Reactive"))
    assert simple_cmd(d.sent[-1])[:4].hex() == "7301320f"  # default 50
    assert d._effect_speed == 80


def test_sensitivity_is_not_inherited_as_effect_speed():
    d = make_mic()
    d._effect_speed = 80
    asyncio.run(d.set_sound_reactive(enable=True, sensitivity=20))
    assert d.mic_sensitivity == 20
    assert d._effect_speed == 80
    asyncio.run(d.set_sound_reactive(enable=False))
    assert d.effect_speed == 80


def test_speed_slider_sets_sensitivity_while_sound_reactive():
    d = make_mic()
    d._effect_speed = 80
    asyncio.run(d.set_sound_reactive(enable=True, sensitivity=20))
    asyncio.run(d.set_effect_speed(65))
    assert simple_cmd(d.sent[-1])[:4].hex() == "7301410f"
    assert d.mic_sensitivity == 65
    assert d._effect_speed == 80


def test_wire_format_unchanged():
    assert bytes(protocol.build_sound_reactive_simple(True, 33))[-5:].hex() == "7301210fa4"
