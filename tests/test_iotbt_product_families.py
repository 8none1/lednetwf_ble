"""IOTBT command family chosen from the advertised product ID.

The IDs here mirror the vendor app's launcher match lists (see the comments on
IOTBT_E0_PRODUCT_IDS and IOTBT_SEGMENT_PRODUCT_IDS in const.py). They are
written out again on purpose, so that an ID dropped from or moved between the
sets in const.py fails a test.
"""
from __future__ import annotations

from itertools import combinations
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.const import (
    IOTBT_E0_PRODUCT_IDS,
    IOTBT_EFFECT_COUNT_BY_PRODUCT,
    IOTBT_SEGMENT_PRODUCT_IDS,
    IOTBT_SEGMENT_WHITE_PRODUCT_IDS,
    IOTBT_V3_PRODUCT_IDS,
)
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
# IOTBTC68 advert (issue #114) used as the template: bytes 8-9 product ID,
# byte 13 flags2.
ADV_TEMPLATE = bytes.fromhex("80070865F0065C6800AA210A0107")

# voiceControlPage / voiceControlIIPage / voiceControlSymphonyPage
E0_CONFIRMED = (100, 197, 253)
E0_ON_TEST = (134,)  # issue #137, moved from v3 provisionally
E0_FROM_LAUNCHER = (
    87, 88, 132, 195, 203, 224, 231, 232,
    245, 252, 257, 514, 519, 527, 528, 541, 552, 553, 554, 557, 576, 577, 579,
    580, 586,
)
# symphonyTabBarsPage (LightStripLauncher)
SEGMENT_CONFIRMED = (121, 170, 173)
SEGMENT_FROM_LAUNCHER = (
    83, 86, 101, 103, 104, 105, 106, 107, 110, 119, 133, 171, 175, 181, 183, 184,
    188, 193,
    182, 242, 243, 520, 530, 533, 539, 556, 558, 559, 560, 563, 578, 602, 604, 609,
)
# Not in any family set: inferred membership only (223, 2456, 594, 595, 624,
# 636), the curtain-launcher products 194 and 605, and 174 (strip launcher but
# curtain protocol).
HELD_BACK = (223, 2456, 594, 595, 624, 636, 194, 605, 174)

# flags2 with bit 0x08 clear and set: the heuristic says "telink" and segment.
FLAGS2_VALUES = (0x05, 0x0D)


def advert(product_id: int, flags2: int) -> bytes:
    out = bytearray(ADV_TEMPLATE)
    out[8] = (product_id >> 8) & 0xFF
    out[9] = product_id & 0xFF
    out[13] = flags2
    return bytes(out)


def iotbt_device(product_id: int, flags2: int) -> LEDNetWFDevice:
    device = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBTABC", product_id=0x00)
    device.update_from_advertisement({}, {SERVICE_UUID_5A00: advert(product_id, flags2)})
    return device


@pytest.mark.parametrize("flags2", FLAGS2_VALUES)
@pytest.mark.parametrize("product_id", E0_FROM_LAUNCHER)
def test_voice_control_products_route_to_e0(product_id, flags2):
    device = iotbt_device(product_id, flags2)
    assert device.advertised_product_id == product_id
    assert device.is_iotbt_e0 is True
    assert device.is_iotbt_segment is False
    assert device.is_iotbt_v3 is False
    assert device.effect_type == EffectType.IOTBT_E0


@pytest.mark.parametrize("flags2", FLAGS2_VALUES)
@pytest.mark.parametrize("product_id", SEGMENT_FROM_LAUNCHER)
def test_light_strip_products_route_to_segment(product_id, flags2):
    device = iotbt_device(product_id, flags2)
    assert device.advertised_product_id == product_id
    assert device.is_iotbt_segment is True
    assert device.is_iotbt_e0 is False
    assert device.is_iotbt_v3 is False
    assert device.effect_type == EffectType.IOTBT_SEGMENT
    # The fixed white channel stays a product 170 feature.
    assert device.has_segment_white is False


@pytest.mark.parametrize("product_id", E0_FROM_LAUNCHER + SEGMENT_FROM_LAUNCHER)
def test_repeated_adverts_keep_the_family(product_id):
    device = iotbt_device(product_id, 0x05)
    before = (device.is_iotbt_e0, device.is_iotbt_segment, device.effect_type)
    for flags2 in (0x0D, 0x05, 0x2A):
        device.update_from_advertisement(
            {}, {SERVICE_UUID_5A00: advert(product_id, flags2)}
        )
        assert (device.is_iotbt_e0, device.is_iotbt_segment, device.effect_type) == before


@pytest.mark.parametrize("product_id", HELD_BACK)
def test_unlisted_products_still_follow_flags2(product_id):
    # No change for a device whose advertised ID is not listed.
    assert iotbt_device(product_id, 0x0D).is_iotbt_segment is True
    device = iotbt_device(product_id, 0x05)
    assert device.is_iotbt_segment is False
    assert device.is_iotbt_e0 is False
    assert device.is_iotbt_v3 is False
    assert device.effect_type == EffectType.IOTBT


@pytest.mark.parametrize("override", ["telink", "segment", "v3"])
@pytest.mark.parametrize("product_id", (87, 514, 83, 609))
def test_manual_override_beats_the_new_ids(product_id, override):
    device = iotbt_device(product_id, 0x05)
    device.set_iotbt_protocol_override(override)
    assert device.is_iotbt_e0 is False
    assert device.is_iotbt_segment is (override == "segment")
    assert device.is_iotbt_v3 is (override == "v3")


def test_family_sets_hold_exactly_the_expected_ids():
    assert IOTBT_E0_PRODUCT_IDS == frozenset(E0_CONFIRMED + E0_ON_TEST + E0_FROM_LAUNCHER)
    assert IOTBT_SEGMENT_PRODUCT_IDS == frozenset(SEGMENT_CONFIRMED + SEGMENT_FROM_LAUNCHER)


def test_family_sets_are_disjoint():
    families = {
        "e0": IOTBT_E0_PRODUCT_IDS,
        "segment": IOTBT_SEGMENT_PRODUCT_IDS,
        "v3": IOTBT_V3_PRODUCT_IDS,
    }
    for (name_a, a), (name_b, b) in combinations(families.items(), 2):
        assert not (a & b), f"{name_a} and {name_b} share {sorted(a & b)}"
    # Products with their own 0xE0 0x02 effect count are on the default
    # (curtain-light, "telink") family, so they belong to none of the sets.
    for ids in families.values():
        assert not (ids & set(IOTBT_EFFECT_COUNT_BY_PRODUCT))
        assert not (ids & set(HELD_BACK))
    assert IOTBT_SEGMENT_WHITE_PRODUCT_IDS <= IOTBT_SEGMENT_PRODUCT_IDS


@pytest.mark.parametrize("product_id", (257, 514, 586, 520, 609, 2456))
def test_advertised_product_id_is_parsed_as_16_bit(product_id):
    parsed = protocol.parse_service_data(advert(product_id, 0x05))
    assert parsed["advertised_product_id"] == product_id
    # The low byte alone must not be what gets looked up: 514 is 0x0202, and
    # product 2 is not in any family set.
    assert iotbt_device(product_id, 0x05).advertised_product_id == product_id


@pytest.mark.parametrize(
    "product_id",
    sorted(IOTBT_E0_PRODUCT_IDS | IOTBT_SEGMENT_PRODUCT_IDS | IOTBT_V3_PRODUCT_IDS),
)
@pytest.mark.parametrize("flags2", FLAGS2_VALUES)
def test_non_iotbt_device_with_a_listed_id_is_untouched(product_id, flags2):
    # Named (non-IOTBT) devices resolve their capabilities from the same
    # numeric product IDs, for example Symphony_Line 0xAA. The family sets
    # must only ever be consulted for IOTBT devices (product_id 0x00).
    device = LEDNetWFDevice(
        MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02AABB", product_id=product_id
    )
    effect_type_before = device.effect_type
    device.update_from_advertisement({}, {SERVICE_UUID_5A00: advert(product_id, flags2)})
    assert device.is_iotbt is False
    assert device.is_iotbt_e0 is False
    assert device.is_iotbt_segment is False
    assert device.is_iotbt_v3 is False
    assert device.has_segment_white is False
    assert device.effect_type == effect_type_before
    assert device.effect_type not in (
        EffectType.IOTBT, EffectType.IOTBT_SEGMENT, EffectType.IOTBT_E0
    )
