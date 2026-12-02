"""parse_service_data accepts the lengths the vendor app accepts.

The app's Dart scanner takes a service data value of exactly 14 bytes; its
Java scanner takes a raw AD of 16 or 29 bytes including the 2-byte UUID, which
is 14 or 27 bytes as Bleak delivers it. Identity is in the first 14 bytes in
both. A 27-byte value used to return None.
"""
from __future__ import annotations

import pytest

from lednetwf_ble import protocol

# IOTBTC68 (issue #114): product 0x00AA, firmware 0x21, LED version 0x0A.
ADV_14 = bytes.fromhex("80070865F0065C6800AA210A0107")
# The same identity as a raw AD: UUID low byte, 0x5A, then the body from the
# BLE version on (the layout parse_service_data has always taken for 16 bytes).
RAW_16 = bytes.fromhex("005A00070865F0065C6800AA210A0107")


def test_14_bytes_unchanged():
    result = protocol.parse_service_data(ADV_14)
    assert result["advertised_product_id"] == 0xAA
    assert result["ble_version"] == 7
    assert result["firmware_ver"] == 0x21
    assert result["led_version"] == 0x0A
    assert result["flags2"] == 0x07
    assert result["mac_address"] == "08:65:F0:06:5C:68"


def test_27_bytes_parse_like_14():
    long_value = ADV_14 + bytes(range(13))
    assert protocol.parse_service_data(long_value) == protocol.parse_service_data(ADV_14)


def test_raw_ad_16_bytes_unchanged():
    result = protocol.parse_service_data(RAW_16)
    assert result["product_id"] == 0xAA
    assert result["ble_version"] == 7
    assert result["led_version"] == 0x0A
    assert result["manufacturer"] == 0x5A00
    assert "advertised_product_id" not in result


def test_raw_ad_27_bytes_still_uses_the_raw_layout():
    result = protocol.parse_service_data(RAW_16 + bytes(11))
    assert result["product_id"] == 0xAA
    assert result["manufacturer"] == 0x5A00


@pytest.mark.parametrize("length", [0, 5, 13, 15])
def test_other_short_lengths_are_rejected(length):
    assert protocol.parse_service_data(bytes(length)) is None


def test_16_bytes_without_the_prefix_is_rejected():
    assert protocol.parse_service_data(ADV_14 + b"\x00\x00") is None
