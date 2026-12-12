"""Ollny RGBW fairy lights (IOTBT226, product 134, firmware 0x31, 16 zones).

Hex is from two Ollny app captures (Android HCI snoop logs) and from direct
writes confirmed on the device.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.const import (
    IOTBT_E0_EFFECTS,
    IOTBT_E0_ZONE_EFFECTS,
    IOTBT_E0_WHITE_SCENE_IDS,
)
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
# IOTBT226 service data: sta 0x5B, product 0x0086, fw 0x31, flags2 0x00.
ADV_IOTBT226 = bytes.fromhex("5B070865F0614226008631080100")


def body(packet: bytearray) -> str:
    return bytes(packet[8:]).hex()


def make_device() -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:61:42:26", "IOTBT226", product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_IOTBT226})
    return d


def test_routed_to_e0_with_white_scenes():
    d = make_device()
    assert d.advertised_product_id == 134
    assert d.is_iotbt_e0
    assert d.effect_type == EffectType.IOTBT_E0
    names = d.effect_list
    for eid in IOTBT_E0_WHITE_SCENE_IDS:
        assert IOTBT_E0_EFFECTS[eid] in names


# The app's own white page: warm is cct 0, cool is cct 100, the level in cctV.
@pytest.mark.parametrize("level,payload", [
    (100, "e00100c100000000640000140000"),   # warm white
    (51, "e00100c100000000330000140000"),
])
def test_warm_white_matches_app(level, payload):
    assert body(protocol.build_iotbt_e0_white_command(level)) == payload


def test_white_scenes_are_the_captured_bytes():
    captured = {
        "Gentle Candlelight": "e12100640200015027000000000000010000000064",
        "Moonlight Trail": "e121006412000150250000000000000200000000640000640000",
        "Quiet Time": "e12100640d01010513000000000000010000000064",
        "Warm Afterglow": "e12100640f000164140000000000000200000000640000640000",
    }
    by_name = {name: eid for eid, name in IOTBT_E0_EFFECTS.items()}
    for name, payload in captured.items():
        eid = by_name[name]
        assert body(protocol.build_iotbt_e0_effect_command(eid, product_id=134)) == payload



GREEN_RED_16 = "".join(
    f"{i:02x}" + ("3c6464" if i % 2 else "006464") + "000000" for i in range(1, 17)
)


# Effect names are the vendor app's CmdSmearSingleEffectType; the bytes are
# the Ollny capture, one tap on each of the page's seven animation buttons.
@pytest.mark.parametrize("animation,speed,header", [
    ("loop_right", 75, "ec1301130000000000000000" + "4b10"),
    ("loop_right", 100, "ec1301130000000000000000" + "6410"),
    ("loop_right", 11, "ec1301130000000000000000" + "0b10"),
    ("loop_left", 11, "ec1301140000000000000000" + "0b10"),
    ("marquee_left", 11, "ec1301150000000000000000" + "0b10"),
    ("marquee_right", 11, "ec1301160000000000000000" + "0b10"),
    ("back_and_forth", 11, "ec1301170000000000000000" + "0b10"),
    ("blink", 11, "ec1301180000000000000000" + "0b10"),
    ("breath", 11, "ec1301190000000000000000" + "0b10"),
])
def test_smear_matches_capture(animation, speed, header):
    colours = [(0, 255, 0), (255, 0, 0)] * 8
    pkt = protocol.build_iotbt_e0_smear_command(
        colours, IOTBT_E0_ZONE_EFFECTS[animation], speed
    )
    assert body(pkt) == header + GREEN_RED_16
    assert bytes(pkt[2:8]).hex() == "8000007e7f0a"


def test_smear_white_zone_is_cctv():
    # Lit every zone pure warm white on the device.
    pkt = protocol.build_iotbt_e0_smear_command([(0, 0, 0, 255)] * 16)
    entries = body(pkt)[28:]
    assert entries == "".join(f"{i:02x}000000006400" for i in range(1, 17))


def test_smear_off_zone_is_all_zero():
    pkt = protocol.build_iotbt_e0_smear_command([(255, 0, 0), (0, 0, 0)])
    assert body(pkt).endswith("01006464000000" + "02000000000000")


def test_smear_brightness_scales_colour_and_white():
    pkt = protocol.build_iotbt_e0_smear_command([(255, 0, 0, 255)], brightness=50)
    assert body(pkt).endswith("01006432003200")


def test_device_rejects_unknown_animation():
    import asyncio

    d = make_device()
    d._send_command = MagicMock()
    assert asyncio.run(d.set_zones([(255, 0, 0)], effect="spin")) is False
    d._send_command.assert_not_called()


# Static paint (E1 23). M1 is byte-identical to the app's last preview write.
PAINT_HEADER = "e123011a0000640010"
FIXED_HEADER = "ec13011a00000000000000004b10"
# Packet B from issue #155: every zone warm white at 100, EC 13 fixed. Written
# from nRF Connect, the zones held still, survived power off/on, and lit pure
# warm white.
FIXED_RED_GREEN = (
    "ec13011a00000000000000004b1001006464000000023c646400000003006464000000043c"
    "646400000005006464000000063c646400000007006464000000083c6464000000090064"
    "640000000a3c64640000000b0064640000000c3c64640000000d0064640000000e3c6464"
    "0000000f006464000000103c6464000000"
)
FIXED_WHITE_100 = (
    "ec13011a00000000000000004b100100000000640002000000006400030000000064000400"
    "000000640005000000006400060000000064000700000000640008000000006400090000"
    "000064000a0000000064000b0000000064000c0000000064000d0000000064000e000000"
    "0064000f00000000640010000000006400"
)
OFF = "00" * 7


def test_paint_matches_capture():
    colours = [(255, 0, 0), (255, 128, 0), (255, 255, 0), (0, 255, 0),
               (0, 255, 255), (0, 0, 255), (0, 0, 0)] + [(0, 0, 0)] * 9
    pkt = protocol.build_iotbt_e0_paint_command(colours)
    expected = (
        PAINT_HEADER
        + "00006464000000" + "000f6464000000" + "001e6464000000" + "003c6464000000"
        + "005a6464000000" + "00786464000000" + OFF * 10
    )
    assert body(pkt) == expected
    assert bytes(pkt[2:8]).hex() == "800000797a0a"


def test_paint_short_list_repeats_and_white():
    pkt = protocol.build_iotbt_e0_paint_command([(255, 0, 0), (0, 255, 0)])
    assert body(pkt) == PAINT_HEADER + ("00006464000000" + "003c6464000000") * 8
    pkt = protocol.build_iotbt_e0_paint_command([(0, 0, 0, 255)])
    assert body(pkt) == PAINT_HEADER + "00000000006400" * 16   # pure warm white on the device


def _sent(d) -> list[str]:
    return [body(call.args[0]) for call in d._send_command.call_args_list]


def _zoned(d) -> list[str]:
    # set_zones sends the payload without a transport header, so that a frame
    # too long for one write is split the way the app splits it (issue #191).
    return [bytes(call.args[0]).hex() for call in d._send_command_segmented.call_args_list]


def test_static_zone_colours_use_fixed():
    import asyncio
    from unittest.mock import AsyncMock

    d = make_device()
    d._send_command_segmented = AsyncMock(return_value=True)
    assert asyncio.run(d.set_zones([(255, 0, 0), (0, 255, 0)]))
    # Two colours repeat along 16 zones: packet A of issue #155 (red/green
    # alternating, fixed), which held still on the string.
    assert _zoned(d)[0] == FIXED_RED_GREEN
    assert d._send_command_segmented.call_args_list[0].kwargs["cmd_family"] == 0x0A
    assert asyncio.run(d.set_zones([(255, 0, 0)], effect="breath", speed=11))
    # An animation fills every zone too: the app has one EC 13 builder for all
    # eight effects and never sends a short list (issue #191). This controller
    # reports 16 points, so one red becomes 16 red entries, speed 0x0b.
    frame = _zoned(d)[1]
    assert frame.startswith("ec1301190000000000000000" + "0b10")
    assert len(bytes.fromhex(frame)) == 14 + 16 * 7
    entries = [bytes.fromhex(frame)[14 + i * 7:14 + (i + 1) * 7] for i in range(16)]
    assert [e[0] for e in entries] == list(range(1, 17))
    assert len({e[1:] for e in entries}) == 1


def test_white_mode_on_134_is_fixed_white():
    import asyncio
    from unittest.mock import AsyncMock

    d = make_device()
    assert d.has_e0_white
    d._send_command = AsyncMock(return_value=True)
    assert asyncio.run(d.set_white(255))
    assert _sent(d)[0] == FIXED_WHITE_100


def test_action_effect_lists_agree():
    # services.yaml, both strings files and the code offer the same effects.
    import json
    from pathlib import Path

    import yaml

    pkg = Path(__file__).resolve().parent.parent / "custom_components" / "lednetwf_ble"
    services = yaml.safe_load((pkg / "services.yaml").read_text())
    assert services["set_zones"]["fields"]["effect"]["selector"]["select"]["options"] == list(
        IOTBT_E0_ZONE_EFFECTS
    )
    for path in (pkg / "strings.json", pkg / "translations" / "en.json"):
        strings = json.loads(path.read_text())
        assert set(strings["selector"]["zone_effect"]["options"]) == set(IOTBT_E0_ZONE_EFFECTS)
        assert set(strings["services"]["set_zones"]["fields"]) == set(
            services["set_zones"]["fields"]
        )


def test_service_data_alone_sets_identity_not_state():
    # __init__.py applies HA's last stored advert, service data only, before the
    # light entity is created (issue #155: a re-added 134 came up with on/off
    # and brightness only). Identity must be learnt; power state must not be.
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:61:42:26", "IOTBT226", product_id=0x00)
    assert d.advertised_product_id is None
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_IOTBT226})
    assert d.advertised_product_id == 134
    assert d.is_iotbt_e0 and d.has_effects and d.has_e0_white
    assert d.is_on is None


def test_setup_seeds_identity_before_platforms():
    # The seeding call must come before the platforms are set up.
    from pathlib import Path

    src = (
        Path(__file__).resolve().parent.parent
        / "custom_components" / "lednetwf_ble" / "__init__.py"
    ).read_text()
    seed = src.index("async_last_service_info(hass, address")
    assert seed < src.index("async_forward_entry_setups(entry, PLATFORMS)")
    assert seed < src.index("query_state_and_wait")
