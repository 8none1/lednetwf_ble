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
import colorsys
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble import paint, protocol
from lednetwf_ble.const import (
    IOTBT_COLOR_ORDERS,
    IOTBT_SEGMENT_EFFECTS,
    IOTBT_SEGMENT_MUSIC_EFFECTS,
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

def test_default_order_is_rgb_for_every_segment_lamp():
    assert IOTBT_SEGMENT_DEFAULT_COLOR_ORDER == {}
    f65 = make("IOTBTF65", ADV_IOTBTF65)
    assert f65.effect_type == EffectType.IOTBT_SEGMENT
    assert (f65.advertised_product_id, f65.firmware_ver) == (173, 0x22)
    assert f65.led_version == 10          # "V10": the same on the #83 lamp
    assert f65.iotbt_color_order == "RGB"
    for name, adv in (("IOTBT6BA", ADV_IOTBT6BA), ("IOTBTC68", ADV_IOTBTC68)):
        d = make(name, adv)
        assert d.effect_type == EffectType.IOTBT_SEGMENT
        assert d.iotbt_color_order == "RGB", name


def test_red_request_on_f65_sends_green_hue():
    d = make("IOTBTF65", ADV_IOTBTF65)
    d.set_iotbt_color_order_override("GRB")
    assert asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert entry(d.sent[-1]) == bytes.fromhex("a13c6464")
    assert asyncio.run(d.set_rgb_color((0, 255, 0), 255))
    assert entry(d.sent[-1]) == bytes.fromhex("a1006464")


def test_other_segment_lamps_still_send_the_requested_hue():
    d = make("IOTBTC68", ADV_IOTBTC68)
    assert asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert entry(d.sent[-1]) == bytes.fromhex("a1006464")


def test_manual_option_applies_and_auto_returns_to_rgb():
    d = make("IOTBTF65", ADV_IOTBTF65)
    d.set_iotbt_color_order_override("GRB")
    assert d.iotbt_color_order == "GRB"
    assert asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert entry(d.sent[-1]) == bytes.fromhex("a13c6464")
    for auto in ("auto", None, "garbage"):
        d.set_iotbt_color_order_override(auto)
        assert d.iotbt_color_order == "RGB"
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


# ---- scenes, music and paint: hue-based palettes -------------------------
#
# A palette entry is A1 hs_hi hs_lo V with hs = (hue << 7) | sat, so hs_hi is
# hue // 2 (00 red, 1E yellow, 3C green, 78 blue) and bit 7 of hs_lo is the
# odd-hue bit. Swapping R and G is hue -> 120 - hue; in hs_hi units that is
# 60 - hs_hi (mod 180), but the odd bit makes the full-hue map the exact one.

def palette_of(packet: bytes, count_at: int = 14) -> list[bytes]:
    """Colour entries (a1 hs_hi hs_lo V) of an E1 01 frame."""
    raw = bytes(packet[8:])
    count = raw[count_at]
    return [raw[count_at + 1 + 4 * i: count_at + 5 + 4 * i] for i in range(count)]


def decode(entry_: bytes) -> tuple[float, float, float]:
    """(r, g, b) in 0-1 of an A1 entry, ignoring the 0-100 value scale."""
    packed = (entry_[1] << 8) | entry_[2]
    return colorsys.hsv_to_rgb((packed >> 7) / 360, (packed & 0x7F) / 100, entry_[3] / 100)


@pytest.mark.parametrize(
    ("hue", "expected"),
    [(0, 120), (120, 0), (240, 240), (60, 60), (30, 90), (180, 300), (300, 180)],
)
def test_grb_hue_is_mirrored_about_60(hue, expected):
    assert protocol.reorder_hue_for_strip(hue, "GRB") == expected


def test_rgb_and_unknown_orders_keep_the_hue():
    for order in ("RGB", "", "nonsense"):
        assert [protocol.reorder_hue_for_strip(h, order) for h in (0, 77, 359)] == [0, 77, 359]


@pytest.mark.parametrize("order", IOTBT_COLOR_ORDERS)
def test_hue_map_equals_a_channel_permutation(order):
    """The hue map is the channel permutation seen through HSV, saturation and value untouched."""
    for r, g, b in [(255, 0, 0), (0, 255, 0), (0, 0, 255), (200, 90, 30), (10, 250, 140),
                    (255, 255, 0), (30, 60, 220), (128, 128, 128)]:
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        r2, g2, b2 = protocol.reorder_rgb_for_strip(r, g, b, order)
        h2, s2, v2 = colorsys.rgb_to_hsv(r2 / 255, g2 / 255, b2 / 255)
        assert (s2, v2) == pytest.approx((s, v))
        if s > 0:
            mapped = protocol.reorder_hue_for_strip(h * 360, order) % 360
            assert mapped == pytest.approx(h2 * 360 % 360, abs=1e-6)


def test_packed_pair_anchors_and_the_odd_hue_bit():
    f = protocol.reorder_hs_for_strip
    assert f(0x00, 0x64, "GRB") == (0x3C, 0x64)     # red -> green
    assert f(0x3C, 0x64, "GRB") == (0x00, 0x64)     # green -> red
    assert f(0x78, 0x64, "GRB") == (0x78, 0x64)     # blue stays
    assert f(0x1E, 0x64, "GRB") == (0x1E, 0x64)     # yellow stays
    assert f(0x4B, 0xE4, "GRB") == (0xA4, 0xE4)     # hue 151 -> 329, still odd
    assert f(0x4B, 0xE4, "RGB") == (0x4B, 0xE4)
    assert f(0x00, 0x00, "GRB") == (0x00, 0x00)     # white has no hue
    assert f(0x58, 0xDE, "GRB") == protocol.pack_hue_saturation(120 - 177 + 360, 94)


def test_scene_template_is_untouched_at_rgb():
    for effect_id in protocol.IOTBT_SEGMENT_EFFECT_SCENES:
        plain = protocol.build_iotbt_segment_effect_command(effect_id, 60, 80)
        assert protocol.build_iotbt_segment_effect_command(
            effect_id, 60, 80, color_order="RGB"
        ) == plain


def test_holiday_scene_under_grb():
    """Scene 5 (Holiday): red, 30, yellow, green, cyan, blue, 273 degrees."""
    plain = palette_of(protocol.build_iotbt_segment_effect_command(5, 60, 80))
    grb = palette_of(protocol.build_iotbt_segment_effect_command(5, 60, 80, color_order="GRB"))
    assert [e[1] for e in plain] == [0x00, 0x0F, 0x1E, 0x3C, 0x5A, 0x78, 0x88]
    # red<->green, cyan<->magenta side, blue and yellow stay; 273 -> 207
    assert [e[1] for e in grb] == [0x3C, 0x2D, 0x1E, 0x00, 0x96, 0x78, 0x67]
    assert [e[2] for e in grb] == [0x64, 0x64, 0x64, 0x64, 0x64, 0x64, 0xE4]
    assert [e[3] for e in grb] == [e[3] for e in plain]


@pytest.mark.parametrize("order", ["GRB", "RBG", "BGR", "GBR", "BRG"])
def test_every_scene_shows_the_template_colours_on_the_strip(order):
    """Only the palette hues change, and the strip's channel permutation undoes the map."""
    for effect_id in protocol.IOTBT_SEGMENT_EFFECT_SCENES:
        plain = protocol.build_iotbt_segment_effect_command(effect_id, 60, 80)
        sent_ = protocol.build_iotbt_segment_effect_command(effect_id, 60, 80, color_order=order)
        assert bytes(plain[8:24]) == bytes(sent_[8:24])             # header and background
        for want, got in zip(palette_of(plain), palette_of(sent_)):
            assert want[0] == got[0] and want[3] == got[3]          # marker, value
            wire = decode(got)                                      # what the lamp drives
            # strip LED order[i] shows wire[i]
            shown = {order[i]: wire[i] for i in range(3)}
            expected = decode(want)
            if (want[1] << 8 | want[2]) & 0x7F:
                assert (shown["R"], shown["G"], shown["B"]) == pytest.approx(expected, abs=1e-6)


def test_effect_command_passes_the_order_for_scenes_and_music():
    scene = protocol.build_effect_command(
        protocol.EffectType.IOTBT_SEGMENT, 5, 60, 80, iotbt_color_order="GRB"
    )
    assert scene == protocol.build_iotbt_segment_effect_command(5, 60, 80, color_order="GRB")
    music = protocol.build_effect_command(
        protocol.EffectType.IOTBT_SEGMENT, 0x0300, 50, 80, iotbt_color_order="GRB"
    )
    assert music == protocol.build_iotbt_music_command(3, 80, 50, color_order="GRB")


def test_music_palette_under_grb():
    plain = bytes(protocol.build_iotbt_music_command(3, 80, 50)[8:])
    grb = bytes(protocol.build_iotbt_music_command(3, 80, 50, color_order="GRB")[8:])
    assert plain[:30] == grb[:30]
    # red, magenta, blue, cyan, green, yellow
    assert plain[31:54:4].hex() == "0096785a3c1e"
    # green, cyan, blue, magenta, red, yellow
    assert grb[31:54:4].hex() == "3c5a7896001e"
    assert plain[30:54:4] == grb[30:54:4] and plain[33:54:4] == grb[33:54:4]


def test_music_is_untouched_at_rgb():
    for effect_id in (1, 8, 26):
        assert protocol.build_iotbt_music_command(
            effect_id, 70, 40, color_order="RGB"
        ) == protocol.build_iotbt_music_command(effect_id, 70, 40)


def test_paint_hue_follows_the_order():
    leds = [1, 2]
    plain = bytes(protocol.build_iotbt_segment_paint_command(leds, 8, 0, 100, 100)[8:])
    grb = bytes(protocol.build_iotbt_segment_paint_command(leds, 8, 0, 100, 100, color_order="GRB")[8:])
    assert plain[7:10] == bytes([0x00, 0x64, 0x64])
    assert grb[7:10] == bytes([0x3C, 0x64, 0x64])                   # red paints green
    green = bytes(protocol.build_iotbt_segment_paint_command(leds, 8, 120, 100, 100, color_order="GRB")[8:])
    assert green[7:10] == bytes([0x00, 0x64, 0x64])
    blue = bytes(protocol.build_iotbt_segment_paint_command(leds, 8, 240, 100, 100, color_order="GRB")[8:])
    assert blue[7:10] == bytes([0x78, 0x64, 0x64])
    odd = bytes(protocol.build_iotbt_segment_paint_command(leds, 8, 151, 100, 100, color_order="GRB")[8:])
    assert odd[7:10] == bytes([0xA4, 0xE4, 0x64])                   # 329 degrees
    white = bytes(protocol.build_iotbt_segment_paint_command(leds, 8, 0, 0, 100, color_order="GRB")[8:])
    assert white[7:10] == bytes([0x00, 0x00, 0x64])                 # no saturation, no hue
    assert plain[:7] == grb[:7] and plain[10:] == grb[10:]          # only the colour differs


def test_paint_is_untouched_at_rgb():
    assert protocol.build_iotbt_segment_paint_command([1, 5], 20, 77, 40, 90, color_order="RGB") == (
        protocol.build_iotbt_segment_paint_command([1, 5], 20, 77, 40, 90)
    )


# ---- device ---------------------------------------------------------------

def scene_hues(packet: bytes) -> list[int]:
    return [e[1] for e in palette_of(packet)]


def test_f65_sends_scene_palettes_in_its_order():
    d = make("IOTBTF65", ADV_IOTBTF65)
    d.set_iotbt_color_order_override("GRB")
    assert asyncio.run(d.set_effect(IOTBT_SEGMENT_EFFECTS[5]))
    assert scene_hues(d.sent[-1]) == [0x3C, 0x2D, 0x1E, 0x00, 0x96, 0x78, 0x67]
    d.set_iotbt_color_order_override("RGB")
    assert asyncio.run(d.set_effect(IOTBT_SEGMENT_EFFECTS[5]))
    assert scene_hues(d.sent[-1]) == [0x00, 0x0F, 0x1E, 0x3C, 0x5A, 0x78, 0x88]


def test_f65_sends_music_palette_in_its_order():
    d = make("IOTBTF65", ADV_IOTBTF65)
    d.set_iotbt_color_order_override("GRB")
    name = IOTBT_SEGMENT_MUSIC_EFFECTS[0x0300]
    assert asyncio.run(d.set_effect(name))
    assert bytes(d.sent[-1][8:])[31:54:4].hex() == "3c5a7896001e"


def test_other_segment_lamp_scene_is_unchanged():
    d = make("IOTBTC68", ADV_IOTBTC68)
    assert asyncio.run(d.set_effect(IOTBT_SEGMENT_EFFECTS[5]))
    assert scene_hues(d.sent[-1]) == [0x00, 0x0F, 0x1E, 0x3C, 0x5A, 0x78, 0x88]


def test_f65_paint_uses_its_order(monkeypatch):
    monkeypatch.setattr(paint, "COMMAND_GAP_SECONDS", 0)
    d = make("IOTBTF65", ADV_IOTBTF65)
    d.set_iotbt_color_order_override("GRB")
    d._led_count = 20
    d._send_command = AsyncMock(return_value=True)
    assert asyncio.run(d.paint_leds({1: (0, 100, 100)}))
    colours = [bytes(c.args[0][8:])[7:10] for c in d._send_command.call_args_list]
    assert bytes([0x3C, 0x64, 0x64]) in colours      # red is painted as hue 120
    assert bytes([0x00, 0x64, 0x64]) not in colours


def test_non_segment_iotbt_effects_ignore_the_order():
    """Telink E1 05 music and E0 02 effects stay untouched even if iotbt_color_order is passed."""
    assert protocol.build_effect_command(
        EffectType.IOTBT, 0x0300, 50, 80, iotbt_color_order="GRB"
    ) == protocol.build_effect_command(EffectType.IOTBT, 0x0300, 50, 80)
    assert protocol.build_effect_command(
        EffectType.IOTBT_E0, 1, 50, 80, iotbt_color_order="GRB"
    ) == protocol.build_effect_command(EffectType.IOTBT_E0, 1, 50, 80)


# ---- zones (E1 03 per-zone colour list) and reverse colour order ----------

def zone_entries(packet: bytes) -> list[bytes]:
    """All A1 hs_hi hs_lo V entries of an E1 03 frame."""
    raw = bytes(packet[8:])
    count = raw[6]
    return [raw[7 + 4 * i: 11 + 4 * i] for i in range(count)]


def test_segment_zones_two_colours_repeat_to_twenty_and_rgb_matches_single():
    pkt = protocol.build_iotbt_segment_zones_command([(255, 0, 0), (0, 255, 0)])
    assert pkt[7] == 0x0B
    raw = bytes(pkt[8:])
    assert raw[:7] == bytes.fromhex("e1030014000014")
    entries = zone_entries(pkt)
    assert len(entries) == 20
    assert entries == [bytes.fromhex("a1006464"), bytes.fromhex("a13c6464")] * 10

    # Single-colour list under RGB produces the exact same frame as single colour
    assert protocol.build_iotbt_segment_zones_command(
        [(0, 255, 133)], brightness=100, color_order="RGB"
    ) == protocol.build_iotbt_segment_color_command(0, 255, 133, 100)
    assert protocol.build_iotbt_segment_color_command(
        colors=[(255, 0, 0), (0, 255, 0)]
    ) == pkt


def test_segment_zones_grb_reorders_every_entry():
    pkt = protocol.build_iotbt_segment_zones_command(
        [(255, 0, 0), (0, 255, 0), (0, 0, 255)],
        brightness=50,
        color_order="GRB",
    )
    entries = zone_entries(pkt)
    assert len(entries) == 20
    red_grb = bytes.fromhex("a13c6432")
    green_grb = bytes.fromhex("a1006432")
    blue_grb = bytes.fromhex("a1786432")
    expected = ([red_grb, green_grb, blue_grb] * 7)[:20]
    assert entries == expected


def test_segment_zones_truncates_above_twenty_and_rejects_empty():
    colors = [(i * 10 % 256, 0, 255) for i in range(25)]
    pkt = protocol.build_iotbt_segment_zones_command(colors)
    assert len(zone_entries(pkt)) == 20
    assert pkt == protocol.build_iotbt_segment_zones_command(colors[:20])
    with pytest.raises(ValueError):
        protocol.build_iotbt_segment_zones_command([])


@pytest.mark.parametrize("order", IOTBT_COLOR_ORDERS)
def test_unorder_rgb_for_strip_inverts_reorder(order):
    rgb = (11, 22, 33)
    wire = protocol.reorder_rgb_for_strip(*rgb, order)
    assert protocol.unorder_rgb_for_strip(*wire, order) == rgb


def test_f65_set_zones_static_repeats_with_grb_and_ignores_speed():
    d = make("IOTBTF65", ADV_IOTBTF65)
    d.set_iotbt_color_order_override("GRB")
    assert asyncio.run(
        d.set_zones([(255, 0, 0), (0, 255, 0)], effect="static", speed=12, brightness=255)
    )
    assert len(d.sent) == 1
    assert zone_entries(d.sent[0]) == [
        bytes.fromhex("a13c6464"), bytes.fromhex("a1006464"),
    ] * 10
    assert d.is_on is True
    assert d.effect is None
    assert d.brightness == 255

    # Brightness scales V; speed has no effect; RGB lamp leaves order alone
    c68 = make("IOTBTC68", ADV_IOTBTC68)
    assert asyncio.run(
        c68.set_zones([(255, 0, 0), (0, 255, 0)], effect="static", speed=99, brightness=128)
    )
    assert zone_entries(c68.sent[0]) == [
        bytes.fromhex("a1006432"), bytes.fromhex("a13c6432"),
    ] * 10


def test_segment_set_zones_rejects_unsupported_effect_with_warning(caplog):
    d = make("IOTBTF65", ADV_IOTBTF65)
    for bad_effect in ("loop_right", "breath", "spin"):
        assert asyncio.run(d.set_zones([(255, 0, 0)], effect=bad_effect)) is False
    assert d.sent == []
    assert any("static" in r.getMessage() for r in caplog.records)


def test_telink_device_rejects_set_zones():
    d = make("IOTBT812", bytes.fromhex("80070865F017581200C20E030105"))
    assert asyncio.run(d.set_zones([(255, 0, 0)])) is False
    assert d.sent == []


def test_light_async_set_zones_allows_segment_and_validates_effect(monkeypatch):
    import sys
    from types import SimpleNamespace

    import lednetwf_ble

    # Load light.py with minimal Home Assistant stubs and restore sys.modules afterwards.
    for name in list(sys.modules):
        if name == "homeassistant" or name.startswith("homeassistant."):
            monkeypatch.delitem(sys.modules, name, raising=False)
    had_attr = hasattr(lednetwf_ble, "light")
    saved_attr = getattr(lednetwf_ble, "light", None)
    saved_light = sys.modules.pop("lednetwf_ble.light", None)

    def _mod(name, **attrs):
        import types
        m = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(m, k, v)
        monkeypatch.setitem(sys.modules, name, m)
        return m

    try:
        if "voluptuous" not in sys.modules:
            _mod("voluptuous", **{n: MagicMock() for n in (
                "Required", "Optional", "Exclusive", "All", "Any", "Coerce", "Range", "Length",
                "ExactSequence", "In",
            )})
        _mod("homeassistant")
        _mod("homeassistant.components")
        _mod(
            "homeassistant.components.light",
            **{n: n.lower() for n in (
                "ATTR_BRIGHTNESS", "ATTR_COLOR_TEMP_KELVIN", "ATTR_EFFECT", "ATTR_HS_COLOR",
                "ATTR_RGB_COLOR", "ATTR_TRANSITION", "ATTR_WHITE",
            )},
            ColorMode=MagicMock(),
            LightEntity=type("LightEntity", (), {}),
            LightEntityFeature=MagicMock(),
        )
        _mod("homeassistant.config_entries", ConfigEntry=MagicMock)
        _mod("homeassistant.core", HomeAssistant=MagicMock, ServiceCall=MagicMock, callback=lambda f: f)
        exc = _mod(
            "homeassistant.exceptions",
            HomeAssistantError=type("HomeAssistantError", (Exception,), {}),
        )
        exc.ServiceValidationError = type("ServiceValidationError", (exc.HomeAssistantError,), {})
        helpers = _mod("homeassistant.helpers")
        helpers.device_registry = _mod("homeassistant.helpers.device_registry", CONNECTION_BLUETOOTH="bluetooth", DeviceInfo=dict)
        helpers.config_validation = _mod("homeassistant.helpers.config_validation", **{n: MagicMock() for n in ("ensure_list", "byte", "boolean", "string")})
        helpers.entity_platform = _mod("homeassistant.helpers.entity_platform", AddEntitiesCallback=MagicMock(), async_get_current_platform=MagicMock())

        from lednetwf_ble import light

        d = make("IOTBTF65", ADV_IOTBTF65)
        d._command_lock = asyncio.Lock()
        entity = light.LEDNetWFLight.__new__(light.LEDNetWFLight)
        entity._device = d
        entity.entity_id = "light.iotbtf65"
        entity.async_write_ha_state = MagicMock()

        call_ok = SimpleNamespace(data={
            "colors": [(255, 0, 0), (0, 255, 0)],
            "effect": "static",
            "speed": 50,
            light.ATTR_BRIGHTNESS: 255,
        })
        asyncio.run(light._async_set_zones(entity, call_ok))
        assert len(d.sent) == 1
        entity.async_write_ha_state.assert_called_once()

        call_bad_effect = SimpleNamespace(data={
            "colors": [(255, 0, 0)],
            "effect": "loop_right",
            "speed": 50,
            light.ATTR_BRIGHTNESS: 255,
        })
        with pytest.raises(light.ServiceValidationError, match="static"):
            asyncio.run(light._async_set_zones(entity, call_bad_effect))
        assert len(d.sent) == 1

        telink = make("IOTBT812", bytes.fromhex("80070865F017581200C20E030105"))
        telink._command_lock = asyncio.Lock()
        entity_telink = light.LEDNetWFLight.__new__(light.LEDNetWFLight)
        entity_telink._device = telink
        entity_telink.entity_id = "light.iotbt812"
        with pytest.raises(light.ServiceValidationError, match="segment"):
            asyncio.run(light._async_set_zones(entity_telink, call_ok))
    finally:
        if saved_light is not None:
            sys.modules["lednetwf_ble.light"] = saved_light
        else:
            sys.modules.pop("lednetwf_ble.light", None)
        if had_attr:
            setattr(lednetwf_ble, "light", saved_attr)
        elif hasattr(lednetwf_ble, "light"):
            delattr(lednetwf_ble, "light")
