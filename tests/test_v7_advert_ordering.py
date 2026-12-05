"""BLE v7 state-only advert whose bytes 8-9 are both zero.

With service data present, v7 manufacturer data is the 25-byte V2 state array
from byte 1 (data[1 + c] = state content c). The app's parser
(parserWifiBleV2ColorCCTStateData, blutter asm) puts the colour value in
content 7 and the colour temperature % in content 8, so data[8] and data[9]
are rgbV and cct. Both are 0 for a light in white mode at its warm end.

The old-style "IOTBT with a 0x5Axx company ID" branch tests data[8:10] == 0 as
"product ID 0" and ran first, so such an advert came back as product 0x00,
format iotbt_5axx, and the config flow set the device up as an IOTBT lamp.
"""
from __future__ import annotations

from lednetwf_ble.protocol import parse_manufacturer_data

# Real IOTWF1BB advert (issue #119, product 0x41, BLE v7):
#   52 | 24 61 01 50 0F 00 00 | 00 | 64 | 64 ...
#        power mode .. speed type hue/sat  rgbV cct cctV
REAL_DIMMER = bytes.fromhex("52246101500F000000646400000000000000000000000000000000")

# The same frame with the colour temperature byte (data[9], content 8) at 0%:
# what a v7 CCT light sends when it is in white mode at its warmest setting.
WARM_WHITE_OFF = bytes.fromhex("52246101500F000000006400000000000000000000000000000000")
WARM_WHITE_ON = bytes.fromhex("52236101500F000000006400000000000000000000000000000000")


def test_real_frame_is_v7_state():
    result = parse_manufacturer_data({0x5A02: REAL_DIMMER}, "IOTWF1BB", has_service_data=True)
    assert result["format"] == "v7_state"


def test_warm_white_frame_is_v7_state_not_iotbt():
    for frame, power in ((WARM_WHITE_OFF, False), (WARM_WHITE_ON, True)):
        result = parse_manufacturer_data({0x5A02: frame}, "IOTWF1BB", has_service_data=True)
        assert result["format"] == "v7_state"
        # Product ID comes from service data, not a made-up 0x00
        assert result["product_id"] is None
        assert result["power_state"] is power
        assert result["brightness_percent"] == 100


def test_no_service_data_reports_no_product_id():
    # Without service data the old IOTBT-with-0x5Axx branch still parses the
    # frame (power from byte 1), but the zero in bytes 8-9 is not a product ID:
    # the same v7 light whose service data was missed from this advert would
    # otherwise be stored as IOTBT product 0x00 by the config flow (audit M23,
    # adverts_routing-01).
    for frame, power in ((WARM_WHITE_OFF, False), (WARM_WHITE_ON, True)):
        result = parse_manufacturer_data({0x5A02: frame}, "LEDnetWF02")
        assert result["format"] == "iotbt_5axx"
        assert result["product_id"] is None
        assert result["power_state"] is power
