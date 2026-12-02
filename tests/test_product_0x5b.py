"""Product 0x5B (91) is typed as the app database has it: an addressable Symphony product.

The app database (Dazzle Bright, DB v43) gives 91 the same row as 121 and 170:
category hc3, protocols common / common1_0 / common2_0 / symphonyE1, state
protocol wifibleSymphony, IC settings. It used to be a SIMPLE strip with
candle mode, an entry copied from the v1 integration's model_0x5b.py, which
was chosen by manufacturer data byte 0 and not by product ID.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

from lednetwf_ble.const import INVERTED_SPEED_PRODUCT_IDS, get_device_capabilities
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

SAME_KEYS = ("has_rgb", "has_ww", "has_cw", "effect_type", "has_segments", "has_ic_config", "has_bg_color")


def make_device(product_id: int = 0x5B) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=product_id)
    d._ble_version = 5
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    return d


def test_0x5b_has_the_capabilities_of_product_170():
    caps_5b = get_device_capabilities(0x5B)
    caps_aa = get_device_capabilities(0xAA)
    assert {k: caps_5b.get(k) for k in SAME_KEYS} == {k: caps_aa.get(k) for k in SAME_KEYS}
    assert caps_5b["effect_type"] == EffectType.SYMPHONY


def test_0x5b_effect_list_and_options():
    d = make_device()
    assert not d.has_candle_mode
    assert not d.uses_0x38_effects
    assert d.has_ic_config
    assert "Candle Mode" not in d.effect_list
    assert d.effect_list == make_device(0xAA).effect_list
    assert 0x5B not in INVERTED_SPEED_PRODUCT_IDS


def test_0x5b_commands():
    d = make_device()
    asyncio.run(d.turn_on())
    assert d.sent[-1][8:10] == bytes.fromhex("3b 23")
    asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert d.sent[-1][8:13] == bytes.fromhex("3b a1 00 64 64")   # was 31 ff 00 00 ...
    asyncio.run(d.set_effect("Effect 5", speed=50, brightness=255))
    assert d.sent[-1][8:12] == bytes.fromhex("42 05 32 64")      # was 38 ...
