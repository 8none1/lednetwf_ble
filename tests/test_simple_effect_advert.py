"""SIMPLE effect state in an advert: byte 17 is the speed, brightness is absent.

State blocks are from the issue #99 capture (product 0x08, LEDnetWF02000816DE07):

    23 38 23 10 FF 00 00 00 03 00 F0   effect 56, speed byte 16, brightness 100%
    23 38 23 10 FF 00 00 00 03 00 F0   the same advert after brightness went to 15%
    23 25 23 01 00 FF 00 00 03 00 F0   effect 37, speed byte 1

Byte 16 (0x23) echoes the power state. Byte 17 is the effect speed, inverted
1-31. The block did not change when the brightness did, so brightness is not
reported. The 14 identity bytes in front are rebuilt from the values in the
issue log (BLE version 5, product 0x08, firmware 25.03).
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.device import LEDNetWFDevice

IDENTITY = "5b 05 08 65 f0 16 de 07 00 08 25 03 01 02"
EFFECT_56 = bytes.fromhex(IDENTITY + "23 38 23 10 ff 00 00 00 03 00 f0 00 00")
EFFECT_37 = bytes.fromhex(IDENTITY + "23 25 23 01 00 ff 00 00 03 00 f0 00 00")
NAME = "LEDnetWF02000816DE07"


@pytest.mark.parametrize("simple_effects", [True, False])
def test_effect_56_speed_is_byte_17_and_brightness_is_absent(simple_effects):
    result = protocol.parse_manufacturer_data(
        {0x5A00: EFFECT_56}, NAME, simple_effects=simple_effects
    )
    assert result["color_mode"] == "effect"
    assert result["effect_id"] == 56
    assert result["effect_speed"] == 0x10
    assert result["brightness_percent"] is None


def test_effect_37_with_the_simple_flag():
    result = protocol.parse_manufacturer_data({0x5A00: EFFECT_37}, NAME, simple_effects=True)
    assert (result["effect_id"], result["effect_speed"]) == (37, 1)
    assert result["brightness_percent"] is None


def test_device_keeps_its_brightness_and_reads_the_speed():
    device = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", NAME, product_id=0x08)
    device._brightness = 38  # 15%, set by the user while the effect runs
    device.update_from_advertisement({0x5A00: EFFECT_56}, {})
    assert device._brightness == 38
    assert device.effect_speed == 50  # inverted 1-31: byte 16 is the midpoint
    assert device.led_version == 3
