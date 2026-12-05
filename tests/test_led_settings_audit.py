"""LED settings fixes from the command audit (led_settings-* items).

Sources: ZENGGE ue/i.java:162-225 (IC names), SymphonySettingForA3.java and
NewSymphonyActivity.java (A2-A9 reply and music layout), b.java:158-171 (A1
reply), comman_for_fill_light.dart:3471-3560 (FillLight query).
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.const import (
    CONF_COLOR_ORDER,
    CONF_DISCONNECT_DELAY,
    CONF_LED_COUNT,
    CONF_LED_TYPE,
    CONF_SEGMENTS,
    DOMAIN,
    LedType,
    symphony_ic_type_names,
    symphony_ic_type_value,
)
from test_app_command_choice import cks, last_payload, make_device
from test_ring_led_options import integration

HEADER = bytes(8)  # transport header; unwrap_response drops the first 8 bytes

# protocol_docs/17 capture: 30 points x 10 segments, IC 1, order 0, music 30 x 10
A3_REPLY = bytes.fromhex("00 63 00 1E 00 0A 01 00 1E 0A B4")


def notify(device, payload: bytes) -> None:
    device._on_notification(0, bytearray(HEADER + payload))


def with_cks(hex_body: str) -> bytes:
    return cks(hex_body)


# ----- led_settings-ledtype-enum -----

def test_a3_names_follow_the_app_table():
    names = symphony_ic_type_names(0xA3)
    assert names[1] == "WS2812B"
    assert names[4] == "WS2811"
    assert names[5] == "UCS1903"        # was offered as WS2811
    assert names[9] == "UCS2904B"
    assert 0 not in names               # no vendor table has value 0


def test_a2_and_a1_names_follow_their_own_tables():
    a2 = symphony_ic_type_names(0xA2)
    assert a2[1] == "UCS1903" and a2[4] == "WS2812B" and a2[11] == "UCS2904B"
    a1 = symphony_ic_type_names(0xA1)
    assert a1[5] == "SK6812" and a1[8] == "LB1914"


@pytest.mark.parametrize("product_id", [0xA4, 0xA6, 0xA7, 0xA9])
def test_a4_to_a9_share_the_a3_table(product_id):
    assert symphony_ic_type_names(product_id) == symphony_ic_type_names(0xA3)


def test_led_version_limits_the_list_like_the_app():
    assert 10 not in symphony_ic_type_names(0xA3, led_version=1)
    assert 10 in symphony_ic_type_names(0xA3, led_version=2)
    assert 38 not in symphony_ic_type_names(0xA3, led_version=2)
    assert 38 in symphony_ic_type_names(0xA3, led_version=3)
    assert 11 not in symphony_ic_type_names(0xA2, led_version=1)
    assert 11 in symphony_ic_type_names(0xA2, led_version=2)


@pytest.mark.parametrize("product_id", [0xA2, 0xA3, 0xAA])
@pytest.mark.parametrize("saved", [0, 1, 5, 11, 12])
def test_saved_wire_value_round_trips(product_id, saved):
    # Whatever the form shows for a saved value maps back to the same byte.
    names = symphony_ic_type_names(product_id, led_version=0, current=saved)
    assert symphony_ic_type_value(product_id, names[saved]) == saved


@pytest.mark.parametrize("product_id", [0xAA, 0xAB, 0xAC, 0xAD])
def test_products_with_no_vendor_table_keep_the_ledtype_names(product_id):
    assert symphony_ic_type_names(product_id) == {t.value: t.name for t in LedType}
    assert "SM16703" not in LedType.__members__


# ----- led_settings-parse-16bit-count, led_settings-01-63-prefix -----

def test_a3_reply_capture_is_parsed_big_endian():
    d = make_device(0xA3, 1)
    notify(d, A3_REPLY)
    assert (d.led_count, d.segments, d._led_type, d._color_order) == (30, 10, 1, 0)
    assert (d._music_led_count, d._music_segments) == (30, 10)


def test_more_than_255_leds_reads_back():
    # 300 x 2 used to read back as 44 LEDs
    d = make_device(0xA2, 1)
    notify(d, with_cks("00 63 01 2C 00 02 04 02 1E 0A"))
    assert (d.led_count, d.segments, d._led_type, d._color_order) == (300, 2, 4, 2)


def test_rgbw_firmware_reply_01_63_is_accepted():
    d = make_device(0xA3, 1)
    notify(d, with_cks("01 63 00 3C 00 01 01 02 3C 01"))
    assert (d.led_count, d.segments, d._color_order) == (60, 1, 2)


def test_01_63_is_still_ignored_outside_a2_a9():
    d = make_device(0xAA, 1)
    notify(d, with_cks("01 63 00 3C 00 01 01 02 3C 01"))
    assert d.led_count is None


def test_00_63_on_aa_ad_keeps_the_old_parser():
    d = make_device(0xAA, 1)
    notify(d, A3_REPLY)
    # Old layout (strip 00, count LE from bytes 2-3): unchanged for 0xAA
    assert d.led_count == protocol.parse_led_settings_response(A3_REPLY[1:])["led_count"]


# ----- led_settings-music-30-10 -----

def a3_write(d) -> bytes:
    return last_payload(d)


def test_music_follows_points_and_segments_inside_the_limits():
    d = make_device(0xA3, 1)
    asyncio.run(d.set_led_settings(100, 1, 2, 5))
    assert a3_write(d) == cks("62 00 64 00 05 01 02 64 05 f0")


def test_music_keeps_the_read_back_layout_outside_the_limits():
    d = make_device(0xA3, 1)
    notify(d, A3_REPLY)
    asyncio.run(d.set_led_settings(300, 1, 2, 4))
    assert a3_write(d) == cks("62 01 2c 00 04 01 02 1e 0a f0")


def test_music_layout_is_queried_when_not_read_yet():
    d = make_device(0xA2, 1)

    async def answer(timeout=3.0):
        notify(d, with_cks("00 63 00 1E 00 0A 01 00 14 08"))
        return {}

    d.query_led_settings_and_wait = answer
    asyncio.run(d.set_led_settings(500, 1, 2, 2))
    assert a3_write(d) == cks("62 01 f4 00 02 01 02 14 08 f0")


def test_music_falls_back_to_30_10_when_the_device_says_nothing():
    d = make_device(0xA3, 1)
    d.query_led_settings_and_wait = AsyncMock(return_value=None)
    asyncio.run(d.set_led_settings(500, 1, 2, 2))
    assert a3_write(d) == cks("62 01 f4 00 02 01 02 1e 0a f0")


@pytest.mark.parametrize("product_id", [0xAA, 0xAD])
def test_aa_ad_write_is_unchanged(product_id):
    d = make_device(product_id, 1)
    asyncio.run(d.set_led_settings(100, 1, 2, 5))
    assert a3_write(d) == cks("62 00 64 00 05 01 02 1e 0a f0")


# ----- led_settings-a1-format / led_settings-a1-parse -----

def test_a1_twelve_byte_reply_is_parsed():
    d = make_device(0xA1, 0)
    # 150 LEDs, WS2812B (4) with its timing 14 12 6 18, 1000 kHz, order 2
    notify(d, with_cks("63 00 96 04 0E 0C 06 12 03 E8 02"))
    assert (d.led_count, d._led_type, d._color_order, d.segments) == (150, 4, 2, 1)


def test_a1_reply_with_a_bad_checksum_is_ignored():
    d = make_device(0xA1, 0)
    notify(d, bytes.fromhex("63 00 96 04 0E 0C 06 12 03 E8 02 00"))
    assert d.led_count is None


def _save(device, options: dict) -> None:
    from unittest.mock import MagicMock

    entry = MagicMock()
    entry.entry_id = "dev"
    entry.options = options
    entry.data = {"product_id": device.product_id}
    hass = MagicMock()
    hass.data = {DOMAIN: {"dev": device}}
    asyncio.run(integration.async_options_updated(hass, entry))


def test_a1_options_save_writes_no_led_settings():
    d = make_device(0xA1, 0)
    d._led_count, d._segments, d._led_type, d._color_order = 60, 1, 1, 2
    d.set_led_settings = AsyncMock(return_value=True)
    _save(d, {CONF_DISCONNECT_DELAY: 30, CONF_LED_COUNT: 100, CONF_SEGMENTS: 1,
              CONF_LED_TYPE: 4, CONF_COLOR_ORDER: 2})
    d.set_led_settings.assert_not_called()


def test_a3_options_save_still_writes_led_settings():
    d = make_device(0xA3, 1)
    d._led_count, d._segments, d._led_type, d._color_order = 60, 1, 1, 2
    d.set_led_settings = AsyncMock(return_value=True)
    _save(d, {CONF_DISCONNECT_DELAY: 30, CONF_LED_COUNT: 100, CONF_SEGMENTS: 1,
              CONF_LED_TYPE: 1, CONF_COLOR_ORDER: 2})
    d.set_led_settings.assert_awaited_once_with(100, 1, 2, 1)


# ----- led_settings-simple-order-never-sent (0x33) -----

def test_0x33_changed_order_is_sent():
    d = make_device(0x33, 1)
    d._color_order = 2   # GRB, as read from the state reply
    _save(d, {CONF_DISCONNECT_DELAY: 30, CONF_COLOR_ORDER: 3})
    assert last_payload(d) == cks("62 00 03 0f")
    assert d.color_order == 3


def test_0x33_unchanged_order_is_not_sent():
    d = make_device(0x33, 1)
    d._color_order = 2
    _save(d, {CONF_DISCONNECT_DELAY: 60, CONF_COLOR_ORDER: 2})
    assert d.sent == []


def test_0x33_unknown_order_is_not_sent():
    d = make_device(0x33, 1)
    d.query_state_and_wait = AsyncMock(return_value=None)
    _save(d, {CONF_DISCONNECT_DELAY: 30, CONF_COLOR_ORDER: 3})
    d.query_state_and_wait.assert_awaited_once()
    assert d.sent == []


def test_0x33_save_without_order_does_nothing():
    d = make_device(0x33, 1)
    d._color_order = 2
    _save(d, {CONF_DISCONNECT_DELAY: 30})
    assert d.sent == []


# ----- led_settings-ring-query, led_settings-ring-parse-16bit -----

def test_fill_light_query_is_the_4_byte_form():
    d = make_device(0x1D, 1)
    asyncio.run(d.query_led_settings())
    assert last_payload(d) == bytes.fromhex("63 12 21 96")


def test_ring_0x53_query_is_unchanged():
    d = make_device(0x53, 1)
    asyncio.run(d.query_led_settings())
    assert last_payload(d) == cks("63 12 21 f0")


@pytest.mark.parametrize("product_id", [0x1D, 0x53])
def test_ring_reply_count_is_16_bit(product_id):
    d = make_device(product_id, 1)
    reply = bytes.fromhex("63 01 2C 01 02")
    assert protocol.parse_ring_led_settings_response(reply)["led_count"] == 300
    notify(d, reply)
    # The device caps at 255: the ring write and the options form hold one byte.
    assert (d.led_count, d._led_type, d._color_order) == (255, 1, 2)


@pytest.mark.parametrize("product_id", [0x1D, 0x53])
def test_ring_reply_under_256_is_unchanged(product_id):
    d = make_device(product_id, 1)
    notify(d, bytes.fromhex("63 00 3C 03 02"))
    assert (d.led_count, d._led_type, d._color_order) == (60, 3, 2)
