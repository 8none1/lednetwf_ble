"""Advert state rules and the V2 advert decode (issue #166).

Rules (maintainer decisions, after both vendor apps' advert handling):
- no advert state while HA has a live connection (the apps ignore adverts for a
  connected MAC, Dazzle Bright ZGHBDeviceHandler.java:165-185);
- none for ADVERT_STATE_IGNORE_AFTER_DISCONNECT_SECONDS after a disconnect and
  ADVERT_STATE_IGNORE_AFTER_COMMAND_SECONDS after our last command;
- an advert equal to the last one applied is skipped (the apps' last-value
  check, BleDeviceManagerServer.java:226, 1359-1364);
- identity (product ID, versions, flags2) always updates.

Decode: company IDs 0x5A00-0x5CFF and v7 state of 26 bytes or more
(ZGHBDevice.java:110-170, 380-385); BLE v6+ state goes through the EA 81
parser as EA 81 00 pid ledVer + state (business.dart:8539, 8757-8840).
"""
from __future__ import annotations

import asyncio
import logging
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import device as device_mod
from lednetwf_ble import protocol
from lednetwf_ble.device import (
    ADVERT_LOG_REPEAT_SECONDS,
    ADVERT_STATE_IGNORE_AFTER_COMMAND_SECONDS,
    ADVERT_STATE_IGNORE_AFTER_DISCONNECT_SECONDS,
    LEDNetWFDevice,
)

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
# Segment lamp (product 170) service data, issue #114 capture
ADV_IOTBTC68 = bytes.fromhex("80070865F0065C6800AA210A0107")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(device_mod.time, "monotonic", c)
    return c


def e0_service_data(product_id: int = 197) -> dict[str, bytes]:
    adv = bytes.fromhex("5B07E498BB000001") + product_id.to_bytes(2, "big") + bytes.fromhex("26070105")
    return {SERVICE_UUID_5A00: adv}


def make_e0(product_id: int = 197) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "E4:98:BB:00:00:01", "IOTBT0001", product_id=0x00)
    d.update_from_advertisement({}, e0_service_data(product_id))
    assert d.is_iotbt_e0 and d.has_e0_readback
    return d


def v2_state(power: int = 0x23, mode: int = 0x24, fx: int = 0x14, speed: int = 0x50,
             hue: int = 0, sat: int = 100, val: int = 100, tail: bytes = b"") -> bytes:
    """25 state bytes: advert data[1 + c] = EA 81 byte c + 6."""
    hs = ((hue & 0x1FF) << 7) | (sat & 0x7F)
    body = bytes([power, mode, fx, speed, 0xF0, hs >> 8, hs & 0xFF, val, 0x00, 0x00]) + tail
    return body + bytes(25 - len(body))


def v7_manu(state: bytes, company_id: int = 0x5A5B, icon: bool = True) -> dict[int, bytes]:
    """State-only v7 manufacturer data: [sta] + 25 state bytes [+ icon flag]."""
    return {company_id: bytes([0x5B]) + state + (b"\x00" if icon else b"")}


def advert(d: LEDNetWFDevice, manu: dict[int, bytes], product_id: int = 197, **kw) -> bool:
    return d.update_from_advertisement(manu, e0_service_data(product_id), **kw)


def format_b(product_id: int, company_id: int = 0x5A00, mode: int = 0x61,
             sub: int = 0xF0, rgb=(255, 0, 0), sens: int = 0) -> dict[int, bytes]:
    data = bytearray(27)
    data[0] = 0x5A
    data[1] = 0x05
    data[2:8] = bytes.fromhex("AABBCCDDEEFF")
    data[8:10] = product_id.to_bytes(2, "big")
    data[14] = 0x23
    data[15] = mode
    data[16] = sub
    data[17] = sens
    data[18:21] = bytes(rgb)
    return {company_id: bytes(data)}


# ----- Item 1: connected -----

def test_connected_skips_state_but_keeps_identity(clock):
    d = LEDNetWFDevice(MagicMock(), "E4:98:BB:00:00:01", "IOTBT0001", product_id=0x00)
    d._client = MagicMock(is_connected=True)
    assert d.has_live_connection
    assert advert(d, v7_manu(v2_state(hue=240, val=50))) is False
    # Identity from the service data still applied
    assert d.advertised_product_id == 197
    assert d.ble_version == 7
    # State not applied
    assert d.is_on is None
    assert d.rgb_color is None


def test_connecting_counts_as_connected(clock):
    d = make_e0()

    async def run():
        async with d._connect_lock:
            return advert(d, v7_manu(v2_state(hue=240)))

    assert asyncio.run(run()) is False
    assert d.rgb_color is None


# ----- Item 2: after a disconnect, after a command -----

def test_ignored_for_60_s_after_disconnect(clock):
    d = make_e0()
    d._client = MagicMock(is_connected=True)
    d._on_disconnected(d._client)
    clock.now += ADVERT_STATE_IGNORE_AFTER_DISCONNECT_SECONDS - 1
    assert advert(d, v7_manu(v2_state(hue=240))) is False
    assert d.rgb_color is None
    clock.now += 2
    assert advert(d, v7_manu(v2_state(hue=240))) is True
    assert d.rgb_color == (0, 0, 255)


def test_disconnect_method_records_time(clock):
    d = make_e0()
    client = MagicMock(is_connected=True)

    async def noop(*a, **k):
        return None

    client.stop_notify = noop
    client.disconnect = noop
    d._client = client
    asyncio.run(d._disconnect())
    assert d._last_disconnect_time == clock.now
    assert advert(d, v7_manu(v2_state(hue=240))) is False


def test_ignored_for_5_s_after_command(clock):
    d = make_e0()
    d._last_command_time = clock.now
    clock.now += ADVERT_STATE_IGNORE_AFTER_COMMAND_SECONDS - 1
    assert advert(d, v7_manu(v2_state(hue=240))) is False
    clock.now += 2
    assert advert(d, v7_manu(v2_state(hue=240))) is True


# ----- Item 3: same as the last advert applied -----

def test_same_advert_skipped_and_change_applies(clock):
    d = make_e0()
    assert advert(d, v7_manu(v2_state(hue=240))) is True
    assert d.rgb_color == (0, 0, 255)
    # HA changes the colour (optimistic state); an unchanged advert must not undo it
    d._rgb = (255, 0, 0)
    assert advert(d, v7_manu(v2_state(hue=240))) is False
    assert d.rgb_color == (255, 0, 0)
    # A real change applies
    assert advert(d, v7_manu(v2_state(hue=120))) is True
    assert d.rgb_color == (0, 255, 0)
    # Returning to an earlier state applies too (last value only, no seen set)
    assert advert(d, v7_manu(v2_state(hue=240))) is True
    assert d.rgb_color == (0, 0, 255)


# ----- Item 4: company IDs -----

@pytest.mark.parametrize("company_id", [0x5A00, 0x5B12, 0x5CFF])
def test_company_ids_5a_to_5c_accepted(company_id):
    result = protocol.parse_manufacturer_data(format_b(0x33, company_id), "LEDnetWF0001")
    assert result is not None
    assert result["product_id"] == 0x33
    assert protocol.is_iotbt_segment_from_manu_data({company_id: b"\x00"})


@pytest.mark.parametrize("company_id", [0x59FF, 0x5D00])
def test_company_ids_outside_range_rejected(company_id):
    assert protocol.parse_manufacturer_data(format_b(0x33, company_id), "LEDnetWF0001") is None


def test_iotbt_name_format_b_takes_5c_company_id():
    result = protocol.parse_manufacturer_data(format_b(197, 0x5C00), "IOTBT0001")
    assert result["advertised_product_id"] == 197


# ----- Item 5: 26-byte v7 state -----

MFR_0x41 = bytes.fromhex("52246101500F000000646400000000000000000000000000000000")


@pytest.mark.parametrize("length", [26, 27, 28])
def test_v7_state_of_26_bytes_or_more_accepted(length):
    data = (MFR_0x41 + bytes(4))[:length]
    result = protocol.parse_manufacturer_data({0x5A02: data}, "IOTWF1BB", has_service_data=True)
    assert result["format"] == "v7_state"
    assert result["brightness_percent"] == 100
    assert protocol.advert_v2_state({0x5A02: data}, True, 7) == data[1:26]


def test_v7_state_of_25_bytes_rejected():
    data = MFR_0x41[:25]
    assert protocol.parse_manufacturer_data({0x5A02: data}, "IOTWF1BB", has_service_data=True) is None
    assert protocol.advert_v2_state({0x5A02: data}, True, 7) is None


def test_v6_state_is_everything_after_byte_0():
    data = MFR_0x41[:20]
    assert protocol.advert_v2_state({0x5A02: data}, True, 6) == data[1:]
    # BLE v5 and no-service-data adverts keep their own decode
    assert protocol.advert_v2_state({0x5A02: data}, True, 5) is None
    assert protocol.advert_v2_state({0x5A02: MFR_0x41}, False, 7) is None


def test_advert_frame_layout():
    frame = protocol.build_advert_state_frame(v2_state(), 197, 0x07)
    assert frame[:6] == bytes([0xEA, 0x81, 0x00, 0x00, 0xC5, 0x07])
    assert frame[6] == 0x23 and frame[7] == 0x24 and frame[8] == 0x14


# ----- Item 6: E0 01 colour from adverts -----

def test_e0_advert_colour_applies_when_disconnected(clock):
    d = make_e0()
    d._effect = "Christmas 1"
    assert advert(d, v7_manu(v2_state(hue=240, sat=100, val=50))) is True
    assert d.is_on is True
    assert d.rgb_color == (0, 0, 255)
    assert d.brightness == 128
    assert d.effect is None
    # Not a query reply: nothing for probing, product ID and version unchanged
    assert d._last_state_response is None
    assert d.advertised_product_id == 197
    assert d.led_version == 0x07


def test_e0_advert_does_not_touch_pending_query(clock):
    d = make_e0()
    d._pending_state_response = asyncio.Event()
    advert(d, v7_manu(v2_state(hue=240)))
    assert not d._pending_state_response.is_set()


@pytest.mark.parametrize("pid", [197, 253, 100])
def test_e0_advert_scene_speed(clock, pid):
    d = make_e0(pid)
    _, scene_mode = device_mod.IOTBT_E0_READBACK_MODES[pid]
    assert advert(d, v7_manu(v2_state(mode=scene_mode, fx=0x02, speed=30)), product_id=pid) is True
    assert d.effect_speed == 30


def test_e0_advert_goes_through_music_guard(clock):
    d = make_e0()
    for name in d.effect_list:
        d._effect = name
        if d._iotbt_e0_music_running():
            break
    else:
        pytest.fail("no music effect on product 197")
    music = d._effect
    d._rgb = (255, 0, 0)
    assert advert(d, v7_manu(v2_state(hue=240))) is True
    assert d.effect == music
    assert d.rgb_color == (255, 0, 0)


def test_e0_advert_power_off(clock):
    d = make_e0()
    advert(d, v7_manu(v2_state(power=0x24)))
    assert d.is_on is False


# ----- Item 6: segment family -----

SEG_TAIL = bytes.fromhex("05003cffffffff01000000")  # EA 81 bytes 16-26


def make_segment() -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBTC68", product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_IOTBTC68})
    assert d.is_iotbt_segment
    return d


def test_segment_advert_fields_match_notification_path(clock):
    # Scene 0x06 at speed 34 (issue #114 capture bytes) with the LED config tail
    state = bytes.fromhex("232506 22 f0 23 64 64 00 64".replace(" ", "")) + SEG_TAIL
    state = state + bytes(25 - len(state))
    by_advert = make_segment()
    assert by_advert.update_from_advertisement(
        {0x5A5B: bytes([0x80]) + state + b"\x00"}, {SERVICE_UUID_5A00: ADV_IOTBTC68}
    ) is True
    by_notification = make_segment()
    by_notification._handle_state_frame(
        protocol.build_advert_state_frame(state, 0xAA, 0x0A)
    )
    for dev in (by_advert, by_notification):
        assert dev.effect_speed == 34
        assert dev.led_count == 60
        assert dev.segments == 1
        assert dev.is_on is True
    # Colour bytes lag on this family and are not applied, by either path
    assert by_advert.rgb_color == by_notification.rgb_color


# ----- Item 7: Sound Reactive only on mic products -----

def test_sound_reactive_advert_on_mic_product(clock):
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:01", "LEDnetWF0001", product_id=0x08)
    assert d.has_builtin_mic
    d.update_from_advertisement(format_b(0x08, mode=0x5D, sub=0x01, sens=40, rgb=(0, 0, 0)))
    assert d.effect == "Sound Reactive"


def test_sound_reactive_advert_ignored_without_mic(clock):
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:02", "LEDnetWF0002", product_id=0x33)
    assert not d.has_builtin_mic
    d.update_from_advertisement(format_b(0x33, mode=0x5D, sub=0x01, sens=40, rgb=(0, 0, 0)))
    assert d.effect != "Sound Reactive"
    assert d.mic_sensitivity is None


# ----- Item 8: firmware flag -----

def test_firmware_flag_is_low_5_bits_of_byte_12():
    sd = bytes.fromhex("5B07E498BB00000100C52607E505")
    assert protocol.parse_service_data(sd)["firmware_flag"] == 0x05


# ----- Item 9: debug line -----

def _lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "Advert via" in r.getMessage()]


def test_log_decisions(clock, caplog):
    caplog.set_level(logging.DEBUG, logger=device_mod.__name__)
    d = make_e0()
    caplog.clear()
    manu = v7_manu(v2_state(hue=240, val=50))

    advert(d, manu, source="proxy-1", rssi=-60, raw=b"\x01")
    advert(d, manu, source="proxy-1", rssi=-60, raw=b"\x01")
    d._client = MagicMock(is_connected=True)
    advert(d, v7_manu(v2_state(hue=120)), raw=b"\x02")
    d._on_disconnected(d._client)
    clock.now += 12
    advert(d, v7_manu(v2_state(hue=120)), raw=b"\x03")
    clock.now += ADVERT_STATE_IGNORE_AFTER_DISCONNECT_SECONDS
    d._last_command_time = clock.now - 3
    advert(d, v7_manu(v2_state(hue=120)), raw=b"\x04")
    d.update_from_advertisement({}, e0_service_data(), raw=b"\x05")

    lines = _lines(caplog)
    assert len(lines) == 6
    assert "via proxy-1 (rssi -60)" in lines[0]
    assert "ble_v=7" in lines[0]
    assert "power=0x23 mode=0x24 fx=0x14 speed=80 hue=240 sat=100 V=50 cct=0 cctV=0" in lines[0]
    assert "raw=01" in lines[0]
    assert lines[0].endswith("-> applied")
    assert lines[1].endswith("-> skipped (same as last)")
    assert lines[2].endswith("-> skipped (connected)")
    assert lines[3].endswith("-> skipped (12 s after disconnect)")
    assert lines[4].endswith("-> skipped (3 s after our last command)")
    assert lines[5].endswith("-> skipped (no state in packet)")


def test_log_rate_limited_for_identical_raw(clock, caplog):
    caplog.set_level(logging.DEBUG, logger=device_mod.__name__)
    d = make_e0()
    d._client = MagicMock(is_connected=True)
    caplog.clear()
    manu = v7_manu(v2_state(hue=240))
    for _ in range(5):
        advert(d, manu, raw=b"\xAA")
        clock.now += 1
    assert len(_lines(caplog)) == 1
    clock.now += ADVERT_LOG_REPEAT_SECONDS
    advert(d, manu, raw=b"\xAA")
    assert len(_lines(caplog)) == 2
    # Different raw bytes are logged at once
    advert(d, manu, raw=b"\xBB")
    assert len(_lines(caplog)) == 3
