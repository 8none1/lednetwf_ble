"""0x42 Symphony effect speed read-back: the 81 reply echoes the percent sent (0xA3, 2 Dec 2026)."""
import pytest
from unittest.mock import MagicMock

from lednetwf_ble.device import LEDNetWFDevice

# Real 0x81 replies from LEDnetWF0200A362D9AB after `42 05 <speed> 4e`.
REPLIES = {
    50: "81a3232505324e00000003005a4e",
    90: "81a32325055a4e00000003005a76",
    10: "81a32325050a4e00000003005a26",
}


@pytest.mark.parametrize("speed", [50, 90, 10])
def test_speed_reads_back_as_sent(speed):
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:62:D9:AB", "LEDnetWF0200A362D9AB", product_id=0xA3)
    d._parse_state_response(bytes.fromhex(REPLIES[speed]))
    assert d.effect is not None
    assert d.effect_speed == speed
    assert d.brightness == int(78 * 255 / 100)
