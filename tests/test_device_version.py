"""deviceMinVer is compared with the LED version, as the vendor app does.

App evidence (Dazzle Bright, blutter asm): binding stores
BleSearchDevice.ledVersion as the device's "version" property
(ble_bind_help.dart), and getDps drops every function whose deviceMinVer is
above DeviceRespBean.version() (home/devices/business.dart).

The LED version is byte 11 of the advert identity block, byte 10 of an 0x81
reply and byte 5 of an EA 81 reply.
"""
from __future__ import annotations

from unittest.mock import MagicMock

from lednetwf_ble.device import LEDNetWFDevice

# Issue #99, product 0x08 (LEDnetWF02000816DE07): the log shows ble_version=5,
# fw=25.03, and this reply to the state query.
ISSUE_99_STATE = bytes.fromhex("810823612310FFF1FF000300F022")


def make_device(product_id: int, ble_version: int | None = 5) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=product_id)
    d._ble_version = ble_version
    return d


def test_ble_version_is_used_until_an_led_version_is_seen():
    assert make_device(0x08).device_version == 5
    assert make_device(0x08, ble_version=None).device_version == 0


def test_led_version_from_0x81_reply():
    d = make_device(0x08)
    d._parse_state_response(ISSUE_99_STATE)
    assert d.led_version == 3
    assert d.device_version == 3


def test_issue_99_device_still_gets_the_0x38_effect_command():
    """`38 25 10 1E` is what the #99 device was sent and answered."""
    d = make_device(0x08)
    d._parse_state_response(ISSUE_99_STATE)
    packet = d._build_effect_command_datadriven(37, 50, 30)
    assert bytes(packet[8:12]) == bytes.fromhex("38 25 10 1e")


def test_led_version_from_ea81_reply():
    # IOTBTC68 capture (issue #114): product 0x00AA, version 0x0A
    d = make_device(0x00)
    d._parse_device_state2_response(bytes.fromhex(
        "ea 81 01 00 aa 0a 23 25 6f 32 f0 70 e4 64 00 64 05 00 3c ff ff ff ff 01 00 00 00"
    ))
    assert d.device_version == 0x0A


def test_function_choice_follows_led_version_not_ble_version():
    """Product 0x06: scene_data_v2 from version 2, scene_data_v3 from 4."""
    old_fw = make_device(0x06, ble_version=5)
    old_fw._led_version = 2
    assert bytes(old_fw._build_effect_command_datadriven(37, 50, 30)[8:9]) == b"\x38"

    new_fw = make_device(0x06, ble_version=5)
    new_fw._led_version = 4
    assert bytes(new_fw._build_effect_command_datadriven(37, 50, 30)[8:10]) == b"\xe0\x02"
