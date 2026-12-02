"""Read-back fixes from the December 2026 final audit (B4, B5) and a pin for R6.

B4: product 0xA1 sends effects by 16-bit model number (61 <hi> <lo> <speed> 0F,
    models 100-399); its state reply was mapped through the 1-100 table of the
    0x42 products, which renamed the running effect.
B5: byte 1 of an 0x81 reply is 8 bits of the product ID. For an IOTBT device
    with a 16-bit ID the low byte could land in a family table (595 -> 83).
R6: the ring form defaults can only be written by changing a value and
    changing it back; pinned here so that the workaround keeps working.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble.const import (
    CONF_COLOR_ORDER,
    CONF_DISCONNECT_DELAY,
    CONF_LED_COUNT,
    CONF_LED_TYPE,
    DOMAIN,
    IOTBT_E0_PRODUCT_IDS,
    IOTBT_PRODUCT_IDS_AMBIGUOUS_IN_0x81,
    IOTBT_SEGMENT_PRODUCT_IDS,
    SYMPHONY_EFFECTS,
)
from lednetwf_ble.device import LEDNetWFDevice
from test_ring_led_options import integration


def state_81(product_id: int, mode: int, sub_mode: int, value1: int = 0x32,
             r: int = 0x64, g: int = 0, b: int = 0) -> bytes:
    """A 14-byte 0x81 reply with a valid checksum."""
    body = bytes([0x81, product_id, 0x23, mode, sub_mode, value1, r, g, b, 0x00, 0x03, 0x00, 0x5A])
    return body + bytes([sum(body) & 0xFF])


def make(product_id: int, name: str = "LEDnetWF02") -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", name, product_id=product_id)
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet))
        return True

    d._send_command = fake_send
    return d


# ----- B4 -----

def test_a1_effect_mode_reply_keeps_the_effect_that_was_set():
    d = make(0xA1)
    asyncio.run(d.set_effect("Effect 157", speed=50))
    assert d.effect == "Effect 157"
    # Effect mode (0x25) with effect byte 5: the 0x42 table calls that "Effect 5"
    d._parse_state_response(state_81(0xA1, 0x25, 0x05))
    assert d.effect == "Effect 157"


def test_a1_effect_mode_reply_does_not_invent_an_effect():
    d = make(0xA1)
    assert d.effect is None
    d._parse_state_response(state_81(0xA1, 0x25, 0x05))
    assert d.effect is None


def test_a3_effect_mode_reply_still_names_the_effect():
    """0x42 products are unchanged: the reply's effect byte is the 1-100 ID."""
    d = make(0xA3)
    d._parse_state_response(state_81(0xA3, 0x25, 0x05))
    assert d.effect == SYMPHONY_EFFECTS[5]


# ----- B5 -----

def test_ambiguous_set_is_the_low_bytes_that_land_in_a_family_table():
    """16-bit IDs matched by the app's launchers whose low byte is a listed 8-bit ID."""
    collisions = {595: 83, 598: 86, 616: 104, 617: 105, 619: 107, 599: 87, 600: 88, 612: 100}
    for wide, low in collisions.items():
        assert wide & 0xFF == low
        assert wide not in IOTBT_SEGMENT_PRODUCT_IDS and wide not in IOTBT_E0_PRODUCT_IDS
        assert low in IOTBT_SEGMENT_PRODUCT_IDS or low in IOTBT_E0_PRODUCT_IDS
    assert IOTBT_PRODUCT_IDS_AMBIGUOUS_IN_0x81 == frozenset(collisions.values())


@pytest.mark.parametrize("low_byte", sorted(IOTBT_PRODUCT_IDS_AMBIGUOUS_IN_0x81))
def test_iotbt_does_not_take_an_ambiguous_8_bit_id_from_0x81(low_byte):
    d = make(0, name="IOTBT253")
    d._parse_state_response(state_81(low_byte, 0x61, 0x23))
    assert d.advertised_product_id is None
    assert d._is_iotbt_segment is False
    assert not d.is_iotbt_e0


def test_iotbt_product_595_is_not_routed_as_segment_product_83():
    d = make(0, name="IOTBT253")
    d._parse_state_response(state_81(595 & 0xFF, 0x61, 0x23))
    assert not d.is_iotbt_segment


@pytest.mark.parametrize("product_id", [121, 170, 173])
def test_iotbt_still_takes_an_unambiguous_id_from_0x81(product_id):
    """Segment products with no 16-bit twin keep the routing added in beta33."""
    d = make(0, name="IOTBT6BA")
    d._parse_state_response(state_81(product_id, 0x61, 0x23))
    assert d.advertised_product_id == product_id
    assert d.is_iotbt_segment


def test_ea81_still_gives_the_16_bit_id():
    d = make(0, name="IOTBT253")
    d._parse_device_state2_response(bytes.fromhex(
        "ea 81 01 02 53 0a 23 25 6f 32 f0 70 e4 64 00 64 05 00 3c ff ff ff ff 01 00 00 00"
    ))
    assert d.advertised_product_id == 595
    assert not d.is_iotbt_segment


@pytest.mark.parametrize("product_id", [83, 0x1D, 0xA3])
def test_non_iotbt_names_are_unchanged(product_id):
    d = make(product_id)
    d._parse_state_response(state_81(product_id, 0x61, 0x23))
    assert d.advertised_product_id == product_id


# ----- R6 -----

DEFAULT_OPTIONS = {
    CONF_DISCONNECT_DELAY: 30,
    CONF_LED_COUNT: 60,
    CONF_LED_TYPE: 1,      # RingLedType.WS2812B
    CONF_COLOR_ORDER: 2,   # ColorOrder.GRB
}


def _save(device: LEDNetWFDevice, options: dict) -> None:
    entry = MagicMock()
    entry.entry_id = "ring"
    entry.options = options
    entry.data = {"product_id": device.product_id}
    hass = MagicMock()
    hass.data = {DOMAIN: {"ring": device}}
    asyncio.run(integration.async_options_updated(hass, entry))


@pytest.mark.parametrize("product_id", [0x53, 0x1D])
def test_ring_defaults_are_written_by_changing_a_value_and_changing_it_back(product_id):
    """Known limit (audit R6): saving the untouched defaults writes nothing.

    The form cannot tell "left alone" from "wants the defaults", and a ring is
    not asked for its settings, so the defaults are the baseline. Changing a
    value, saving, then restoring it writes the defaults.
    """
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=product_id)
    d.set_led_settings = AsyncMock(return_value=True)
    integration._seed_ring_led_settings(d, {CONF_DISCONNECT_DELAY: 30})

    _save(d, dict(DEFAULT_OPTIONS))
    d.set_led_settings.assert_not_called()

    _save(d, {**DEFAULT_OPTIONS, CONF_LED_COUNT: 61})
    d.set_led_settings.assert_awaited_once_with(61, 1, 2, 1)

    _save(d, dict(DEFAULT_OPTIONS))
    assert d.set_led_settings.await_count == 2
    d.set_led_settings.assert_awaited_with(60, 1, 2, 1)
