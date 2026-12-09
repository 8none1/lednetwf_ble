"""Segmented ("lower transport layer") writes, as the vendor apps build them.

Reference: LowerTransportLayerEncoder.generator / generatorV1 in both apps'
Java layers (com/zengge/hagallbjarkan/protocol/zgble/). _java_generator below
is a literal port of the Java loop, including its calculateSegNum, so the
Python implementation is checked against the app's own arithmetic.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.device import LEDNetWFDevice


def _java_generator(payload: bytes, seq: int, cmd_id: int, i10: int) -> list[bytes]:
    """Literal port of LowerTransportLayerEncoder.generator (v0, no protect/ack)."""
    i12 = i10 - 8
    if len(payload) <= i12:
        n = len(payload)
        return [bytes([0x00, seq, 0x80, 0x00, n >> 8, n & 0xFF, (n + 1) & 0xFF, cmd_id]) + payload]
    length = (len(payload) - i10) + 8
    i11 = i10 - 5
    if length <= i11:
        seg_num = 2
    else:
        seg_num = length // i11 + 1 if length % i11 == 0 else length // i11 + 2
    out = []
    i14 = 0
    for i13 in range(seg_num):
        if i13 == 0:
            n = len(payload)
            out.append(bytes([0x40, seq, 0, 0, n >> 8, n & 0xFF, (i10 - 7) & 0xFF, cmd_id])
                       + payload[:i12])
            i14 = i12
        else:
            s10 = (0x8000 | i13) if i13 == seg_num - 1 else i13
            i_min = min(len(payload) - i14, i10 - 5)
            out.append(bytes([0x40, seq, s10 >> 8, s10 & 0xFF, i_min & 0xFF])
                       + payload[i14:i14 + i_min])
            i14 += i_min
    return out


def _reassemble(packets: list[bytes], version: int = 0) -> tuple[int, int, bytes]:
    """Rebuild (seq, cmdId, payload) the way the device decoder would."""
    head = 8 if version == 0 else 9
    sub = 5 if version == 0 else 6
    first = packets[0]
    seq, cmd_id = first[1], first[head - 1]
    total = (first[4] << 8) | first[5]
    data = bytearray(first[head:])
    for expected, pkt in enumerate(packets[1:], start=1):
        assert pkt[0] == 0x40 | version and pkt[1] == seq
        idx = ((pkt[2] << 8) | pkt[3]) & 0x7FFF
        assert idx == expected
        n = pkt[4] if version == 0 else (pkt[4] << 8) | pkt[5]
        assert len(pkt) == sub + n
        data += pkt[sub:]
    assert len(data) == total
    return seq, cmd_id, bytes(data)


PAYLOAD_800 = bytes(i & 0xFF for i in range(800))


@pytest.mark.parametrize("length", [0, 1, 9, 95, 174])
def test_fits_one_packet_equals_wrap_command(length):
    payload = bytes(range(length))
    packets = protocol.segment_command(payload, 0x0B, seq=7, max_segment=182)
    assert packets == [protocol.wrap_command(payload, 0x0B, seq=7)]


def test_boundary_one_byte_over_splits():
    # 182 - 8 = 174 fits; 175 does not
    packets = protocol.segment_command(bytes(175), 0x0B, seq=1, max_segment=182)
    assert [len(p) for p in packets] == [182, 6]
    assert bytes(packets[1][:5]) == bytes([0x40, 0x01, 0x80, 0x01, 0x01])


def test_three_segment_headers_byte_exact():
    payload = bytes(range(40))
    packets = protocol.segment_command(payload, 0x0A, seq=0x33, max_segment=20)
    # first: 12 bytes of payload, byte 6 = 20 - 7 = 13
    assert bytes(packets[0][:8]) == bytes([0x40, 0x33, 0x00, 0x00, 0x00, 0x28, 0x0D, 0x0A])
    assert bytes(packets[0][8:]) == payload[:12]
    # then 15 bytes per packet (20 - 5), the last flagged with 0x8000
    assert bytes(packets[1][:5]) == bytes([0x40, 0x33, 0x00, 0x01, 0x0F])
    assert bytes(packets[1][5:]) == payload[12:27]
    assert bytes(packets[2][:5]) == bytes([0x40, 0x33, 0x80, 0x02, 0x0D])
    assert bytes(packets[2][5:]) == payload[27:]
    assert len(packets) == 3


@pytest.mark.parametrize("length", [175, 300, 351, 352, 527, 528, 800, 1000])
@pytest.mark.parametrize("max_segment", [20, 182, 252, 255])
def test_matches_java_generator(length, max_segment):
    payload = bytes((i * 7) & 0xFF for i in range(length))
    got = [bytes(p) for p in protocol.segment_command(payload, 0x0B, 0x5A, max_segment)]
    assert got == _java_generator(payload, 0x5A, 0x0B, max_segment)
    assert all(len(p) <= max_segment for p in got)
    if len(got) > 1:
        assert got[0][2:4] == b"\x00\x00"
        assert got[-1][2] & 0x80 and not any(p[2] & 0x80 for p in got[:-1])


@pytest.mark.parametrize("max_segment", [20, 182, 252, 255])
def test_round_trip(max_segment):
    packets = protocol.segment_command(PAYLOAD_800, 0x0B, seq=200, max_segment=max_segment)
    assert _reassemble(packets) == (200, 0x0B, PAYLOAD_800)


def test_v1_headers_and_round_trip():
    payload = bytes(range(256)) * 3  # 768 bytes
    single = protocol.segment_command(payload[:10], 0x0B, seq=4, max_segment=508, version=1)
    assert bytes(single[0][:9]) == bytes([0x01, 0x04, 0x80, 0x00, 0x00, 0x0A, 0x00, 0x0B, 0x0B])
    packets = protocol.segment_command(payload, 0x0B, seq=4, max_segment=508, version=1)
    # first: 508 - 9 = 499 bytes, length field 500; then 768 - 499 = 269 bytes
    assert bytes(packets[0][:9]) == bytes([0x41, 0x04, 0x00, 0x00, 0x03, 0x00, 0x01, 0xF4, 0x0B])
    assert bytes(packets[1][:6]) == bytes([0x41, 0x04, 0x80, 0x01, 0x01, 0x0D])
    assert _reassemble(packets, version=1) == (4, 0x0B, payload)


@pytest.mark.parametrize("max_segment", [8, 256])
def test_rejects_sizes_the_headers_cannot_carry(max_segment):
    with pytest.raises(ValueError):
        protocol.segment_command(bytes(10), max_segment=max_segment)


@pytest.mark.parametrize("mtu, expected", [
    (None, 182), (23, 182),  # unknown: the app's own request of 186, minus 4
    (24, 20), (186, 182), (247, 243), (256, 252), (517, 255),
])
def test_segment_size_for_mtu(mtu, expected):
    assert protocol.segment_size_for_mtu(mtu) == expected


def test_segment_size_for_mtu_v1_cap():
    assert protocol.segment_size_for_mtu(517, version=1) == 512
    assert protocol.segment_size_for_mtu(300, version=1) == 296


# --- device path -------------------------------------------------------------

def _device(mtu):
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBTB6D", product_id=0x00)
    client = MagicMock()
    client.mtu_size = mtu
    client.write_gatt_char = AsyncMock()
    d._ensure_connected = AsyncMock(return_value=client)
    d._log_identity_once = lambda: None
    return d, client


def test_device_sends_segments_in_order_with_one_sequence():
    d, client = _device(256)  # packets of 252
    d._seq = 9
    d._paint_active = True
    assert asyncio.run(d._send_command_segmented(PAYLOAD_800, 0x0B)) is True
    sent = [bytes(c.args[1]) for c in client.write_gatt_char.await_args_list]
    assert sent == [bytes(p) for p in protocol.segment_command(PAYLOAD_800, 0x0B, 10, 252)]
    assert len(sent) == 4 and {p[1] for p in sent} == {10}
    assert all(c.kwargs["response"] is False for c in client.write_gatt_char.await_args_list)
    assert d._seq == 10
    assert d._paint_active is False
    assert d._last_command_time > float("-inf")


def test_device_short_payload_matches_send_command():
    payload = bytes([0xE1, 0x0D, 0x01, 0x02, 0x03])
    d1, c1 = _device(23)
    d2, c2 = _device(23)
    asyncio.run(d1._send_command_segmented(payload, 0x0B))
    asyncio.run(d2._send_command(protocol.wrap_command(payload, 0x0B)))
    assert c1.write_gatt_char.await_count == 1
    assert bytes(c1.write_gatt_char.await_args.args[1]) == bytes(c2.write_gatt_char.await_args.args[1])


def test_device_unknown_mtu_uses_app_size():
    d, client = _device(None)
    assert asyncio.run(d._send_command_segmented(PAYLOAD_800))
    lengths = [len(c.args[1]) for c in client.write_gatt_char.await_args_list]
    assert lengths[0] == 182 and max(lengths) == 182


def test_device_bleak_error_returns_false():
    from bleak.exc import BleakError

    d, client = _device(256)
    client.write_gatt_char = AsyncMock(side_effect=[None, BleakError("gone")])
    assert asyncio.run(d._send_command_segmented(PAYLOAD_800)) is False
    assert client.write_gatt_char.await_count == 2
