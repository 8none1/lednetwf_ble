"""Service-data-only advert packets must not re-apply stored manufacturer data.

BLE v7 devices send identity (service data) and state (manufacturer data) in
separate packets: flags (3) + 14-byte service data (18) + the 27 to 29-byte
state manufacturer data (29 to 31) do not fit in one 31-byte packet. Home
Assistant delivers the identity packet together with the scanner's stored
manufacturer data, which can be hours old (the same path that name-only
packets took, see test_raw_advert_state.py).
"""
from __future__ import annotations

from unittest.mock import MagicMock

from lednetwf_ble import protocol
from lednetwf_ble.device import LEDNetWFDevice

NAME_ONLY = b"\x02\x01\x06\x15\tLEDnetWF0200A362D9AB"
# Product 0xA3, BLE v5: identity and state in one manufacturer data field
FULL_0XA3 = (
    b"\x02\x01\x06\x15\tLEDnetWF0200A362D9AB"
    b"\x1e\xff\x00ZV\x05\x08e\xf0b\xd9\xab\x00\xa3-\x03\x01\x02$b\x012\xff"
    b"\x00\x00\x00\x03\x00Z\x00\x00"
)

SD_UUID = "00005a02-0000-1000-8000-00805f9b34fb"
# Issue #119 identity: product 0x41, BLE v7, LED version 4
SD_VALUE = bytes.fromhex("5207" + "08e9a0a6b1bb" + "0041" + "04" + "04" + "01" + "00")
# Issue #119 state-only manufacturer data: 0x24 = off, 0x23 = on
MFR_OFF = bytes.fromhex("52246101500F000000646400000000000000000000000000000000")
MFR_ON = bytes.fromhex("52236101500F000000646400000000000000000000000000000000")


def _mfr_ad(value: bytes) -> bytes:
    return bytes([len(value) + 3, 0xFF, 0x02, 0x5A]) + value


RAW_SD_ONLY = b"\x02\x01\x06" + bytes([len(SD_VALUE) + 3, 0x16, 0x02, 0x5A]) + SD_VALUE
RAW_MFR_ON = _mfr_ad(MFR_ON)
RAW_MFR_OFF = _mfr_ad(MFR_OFF)


def test_identity_and_state_cannot_share_one_packet():
    assert len(RAW_SD_ONLY) + len(RAW_MFR_ON) > 31


def test_ad_fields():
    assert protocol.raw_advert_ad_fields(None) is None
    assert protocol.raw_advert_ad_fields(b"") == (False, False)
    assert protocol.raw_advert_ad_fields(NAME_ONLY) == (False, False)
    assert protocol.raw_advert_ad_fields(FULL_0XA3) == (True, False)
    assert protocol.raw_advert_ad_fields(RAW_SD_ONLY) == (False, True)
    assert protocol.raw_advert_ad_fields(RAW_MFR_ON) == (True, False)
    assert protocol.raw_advert_ad_fields(RAW_SD_ONLY + RAW_MFR_ON) == (True, True)


def test_no_raw_passes_everything_through_unchanged():
    manu, sd = {0x5A02: MFR_OFF}, {SD_UUID: SD_VALUE}
    out = protocol.fresh_advert_data(None, manu, sd)
    assert out[0] is manu and out[1] is sd
    out = protocol.fresh_advert_data(None, manu, None)
    assert out[0] is manu and out[1] is None
    out = protocol.fresh_advert_data(None, {}, sd)
    assert out == ({}, sd)


def test_name_only_packet_applies_nothing():
    assert protocol.fresh_advert_data(NAME_ONLY, {0x5A02: MFR_OFF}, {SD_UUID: SD_VALUE}) is None


def test_service_data_only_packet_drops_stored_manufacturer_data():
    sd = {SD_UUID: SD_VALUE}
    assert protocol.fresh_advert_data(RAW_SD_ONLY, {0x5A02: MFR_OFF}, sd) == ({}, sd)


def test_manufacturer_packet_is_fresh_and_keeps_the_identity():
    """The stored service data stays: it selects the v7 state-only layout."""
    manu, sd = {0x5A02: MFR_ON}, {SD_UUID: SD_VALUE}
    assert protocol.fresh_advert_data(RAW_MFR_ON, manu, sd) == (manu, sd)
    assert protocol.fresh_advert_data(RAW_SD_ONLY + RAW_MFR_ON, manu, sd) == (manu, sd)


def test_0xa3_full_packet_is_unchanged():
    manu = {0x5A00: FULL_0XA3[-29:]}
    out = protocol.fresh_advert_data(FULL_0XA3, manu, {})
    assert out[0] is manu and out[1] == {}


def _v7_device() -> LEDNetWFDevice:
    return LEDNetWFDevice(MagicMock(), "08:E9:A0:A6:B1:BB", "IOTWF1BB", product_id=0x41)


def _deliver(d: LEDNetWFDevice, raw, manu, sd) -> None:
    """What the Bluetooth callback in __init__.py does with one packet."""
    fresh = protocol.fresh_advert_data(raw, manu, sd)
    if fresh is not None:
        d.update_from_advertisement(*fresh)


def test_identity_packet_does_not_reapply_a_stale_state():
    d = _v7_device()
    sd = {SD_UUID: SD_VALUE}
    # A fresh state packet: the light is on
    _deliver(d, RAW_MFR_ON, {0x5A02: MFR_ON}, sd)
    assert d.is_on is True
    # Another scanner hears the identity packet; its stored state says "off"
    _deliver(d, RAW_SD_ONLY, {0x5A02: MFR_OFF}, sd)
    assert d.is_on is True
    # Identity is still taken from the packet
    assert d._ble_version == 7 and d._led_version == 4
    # A real state packet saying "off" applies
    _deliver(d, RAW_MFR_OFF, {0x5A02: MFR_OFF}, sd)
    assert d.is_on is False


def test_state_packet_still_parses_as_v7_state_with_the_stored_identity():
    """Dropping the service data here would parse the state as an identity frame."""
    manu, sd = protocol.fresh_advert_data(RAW_MFR_ON, {0x5A02: MFR_ON}, {SD_UUID: SD_VALUE})
    result = protocol.parse_manufacturer_data(manu, "IOTWF1BB", has_service_data=bool(sd))
    assert result["format"] == "v7_state"
    assert result["power_state"] is True


def test_without_raw_the_merged_view_applies_as_before():
    d = _v7_device()
    _deliver(d, None, {0x5A02: MFR_ON}, {SD_UUID: SD_VALUE})
    assert d.is_on is True
    _deliver(d, None, {0x5A02: MFR_OFF}, {SD_UUID: SD_VALUE})
    assert d.is_on is False


def test_identity_only_update_leaves_state_alone_on_iotbt():
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBT812", product_id=0)
    d._is_on = True
    sd = {SD_UUID: bytes.fromhex("5b070865f067c54900865008012c")}
    assert d.update_from_advertisement({}, sd) is False
    assert d.is_on is True
    assert d._advertised_product_id == 0x86
