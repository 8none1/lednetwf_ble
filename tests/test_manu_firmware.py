"""Firmware number from manufacturer-data-only adverts (0x1D and 0xA3 strips).

App: Surplife ZGHBDevice.setDeviceInfo reads the firmware low byte at value[10]
and, from BLE v6, the high bits at value[12] >> 2; feature flags value[13] & 0x1F.
Advert below is a live 0x1D FillLight, 7 Dec 2026.
"""
from __future__ import annotations

from unittest.mock import MagicMock

from lednetwf_ble import protocol
from lednetwf_ble.device import LEDNetWFDevice

FILLLIGHT = bytes.fromhex("530508 65F00CCEBF 001D 0F 02 01 01 2461F0001A00000002003C0000".replace(" ", ""))
COMPANY = 0x5A02


def test_parse_reads_firmware_number_and_flags():
    r = protocol.parse_manufacturer_data({COMPANY: FILLLIGHT})
    assert r["firmware_ver"] == 0x0F
    assert r["firmware_flag"] == 0x01


def test_ble_v6_adds_high_bits():
    data = bytearray(FILLLIGHT)
    data[1] = 6          # BLE version
    data[12] = 0x05      # check key 1, firmware high 1
    r = protocol.parse_manufacturer_data({COMPANY: bytes(data)})
    assert r["firmware_ver"] == 0x10F


def test_device_takes_firmware_from_manufacturer_data():
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:0C:CE:BF", "x", product_id=0x1D)
    d.update_from_advertisement({COMPANY: FILLLIGHT}, {})
    assert d.firmware_ver == 15
    assert d.firmware_flag == 0x01
    assert d.app_firmware_version == "1D.0015.05,V2"


def test_service_data_v6_adds_high_bits():
    sd = bytes.fromhex("5606" "E498BB000001" "0086" "1D" "05" "05" "08")
    r = protocol.parse_service_data(sd)
    assert r["firmware_ver"] == 0x11D


def test_service_data_v5_low_byte_only():
    sd = bytes.fromhex("5605" "E498BB000001" "0086" "1D" "05" "05" "08")
    assert protocol.parse_service_data(sd)["firmware_ver"] == 0x1D
