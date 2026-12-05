"""Product ID from state replies, for use before the first advert.

App evidence (Dazzle Bright, blutter asm):
  - parserWifiBleV2DeviceInfoStateData: productId = head[3] << 8 | head[4]
  - _onBLEChannelDeviceUpdate writes the advertised product ID into bytes 3-4
    when it rebuilds an EA 81 frame from an advert
  - parserWifiBleV1LightStandardState takes the product ID from byte 1 of a
    real 0x81 reply
Old Java agrees: DeviceState2 reads (b[3] << 8 | b[4]) & 0xFFFF as the device
type and stops if it is 0.
"""
from __future__ import annotations

from unittest.mock import MagicMock

from lednetwf_ble.device import LEDNetWFDevice

# IOTBTC68 capture (issue #114): product 0x00AA (170), version 0x0A
SEGMENT_STATE = bytes.fromhex(
    "ea 81 01 00 aa 0a 23 25 6f 32 f0 70 e4 64 00 64 05 00 3c ff ff ff ff 01 00 00 00"
)
# Same frame shape with the product bytes swapped for other families
E0_STATE = bytes.fromhex(
    "ea 81 01 00 c5 08 23 24 01 32 00 00 64 64 00 00 00 00 00 00 00 00 00 00 00 00 00"
)
SERVICE_UUID = "00005a02-0000-1000-8000-00805f9b34fb"


def make_iotbt(name: str = "IOTBTC68") -> LEDNetWFDevice:
    return LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", name, product_id=0x00)


def test_ea81_fills_product_id_and_routes_segment_family():
    d = make_iotbt()
    assert d.advertised_product_id is None
    assert not d.is_iotbt_segment
    d._parse_device_state2_response(SEGMENT_STATE)
    assert d.advertised_product_id == 170
    assert d.is_iotbt_segment
    # The same frame is then read with the segment layout
    assert d.led_count == 60
    assert d.segments == 1  # byte 23; byte 16 (0x05) is the IC type id


def test_ea81_fills_product_id_and_routes_e0_family():
    d = make_iotbt("IOTBT6E0")
    d._parse_device_state2_response(E0_STATE)
    assert d.advertised_product_id == 197
    assert d.is_iotbt_e0
    assert not d.is_iotbt_segment


def test_ea81_does_not_override_an_advert_value():
    d = make_iotbt()
    d._advertised_product_id = 62  # as set from service data
    d._parse_device_state2_response(SEGMENT_STATE)
    assert d.advertised_product_id == 62
    assert not d.is_iotbt_segment


def test_ea81_product_zero_is_ignored():
    d = make_iotbt()
    frame = bytearray(SEGMENT_STATE)
    frame[3:5] = b"\x00\x00"
    d._parse_device_state2_response(bytes(frame))
    assert d.advertised_product_id is None


def test_ea81_product_id_is_not_masked():
    # Product IDs above 0x7FFF exist in the vendor database (61441 = 0xF001)
    d = make_iotbt()
    frame = bytearray(SEGMENT_STATE)
    frame[3:5] = b"\xf0\x01"
    d._parse_device_state2_response(bytes(frame))
    assert d.advertised_product_id == 0xF001


def test_manual_override_still_wins():
    d = make_iotbt()
    d.set_iotbt_protocol_override("telink")
    d._parse_device_state2_response(SEGMENT_STATE)
    assert d.advertised_product_id == 170
    assert not d.is_iotbt_segment


def test_later_advert_replaces_the_state_value():
    d = make_iotbt()
    d._parse_device_state2_response(E0_STATE)
    assert d.advertised_product_id == 197
    # 14-byte service data advertising product 0x003E (62)
    service = bytes.fromhex("5207A817106631BB003EE0040100")
    d.update_from_advertisement({}, {SERVICE_UUID: service})
    assert d.advertised_product_id == 62


def test_0x81_reply_fills_product_id_from_byte_1():
    # Real 0xA3 frame: byte 1 is the product ID
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:62:D9:AB", "LEDnetWF0200A362D9AB", product_id=0xA3)
    assert d.advertised_product_id is None
    d._parse_state_response(bytes.fromhex("81A323610B32572B000003005AC4"))
    assert d.advertised_product_id == 0xA3


def test_0x81_reply_does_not_override():
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:62:D9:AB", "LEDnetWF0200A362D9AB", product_id=0xA3)
    d._advertised_product_id = 0xA6
    d._parse_state_response(bytes.fromhex("81A323610B32572B000003005AC4"))
    assert d.advertised_product_id == 0xA6


def test_ea81_header_fields_are_labelled_correctly():
    # Bytes 3-4 product ID, byte 5 version, byte 7 mode. Byte 5 used to be
    # stored as "mode" and bytes 3-4 as a 0x7FFF-masked "mesh address".
    d = make_iotbt()
    d._parse_device_state2_response(SEGMENT_STATE)
    state = d._last_state_response
    assert state["product_id"] == 0x00AA
    assert state["version"] == 0x0A
    assert state["mode"] == 0x25
    assert state["mode_type"] == 0x25

    frame = bytearray(SEGMENT_STATE)
    frame[3:5] = b"\xf0\x01"
    d._parse_device_state2_response(bytes(frame))
    assert d._last_state_response["product_id"] == 0xF001
