"""E0 01 string-light family, product 197 (issue #126). Hex is from the issue capture."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import protocol
from lednetwf_ble.const import IOTBT_E0_EFFECTS, get_effect_id, get_effect_list
from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import EffectType

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
# IOTBT6E0 service data from the issue: sta 0x5B, product 0x00C5, flags2 0x2A (bit 0x08 set).
ADV_IOTBT6E0 = bytes.fromhex("5B070865F05256E000C54208012A")


WHITE_SCENES = frozenset(range(119, 128))  # Ollny white-LED scenes


def body(packet: bytearray) -> str:
    """Payload after the 8-byte transport header."""
    return bytes(packet[8:]).hex()


def hidden_scene_ids(product_id) -> frozenset:
    """Hidden E1 21 scene IDs of a product, without the music IDs (0x100 and up)."""
    return frozenset(
        eid for eid in protocol.iotbt_e0_hidden_scenes(product_id) if eid < 0x100
    )


def make_device() -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:52:56:E0", "IOTBT6E0", product_id=0x00)
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_IOTBT6E0})
    return d


def test_routed_as_e0_not_segment_despite_flags2():
    d = make_device()
    assert d.advertised_product_id == 0xC5
    assert d.is_iotbt_e0
    assert not d.is_iotbt_segment
    assert not d.is_iotbt_v3
    assert d.effect_type == EffectType.IOTBT_E0


@pytest.mark.parametrize("flags2", [0x05, 0x2A])
def test_product_253_routed_as_e0_whatever_flags2(flags2):
    # Surplife tree star, issue #130: product 0x00FD, firmware 0x07. The issue logs
    # carry no advertisement, so flags2 is unknown; routing must not depend on it.
    d = LEDNetWFDevice(MagicMock(), "E4:98:BB:00:00:00", "IOTBTAF1", product_id=0x00)
    adv = bytes.fromhex("5B07E498BB00000000FD260701") + bytes([flags2])
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: adv})
    assert d.advertised_product_id == 0xFD
    assert d.is_iotbt_e0
    assert not d.is_iotbt_segment
    assert not d.is_iotbt_v3
    assert d.effect_type == EffectType.IOTBT_E0


def test_product_100_routed_as_e0_with_flags2_bit_clear():
    # Surplife-app string lights: product 0x0064, flags2 0x05. MAC tail zeroed.
    d = LEDNetWFDevice(MagicMock(), "E4:98:BB:00:00:00", "IOTBT000", product_id=0x00)
    d.update_from_advertisement(
        {}, {SERVICE_UUID_5A00: bytes.fromhex("5B07E498BB000000006426050105")}
    )
    assert d.advertised_product_id == 0x64
    assert d.is_iotbt_e0
    assert not d.is_iotbt_segment
    assert not d.is_iotbt_v3
    assert d.effect_type == EffectType.IOTBT_E0


def test_manual_override_wins():
    d = make_device()
    d.set_iotbt_protocol_override("telink")
    assert not d.is_iotbt_e0


@pytest.mark.parametrize("on,payload", [
    (True, "e0010023" + "00" * 10),
    (False, "e0010024" + "00" * 10),
])
def test_power(on, payload):
    assert body(protocol.build_iotbt_e0_power_command(on)) == payload


@pytest.mark.parametrize("rgb,expected", [
    ((255, 0, 0), "e00100c100646400000000140000"),     # red
    ((0, 255, 0), "e00100c13c646400000000140000"),     # green
    ((0, 0, 255), "e00100c178646400000000140000"),     # blue
    ((255, 255, 0), "e00100c11e646400000000140000"),   # yellow
    ((0, 255, 255), "e00100c15a646400000000140000"),   # cyan
    ((255, 255, 255), "e00100c100006400000000140000"),  # white
])
def test_solid_colours_match_capture(rgb, expected):
    assert body(protocol.build_iotbt_e0_color_command(*rgb, 100)) == expected


def test_brightness_is_value_byte():
    assert body(protocol.build_iotbt_e0_color_command(255, 255, 255, 49)) == "e00100c100003100000000140000"


def test_header_matches_capture():
    # "Power ON" row: 0004 80 00 000e 0f 0a ...; seq is stamped by the device class.
    pkt = protocol.build_iotbt_e0_power_command(True)
    assert pkt[2:4] == b"\x80\x00" and pkt[5] == 0x0E and pkt[6] == 0x0F and pkt[7] == 0x0A


def test_all_scenes_are_well_formed_and_named():
    # 1-82: the default table. 83-118: scenes only the voiceControlPage tables have.
    # 119-127: the Ollny white-LED scenes, also in the default table.
    assert len(IOTBT_E0_EFFECTS) == 127
    assert len(set(IOTBT_E0_EFFECTS.values())) == 127  # names are unique
    assert set(protocol.IOTBT_E0_SCENES) == set(range(1, 83)) | WHITE_SCENES
    assert set(IOTBT_E0_EFFECTS) == set(range(1, 128))
    for eid in protocol.IOTBT_E0_SCENES:
        pkt = protocol.build_iotbt_e0_effect_command(eid)
        p = bytes(pkt[8:])
        assert p[:2] == b"\xe1\x21"
        assert len(p) == 16 + 5 * p[15]            # colour count at byte 15
        assert ((pkt[4] << 8) | pkt[5]) == len(p)  # header length agrees


def test_known_scene_matches_capture():
    eid = get_effect_id("Meteor Shower", EffectType.IOTBT_E0)
    assert body(protocol.build_iotbt_e0_effect_command(eid)) == "e12100640b00056450007864640000011e64640000"


def test_effect_list_and_dispatch():
    assert "Christmas 1" in get_effect_list(EffectType.IOTBT_E0)
    pkt = protocol.build_effect_command(EffectType.IOTBT_E0, 1, 50, 100)
    # byte 8 carries the requested speed (50 = 0x32), not the template's 0x50
    assert body(pkt).startswith("e12100640200015032")


def test_identity_line_logged_once_per_debug_session(caplog):
    # Bug-report logs rarely contain the advertisement parse (a connected device
    # stops advertising), so the first command of a debug session repeats it.
    import logging

    d = make_device()
    logger = "lednetwf_ble.device"
    with caplog.at_level(logging.DEBUG, logger=logger):
        d._log_identity_once()
        d._log_identity_once()
    lines = [r.getMessage() for r in caplog.records if "Device identity" in r.getMessage()]
    assert len(lines) == 1
    assert "advertised_product_id=0xC5" in lines[0]
    assert "flags2=0x2A" in lines[0]
    assert "effect_type=IOTBT_E0" in lines[0]
    assert "service_data=5B 07 08 65 F0 52 56 E0 00 C5 42 08 01 2A" in lines[0]

    # Debug off clears the flag, so the next debug session logs the line again.
    caplog.clear()
    with caplog.at_level(logging.INFO, logger=logger):
        d._log_identity_once()
    with caplog.at_level(logging.DEBUG, logger=logger):
        d._log_identity_once()
    assert sum("Device identity" in r.getMessage() for r in caplog.records) == 1


# --- Issue #130: product 253 tree star, beta27 test -------------------------------

def make_star() -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "E4:98:BB:00:00:00", "IOTBTAF1", product_id=0x00)
    d.update_from_advertisement(
        {}, {SERVICE_UUID_5A00: bytes.fromhex("5B07E498BB00000000FD26070105")}
    )
    return d


def test_scene_brightness_goes_in_byte_3():
    # Full brightness leaves the captured template untouched.
    assert body(protocol.build_iotbt_e0_effect_command(1, 100)) == protocol.IOTBT_E0_SCENES[1]
    p = bytes(protocol.build_iotbt_e0_effect_command(1, 23)[8:])
    assert p[3] == 23
    assert p[4:] == bytes.fromhex(protocol.IOTBT_E0_SCENES[1])[4:]


@pytest.mark.parametrize("pct,expected", [(0, 1), (150, 100)])
def test_scene_brightness_clamped(pct, expected):
    assert protocol.build_iotbt_e0_effect_command(1, pct)[8 + 3] == expected


def test_dispatch_passes_brightness():
    pkt = protocol.build_effect_command(EffectType.IOTBT_E0, 1, 50, 40)
    assert pkt[8 + 3] == 40


# The 15 scenes reported broken on product 253 with beta27 (issue #130).
STAR_BROKEN_ON_BETA27 = {2, 6, 7, 8, 9, 10, 12, 16, 18, 23, 29, 32, 37, 38, 40}


def test_star_hidden_scenes_are_the_high_fx_engines():
    # Scene IDs only: the music IDs (0x100 and up) are covered further down.
    hidden = hidden_scene_ids(253)
    # Among the captured scenes, exactly the reported ones: unchanged from beta28.
    assert {eid for eid in hidden if eid <= 42} == STAR_BROKEN_ON_BETA27
    # The rule is the fx byte, so it reaches the scenes added from the app too.
    # 83 and up belong to the voiceControlPage products only.
    assert {eid for eid in hidden if eid <= 82} == {
        eid for eid, hexstr in protocol.IOTBT_E0_SCENES.items()
        if bytes.fromhex(hexstr)[4] >= 0x19 and eid <= 82
    }
    assert {eid for eid in hidden if eid > 82} == set(range(83, 119)) | WHITE_SCENES
    assert {48, 53, 55, 56, 58, 59} <= hidden      # fx 0x1d, 0x20, 0x20, 0x22, 0x21, 0x1b
    assert not {43, 44, 49, 82} & hidden           # fx 0x0f, 0x0e, 0x0d, 0x11


def test_star_effect_list_hides_unsupported_scenes():
    d = make_star()
    effects = d.effect_list
    assert "Christmas 1" in effects and "Quality Stroke" in effects
    assert "Christmas 2" not in effects and "Fireworks Festival" not in effects
    captured = [name for eid, name in IOTBT_E0_EFFECTS.items() if eid <= 42]
    assert sum(1 for name in captured if name in effects) == 27
    assert "Sea Wave" in effects and "Green Meadow" not in effects
    assert sum(1 for name in IOTBT_E0_EFFECTS.values() if name in effects) == 55
    assert "Christmas tree" not in effects      # 101, voiceControlPage list only
    # A hidden scene cannot be selected by name either.
    assert get_effect_id(
        "Green Meadow", EffectType.IOTBT_E0,
        iotbt_e0_hidden_scenes=d.iotbt_e0_hidden_scenes,
    ) is None


def test_other_e0_products_keep_all_scenes():
    d = make_device()  # product 197
    effects = d.effect_list
    assert all(IOTBT_E0_EFFECTS[eid] in effects for eid in range(1, 83))
    # The voiceControlPage scenes (83 and up) are not offered to other products.
    assert not any(IOTBT_E0_EFFECTS[eid] in effects for eid in range(83, 119))


# --- Speed on a running E1 21 scene ---------------------------------------------

def test_scene_speed_goes_in_byte_8():
    p = bytes(protocol.build_iotbt_e0_effect_command(1, 100, 77)[8:])
    assert p[8] == 77
    tpl = bytes.fromhex(protocol.IOTBT_E0_SCENES[1])
    assert p[:8] == tpl[:8] and p[9:] == tpl[9:]


def test_scene_speed_none_keeps_template():
    assert body(protocol.build_iotbt_e0_effect_command(1, 100)) == protocol.IOTBT_E0_SCENES[1]


@pytest.mark.parametrize("pct,expected", [(0, 1), (150, 100)])
def test_scene_speed_clamped(pct, expected):
    assert protocol.build_iotbt_e0_effect_command(1, 100, pct)[8 + 8] == expected


def test_dispatch_passes_speed():
    pkt = protocol.build_effect_command(EffectType.IOTBT_E0, 1, 90, 100)
    assert pkt[8 + 8] == 90


# --- Scenes added from the vendor app (Dazzle Bright tabList) ---------------------

# IDs 1-42 as shipped in 2.0.1-beta32: captured from real devices, must not change.
CAPTURED_SHA256 = "06912165ac90523d1141f7779d713d6136f3f610d18beea19e4794e39e60e7f9"


def test_captured_scenes_and_names_are_unchanged():
    import hashlib

    blob = "".join(
        f"{eid}:{IOTBT_E0_EFFECTS[eid]}:{protocol.IOTBT_E0_SCENES[eid]}\n"
        for eid in range(1, 43)
    )
    assert hashlib.sha256(blob.encode()).hexdigest() == CAPTURED_SHA256


def test_app_scene_data_reproduces_the_captures():
    # 33 scenes are in both the capture and the app; 31 match byte for byte.
    assert len(protocol.IOTBT_E0_APP_SCENES) == 33
    assert set(protocol.IOTBT_E0_APP_SCENE_DIFFS) == {33, 35}
    identical = 0
    for eid, app_hex in protocol.IOTBT_E0_APP_SCENES.items():
        captured = bytes.fromhex(protocol.IOTBT_E0_SCENES[eid])
        app = bytes.fromhex(app_hex)
        if eid in protocol.IOTBT_E0_APP_SCENE_DIFFS:
            # Astral Summit / Meteoric Crest: otherMode is 00 on the wire, 02 in the app.
            off = protocol.IOTBT_E0_APP_SCENE_DIFFS[eid]
            assert (captured[off], app[off]) == (0x00, 0x02)
            assert captured[:off] + captured[off + 1:] == app[:off] + app[off + 1:]
        else:
            assert captured == app, IOTBT_E0_EFFECTS[eid]
            identical += 1
    assert identical == 31
    # The nine Aurelux-only festival scenes are the ones with no app counterpart.
    assert set(range(1, 43)) - set(protocol.IOTBT_E0_APP_SCENES) == set(range(16, 25))


@pytest.mark.parametrize("eid,name,expected", [
    (43, "Late autumn", "e12100640f00016450000000000000020ee46400000564640000"),
    (49, "Northern Lights", "e12100640d02010363000000000000010ee4640000"),
    (54, "Thunder and lightning", "e12100640700016450000000000000025a646400000000640000"),
    (64, "Wedding Vow", "e12100640f0005645000000000000003a5646400000000640000a564640000"),
    (82, "Meditation", "e121006411000150500000000000000208e46400000000640000"),
])
def test_new_scene_payloads(eid, name, expected):
    assert IOTBT_E0_EFFECTS[eid] == name
    assert get_effect_id(name, EffectType.IOTBT_E0) == eid
    assert body(protocol.build_iotbt_e0_effect_command(eid)) == expected
    # Through the dispatcher the speed byte (8) is the requested speed; the rest is the template.
    sent = body(protocol.build_effect_command(EffectType.IOTBT_E0, eid, 80, 100))
    assert sent == expected[:16] + "50" + expected[18:]


def test_new_scenes_listed_after_the_captured_ones():
    effects = make_device().effect_list
    assert effects[:42] == [IOTBT_E0_EFFECTS[i] for i in range(1, 43)]
    assert effects[42:82] == [IOTBT_E0_EFFECTS[i] for i in range(43, 83)]


# --- Per-product scene lists ------------------------------------------------------

def test_product_224_hides_the_four_fx_the_app_drops():
    hidden = hidden_scene_ids(224) - set(range(83, 119)) - WHITE_SCENES
    assert {bytes.fromhex(protocol.IOTBT_E0_SCENES[eid])[4] for eid in hidden} <= {1, 3, 7, 16}
    # Birthday, Thunder and lightning and Cloakroom are the three the app removes.
    assert {IOTBT_E0_EFFECTS[eid] for eid in hidden} == {
        "Birthday", "Thunder and lightning", "Cloakroom",
    }


def test_products_without_a_rule_hide_nothing():
    from lednetwf_ble.const import IOTBT_E0_MULTICOLOUR_EFFECTS, IOTBT_E0_MUSIC_V2_EFFECTS

    for pid in (132, 134, 197, None):
        # All 82 scenes of the default table; 83-118 are voiceControlPage only.
        # The white-LED scenes 119-127 only on a product with a warm-white channel.
        expected = frozenset(range(83, 119))
        if pid != 134:
            expected |= WHITE_SCENES
        assert hidden_scene_ids(pid) == expected
        # Their music is EC 03, so the E1 24 modes are what is left out.
        # Product 134 also hides Spectrum (EC 03 mode 9), which lights nothing
        # on that string (issue #155).
        music = frozenset({0x900}) if pid == 134 else frozenset()
        # EC 07 multi-colour presets only on 134 and 197.
        multicolour = (
            frozenset() if pid in (134, 197) else frozenset(IOTBT_E0_MULTICOLOUR_EFFECTS)
        )
        assert protocol.iotbt_e0_hidden_scenes(pid) == (
            expected | frozenset(IOTBT_E0_MUSIC_V2_EFFECTS) | music | multicolour
        )


def test_symphony_page_products_get_no_ec03_music():
    # voiceControlSymphonyPage (253, 514): the app's music component for that
    # page sends E1 24 and never EC 03, so the EC 03 modes are not offered.
    from lednetwf_ble.const import IOTBT_E0_MUSIC_EFFECTS

    for pid in (253, 514):
        hidden = protocol.iotbt_e0_hidden_scenes(pid)
        assert set(IOTBT_E0_MUSIC_EFFECTS) <= hidden
        effects = get_effect_list(EffectType.IOTBT_E0, iotbt_e0_hidden_scenes=hidden)
        assert not set(IOTBT_E0_MUSIC_EFFECTS.values()) & set(effects)
        assert get_effect_id(
            "Music: Spectrum", EffectType.IOTBT_E0, iotbt_e0_hidden_scenes=hidden
        ) is None
    assert not set(IOTBT_E0_MUSIC_EFFECTS.values()) & set(make_star().effect_list)


def test_voice_control_page_products_get_no_ec03_music():
    from lednetwf_ble.const import IOTBT_E0_MUSIC_EFFECTS

    for pid in (87, 88, 100, 195):
        hidden = protocol.iotbt_e0_hidden_scenes(pid, 5)
        assert set(IOTBT_E0_MUSIC_EFFECTS) <= hidden
        assert get_effect_id(
            "Music: Spectrum", EffectType.IOTBT_E0, iotbt_e0_hidden_scenes=hidden
        ) is None


def test_junxin_products_use_their_own_table():
    table = protocol.IOTBT_E0_SCENES_JUNXIN
    assert len(table) == 73
    assert set(table) == set(protocol.IOTBT_E0_SCENES) - set(range(16, 25)) - WHITE_SCENES
    for pid in (231, 232):
        assert protocol.iotbt_e0_scene_table(pid) is table
        assert hidden_scene_ids(pid) == (
            frozenset(range(16, 25)) | frozenset(range(83, 119)) | WHITE_SCENES
        )
        assert protocol.build_iotbt_e0_effect_command(16, product_id=pid) is None
    # Birthday (15): seven colours and speed 75 here, six colours and speed 80 by default.
    junxin = body(protocol.build_effect_command(
        EffectType.IOTBT_E0, 15, 75, 100, iotbt_e0_product_id=231))
    assert junxin == (
        "e1210064010001644b0000000000000700006400000064640000"
        "1e646400003c646400005a6464000078646400009664640000"
    )
    assert junxin != body(protocol.build_iotbt_e0_effect_command(15))
    for hexstr in table.values():
        p = bytes.fromhex(hexstr)
        assert p[:4] == b"\xe1\x21\x00\x64" and len(p) == 16 + 5 * p[15]


def test_other_products_keep_the_default_table():
    for pid in (134, 197, 253, None):
        assert protocol.iotbt_e0_scene_table(pid) is protocol.IOTBT_E0_SCENES
        assert body(protocol.build_iotbt_e0_effect_command(1, product_id=pid)) == \
            protocol.IOTBT_E0_SCENES[1]


# --- EC 03 music modes ------------------------------------------------------------

MUSIC_COLOURS = (
    "0064640000" "1e64640000" "3c64640000" "5a64640000" "7864640000" "9664640000"
)


@pytest.mark.parametrize("mode,name", [
    (1, "Music: Sync Breath"),
    (2, "Music: Async Breath"),
    (3, "Music: Gradient"),
    (4, "Music: Jump"),
    (5, "Music: Strobe"),
    (6, "Music: Background Flicker"),
    (7, "Music: Columnar Rhythm"),
    (8, "Music: Water"),
    (9, "Music: Spectrum"),
])
def test_music_mode_payload(mode, name):
    eid = get_effect_id(name, EffectType.IOTBT_E0)
    assert eid == mode << 8
    # EC 03 <micOpen 01> <brightness 100> <mode> <afterglow 00> <sensitivity 50> <6 colours>
    expected = f"ec030164{mode:02x}003206" + MUSIC_COLOURS
    assert body(protocol.build_iotbt_e0_music_command(mode)) == expected
    pkt = protocol.build_effect_command(EffectType.IOTBT_E0, eid, 50, 100)
    assert body(pkt) == expected
    # Same transport header as the E1 21 scenes: cmd_family 0x0A, length matches.
    assert pkt[7] == 0x0A and ((pkt[4] << 8) | pkt[5]) == len(pkt) - 8


def test_music_brightness_and_sensitivity_bytes():
    p = bytes(protocol.build_effect_command(EffectType.IOTBT_E0, 0x900, 80, 40)[8:])
    assert p[:8].hex() == "ec03012809005006"
    assert bytes(protocol.build_iotbt_e0_music_command(9, 0, 150)[8:])[3:7:3] == b"\x01\x64"


@pytest.mark.parametrize("mode", [0, 10])
def test_music_mode_out_of_range(mode):
    assert protocol.build_iotbt_e0_music_command(mode) is None


def test_e0_family_lists_ec03_music_and_no_e1_05_music():
    from lednetwf_ble.const import IOTBT_E0_MUSIC_EFFECTS, IOTBT_MUSIC_EFFECTS

    for d in (make_device(),):
        effects = d.effect_list
        # Product 197: the EC 03 music modes, then the 5 EC 07 multi-colour presets
        assert effects[-14:-5] == list(IOTBT_E0_MUSIC_EFFECTS.values())
        assert not set(IOTBT_MUSIC_EFFECTS.values()) & set(effects)
        assert "Sound Reactive" not in effects
        assert len(effects) == len(set(effects))
    # The old "Music N" names do not resolve, and nothing in this family builds E1 05.
    assert get_effect_id("Music 1", EffectType.IOTBT_E0) is None
    for eid in list(protocol.IOTBT_E0_SCENES) + list(IOTBT_E0_MUSIC_EFFECTS):
        assert body(protocol.build_effect_command(EffectType.IOTBT_E0, eid))[:4] in ("e121", "ec03")
    # A product on EC 03 is not offered the E1 24 modes.
    assert not any(name in make_device().effect_list for name in (
        "Music: Breathe", "Music: Passion", "Music: Star Burst", "Music: Change Color",
    ))


def test_other_iotbt_families_do_not_get_ec03_music():
    from lednetwf_ble.const import IOTBT_E0_MUSIC_EFFECTS

    for etype in (EffectType.IOTBT, EffectType.IOTBT_SEGMENT):
        assert not set(IOTBT_E0_MUSIC_EFFECTS.values()) & set(get_effect_list(etype))
        assert body(protocol.build_effect_command(etype, 0x100, 50, 100))[:4] == "e105"


def test_music_effect_name_round_trip_on_device():
    d = make_device()
    assert d._effect_id_to_name(0x900) == "Music: Spectrum"
    assert d._effect_id_to_name(1) == "Christmas 1"


# --- E1 24 music modes (voiceControlPage and voiceControlSymphonyPage) ------------

# Colours of SymphonyControl.musicDefaultList: red, magenta, blue, cyan, green, yellow.
MUSIC_V2_VC_COLOURS = (
    "0064640000" "9664640000" "7864640000" "5a64640000" "3c64640000" "1e64640000"
)
# Colours of the Symphony page's _defaultWireLightList: red, yellow, green, cyan,
# blue, magenta.
MUSIC_V2_SYM_COLOURS = MUSIC_COLOURS


def make_product(pid: int, led_version: int = 5) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "E4:98:BB:00:00:00", "IOTBT000", product_id=0x00)
    adv = bytes.fromhex("5B07E498BB000000") + pid.to_bytes(2, "big") + bytes(
        [0x26, led_version, 0x01, 0x05]
    )
    d.update_from_advertisement({}, {SERVICE_UUID_5A00: adv})
    assert d.advertised_product_id == pid and d.is_iotbt_e0
    return d


@pytest.mark.parametrize("eid,name,perform_mode", [
    (0x2401, "Music: Breathe", 1),     # syncBreathe
    (0x2402, "Music: Cheerful", 2),    # asyncBreathe
    (0x2403, "Music: Flow", 5),        # syncGradient
    (0x2404, "Music: Energy", 6),      # asyncGradient
    (0x2405, "Music: Twinkle", 8),     # asyncStrobe
    (0x2406, "Music: Relax", 28),      # segmentationAsyncBreathe
    (0x2407, "Music: Brisk", 30),      # segmentationAsyncStrobe
    (0x2408, "Music: Passion", 21),    # colorfulFlicker
])
def test_music_v2_voice_control_payload(eid, name, perform_mode):
    hidden = protocol.iotbt_e0_hidden_scenes(100)
    assert get_effect_id(name, EffectType.IOTBT_E0, iotbt_e0_hidden_scenes=hidden) == eid
    # E1 24 <isOpen 01> <brightness 100> <performMode> <otherMode 00> <direction 01>
    # <sensitivity 50> 16 x 00 <pointMode 00> <bg 5 x 00> <n 06> 6 colours
    expected = (
        f"e1240164{perform_mode:02x}000132" + "00" * 16 + "00" + "00" * 5 + "06"
        + MUSIC_V2_VC_COLOURS
    )
    pkt = protocol.build_effect_command(EffectType.IOTBT_E0, eid, 50, 100)
    assert body(pkt) == expected
    assert len(pkt) - 8 == 61
    # Same transport header as the E1 21 scenes: cmd_family 0x0A, length matches.
    assert pkt[7] == 0x0A and ((pkt[4] << 8) | pkt[5]) == len(pkt) - 8


@pytest.mark.parametrize("eid,name,music_type,other_mode", [
    (0x2411, "Music: Star Burst", 5, 0),
    (0x2412, "Music: Stroboscopic", 6, 0),
    (0x2413, "Music: Start Flash", 7, 0),
    (0x2414, "Music: Specific Flash", 8, 0),
    (0x2415, "Music: Colorful Amplification", 9, 2),
    (0x2416, "Music: Drums", 10, 0),
    (0x2417, "Music: Flicker", 11, 0),
    (0x2418, "Music: Music Water", 12, 0),
    (0x2419, "Music: Segmented Flash", 13, 0),
    (0x241A, "Music: Change Color", 14, 0),
])
def test_music_v2_symphony_payload(eid, name, music_type, other_mode):
    hidden = protocol.iotbt_e0_hidden_scenes(253)
    assert get_effect_id(name, EffectType.IOTBT_E0, iotbt_e0_hidden_scenes=hidden) == eid
    expected = (
        f"e1240164{music_type:02x}{other_mode:02x}0132" + "00" * 16 + "00" + "00" * 5
        + "06" + MUSIC_V2_SYM_COLOURS
    )
    assert body(protocol.build_effect_command(EffectType.IOTBT_E0, eid, 50, 100)) == expected


def test_music_v2_brightness_and_sensitivity_bytes():
    p = bytes(protocol.build_effect_command(EffectType.IOTBT_E0, 0x2408, 80, 40)[8:])
    assert p[:8].hex() == "e124012815000150"
    p = bytes(protocol.build_iotbt_e0_music_v2_command(0x2401, 0, 150)[8:])
    assert (p[3], p[7]) == (1, 100)


def test_music_v2_unknown_id():
    assert protocol.build_iotbt_e0_music_v2_command(0x2400) is None
    assert protocol.build_iotbt_e0_music_v2_command(0x100) is None


@pytest.mark.parametrize("pid", [87, 88, 100, 195])
def test_voice_control_page_products_list_their_e1_24_music(pid):
    from lednetwf_ble.const import (
        IOTBT_E0_MUSIC_EFFECTS,
        IOTBT_E0_MUSIC_V2_SYMPHONY_EFFECTS,
        IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS,
    )

    effects = make_product(pid).effect_list
    expected = [
        name for eid, name in IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS.items()
        # 195 (p3_no_order) loses Relax and Brisk, as on the app's music page
        if not (pid == 195 and eid in (0x2406, 0x2407))
    ]
    assert effects[-len(expected):] == expected
    assert not set(IOTBT_E0_MUSIC_EFFECTS.values()) & set(effects)
    assert not set(IOTBT_E0_MUSIC_V2_SYMPHONY_EFFECTS.values()) & set(effects)
    assert len(effects) == len(set(effects))


@pytest.mark.parametrize("pid", [253, 514])
def test_symphony_page_products_list_their_e1_24_music(pid):
    from lednetwf_ble.const import (
        IOTBT_E0_MUSIC_EFFECTS,
        IOTBT_E0_MUSIC_V2_SYMPHONY_EFFECTS,
        IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS,
    )

    effects = make_product(pid).effect_list
    assert effects[-10:] == list(IOTBT_E0_MUSIC_V2_SYMPHONY_EFFECTS.values())
    assert not set(IOTBT_E0_MUSIC_EFFECTS.values()) & set(effects)
    assert not set(IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS.values()) & set(effects)
    assert len(effects) == len(set(effects))


def test_music_names_are_unique_across_the_three_lists():
    from lednetwf_ble.const import IOTBT_E0_MUSIC_EFFECTS, IOTBT_E0_MUSIC_V2_EFFECTS

    names = list(IOTBT_E0_MUSIC_EFFECTS.values()) + list(IOTBT_E0_MUSIC_V2_EFFECTS.values())
    assert len(names) == len(set(names)) == 27
    assert not set(names) & set(IOTBT_E0_EFFECTS.values())
    assert set(protocol.IOTBT_E0_MUSIC_V2_MODES) == set(IOTBT_E0_MUSIC_V2_EFFECTS)
    assert not set(IOTBT_E0_MUSIC_V2_EFFECTS) & set(IOTBT_E0_MUSIC_EFFECTS)


def test_music_v2_effect_name_round_trip_on_device():
    d = make_product(100)
    assert d._effect_id_to_name(0x2403) == "Music: Flow"
    assert make_product(253)._effect_id_to_name(0x2416) == "Music: Drums"


# --- voiceControlPage scene list (SymphonyControl.defaultList): 87, 88, 100, 195 ---

# Scenes of the product-100 list that are byte-identical to a template the
# product was already offered. They keep the old ID and name.
VC_KEPT = {
    5: "Halloween 2",       # app: Weird
    11: "Forest Day",       # app: Four seasons
    15: "Birthday",         # app: Colorful breath
    37: "Science",          # app: Streamer
    41: "Rainbow Water",    # app: Rainbow
    42: "Quality Stroke",   # app: Marquee
    57: "Trend",            # app: Cover
}


def test_voice_control_tables_shape():
    a = protocol.IOTBT_E0_SCENES_VOICE_CONTROL
    b = protocol.IOTBT_E0_SCENES_VOICE_CONTROL_87_88
    assert len(a) == 40 and len(b) == 43
    # 87 / 88 have the three scenes the app drops for 100 / 195.
    assert set(b) - set(a) == {94, 103, 104}
    assert [IOTBT_E0_EFFECTS[eid] for eid in (94, 103, 104)] == [
        "Fireworks", "Falling snow", "Sublimation",
    ]
    assert {bytes.fromhex(b[eid])[4] for eid in (94, 103, 104)} == {12, 23, 24}
    assert set(a) == set(VC_KEPT) | (set(range(83, 119)) - {94, 103, 104})
    for table in (a, b):
        for hexstr in table.values():
            p = bytes.fromhex(hexstr)
            assert p[:4] == b"\xe1\x21\x00\x64" and len(p) == 16 + 5 * p[15]
            assert p[9:15] == bytes(6)          # rotate 0, no background colour
    # The two variants differ in the speed byte only.
    for eid in a:
        pa, pb = bytes.fromhex(a[eid]), bytes.fromhex(b[eid])
        assert pa[:8] == pb[:8] and pa[9:] == pb[9:]
    assert {bytes.fromhex(h)[8] for h in a.values()} == {80, 100}   # 100: Colorful
    assert bytes.fromhex(b[84])[8] == 60        # default speed
    assert bytes.fromhex(b[91])[8] == 10        # Stars
    assert bytes.fromhex(b[37])[8] == 90        # Streamer


def test_voice_control_kept_scenes_are_byte_identical():
    for eid, name in VC_KEPT.items():
        assert IOTBT_E0_EFFECTS[eid] == name
        assert protocol.IOTBT_E0_SCENES_VOICE_CONTROL[eid] == protocol.IOTBT_E0_SCENES[eid]
    # No other scene of the list equals an existing template.
    existing = set(protocol.IOTBT_E0_SCENES.values())
    for eid, hexstr in protocol.IOTBT_E0_SCENES_VOICE_CONTROL.items():
        assert (hexstr in existing) == (eid in VC_KEPT)


@pytest.mark.parametrize("eid,name,expected", [
    # Christmas, Christmas tree, Candlelight, Sparkling: product 100 payloads.
    (84, "Christmas", "e1210064020001505000000000000003000064000000646400003c64640000"),
    (101, "Christmas tree",
     "e1210064150001645000000000000004000064000000646400003c646400001e64640000"),
    (83, "Candlelight", "e121006402000150500000000000000300006400001e646400000e64640000"),
    (92, "Sparkling", "e1210064090001505000000000000003000064000067e46400007864640000"),
])
def test_voice_control_scene_payloads_product_100(eid, name, expected):
    d = make_product(100)
    assert name in d.effect_list
    assert get_effect_id(
        name, EffectType.IOTBT_E0, iotbt_e0_hidden_scenes=d.iotbt_e0_hidden_scenes
    ) == eid
    assert body(protocol.build_iotbt_e0_effect_command(eid, product_id=100)) == expected
    assert body(protocol.build_iotbt_e0_effect_command(eid, product_id=195)) == expected
    # 87 / 88: the same scene at that variant's speed.
    other = body(protocol.build_iotbt_e0_effect_command(eid, product_id=88))
    assert other[:16] == expected[:16] and other[18:] == expected[18:]
    assert other == body(protocol.build_iotbt_e0_effect_command(eid, product_id=87))
    # Not offered to, and not built for, a product on the default table.
    assert protocol.build_iotbt_e0_effect_command(eid, product_id=197) is None
    assert protocol.build_iotbt_e0_effect_command(eid) is None


def test_product_100_effect_list():
    from lednetwf_ble.const import IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS

    effects = make_product(100).effect_list
    scenes = effects[:-8]
    assert effects[-8:] == list(IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS.values())
    assert len(scenes) == 40 and len(set(effects)) == len(effects)
    # The seven kept names come first (ID order), then the list's own scenes.
    assert scenes[:7] == [VC_KEPT[eid] for eid in sorted(VC_KEPT)]
    assert scenes[7:10] == ["Candlelight", "Christmas", "Colorful jump"]
    assert scenes[-3:] == ["Shine", "Flow", "Spark"]
    for name in ("Fireworks", "Falling snow", "Sublimation"):
        assert name not in scenes
    # Names that were offered to product 100 before and are not in its own list.
    for name in ("Christmas 1", "Meteor Shower", "Late autumn", "Meditation", "Halloween 3"):
        assert name not in scenes
    assert "Halloween 2" in scenes and "Halloween 2 (Filling Breathe)" in scenes
    assert "Halloween 3 (Interval)" in scenes
    assert "Warmth" in scenes and "Warmth (Cozy)" in scenes


@pytest.mark.parametrize("pid", [87, 88])
def test_products_87_88_effect_list(pid):
    effects = make_product(pid).effect_list
    scenes = effects[:-8]
    assert len(scenes) == 43
    for name in ("Fireworks", "Falling snow", "Sublimation", "Christmas tree"):
        assert name in scenes
    assert "Christmas 1" not in scenes


@pytest.mark.parametrize("led_version,offered", [(None, False), (1, False), (2, True), (5, True)])
def test_voice_control_versioned_scenes_follow_led_version(led_version, offered):
    # Streamer (kept as 37 Science), Shine, Flow, Spark: only from version 2.
    versioned = {37, 116, 117, 118}
    assert protocol.IOTBT_E0_VOICE_CONTROL_VERSIONED_SCENES == versioned
    for pid in (87, 88, 100):
        hidden = protocol.iotbt_e0_hidden_scenes(pid, led_version)
        assert bool(versioned & hidden) != offered
        assert (versioned <= hidden) != offered
    # 195 loses Streamer (fx 31) and Flow (33) to its own rule at any version.
    hidden = protocol.iotbt_e0_hidden_scenes(195, led_version)
    assert {37, 117} <= hidden
    assert ({116, 118} <= hidden) != offered and bool({116, 118} & hidden) != offered
    # The version changes nothing for a product on another table.
    assert protocol.iotbt_e0_hidden_scenes(197, led_version) == protocol.iotbt_e0_hidden_scenes(197)


def test_product_100_versioned_scenes_on_device():
    assert "Science" not in make_product(100, led_version=1).effect_list
    assert len(make_product(100, led_version=1).effect_list) == 36 + 8
    assert "Science" in make_product(100, led_version=5).effect_list


# --- Product 195 (p3_no_order): the app removes 18 engines -------------------------

P3_NO_ORDER_FX = {11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 28, 29, 30, 31, 33, 35, 36, 37}


def test_product_195_hides_the_p3_no_order_engines():
    from lednetwf_ble.const import IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT

    assert IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT[195] == P3_NO_ORDER_FX
    table = protocol.iotbt_e0_scene_table(195)
    assert table is protocol.IOTBT_E0_SCENES_VOICE_CONTROL
    hidden = protocol.iotbt_e0_hidden_scenes(195, 5)
    removed = {eid for eid in table if eid in hidden}
    assert {bytes.fromhex(table[eid])[4] for eid in removed} <= P3_NO_ORDER_FX
    assert not {bytes.fromhex(table[eid])[4] for eid in table if eid not in hidden} & P3_NO_ORDER_FX
    assert {IOTBT_E0_EFFECTS[eid] for eid in removed} == {
        "Quality Stroke",           # app: Marquee (11)
        "Colorful shooting stars",  # 13
        "Rainbow Water",            # app: Rainbow (14)
        "Trend",                    # app: Cover (15)
        "Building Blocks",          # 16
        "Collision",                # 25
        "Segmentation",             # 26
        "Halloween 3 (Interval)",   # 26
        "Warmth (Cozy)",            # 28
        "Halloween",                # 29
        "Frightened",               # 30
        "Science",                  # app: Streamer (31)
        "Flow",                     # 33
        "Accumulation",             # 35
        "Time Travel",              # 36
        "Tunnel",                   # 37
    }


def test_product_195_effect_list():
    effects = make_product(195).effect_list
    scenes = effects[:-6]  # six E1 24 music modes (Relax and Brisk hidden)
    assert len(scenes) == 24
    assert "Christmas" in scenes and "Christmas tree" in scenes and "Shine" in scenes
    assert "Tunnel" not in scenes and "Rainbow Water" not in scenes
    # Product 100 has the same table and no such rule.
    assert len(make_product(100).effect_list) - 8 == 40
    assert get_effect_id(
        "Tunnel", EffectType.IOTBT_E0,
        iotbt_e0_hidden_scenes=make_product(195).iotbt_e0_hidden_scenes,
    ) is None


# --- A scene starts at its preset's own speed ---------------------------------------

def capture_sends(d: LEDNetWFDevice) -> LEDNetWFDevice:
    d.sent = []

    async def fake_send(packet, *args, **kwargs):
        d.sent.append(bytes(packet[8:]).hex())
        return True

    d._send_command = fake_send
    return d


def test_scene_speed_helper():
    assert protocol.iotbt_e0_scene_speed(1) == 80            # 0x50, most presets
    assert protocol.iotbt_e0_scene_speed(3) == 100           # Christmas 3
    assert protocol.iotbt_e0_scene_speed(7) == 78            # Valentine's Day, 0x4e
    assert protocol.iotbt_e0_scene_speed(1, 231) == 75       # products 231 / 232
    assert protocol.iotbt_e0_scene_speed(84, 100) == 80      # Christmas, product 100
    assert protocol.iotbt_e0_scene_speed(84, 88) == 60       # the same scene on 88
    assert protocol.iotbt_e0_scene_speed(84) is None         # not in the default table
    assert protocol.iotbt_e0_scene_speed(0x900) is None      # a music mode
    assert protocol.iotbt_e0_scene_speed(0x2401, 100) is None


def test_selecting_a_scene_sends_the_preset_speed_not_50():
    d = capture_sends(make_device())      # product 197
    assert d.effect_speed == 50
    assert asyncio.run(d.set_effect("Christmas 1"))
    # The captured template, speed byte 0x50 included.
    assert d.sent[-1] == protocol.IOTBT_E0_SCENES[1]
    assert d.effect_speed == 80           # the slider follows the preset
    asyncio.run(d.set_effect("Valentine's Day"))
    assert d.sent[-1] == protocol.IOTBT_E0_SCENES[7] and d.effect_speed == 78


def test_explicit_speed_is_still_sent():
    d = capture_sends(make_device())
    asyncio.run(d.set_effect("Christmas 1", speed=33))
    assert bytes.fromhex(d.sent[-1])[8] == 33 and d.effect_speed == 33
    # The Effect Speed entity re-sends the running scene with the new speed.
    asyncio.run(d.set_effect_speed(61))
    assert bytes.fromhex(d.sent[-1])[8] == 61 and d.effect_speed == 61
    # A brightness change passes the current speed (light.py), which is kept.
    asyncio.run(d.set_effect(d.effect, speed=d.effect_speed, brightness=128))
    p = bytes.fromhex(d.sent[-1])
    assert (p[3], p[8]) == (50, 61)


def test_reselecting_the_running_scene_keeps_the_slider_speed():
    d = capture_sends(make_device())
    asyncio.run(d.set_effect("Christmas 1"))
    asyncio.run(d.set_effect_speed(20))
    asyncio.run(d.set_effect("Christmas 1"))
    assert bytes.fromhex(d.sent[-1])[8] == 20
    # A different scene starts at its own preset speed again.
    asyncio.run(d.set_effect("Christmas 3"))
    assert bytes.fromhex(d.sent[-1])[8] == 100 and d.effect_speed == 100


def test_scene_preset_speed_per_product_table():
    d = capture_sends(make_product(231))
    asyncio.run(d.set_effect("Christmas 1"))
    assert d.sent[-1] == protocol.IOTBT_E0_SCENES_JUNXIN[1] and d.effect_speed == 75
    d = capture_sends(make_product(88))
    asyncio.run(d.set_effect("Christmas"))
    assert d.sent[-1] == protocol.IOTBT_E0_SCENES_VOICE_CONTROL_87_88[84]
    assert d.effect_speed == 60


def test_music_mode_sensitivity_is_not_the_scene_speed():
    # EC 03 starts at the app's device-mic default, 50, and the slider shows it.
    d = capture_sends(make_device())
    asyncio.run(d.set_effect("Music: Spectrum"))
    assert bytes.fromhex(d.sent[-1])[6] == 50 and d.effect_speed == 50
    # E1 24 starts at 100 (what the voice-control pages send when they hold
    # no value), not at the 80 the scene before it left on the slider.
    d = capture_sends(make_product(100))
    asyncio.run(d.set_effect("Christmas"))
    assert d.effect_speed == 80
    asyncio.run(d.set_effect("Music: Breathe"))
    assert d.sent[-1].startswith("e12401640100" + "01" + "64")
    assert d.effect_speed == 100 and d.mic_sensitivity == 100
    # The slider now moves the sensitivity, and the scene speed is kept.
    asyncio.run(d.set_effect_speed(30))
    assert d.sent[-1].startswith("e12401640100" + "01" + "1e")
    assert d._effect_speed == 80 and d.mic_sensitivity == 30
    asyncio.run(d.set_effect("Christmas"))
    assert bytes.fromhex(d.sent[-1])[8] == 80 and d.effect_speed == 80


# --- Warm white on the temp_warm products (88, 134) --------------------------------

@pytest.mark.parametrize("pct,expected", [
    (100, "e00100c100000000640000140000"),
    (50, "e00100c100000000320000140000"),
    (0, "e00100c100000000010000140000"),      # clamped: 0 would be "off"
    (150, "e00100c100000000640000140000"),
])
def test_warm_white_payload(pct, expected):
    pkt = protocol.build_iotbt_e0_white_command(pct)
    # E0 01 00 C1 <hs 00 00> <V 00> <cct 00> <cctV> 00 00 14 00 00
    assert body(pkt) == expected
    assert pkt[7] == 0x0A and ((pkt[4] << 8) | pkt[5]) == 14


def test_warm_white_shares_the_colour_command_layout():
    colour = bytes(protocol.build_iotbt_e0_color_command(255, 0, 0, 100)[8:])
    white = bytes(protocol.build_iotbt_e0_white_command(100)[8:])
    assert colour[:4] == white[:4] == bytes.fromhex("e00100c1")
    assert colour[9:] == white[9:]                    # fade and delay
    assert (colour[6], colour[7], colour[8]) == (100, 0, 0)   # V, cct, cctV
    assert (white[6], white[7], white[8]) == (0, 0, 100)


@pytest.mark.parametrize("pid,has_white", [
    (88, True), (134, True),
    (87, False), (100, False), (195, False), (197, False), (253, False), (132, False),
])
def test_only_temp_warm_products_have_white(pid, has_white):
    d = make_product(pid)
    assert d.has_e0_white is has_white
    assert not d.has_segment_white and not d.has_fixed_white and not d.has_color_temp


def test_product_2456_is_listed_but_not_routed():
    from lednetwf_ble.const import IOTBT_E0_PRODUCT_IDS, IOTBT_E0_WARM_WHITE_PRODUCT_IDS

    assert IOTBT_E0_WARM_WHITE_PRODUCT_IDS == {88, 134, 2456}
    assert 2456 not in IOTBT_E0_PRODUCT_IDS


def test_set_white_on_product_134():
    d = capture_sends(make_product(134))
    assert asyncio.run(d.set_white(128))
    # 134 (Ollny IOTBT226) whites through the static zone command (EC 13 fixed):
    # every zone on the warm-white channel, which lit pure warm white where
    # E0 01 00 C1 mixed in blue (IOTBT_E0_PAINT_WHITE_PRODUCT_IDS).
    assert d.sent[-1] == "ec13011a00000000000000004b10" + "".join(
        f"{z:02x}0000000032" + "00" for z in range(1, 17)
    )
    assert d.white_mode and d.brightness == 128 and d.rgb_color is None
    # A colour leaves white mode and sends cct / cctV as zero again.
    asyncio.run(d.set_rgb_color((255, 0, 0), 255))
    assert d.sent[-1] == "e00100c100646400000000140000"
    assert not d.white_mode
    # A scene is not white mode either.
    asyncio.run(d.set_white(255))
    asyncio.run(d.set_effect("Christmas 1"))
    assert not d.white_mode


def test_set_white_refused_without_the_channel():
    d = capture_sends(make_product(197))
    assert not asyncio.run(d.set_white(255))
    assert d.sent == []


def test_override_away_from_e0_drops_white_mode():
    d = capture_sends(make_product(134))
    asyncio.run(d.set_white(255))
    d.set_iotbt_protocol_override("v3")
    assert not d.has_e0_white and not d.white_mode
