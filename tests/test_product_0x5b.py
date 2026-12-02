"""Product 0x5B (91) under a LEDnetWF name keeps its 2.0.1-beta34 commands.

2.0.1-beta35 re-typed 91 as an addressable Symphony product (3B A1 colour,
42 / 41 effects, 62 / 63 LED settings) from the app database row. That is
reverted:

- The database functions for 91 are custom_data_hc3 (E1 01),
  static_colorful_hc3 (E1 03) and set_wiring_v2 (E0 14). 42, 41, 62 and 63
  are not app commands for the product, so beta35 swapped one unconfirmed
  command set for another.
- What the app sends cannot be read from its code: no launcher matches
  product 91 and the product has no panel in this app build.
- No capture of a product 91 device exists.

So the bytes every release up to beta34 sent stay. The candle command is the
one difference from beta34: 39 D1 ... <extent>, the form in the issue #24
capture, which every candle product got in beta35.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

from lednetwf_ble.const import INVERTED_SPEED_PRODUCT_IDS, get_device_capabilities
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType


def make_device(product_id: int = 0x5B, led_version: int | None = None) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=product_id)
    d._ble_version = 5
    d._led_version = led_version
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    return d


def payloads(d) -> list[str]:
    return [p[8:].hex() for p in d.sent]


def test_0x5b_is_a_simple_strip_with_candle_mode():
    caps = get_device_capabilities(0x5B)
    assert caps["effect_type"] == EffectType.SIMPLE
    assert caps["has_candle_mode"] and caps["uses_0x38_effects"]
    assert not caps.get("has_ic_config")
    assert 0x5B in INVERTED_SPEED_PRODUCT_IDS

    d = make_device()
    assert d.has_candle_mode and d.uses_0x38_effects and not d.has_ic_config
    # The 20 SIMPLE effects plus Candle Mode, as up to beta34
    assert len(d.effect_list) == 21
    assert "Candle Mode" in d.effect_list
    assert "Seven color cross fade" in d.effect_list


def test_0x5b_commands_match_beta34():
    """Bytes from the differential driver run against the v2.0.1-beta34 tree."""
    for led_version in (None, 0, 3, 10, 12):
        d = make_device(led_version=led_version)
        d._is_on = True
        d._brightness = 255
        asyncio.run(d.turn_on())
        asyncio.run(d.set_rgb_color((255, 64, 0), 200))
        asyncio.run(d.set_effect("Seven color cross fade", 70, 180))
        d._effect = None
        asyncio.run(d.set_effect("Cyan gradual change", 70, 180))
        assert payloads(d) == [
            "3b230000000000000032000090",
            "31c832000000f00f2a",
            "38250a47ae",
            "382a0a47b3",
        ], led_version


def test_0x5b_candle_is_the_captured_form():
    d = make_device()
    d._is_on = True
    asyncio.run(d.set_rgb_color((255, 64, 0), 200))
    asyncio.run(d.set_effect("Candle Mode", 70, 180))
    # beta34 sent 39 01 ff 40 00 0a 47 00; the issue #24 capture has D1 and an
    # extent of 1-3 in the last byte
    assert payloads(d)[-1] == "39d1ff40000a47039d"


def test_0x5b_sends_no_symphony_commands():
    """No 62 / 63 LED settings query and no 42 / 41 effects for product 91."""
    d = make_device()
    assert not d.has_ic_config
    asyncio.run(d.set_effect("Seven color cross fade", 50, 255))
    assert all(p[8] not in (0x41, 0x42, 0x62, 0x63) for p in d.sent)
