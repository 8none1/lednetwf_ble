"""SIMPLE effect speed: the state read-back must use the scale that was sent.

SIMPLE effects sent as 0x61 / 0x38 / scene_data / scene_data_v2 carry the
speed as an inverted 1-31 byte (1 = fastest). ble_devices.json declares
speed min=1 max=31 for scene_data and scene_data_v2 on every product, and
0-100 only for scene_data_v3. The 0x81 state reply echoes the byte that was
sent (byte 5, issue #99 capture), so the decode must use the same scale.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from lednetwf_ble.const import convert_speed_to_inverted_31
from lednetwf_ble.device import LEDNetWFDevice


def make_device(product_id: int, led_version: int) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=product_id)
    d._ble_version = 5
    d._led_version = led_version
    return d


def state_frame(product_id: int, effect_id: int, speed_byte: int, led_version: int) -> bytes:
    """0x81 reply for a SIMPLE device running an effect (effect ID in byte 3).

    Byte 10 is the LED version, the value deviceMinVer is compared with.
    """
    body = bytes([0x81, product_id, 0x23, effect_id, 0x23, speed_byte,
                  0xFF, 0x00, 0x00, 0x00, led_version, 0x00, 0x00])
    return body + bytes([sum(body) & 0xFF])


# (product, LED version) pairs that send the inverted 1-31 byte but are not in
# INVERTED_SPEED_PRODUCT_IDS: 0x33 below v11 (0x61 / scene_data_v2), 0x06 below
# v4, 0x44 (scene_data only), 0x27 (not in the JSON, 0x38 effects).
@pytest.mark.parametrize("product_id,led_version", [
    (0x33, 5), (0x33, 9), (0x06, 2), (0x44, 5), (0x27, 5),
])
@pytest.mark.parametrize("speed", [1, 10, 24, 50, 80, 100])
def test_inverted_speed_round_trips(product_id, led_version, speed):
    d = make_device(product_id, led_version)
    sent = convert_speed_to_inverted_31(speed)
    d._parse_state_response(state_frame(product_id, 41, sent, led_version))
    # Whatever is read back must encode to the byte the device already has,
    # so re-sending the effect does not move the speed.
    assert convert_speed_to_inverted_31(d.effect_speed) == sent


def test_80_percent_no_longer_reads_back_as_7_percent():
    d = make_device(0x33, 5)
    d._parse_state_response(state_frame(0x33, 41, 7, 5))  # 80% sends byte 7
    assert d.effect_speed == 80


def test_scene_data_v3_firmware_still_reads_percent():
    # 0x33 from v11 sends E0 02 (scene_data_v3) with speed 0-100. That
    # read-back is left as a percentage, as before.
    d = make_device(0x33, 11)
    d._parse_state_response(state_frame(0x33, 41, 80, 11))
    assert d.effect_speed == 80


def test_listed_inverted_product_unchanged():
    # 0x08 was already decoded as inverted 1-31.
    d = make_device(0x08, 5)
    d._parse_state_response(state_frame(0x08, 41, 7, 5))
    assert d.effect_speed == 80
