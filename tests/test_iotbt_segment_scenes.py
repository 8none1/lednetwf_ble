"""IOTBT segment scene templates against the issue #139 capture.

Issue #139 (IOTBTD82, Zengge "BT SPI LED Controller") captured the app's write for
every one of the 46 built-in scenes, tapped one by one with the scene names read
from the app. Each payload below is the app's E1 01 write for the scene at that
position in const.IOTBT_SEGMENT_EFFECTS. The earlier #83 capture had the Festival
tab (25-36) paired with names four places out, so these pin the corrected pairing.
"""
from __future__ import annotations

import pytest

from lednetwf_ble.const import IOTBT_SEGMENT_EFFECTS
from lednetwf_ble.protocol import build_iotbt_segment_effect_command

# Header is 8 bytes (00 seq 80 00 len_hi len_lo len+1 cmd); payload follows.
HEADER_LEN = 8

APP_SCENE_PAYLOADS = {
    1: "e1010064010001645000a100000004a158de61a13c6464a168e464a1966464",
    2: "e1010064030001645000a100000005a10c6464a11e6464a15a6464a16ce464a1966464",
    3: "e1010064140001644100a100000003a1506464a15d6464a1876464",
    4: "e1010064050001645000a100000004a1856464a196e450a16bd864a159e464",
    5: "e1010064020201645000a100000007a1006464a10f6464a11e6464a13c6464a15a6464a1786464a188e464",
    6: "e1010064090001645000a100000004a11ce464a19a6364a1aa6464a164e464",
    7: "e1010064020001645000a100000002a146e364a165e464",
    8: "e1010064030001645000a100000002a15a3764a1000064",
    9: "e1010064080001642800a100000003a1006464a10fe464a11e6464",
    10: "e1010064060001645000a100000003a11c6464a1136464a1a86464",
    11: "e1010064030001645000a100000003a15ae464a1676464a163ac64",
    12: "e1010064060001645000a100000002a15ce464a14ce464",
    13: "e10100640c0101643c00a100000002a167e464a182e464",
    14: "e1010064090001645000a100000002a13ce464a12d6464",
    15: "e1010064020001645000a100000003a170e464a15fe464a147e464",
    16: "e1010064120101645000a100000005a1226464a109e464a15de464a18c6464a1000064",
    17: "e1010064160001645000a100000003a1646464a14f6464a13ce464",
    18: "e1010064160001645000a100000003a110e264a11e6464a1016464",
    19: "e1010064140002644100a100000004a118e464a103e364a1a26464a186e464",
    20: "e1010064130001645000a100000003a11de364a1105f64a1006464",
    21: "e10100640d0201643c00a100000002a11e6464a1000064",
    22: "e10100640b0001645000a100000002a1000064a1646464",
    23: "e1010064110101645000a100000002a11a6464a1000064",
    24: "e1010064100001645000a100000006a1006464a11e6464a13c6464a15a6464a1946464a1000064",
    25: "e1010064030001645000a100000005a1006464a119e464a13be464a166e464a1856464",
    26: "e1010064660001645000a100000004a1006464a1000064a13c6464a1000064",
    27: "e1010064150001645000a100000005a159e464a1436464a10be464a186e464a179e464",
    28: "e1010064650001645000a100000004a1006464a10c6464a17ce464a145e464",
    29: "e1010064080001642800a100000002a1aa6464a191e464",
    30: "e1010064060001645000a100000004a11de464a10de464a161e464a18be464",
    31: "e1010064020001645000a100000003a1a06464a1a41564a188e464",
    32: "e1010064090001645000a100000003a152e464a139e464a1286464",
    33: "e10100640a0001643200a100000002a1686464a15ee464",
    34: "e1010064030001645000a100000003a1006464a11e6464a19d6464",
    35: "e1010064070001645000a100000008a1076464a1076464a120e464a120e464a1436464a1436464a165e464a165e464",
    36: "e1010064060001645000a100000005a13ce464a1146464a1006464a18e6464a16ce464",
    37: "e1010064090001645000a100000003a1446464a157e450a11ee064",
    38: "e1010064010001645000a100000004a190df64a19fdc64a16c6464a1636464",
    39: "e10100640f0001645000a100000003a1a2e464a1006464a18be464",
    40: "e10100640a0001643200a100000003a12f6464a11ae464a10de464",
    41: "e10100640f0001645000a100000005a10e6464a1226464a1506464a175e464a1916464",
    42: "e10100640a0001643200a100000005a11c6464a10de464a1a6e464a1936464a18a6464",
    43: "e1010064060001645000a100000008a1236464a1236464a13fe464a13fe464a13fe464a15be464a15be464a15be464",
    44: "e1010064120001645000a100000004a187e464a19ae464a15de464a16e6464",
    45: "e10100640e0001643200a100000002a1006464a173e464",
    46: "e1010064040101645000a100000002a1006464a173e464",
}


def test_every_captured_effect_has_a_payload():
    # 1-46 are the captured scenes. 47 onwards come from the vendor app's preset
    # table and are covered by tests/test_iotbt_segment_app_scenes.py.
    assert set(APP_SCENE_PAYLOADS) == {eid for eid in IOTBT_SEGMENT_EFFECTS if eid <= 46}
    assert set(APP_SCENE_PAYLOADS) == set(range(1, 47))


@pytest.mark.parametrize("effect_id", sorted(APP_SCENE_PAYLOADS))
def test_scene_matches_app_payload(effect_id):
    expected = bytes.fromhex(APP_SCENE_PAYLOADS[effect_id])
    speed = expected[8]  # speed is caller-supplied, take it from the capture
    packet = build_iotbt_segment_effect_command(effect_id, speed=speed)
    assert packet[7] == 0x0B
    assert bytes(packet[HEADER_LEN:]) == expected


def test_festival_names_follow_issue_139():
    # Spot checks that are obvious by colour: Christmas 2 is red/white/green/white,
    # Valentines Day is pink/magenta.
    christmas_2 = bytes(build_iotbt_segment_effect_command(26, speed=80))[HEADER_LEN:]
    assert IOTBT_SEGMENT_EFFECTS[26] == "Christmas 2"
    assert christmas_2.hex().endswith("a1006464a1000064a13c6464a1000064")
    valentines = bytes(build_iotbt_segment_effect_command(29, speed=40))[HEADER_LEN:]
    assert IOTBT_SEGMENT_EFFECTS[29] == "Valentines Day"
    assert valentines.hex().endswith("a1aa6464a191e464")


@pytest.mark.parametrize("brightness, expected", [(20, 0x14), (100, 0x64), (0, 0x01), (150, 0x64)])
def test_scene_brightness_goes_in_byte_3(brightness, expected):
    # Issue #139: byte 3 of E1 01 is scene brightness, confirmed by eye.
    payload = bytes(build_iotbt_segment_effect_command(11, speed=80, brightness=brightness))[HEADER_LEN:]
    assert payload[3] == expected
    # Everything else is the app's Iceland Blue template unchanged.
    app = bytes.fromhex(APP_SCENE_PAYLOADS[11])
    assert payload[:3] == app[:3] and payload[4:] == app[4:]
