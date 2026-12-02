"""IOTBT segment LED settings: the LED count is 16-bit big-endian on the wire.

App builders (blutter asm):
  buildEffectLengthHEXCommand  (command_protocol_lib/wifi&ble/symphony2.0_E1.dart)
      E1 08 <FF> <len_hi> <len_lo> <4 x packed colour> <last>
  buildLEDSettingsCommand      (command_protocol_lib/wifi&ble/common2.0_E0.dart)
      E0 14 01 00 <points_hi> <points_lo> <segments> 00
The integration clamped the count to 255 and left the high byte at 00.
"""
from __future__ import annotations

from lednetwf_ble import protocol


def preview(leds: int, segments: int) -> str:
    return bytes(protocol.build_iotbt_segment_led_settings_command(leds, segments))[-14:].hex()


def commit(leds: int, segments: int) -> str:
    return bytes(protocol.build_iotbt_segment_led_commit_command(leds, segments))[-8:].hex()


def test_counts_up_to_255_are_byte_identical_to_the_issue_83_capture():
    # E0 14 01 00 00 3C 01 00 is the #83 capture for 60 LEDs / 1 segment
    assert commit(60, 1) == "e014010000" "3c" "0100"
    assert preview(60, 1) == "e108ff00" "3c" "00643c6478640000" "01"
    assert commit(255, 3) == "e014010000" "ff" "0300"
    assert preview(255, 3) == "e108ff00" "ff" "00643c6478640000" "03"


def test_count_above_255_uses_the_high_byte():
    # 300 = 0x012C
    assert commit(300, 2) == "e0140100" "012c" "0200"
    assert preview(300, 2) == "e108ff" "012c" "00643c6478640000" "02"


def test_count_is_clamped_to_16_bits():
    assert commit(70000, 1) == "e0140100" "ffff" "0100"
    assert commit(0, 1) == "e0140100" "0001" "0100"
