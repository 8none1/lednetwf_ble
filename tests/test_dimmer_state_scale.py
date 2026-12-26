"""Dimmer state replies: the brightness field is scaled by state protocol.

Products 23, 33 and 65 declare `wifibleBrightness` below LED version 4 and
`wifibleLightStandardV2` from 4 (`ble_devices.json`), and the two protocols
put the brightness on different scales.

Issue #214, product 0x41 at LED version 3, is the capture for the older
protocol. The frames below are from the reporter's log: Home Assistant asked
for 76 and then 102 out of 255, the integration sent 30% and 40%, and the
replies carry 38 and 51, which is the percentage on a 0-127 field. Read as
0-255 the slider fell to half a second after every change.

Issue #119, the same product at LED version 4, is the capture for the newer
protocol: brightness commands of 77, 57 and 100 percent came back as 0x4D,
0x39 and 0x64, the percentage unchanged. That device answers with an EA 81
reply, parsed elsewhere, so a 14-byte reply from a device on the newer
protocol has never been seen and keeps the 0-255 reading.

The vendor app reads the byte as 0-255 whatever the product and version
(`parserWifiBleLightDIMState`, Dazzle Bright
`default_state_prootocol_parser.dart:7548`), which matches neither capture.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from lednetwf_ble.device import LEDNetWFDevice

# Issue #214, LED version 3 (byte 10 = 0x03), brightness byte 6.
# Sent 30% (HA 76/255), replied 0x26 = 38.
DIM_V3_30PCT = bytes.fromhex("8141236100012600000003000F7F")
# Sent 40% (HA 102/255), replied 0x33 = 51.
DIM_V3_40PCT = bytes.fromhex("8141236100013300000003000F8C")
# The same frame shape with LED version 4 in byte 10, brightness byte 0x26.
DIM_V4_SHAPE = bytes.fromhex("8141236100012600000004000F80")


def make_dimmer(product_id: int = 0x41) -> LEDNetWFDevice:
    return LEDNetWFDevice(
        MagicMock(), "E4:98:BB:0F:0B:00", "LEDnetWF020041F80F0B", product_id=product_id
    )


# ----- the scale helper -----


@pytest.mark.parametrize("product_id", [23, 33, 65])
def test_every_dimmer_is_0_127_below_version_4(product_id):
    dimmer = make_dimmer(product_id)
    dimmer._led_version = 3
    assert dimmer._dimmer_state_scale() == 127


@pytest.mark.parametrize("product_id", [23, 33, 65])
def test_every_dimmer_keeps_0_255_from_version_4(product_id):
    dimmer = make_dimmer(product_id)
    dimmer._led_version = 4
    assert dimmer._dimmer_state_scale() == 255


def test_an_unknown_version_takes_the_older_protocol():
    # The database gives wifibleBrightness from version 0, so a device that
    # has not said which version it runs is read as the older protocol. A
    # 0x81 reply carries the version in byte 10 and sets it before the
    # brightness is parsed, so this only covers a device seen no other way.
    dimmer = make_dimmer()
    assert dimmer.led_version is None
    assert dimmer._dimmer_state_scale() == 127


def test_a_product_outside_the_database_keeps_0_255():
    dimmer = make_dimmer()
    dimmer._product_id = 0xEE
    assert dimmer._dimmer_state_scale() == 255


# ----- the reporter's frames -----


def test_30_percent_reads_back_as_the_brightness_asked_for():
    dimmer = make_dimmer()
    dimmer._parse_state_response(DIM_V3_30PCT)
    assert dimmer.led_version == 3
    assert dimmer.brightness == 76
    assert dimmer.rgb_color is None
    assert dimmer.effect is None


def test_40_percent_reads_back_as_the_brightness_asked_for():
    dimmer = make_dimmer()
    dimmer._parse_state_response(DIM_V3_40PCT)
    assert dimmer.brightness == 102


def test_a_dark_dimmer_stays_at_zero():
    dark = bytes.fromhex("8141236100010000000003000F59")
    dimmer = make_dimmer()
    dimmer._parse_state_response(dark)
    assert dimmer.brightness == 0


def test_full_brightness_does_not_overflow():
    # 0x7F is the top of the field on this protocol.
    full = bytes.fromhex("8141236100017F00000003000FD8")
    dimmer = make_dimmer()
    dimmer._parse_state_response(full)
    assert dimmer.brightness == 255


def test_the_newer_protocol_is_left_alone():
    dimmer = make_dimmer()
    dimmer._parse_state_response(DIM_V4_SHAPE)
    assert dimmer.led_version == 4
    assert dimmer.brightness == 38
