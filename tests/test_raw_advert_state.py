"""Name-only advert packets must not re-apply a scanner's stored state (0xA3, 2 Dec 2026)."""
from lednetwf_ble import protocol

# Raw packets captured from HA's Bluetooth diagnostics for LEDnetWF0200A362D9AB.
NAME_ONLY = b"\x02\x01\x06\x15\tLEDnetWF0200A362D9AB"
FULL = (
    b"\x02\x01\x06\x15\tLEDnetWF0200A362D9AB"
    b"\x1e\xff\x00ZV\x05\x08e\xf0b\xd9\xab\x00\xa3-\x03\x01\x02$b\x012\xff"
    b"\x00\x00\x00\x03\x00Z\x00\x00"
)
# IOTBT-style packet: flags, then 16-bit service data under UUID 0x5A02.
SERVICE_DATA_ONLY = b"\x02\x01\x06" + bytes([0x11, 0x16, 0x02, 0x5A]) + bytes.fromhex(
    "5b070865f067c54900865008012c"
)


def test_name_only_packet_has_no_state():
    assert protocol.raw_advert_has_state(NAME_ONLY) is False


def test_full_packet_has_state():
    assert protocol.raw_advert_has_state(FULL) is True


def test_service_data_counts_as_state():
    assert protocol.raw_advert_has_state(SERVICE_DATA_ONLY) is True


def test_no_raw_is_trusted():
    # Local adapters give no raw packet: keep today's behaviour.
    assert protocol.raw_advert_has_state(None) is True


def test_empty_and_truncated_packets():
    assert protocol.raw_advert_has_state(b"") is False
    assert protocol.raw_advert_has_state(b"\x00\x00") is False
    # Length byte claims more than is there, type byte present: still read.
    assert protocol.raw_advert_has_state(b"\x1e\xff\x00") is True
