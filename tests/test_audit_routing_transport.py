"""Audit fixes, routing and transport group (COMMAND_AUDIT.md).

- adverts_routing-03: an IOTBT device with Format B manufacturer data and no
  service data keeps its product ID (ZENGGE ZGHBDevice.newDevice reads it from
  the manufacturer entry when there is no service data).
- inline_probe_restore_family: capability probing restores an RGB state with
  the 0x31 family it tested with, not 3B A1.
- transport-no-fragment: a write longer than MTU - 3 is logged at debug and
  still sent whole.

adverts_routing-01 (M23) is covered in test_v7_advert_ordering.py.
"""
from __future__ import annotations

import asyncio
import logging
import warnings
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble import device as device_mod
from lednetwf_ble.device import LEDNetWFDevice, _client_mtu
from lednetwf_ble.protocol import EffectType, parse_manufacturer_data

# --- adverts_routing-03 ------------------------------------------------------------

# IOTBTC68 service data (issue #114): sta 80, BLE v7, MAC, product 0x00AA (170),
# fw 0x21, led 0x0A, check key 01, flags2 07. Format B manufacturer data starts
# with the same 14 bytes, then the 11-byte state block (power first) and 2 bytes
# rfu. The frame below is derived from that capture (no IOTBT Format B advert
# has been captured): power on, rest of the state zero.
IOTBTC68_IDENTITY = bytes.fromhex("80070865F0065C6800AA210A0107")


def format_b(product_id: int = 0x00AA, power: int = 0x23) -> bytes:
    out = bytearray(IOTBTC68_IDENTITY + bytes(13))
    out[8] = (product_id >> 8) & 0xFF
    out[9] = product_id & 0xFF
    out[14] = power
    assert len(out) == 27
    return bytes(out)


# IOTBT6BA state-only manufacturer data (issue #83 btsnoop capture): byte 1 is
# the power marker, so there is no identity in it.
IOTBT6BA_STATE = bytes.fromhex(
    "80242509 64F01CE4 64000001 0039FFFF FFFF0100 00010000 000000".replace(" ", "")
)


def test_iotbt_format_b_without_service_data_keeps_product_id():
    for power_byte, power in ((0x23, True), (0x24, False)):
        result = parse_manufacturer_data({0x5A00: format_b(power=power_byte)}, "IOTBTC68")
        assert result["format"] == "iotbt_name"
        # Capabilities still resolve as product 0 for IOTBT names
        assert result["product_id"] == 0x00
        assert result["advertised_product_id"] == 170
        assert result["power_state"] is power


def test_iotbt_format_b_with_service_data_leaves_id_to_service_data():
    result = parse_manufacturer_data(
        {0x5A00: format_b()}, "IOTBTC68", has_service_data=True
    )
    assert result["advertised_product_id"] is None


def test_iotbt_state_only_frame_is_unchanged():
    result = parse_manufacturer_data({0x5A00: IOTBT6BA_STATE}, "IOTBT6BA")
    assert result["advertised_product_id"] is None
    assert result["power_state"] is False  # byte 1 = 0x24, as before
    assert result["product_id"] == 0x00


def test_telink_iotbt_advert_is_unchanged():
    # Telink 0x1102 entries are not Format B
    result = parse_manufacturer_data({0x1102: bytes.fromhex("00236601")}, "IOTBT812")
    assert result["advertised_product_id"] is None
    assert result["power_state"] is True


def test_non_iotbt_name_does_not_get_the_new_field():
    # Same frame from a LEDnetWF name goes through Format B as before
    result = parse_manufacturer_data({0x5A00: format_b()}, "LEDnetWF02")
    assert "advertised_product_id" not in result
    assert result["product_id"] == 170


def iotbt_device() -> LEDNetWFDevice:
    return LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBTC68", product_id=0x00)


@pytest.mark.parametrize(
    "product_id, e0, segment, effect_type",
    [
        (197, True, False, EffectType.IOTBT_E0),        # voiceControlPage
        (170, False, True, EffectType.IOTBT_SEGMENT),   # symphonyTabBarsPage
    ],
)
def test_device_routes_on_format_b_product_id(product_id, e0, segment, effect_type):
    d = iotbt_device()
    d.update_from_advertisement({0x5A00: format_b(product_id)})
    assert d.advertised_product_id == product_id
    assert d.is_iotbt_e0 is e0
    assert d.is_iotbt_segment is segment
    assert d.effect_type == effect_type
    assert d.is_on is True


def test_device_without_format_b_has_no_advertised_id():
    d = iotbt_device()
    d.update_from_advertisement({0x5A00: IOTBT6BA_STATE})
    assert d.advertised_product_id is None


# --- inline_probe_restore_family ---------------------------------------------------

def _run_probe(initial: dict, monkeypatch) -> list[bytearray]:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=None)
    sent: list[bytearray] = []

    async def fake_send(packet, *args, **kwargs):
        sent.append(bytearray(packet))
        return True

    # Replies: baseline, then after each of the three 0x31 test frames
    replies = [initial, {"r": 0x32}, {"ww": 0x32}, {"cw": 0}]
    d._query_state_and_wait = AsyncMock(side_effect=replies)
    d._send_command = fake_send
    monkeypatch.setattr(device_mod.asyncio, "sleep", AsyncMock())
    asyncio.run(d.probe_capabilities())
    return sent


def test_probe_restores_rgb_with_0x31(monkeypatch):
    sent = _run_probe({"r": 0xFF, "g": 0x80, "b": 0x10, "ww": 0, "cw": 0}, monkeypatch)
    # Three tests plus the restore, all in the 0x31 family
    assert len(sent) == 4
    restore = sent[-1][8:]  # strip the 8-byte transport header
    body = bytes([0x31, 0xFF, 0x80, 0x10, 0x00, 0x00, 0xF0, 0x0F])
    assert restore == body + bytes([sum(body) & 0xFF])


def test_probe_white_restore_is_unchanged(monkeypatch):
    sent = _run_probe({"r": 0, "g": 0, "b": 0, "ww": 0x40, "cw": 0}, monkeypatch)
    body = bytes([0x31, 0x00, 0x00, 0x00, 0x40, 0x00, 0x0F, 0x0F])
    assert sent[-1][8:] == body + bytes([sum(body) & 0xFF])


# --- transport: write longer than MTU - 3 --------------------------------------------

class _Client:
    def __init__(self, mtu):
        self._mtu = mtu
        self.write_gatt_char = AsyncMock()

    @property
    def mtu_size(self):
        if isinstance(self._mtu, Exception):
            raise self._mtu
        if self._mtu == "warn":
            # What bleak's BlueZ backend does before it has acquired the MTU
            warnings.warn("Using default MTU value.")
            return 23
        return self._mtu


def test_client_mtu_reads_value_and_never_raises():
    assert _client_mtu(_Client(185)) == 185
    assert _client_mtu(_Client(None)) is None
    assert _client_mtu(_Client(RuntimeError("no link"))) is None
    assert _client_mtu(MagicMock()) is None  # not an int
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert _client_mtu(_Client("warn")) == 23


def _send(packet: bytes, client, caplog) -> list[str]:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=0x1D)
    d._ensure_connected = AsyncMock(return_value=client)
    d._log_identity_once = lambda: None
    with caplog.at_level(logging.DEBUG, logger=device_mod.__name__):
        assert asyncio.run(d._send_command(bytearray(packet))) is True
    client.write_gatt_char.assert_awaited_once()
    # Sent whole: same length as given
    assert len(client.write_gatt_char.await_args.args[1]) == len(packet)
    return [r.getMessage() for r in caplog.records if "longer than MTU" in r.getMessage()]


def test_long_write_is_logged_and_sent_whole(caplog):
    # 95 bytes, the length of an E1 03 frame with 20 segments
    msgs = _send(bytes(95), _Client(23), caplog)
    assert len(msgs) == 1
    assert "95 bytes" in msgs[0] and "MTU 23 - 3 = 20" in msgs[0]


def test_short_write_is_not_logged(caplog):
    assert _send(bytes(20), _Client(23), caplog) == []
    assert _send(bytes(95), _Client(185), caplog) == []
