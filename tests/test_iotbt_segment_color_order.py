"""Segment-family static colour order (E1 03 carries HSV, the lamp picks the channel order).

Device: IOTBTF65, product 173 (0xAD), firmware 0x22 (service-data byte 10; the LED version is 10),
a 300 x WS2812B string.
Requested red showed green and requested green showed red; blue was right. The
E1 family has no colour-order byte, so the integration pre-permutes the colour
(GRB) for product 173 firmware 0x22 and offers a manual option. Other lamps, including
the confirmed IOTBT6BA (#83, firmware 0x1F) and IOTBTC68 (#114, firmware 0x21), are
unchanged.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.const import (
    IOTBT_COLOR_ORDERS,
    IOTBT_SEGMENT_DEFAULT_COLOR_ORDER,
)
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
# Raw service data of the IOTBTF65 advert: sta 80, ble_v 7, MAC, product 00AD,
# firmware 0x22, LED version 0x0A, flags 01, flags2 0x0D.
ADV_IOTBTF65 = bytes.fromhex("80070865f0de4f6500ad220a010d")
# IOTBT6BA (#83): firmware 0x1F, same product and family.
ADV_IOTBT6BA = bytes.fromhex("80070865f0de4f6500ad1f0a010d")
# IOTBTC68 (#114): product 170, firmware 0x21.
ADV_IOTBTC68 = bytes.fromhex("80070865F0065C6800AA210A0107")


def entry(packet: bytes) -> bytes:
    """First colour entry (a1 hs_hi hs_lo bri) of an E1 03 frame."""
    return bytes(packet[8:])[7:11]


def make(name: str, adv: bytes) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", name, product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: adv})
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    return d


# ---- builder -------------------------------------------------------------

@pytest.mark.parametrize(
    ("order", "rgb", "expected"),
    [
        ("RGB", (10, 20, 30), (10, 20, 30)),
        ("GRB", (255, 0, 0), (0, 255, 0)),
        ("GRB", (0, 255, 0), (255, 0, 0)),
        ("GRB", (0, 0, 255), (0, 0, 255)),
        ("RBG", (10, 20, 30), (10, 30, 20)),
        ("GBR", (10, 20, 30), (20, 30, 10)),
        ("BRG", (10, 20, 30), (30, 10, 20)),
        ("BGR", (10, 20, 30), (30, 20, 10)),
        ("nonsense", (10, 20, 30), (10, 20, 30)),
    ],
)
def test_reorder_rgb_for_strip(order, rgb, expected):
    assert protocol.reorder_rgb_for_strip(*rgb, order) == expected


@pytest.mark.parametrize("order", IOTBT_COLOR_ORDERS)
def test_reorder_is_undone_by_the_strip(order):
    """What the strip shows is the requested colour: lamp channel i drives LED order[i]."""
    requested = {"R": 11, "G": 22, "B": 33}
    wire = protocol.reorder_rgb_for_strip(11, 22, 33, order)
    shown = {order[i]: wire[i] for i in range(3)}
    assert shown == requested


def test_default_order_leaves_the_frame_unchanged():
    # Same vectors as test_iotbt_segment_colour (issue #114 capture).
    packet = protocol.build_iotbt_segment_color_command(0, 255, 0, 100, segment_count=20)
    assert entry(packet) == bytes.fromhex("a13c6464")
    packet = protocol.build_iotbt_segment_color_command(
        0, 255, 0, 100, segment_count=20, color_order="RGB"
    )
    assert entry(packet) == bytes.fromhex("a13c6464")


def test_grb_swaps_red_and_green_in_the_frame():
    red = protocol.build_iotbt_segment_color_command(255, 0, 0, 100, color_order="GRB")
    green = protocol.build_iotbt_segment_color_command(0, 255, 0, 100, color_order="GRB")
    blue = protocol.build_iotbt_segment_color_command(0, 0, 255, 100, color_order="GRB")
    assert entry(red) == bytes.fromhex("a13c6464")     # hue 120: the lamp lights its 2nd channel
    assert entry(green) == bytes.fromhex("a1006464")   # hue 0
    assert entry(blue) == entry(
        protocol.build_iotbt_segment_color_command(0, 0, 255, 100)
    )                                                   # hue 240, unchanged


# ---- device --------------------------------------------------------------

def test_default_order_by_product_and_firmware():
    assert IOTBT_SEGMENT_DEFAULT_COLOR_ORDER == {(173, 0x22): "GRB"}
    f65 = make("IOTBTF65", ADV_IOTBTF65)
    assert f65.effect_type == EffectType.IOTBT_SEGMENT
    assert (f65.advertised_product_id, f65.firmware_ver) == (173, 0x22)
    assert f65.led_version == 10          # "V10": the same on the #83 lamp
    assert f65.iotbt_color_order == "GRB"
    for name, adv in (("IOTBT6BA", ADV_IOTBT6BA), ("IOTBTC68", ADV_IOTBTC68)):
        d = make(name, adv)
        assert d.effect_type == EffectType.IOTBT_SEGMENT
        assert d.iotbt_color_order == "RGB", name


def test_red_request_on_f65_sends_green_hue():
    d = make("IOTBTF65", ADV_IOTBTF65)
    assert asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert entry(d.sent[-1]) == bytes.fromhex("a13c6464")
    assert asyncio.run(d.set_rgb_color((0, 255, 0), 255))
    assert entry(d.sent[-1]) == bytes.fromhex("a1006464")


def test_other_segment_lamps_still_send_the_requested_hue():
    d = make("IOTBTC68", ADV_IOTBTC68)
    assert asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert entry(d.sent[-1]) == bytes.fromhex("a1006464")


def test_manual_option_beats_the_default_and_auto_restores_it():
    d = make("IOTBTF65", ADV_IOTBTF65)
    d.set_iotbt_color_order_override("RGB")
    assert d.iotbt_color_order == "RGB"
    assert asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert entry(d.sent[-1]) == bytes.fromhex("a1006464")
    for auto in ("auto", None, "garbage"):
        d.set_iotbt_color_order_override(auto)
        assert d.iotbt_color_order == "GRB"
    d.set_iotbt_color_order_override("BRG")
    assert d.iotbt_color_order == "BRG"


def test_manual_option_applies_to_a_lamp_with_no_default():
    d = make("IOTBTC68", ADV_IOTBTC68)
    d.set_iotbt_color_order_override("GRB")
    assert asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert entry(d.sent[-1]) == bytes.fromhex("a13c6464")


def test_telink_family_ignores_the_option():
    """The option is segment-only: the curtain-light E2 0B path is not touched."""
    d = make("IOTBT812", bytes.fromhex("80070865F017581200C20E030105"))
    assert d.effect_type != EffectType.IOTBT_SEGMENT
    d.set_iotbt_color_order_override("GRB")
    assert asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    d.set_iotbt_color_order_override(None)
    first = d.sent[-1]
    assert asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert d.sent[-1] == first


def test_same_firmware_on_another_product_is_not_defaulted():
    """Byte 10 alone is not enough: product 170 with firmware 0x22 stays RGB."""
    adv = bytes.fromhex("80070865f0065c6800aa220a0107")
    d = make("IOTBTC68", adv)
    assert (d.advertised_product_id, d.firmware_ver) == (170, 0x22)
    assert d.iotbt_color_order == "RGB"
