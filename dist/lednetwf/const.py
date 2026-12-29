"""Constants for LEDnetWF BLE v2 integration."""
import logging
from enum import IntEnum
from typing import Final

_LOGGER = logging.getLogger(__name__)

DOMAIN: Final = "lednetwf_ble"

# Configuration keys
CONF_MODEL: Final = "model"
CONF_PRODUCT_ID: Final = "product_id"
CONF_DISCONNECT_DELAY: Final = "disconnect_delay"
CONF_LED_COUNT: Final = "led_count"
CONF_SEGMENTS: Final = "segments"
CONF_LED_TYPE: Final = "led_type"
CONF_COLOR_ORDER: Final = "color_order"
CONF_IOTBT_PROTOCOL: Final = "iotbt_protocol"
CONF_IOTBT_COLOR_ORDER: Final = "iotbt_color_order"
CONF_DEFAULT_TRANSITION: Final = "default_transition"
# Show the light as available whatever Home Assistant hears from it (issue #176):
# for lights whose adverts a sparse set of relays misses now and then.
CONF_ALWAYS_AVAILABLE: Final = "always_available"

# IOTBT protocol override choices (for the 0x5A00 family where Telink vs segment
# cannot be auto-detected reliably across firmware versions).
#
# Naming note: the family called "Telink" throughout this integration (power
# 0x71, colour 0xE2 0x0B <hue> <bri>, effects 0xE0 0x02) is not a Telink mesh
# protocol. The decompiled vendor app (Dazzle Bright build) shows it is the
# curtain-light command set: protocol curtainLightE2 for colour
# (magichome2_send_command/src/curtain_light/builder.dart:6952-6979,
# buildHEXColorFulSingleColorCmd, bytes E2 0B) plus common2_0 for the 0xE0 0x02
# scenes (scene_data_v3). The "telink" name is kept for the override value and
# the constants because users already have it stored in their options.
#
# How the app picks a command family: findLauncher walks _allLauncherList and
# opens the page of the first launcher whose match list holds the device's
# (transport, product ID) pair (magichome2_control_page/framework/launcher/
# launcher_all.dart:104-162, list order at :174-882). The product-ID sets below
# mirror those launcher match lists, "BLE" matches only.
IOTBT_PROTOCOL_AUTO: Final = "auto"
IOTBT_PROTOCOL_TELINK: Final = "telink"
IOTBT_PROTOCOL_SEGMENT: Final = "segment"
IOTBT_PROTOCOL_V3: Final = "v3"

# Real product IDs (from advertisement bytes 8-9, see parse_service_data) that are
# known to need the v3 command family. These devices advertise as "IOTBT*" and get
# product_id 0x00 forced for capability lookup, so this set is the only place their
# real identity is used.
#
# Product 62 (0x3E): JM Zengge ZJ-BBLA-RGBWW battery mood light. Declares
# colour_data_v3 / switch_led_v3 / protocol common2_0 in the vendor app's
# ble_devices.json, and confirmed on hardware to ignore the Telink 0xE2 colour
# command while accepting 0xE0 0x01. Source: PR #101.
IOTBT_V3_PRODUCT_IDS: Final = frozenset({62})

# Real product IDs (advertisement bytes 8-9) known to need the segment command
# family (0xE1 0x03 colour, 0xE1 0x01 scenes). When the protocol override is
# auto, a product listed here is treated as segment whatever service-data flags2
# says, because the flags2 bit 0x08 heuristic is known to miss some of them.
#
# Product 170 (0xAA): IOTBTC68 lamp, issue #114. Declares protocol symphonyE1 in
# the vendor app's ble_devices.json. Advertises flags2 = 0x07 (bit 0x08 clear),
# so flags2 alone picked Telink; the owner's Surplife capture shows the segment
# command set, and the manual 'segment' override is confirmed working.
# Product 173 (0xAD): IOTBT6BA, issue #83. Already detected as segment from
# flags2 = 0x0D (bit 0x08 set); listed so it no longer depends on that bit.
# Product 121 (0x79): Philips Chromabright string lights (IOTBTD0B), issue #141.
# flags2 = 0x0D, service data under UUID 0x5A02. Vendor capture shows E1 03
# colour and E1 01 scenes; the 'segment' override is confirmed working. Listed
# for the same reason as 173.
#
# The rest of the set is the vendor app's symphonyTabBarsPage group: every
# product LightStripLauncher matches for BLE
# (magichome2_control_page/framework/launcher/launcher_light_strip.dart:11-1676,
# page name at :1710-1713), which is the page 121 and 170 open. Not confirmed on
# hardware. Only a device with flags2 bit 0x08 clear changes behaviour, because
# one with the bit set already resolved to segment.
# In the app's product database (protocol symphonyE1, panel symphony_line,
# functions static_colorful_hc3 + custom_data_hc3): 83, 86, 101, 103, 104, 105,
# 106, 107, 110, 119, 133, 171, 175, 181, 183, 184, 188, 193.
# Named by the launcher only (no database row): 182, 242, 243, 520, 530, 533,
# 539, 556, 558, 559, 560, 563, 578, 602, 604, 609.
# Left out on purpose: 174 (same launcher, but declares curtainLightE2) and 605
# (CurtainLightLauncher matches it first). 173 is a curtain-launcher product and
# is listed from its capture alone.
IOTBT_SEGMENT_PRODUCT_IDS: Final = frozenset({
    # Confirmed on hardware
    121, 170, 173,
    # symphonyTabBarsPage, in the app database
    83, 86, 101, 103, 104, 105, 106, 107, 110, 119, 133, 171, 175, 181, 183, 184,
    188, 193,
    # symphonyTabBarsPage, launcher only
    182, 242, 243, 520, 530, 533, 539, 556, 558, 559, 560, 563, 578, 602, 604, 609,
})

# 8-bit product IDs that an IOTBT device's 0x81 state reply cannot vouch for.
# Byte 1 of an 0x81 reply holds 8 bits of the product ID. The app's launchers
# also match 16-bit IDs (257 to 641), and for these the low byte equals an
# 8-bit ID in one of the family tables above while the 16-bit ID is not in
# that family: 595 -> 83, 598 -> 86, 616 -> 104, 617 -> 105, 619 -> 107
# (segment table) and 599 -> 87, 600 -> 88, 612 -> 100 (E0 01 table). For
# these values the product ID is taken from the advert or an EA 81 reply only.
IOTBT_PRODUCT_IDS_AMBIGUOUS_IN_0x81: Final = frozenset({83, 86, 87, 88, 100, 104, 105, 107})

# Segment products with a fixed warm-white channel driven by 0xE0 0x01 0x00 0xB1
# (brightness only, no colour temperature). Issue #114 capture; 173 is not
# included until someone captures it.
IOTBT_SEGMENT_WHITE_PRODUCT_IDS: Final = frozenset({170})
# Real product IDs (advertisement bytes 8-9) for the E0 01 string-light family:
# power is E0 01 00 23/24, colour is E0 01 00 C1 <H/2> <S|hue bit> <V> <CT> <W> ...,
# scenes are E1 21. These devices advertise flags2 bit 0x08 like segment lamps, so
# the product ID has to win over the flags2 heuristic.
# Product 197 (0xC5): Minetom IR + Bluetooth Christmas String Lights (IOTBT6E0),
# issue #126. Not present in the vendor ble_devices.json.
# Product 100 (0x64): Christmas string lights sold with the Surplife app. flags2 is
# 0x05 (bit 0x08 clear), so the heuristic would pick Telink, where only power works.
# E0 01 power/colour and E1 21 scenes confirmed by direct writes with EA 81 readback.
# Product 253 (0xFD): Surplife Christmas tree star (IOTBTAF1), issue #130. Power,
# colour, brightness and 27 of the 42 E1 21 scenes confirmed by a user on beta27.
#
# The rest of the set is the vendor app's voice-control page group, the pages the
# three confirmed products open. Not confirmed on hardware. Source: the BLE
# matches in magichome2_control_page/framework/launcher/:
#   launcher_voice_control.dart:11-121 (voiceControlPage, name at :172-175):
#     87, 88, 195, alongside 100.
#   launcher_voice_control_ii.dart:11-892 (voiceControlIIPage, name at :923-926):
#     132, 203, 224, 231, 232, alongside 197; and launcher only (no database
#     row): 245, 252, 257, 519, 527, 528, 541, 552, 553, 554, 557, 576, 577, 579,
#     580, 586.
#   launcher_voice_control_symphony.dart:11-69 (voiceControlSymphonyPage, name at
#     :108-111): 514 (launcher only), alongside 253.
# The eight database-backed products declare symphonyE4 + custom_68code with
# state protocol wifibleCarrierWaveSymphony, the same as 100 and 197.
# Product 134 (0x86): IOTBT549 Dazzle Bright Christmas tree (448 LEDs), issue #137,
# same launcher as 197. Was listed as v3: power and E0 01 00 A1 colour worked, but
# E0 02 effects were ignored on beta32, the same pattern as product 253. Moved
# here provisionally, on test.
# Left out on purpose: 223, 2456, 594, 595, 624, 636, whose membership is
# inferred rather than read from one of these three launchers.
IOTBT_E0_PRODUCT_IDS: Final = frozenset({
    # Confirmed on hardware
    100, 197, 253,
    # On test (issue #137)
    134,
    # voiceControlPage
    87, 88, 195,
    # voiceControlIIPage, in the app database
    132, 203, 224, 231, 232,
    # voiceControlIIPage, launcher only
    245, 252, 257, 519, 527, 528, 541, 552, 553, 554, 557, 576, 577, 579, 580, 586,
    # voiceControlSymphonyPage, launcher only
    514,
})

# E1 21 scenes a product does not run are hidden from its effect list. The rules
# are written against the animation engine byte (fx, byte 4 of the E1 21 payload)
# and turned into scene IDs by protocol.iotbt_e0_hidden_scenes, so they also
# cover scenes added later.
# Product 253: the 15 scenes reported as not working on beta27 (issue #130) are
# exactly the ones with fx 0x19 or above. The star runs every scene with fx 0x16
# or below.
IOTBT_E0_MAX_FX_BY_PRODUCT: Final = {
    253: 0x16,
}
# Product 224: the vendor app (Dazzle Bright, SymphonyControl._noSupportE0TypeList)
# drops the scenes using fx 1 syncBreathe, 3 syncJump, 7 syncStrobe and
# 16 buildingBlocks. Not confirmed on hardware, like the routing of 224 itself.
# Product 195: the app's database gives it the function "p3_no_order" (as it
# does 223, which is not routed to this family). For such a product the scene
# page drops every scene whose engine is in SymphonyControl.removeTypeList:
# voice_control_scene_biz_component/effect.dart:6273 calls isP3NoOrder() and
# then removeTypeModel() (symphony_control.dart:9410, list at :9489). The 18
# engines: 11 marquee, 12 fireworks, 13 meteor, 14 runningWater, 15 cover,
# 16 buildingBlocks, 23 fallingSnow, 24 sublimation, 25 collision, 26 interval,
# 28 segmentationAsyncBreathe, 29 segmentationAsyncJump,
# 30 segmentationAsyncStrobe, 31 colorfulMarquee, 33 squirm, 35 accumulation,
# 36 shuttle, 37 shuttle2. Not confirmed on hardware.
IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT: Final = {
    224: frozenset({1, 3, 7, 16}),
    195: frozenset({11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 28, 29, 30, 31, 33, 35, 36, 37}),
}
# E0 01 family products with a warm-white channel next to the RGB LEDs. The
# app's database gives the function "temp_warm" to 88, 134 and 2456 and to no
# other product of the family, and none has "temp_cct"
# (getDeviceMixType, magichome2_control_page/src/config/voice_control/
# voice_control_config.dart:259: temp_cct is mix type 1 "RGBWW", temp_warm is
# 2 "RGBW", anything else 0 "RGB"). White travels in the colour command, see
# protocol.build_iotbt_e0_white_command. 2456 is listed for completeness: it
# has a database row and no launcher, so it is not in IOTBT_E0_PRODUCT_IDS and
# the entry has no effect until it is. Not confirmed on hardware; 134 is the
# issue #137 tree.
IOTBT_E0_WARM_WHITE_PRODUCT_IDS: Final = frozenset({88, 134, 2456})

# Effects of the lednetwf_ble.set_zones action (E0 01 family only).
#
# Every effect is the EC 13 command (protocol.build_iotbt_e0_smear_command),
# byte 3. "static" is the app's eighth value, fixed 0x1A
# (IOTBT_E0_ZONE_FIXED): every zone holds its colour. The Ollny app's eighth
# button sends it, and direct writes on product 134 held still, through power
# off/on (issue #155). Before 2.0.1-beta38 "static" sent E1 23, which the app
# only sends as a live preview while its multi-frame page is edited.
#
# The rest are the per-zone animations. Names and values are the
# vendor app's CmdSmearSingleEffectType enum (Dazzle Bright,
# app_common_command_lib/voice_control_ii/bean/cmd_smear_effect_type.dart,
# values in blutter objs.txt): loopRight 0x13, loopLeft 0x14, marqueeLeft 0x15,
# marqueeRight 0x16, marqueeLeftRight 0x17, blink 0x18, breath 0x19. An Ollny
# app capture on product 134 sent 0x13-0x19 for the page's seven animation
# buttons in that order (issue #155).
IOTBT_E0_ZONE_EFFECTS: Final = {
    "static": None,
    "loop_right": 0x13,        # the app page's default
    "loop_left": 0x14,
    "marquee_left": 0x15,
    "marquee_right": 0x16,
    "back_and_forth": 0x17,    # marqueeLeftRight
    "blink": 0x18,
    "breath": 0x19,
}
# The EC 13 entry count is one byte, so 255 is the format's own limit. Longer
# frames than one write are split the way the app splits them (issue #191);
# the old cap of 30 was the most that fit a single write.
IOTBT_E0_SMEAR_MAX_ZONES: Final = 255
# EC 13 byte 3 for "static": fixed in the app's CmdSmearSingleEffectType.
IOTBT_E0_ZONE_FIXED: Final = 0x1A
# Entries in a static (fixed) zone command and in the E1 23 paint command when
# the controller has not said how many LEDs it has. The app uses the reported
# point count and falls back to 20; 16 is what the one captured controller
# reported, and is kept as the fallback the integration has always sent.
IOTBT_E0_PAINT_ZONES: Final = 16
# Products whose white mode uses the static zone command (EC 13 fixed) with
# every zone on the warm-white channel. On product 134 (Ollny IOTBT226) that
# lights pure warm white, while the app's own white (E0 01 00 C1,
# build_iotbt_e0_white_command) mixes in blue. Confirmed by direct writes on
# that device only. Brightness changes flicker briefly, as every zone update
# does on that string.
IOTBT_E0_PAINT_WHITE_PRODUCT_IDS: Final = frozenset({134})

# Music modes hidden per product.
# Product 134: EC 03 Spectrum (9) gives a state reply but no light (issue #155);
# modes 7 and 8 work there although the Ollny app offers only 1-6.
# Product 195 ("p3_no_order"): the music page drops the E1 24 entries whose
# performMode is in SymphonyControl.removeTypeList, as the scene page does
# (IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT above):
# voice_control_music_biz_component/effect.dart:6184-6232 calls isP3NoOrder()
# then removeTypeModel() on musicDefaultList, in both Dazzle Bright and ZENGGE.
# That removes Relax (performMode 28) and Brisk (30). Not confirmed on hardware.
IOTBT_E0_HIDDEN_MUSIC_BY_PRODUCT: Final = {
    134: frozenset({0x900}),
    195: frozenset({0x2406, 0x2407}),
}

# Scenes of the default E1 21 table that drive the warm-white channel alone
# (protocol.IOTBT_E0_SCENES 119-127, from an Ollny app capture on product 134).
# Hidden on products without that channel, where they would show nothing.
IOTBT_E0_WHITE_SCENE_IDS: Final = frozenset(range(119, 128))

# Which music command a product of this family gets. In the vendor app:
# - voiceControlIIPage sends EC 03 (voice_control_ii_music_biz_component/
#   effect.dart). That is every product not listed below.
# - voiceControlPage (87, 88, 100, 195) sends E1 24 with the eight modes of
#   SymphonyControl.musicDefaultList (voice_control_biz_component/component/
#   voice_control_music_biz_component/effect.dart:985, :1104, :1249).
# - voiceControlSymphonyPage (253, 514) sends E1 24 with the ten modes of its
#   own default list (voice_control_symphony_biz_component/component/
#   music_biz_component/effect.dart:3097, :3220, :3403; list in
#   bean/local_music_data.dart, _defaultWireLightList). That page calls
#   sendVoiceControlMusicModeV2Command six times and sendMusicModeCommand
#   (EC 03) nowhere.
# Both E1 24 lists go through the same builder; see
# protocol.build_iotbt_e0_music_v2_command.
IOTBT_E0_MUSIC_V2_VOICE_CONTROL_PRODUCT_IDS: Final = frozenset({87, 88, 100, 195})
IOTBT_E0_MUSIC_V2_SYMPHONY_PRODUCT_IDS: Final = frozenset({253, 514})
# Products that are not offered the EC 03 music modes (IOTBT_E0_MUSIC_EFFECTS).
IOTBT_E0_NO_EC03_MUSIC_PRODUCT_IDS: Final = (
    IOTBT_E0_MUSIC_V2_VOICE_CONTROL_PRODUCT_IDS | IOTBT_E0_MUSIC_V2_SYMPHONY_PRODUCT_IDS
)

# EA 81 read-back for the E0 01 family: the byte 7 values that mean static
# colour and scene, per product. Products not listed keep power-only read-back
# (LEDNetWFDevice.has_e0_readback).
# 197 and 253: 0x24 static, 0x25 scene [capture] (issues #126, #130).
# 100: 0xA3 static, 0x71 scene [capture] (direct writes, see
# protocol_docs/10_device_specific.md).
# 134 reports 0x66 after EC 13 zones and is left out: its static and scene
# values have not been seen. 87, 88, 195 and 514 have no capture.
# Byte 8 in static mode: 0x14 one solid colour, 0x01 after an EC 07 multi-colour
# preset (bytes 11-13 then hold only the last palette colour).
IOTBT_E0_READBACK_MODES: Final = {
    197: (0x24, 0x25),
    253: (0x24, 0x25),
    100: (0xA3, 0x71),
}
IOTBT_E0_READBACK_FX_SOLID: Final = 0x14
IOTBT_E0_READBACK_FX_MULTICOLOUR: Final = 0x01

# Multi-colour presets (EC 07, protocol.build_iotbt_e0_multicolour_command).
# Products: ZENGGE hard-codes [134, 197] for this page
# (command_protocol_lib/wifi&ble/P3_1314_EC.dart, buildP3StaticColorfulRandomCmd).
# The Dazzle Bright database also gives function p3_random_colorful to 203, 231,
# 232 and 2456; those are not offered until a capture confirms them.
IOTBT_E0_MULTICOLOUR_PRODUCT_IDS: Final = frozenset({134, 197})
# The apps' default list (getDefaultMultiColorList, identical in both apps,
# voice_control_ii_biz_component/data/static_color_internal_data.dart:6), as RGB.
# IDs 0xE701 up ("EC 07"), clear of the scene IDs (1-127), the EC 03 music IDs
# (0x100-0x900), the E1 24 music IDs (0x2401-0x241A) and the 0xFFFE/0xFFFF
# markers. 8500FF is purple (hue 271), FF2300 orange-red (hue 8).
IOTBT_E0_MULTICOLOUR_PRESETS: Final = {
    0xE701: ((0xFF, 0x00, 0x00), (0x00, 0xFF, 0x00)),
    0xE702: ((0xFF, 0x00, 0x00), (0xFF, 0xFF, 0xFF), (0x00, 0x00, 0xFF)),
    0xE703: ((0xFF, 0xFF, 0x00), (0xFF, 0x00, 0x00)),
    0xE704: ((0x85, 0x00, 0xFF), (0xFF, 0x23, 0x00)),
    0xE705: (
        (0xFF, 0x00, 0x00), (0x00, 0xFF, 0x00), (0x00, 0x00, 0xFF), (0x00, 0xFF, 0xFF),
        (0x85, 0x00, 0xFF), (0xFF, 0xFF, 0x00), (0xFF, 0x23, 0x00),
    ),
}
IOTBT_E0_MULTICOLOUR_EFFECTS: Final = {
    0xE701: "Multi-colour: Red / Green",
    0xE702: "Multi-colour: Red / White / Blue",
    0xE703: "Multi-colour: Yellow / Red",
    0xE704: "Multi-colour: Purple / Orange-Red",
    0xE705: "Multi-colour: Rainbow",
}

IOTBT_PROTOCOL_CHOICES: Final = (
    IOTBT_PROTOCOL_AUTO,
    IOTBT_PROTOCOL_TELINK,
    IOTBT_PROTOCOL_SEGMENT,
    IOTBT_PROTOCOL_V3,
)

# Host-side colour order for the segment family (E1 03 static colour).
#
# E1 03 carries hue/saturation/value, not channels, and the E1 family has no
# colour-order byte: the lamp turns the HSV into RGB and writes the channels in
# the order its stored IC type implies (protocol_docs/19 "LED count"). The
# integration cannot write that IC type (no IOTBT IC table, E0 14 mode 00 is
# unverified), so a strip whose data order differs from what the lamp assumes
# shows R and G swapped. The option below pre-permutes the requested colour so
# the strip shows what was asked. The value is the strip's data order: "GRB"
# means the lamp's first channel drives the strip's green LED.
IOTBT_COLOR_ORDER_AUTO: Final = "auto"
IOTBT_COLOR_ORDERS: Final = ("RGB", "RBG", "GRB", "GBR", "BRG", "BGR")
IOTBT_COLOR_ORDER_CHOICES: Final = (IOTBT_COLOR_ORDER_AUTO, *IOTBT_COLOR_ORDERS)
# Segment lamps listed here default to the given order when the option is
# "auto"; every other segment lamp stays on RGB. Key: (advertised product ID,
# advertised firmware version), i.e. service-data bytes 8-9 and byte 10.
# (173, 0x22): IOTBTF65, WS2812B string, app version 80.00AD.22.0D_V10: a
# requested red shows green and green shows red, blue is right (GRB). Byte 10
# is the firmware number (0x22), not the LED version, which is 10 ("V10") on
# this lamp and on the IOTBT6BA of #83 (firmware 0x1F) that shows correct
# colours, so the LED version cannot tell them apart.
IOTBT_SEGMENT_DEFAULT_COLOR_ORDER: Final = {(173, 0x22): "GRB"}

# Default values
DEFAULT_DISCONNECT_DELAY: Final = 30  # seconds; 0 = stay connected (keep-alive)
KEEPALIVE_RECONNECT_DELAY: Final = 2  # seconds after a drop before reconnecting
KEEPALIVE_RETRY_MIN: Final = 15  # first retry after a failed keep-alive connect, doubling
KEEPALIVE_RETRY_MAX: Final = 300
# Bounds the disconnect that cleans up after a failed connect. bleak's BlueZ
# backend times a disconnect out at 10 s, longer than the config flow's own
# 15 s budget leaves spare.
CLEANUP_DISCONNECT_TIMEOUT: Final = 5
DEFAULT_LED_COUNT: Final = 60
DEFAULT_SEGMENTS: Final = 1
DEFAULT_EFFECT_SPEED: Final = 50  # 0-100

# BLE UUIDs
WRITE_CHARACTERISTIC_UUID: Final = "0000ff01-0000-1000-8000-00805f9b34fb"
NOTIFY_CHARACTERISTIC_UUID: Final = "0000ff02-0000-1000-8000-00805f9b34fb"

# Manufacturer ID ranges (from protocol docs)
MANUFACTURER_ID_PRIMARY: Final = range(23120, 23123)  # 0x5A50-0x5A52
MANUFACTURER_ID_EXTENDED: Final = (
    list(range(23123, 23134)) +  # 23123-23133
    list(range(23072, 23088)) +  # 0x5A20-0x5A2F
    list(range(23136, 23152)) +  # 0x5A60-0x5A6F
    list(range(23152, 23168)) +  # 0x5A70-0x5A7F
    list(range(23168, 23184))    # 0x5A80-0x5A8F
)

# Color temperature range (Kelvin)
MIN_KELVIN: Final = 2700
MAX_KELVIN: Final = 6500


class LedType(IntEnum):
    """LED chip types offered for Symphony products with no vendor IC table.

    Used only for 0xAA-0xAD (170-173), where neither app has an IC name list
    for the 62/63 commands. Products 0xA1-0xA9 take their names from
    SYMPHONY_IC_TYPE_TABLES below instead. Most of these names do not match
    any vendor table (WS2812B=1 is the one that agrees with A3+), so treat
    them as unverified. The value is the wire byte (byte 6 of the 00 63
    reply, byte 5 of the A3 0x62 write).
    """
    WS2812B = 1   # Device returns 1 for WS2812B on A3+
    SM16716 = 2
    SK6812 = 3
    INK1003 = 4
    WS2811 = 5
    WS2801 = 6
    WS2815 = 7
    SK6812_RGBW = 8
    TM1914 = 9
    UCS1903 = 10
    UCS2904B = 11


# IC chip names per Symphony product, as (wire value, name, min LED version).
# The wire value is what the 0x62 write and the 0x63 reply carry; only the
# names differ between products. Min LED version: the entry is only listed by
# the app when the device's LED version (advert byte 11) is at least this.
# Source: ZENGGE ue/i.java:162-225. A1 uses k() (ucPopupSymphonySetting.java:138),
# A2 uses l() (NewSymphonyActivity.java:281), A3/A4/A6/A7/A9 use m(false)
# (SymphonySettingForA3.java:371, RGB firmware). No vendor table has value 0.
_SYMPHONY_IC_TYPES_A1: Final = (
    (1, "UCS1903", 0), (2, "SM16703", 0), (3, "WS2811", 0), (4, "WS2812B", 0),
    (5, "SK6812", 0), (6, "INK1003", 0), (7, "WS2801", 2), (8, "LB1914", 2),
)
_SYMPHONY_IC_TYPES_A2: Final = (
    (1, "UCS1903", 0), (2, "SM16703", 0), (3, "WS2811", 0), (4, "WS2812B", 0),
    (5, "SK6812", 0), (6, "INK1003", 0), (7, "WS2801", 0), (8, "WS2815", 0),
    (9, "APA102", 0), (10, "TM1914", 0), (11, "UCS2904B", 2),
)
_SYMPHONY_IC_TYPES_A3: Final = (
    (1, "WS2812B", 0), (2, "SM16703", 0), (3, "SM16704", 0), (4, "WS2811", 0),
    (5, "UCS1903", 0), (6, "SK6812", 0), (7, "SK6812RGBW", 0), (8, "INK1003", 0),
    (9, "UCS2904B", 0), (10, "JY1903", 2), (11, "WS2812E", 3), (38, "WS2815F", 3),
)
SYMPHONY_IC_TYPE_TABLES: Final = {
    0xA1: _SYMPHONY_IC_TYPES_A1,
    0xA2: _SYMPHONY_IC_TYPES_A2,
    0xA3: _SYMPHONY_IC_TYPES_A3,
    0xA4: _SYMPHONY_IC_TYPES_A3,
    0xA6: _SYMPHONY_IC_TYPES_A3,
    0xA7: _SYMPHONY_IC_TYPES_A3,
    0xA9: _SYMPHONY_IC_TYPES_A3,
}


def symphony_ic_type_names(
    product_id: int | None,
    led_version: int | None = None,
    current: int | None = None,
) -> dict[int, str]:
    """Return {wire value: name} of the LED chip types offered for a Symphony product.

    led_version: the device's LED version; None lists every entry of the table.
    current: a saved wire value. When it is not in the list it is added as
    "IC <n>", so saving the form unchanged writes the same byte back.
    Products with no vendor table (0xAA-0xAD) get the LedType names.
    """
    table = SYMPHONY_IC_TYPE_TABLES.get(product_id)
    if table is None:
        names = {t.value: t.name for t in LedType}
    else:
        names = {
            value: name
            for value, name, min_version in table
            if led_version is None or led_version >= min_version
        }
    if current is not None and current not in names:
        names[current] = f"IC {current}"
    return names


def symphony_ic_type_value(product_id: int | None, name: str) -> int:
    """Return the wire value of an LED chip type name from symphony_ic_type_names."""
    for value, known in symphony_ic_type_names(product_id).items():
        if known == name:
            return value
    if name.startswith("IC ") and name[3:].isdigit():
        return int(name[3:])
    raise KeyError(name)


# Symphony products whose LED settings reply is 00/01 63 with 16-bit points and
# segments, and whose 0x62 write carries music points/segments (ZENGGE
# NewSymphonyActivity.java:216-227 for A2, SymphonySettingForA3.java:126-140
# for A3/A4/A6/A7/A9).
SYMPHONY_A2_A9_PRODUCT_IDS: Final = frozenset(range(0xA2, 0xAA))

# Old Symphony controller (0xA1): its 62/63 LED settings form (13-byte write
# with IC timing, 12-byte reply) is not implemented, so the options form does
# not offer LED settings for it.
SYMPHONY_A1_PRODUCT_ID: Final = 0xA1

# FillLight (0x1D): ZENGGE queries its LED settings with 63 12 21 <cks>
# (comman_for_fill_light.dart:3471-3560), 4 bytes, not 63 12 21 F0 <cks>.
FILL_LIGHT_PRODUCT_ID: Final = 0x1D

# Products the ZENGGE Java app paints with the 0x59 "static colourful" frame
# (COMM/Protocol/e.java): the n7 tab of Ctrl_Mini_RGB_Symphony_new_0xA3 and
# its subclasses 0xA4, 0xA7 and 0xA9. 0xA2 has no such tab. Tested on 0xA3
# only (9 Dec 2026).
SYMPHONY_PAINT_PRODUCT_IDS: Final = frozenset({0xA3, 0xA4, 0xA7, 0xA9})
# The app paints 0xA7 with 150 LEDs whatever its LED count (e.java:21).
SYMPHONY_PAINT_FIXED_LED_COUNT: Final = {0xA7: 150}
# 0xA9 alone gets the Twinkly mode in the app's mode picker.
SYMPHONY_PAINT_TWINKLY_PRODUCT_ID: Final = 0xA9


class ColorOrder(IntEnum):
    """RGB color ordering for LED strips (addressable/Symphony devices)."""
    RGB = 0
    RBG = 1
    GRB = 2
    GBR = 3
    BRG = 4
    BGR = 5


class RingLedType(IntEnum):
    """LED chip types for ADDRESSABLE_0x53 ring / FillLight devices.

    These devices use a DIFFERENT chip-type numbering to the strip/Symphony
    LedType enum (e.g. WS2811 is 3 here, 5 there), so they need their own map.
    Values taken from the v1 integration's LedTypes_RingLight, which is what
    worked on these devices before the v2 rewrite.
    """
    WS2812B = 1
    SM16703 = 2
    WS2811 = 3
    UCS1903 = 4
    SK6812 = 5
    INK1003 = 6


class SimpleColorOrder(IntEnum):
    """RGB color ordering for SIMPLE devices (0x33, etc.).

    SIMPLE devices use different values than addressable strips.
    Source: protocol_docs/17_color_order_settings.md
    """
    RGB = 1
    GRB = 2
    BRG = 3


class EffectType(IntEnum):
    """Effect command type based on device.

    Based on DEVICE_IDENTIFICATION_GUIDE.md - use product_id for detection.
    """
    NONE = 0
    SIMPLE = 1              # 0x61 command, effects 37-56
    SYMPHONY = 2            # 0x38 command WITH checksum (5 bytes)
    ADDRESSABLE_0x53 = 3    # 0x38 command NO checksum (4 bytes), brightness in byte 3
    IOTBT = 4               # 0xE0 0x02 command, effects 1-12 (vendor curtain-light set, "telink" override)
    IOTBT_SEGMENT = 5       # 0xE1 0x01 command, segment-based with palette (newer IOTBT)
    IOTBT_E0 = 6            # 0xE1 0x21 scenes (Minetom string lights, product 197)


class ValueScale(IntEnum):
    """Value scale for brightness/speed in advertisement data.

    Determines how to convert raw advertisement values to internal 0-255/0-100 format.
    """
    PERCENT = 0         # 0-100 percentage scale (default for most devices)
    RAW_255 = 1         # 0-255 raw scale (some newer devices)
    INVERTED_31 = 2     # 0x01-0x1F inverted scale (0x54, 0x55, 0x62 devices)


# Simple effects (0x61 command) - IDs 37-56 for non-Symphony RGB devices
SIMPLE_EFFECTS: Final = {
    37: "Seven color cross fade",
    38: "Red gradual change",
    39: "Green gradual change",
    40: "Blue gradual change",
    41: "Yellow gradual change",
    42: "Cyan gradual change",
    43: "Purple gradual change",
    44: "White gradual change",
    45: "Red/green cross fade",
    46: "Red/blue cross fade",
    47: "Green/blue cross fade",
    48: "Seven color strobe flash",
    49: "Red strobe flash",
    50: "Green strobe flash",
    51: "Blue strobe flash",
    52: "Yellow strobe flash",
    53: "Cyan strobe flash",
    54: "Purple strobe flash",
    55: "White strobe flash",
    56: "Seven color jumping change",
}

# Static effects for devices with background color support (0x56, 0x80)
# These effects support both foreground and background colors using the 0x41 command
# Effect ID 1 is "Solid Color" which is just foreground, no background
# Effects 2-10 are "Static Effects" with foreground + background
STATIC_EFFECTS_WITH_BG: Final = {
    2: "Static Effect 2",
    3: "Static Effect 3",
    4: "Static Effect 4",
    5: "Static Effect 5",
    6: "Static Effect 6",
    7: "Static Effect 7",
    8: "Static Effect 8",
    9: "Static Effect 9",
    10: "Static Effect 10",
}

# Regular effects for 0x56/0x80 devices (0x42 command) - IDs 1-99
STRIP_EFFECTS: Final = {
    i: f"Effect {i}" for i in range(1, 100)
}

# Symphony Function Mode effects (0x42 command) - IDs 1-100
# Source: FunctionModeFragment.java - effects are numbered only, no names in the app
# Format: 0x42 [effect_id] [speed] [brightness] [checksum]
# Note: 0xA6 devices have 227 effects, 0xA9 have 131 effects, others have 100
SYMPHONY_EFFECTS: Final = {
    i: f"Effect {i}" for i in range(1, 101)
}

# Symphony Settled Mode effects (0x41 command) - IDs 1-10
# Source: SettledModeFragment.java, protocol_docs/15_static_effects_with_bg_color.md
# Effect 1 = Solid Color (FG only, no background)
# Effects 2-10 = Static effects with FG+BG color support
# Format: [0x41, mode, FG_R, FG_G, FG_B, BG_R, BG_G, BG_B, speed, direction, 0x00, 0xF0, checksum]
SYMPHONY_SETTLED_EFFECTS: Final = {
    1: "Solid Color",
    2: "Static Effect 2",
    3: "Static Effect 3",
    4: "Static Effect 4",
    5: "Static Effect 5",
    6: "Static Effect 6",
    7: "Static Effect 7",
    8: "Static Effect 8",
    9: "Static Effect 9",
    10: "Static Effect 10",
}

# Symphony Settled effects that support background color (2-10, not 1)
SYMPHONY_SETTLED_BG_EFFECTS: Final = frozenset(range(2, 11))  # 2-10 inclusive

# Symphony Scene effects (0x38 command) - IDs 1-44
# Source: protocol_docs/07_effect_names.md (extracted from Android APK strings.xml)
# These are named effects available in "Scene Mode" - NOT used by most Symphony devices
# UI Type determines which color pickers are available
SYMPHONY_SCENE_EFFECTS: Final = {
    # StartColor_EndColor effects (1-4)
    1: "Change gradually",
    2: "Bright up and Fade gradually",
    3: "Change quickly",
    4: "Strobe-flash",
    # ForegroundColor_BackgroundColor effects (5-18)
    5: "Running, 1point from start to end",
    6: "Running, 1point from end to start",
    7: "Running, 1point from middle to both ends",
    8: "Running, 1point from both ends to middle",
    9: "Overlay, from start to end",
    10: "Overlay, from end to start",
    11: "Overlay, from middle to both ends",
    12: "Overlay, from both ends to middle",
    13: "Fading and running, 1point from start to end",
    14: "Fading and running, 1point from end to start",
    15: "Olivary Flowing, from start to end",
    16: "Olivary Flowing, from end to start",
    17: "Running, 1point w/background from start to end",
    18: "Running, 1point w/background from end to start",
    # FirstColor_SecondColor effects (19-26)
    19: "2 colors run, multi points w/black background from start to end",
    20: "2 colors run, multi points w/black background from end to start",
    21: "2 colors run alternately, fading from start to end",
    22: "2 colors run alternately, fading from end to start",
    23: "2 colors run alternately, multi points from start to end",
    24: "2 colors run alternately, multi points from end to start",
    25: "Fading out Flows, from start to end",
    26: "Fading out Flows, from end to start",
    # Only_BackgroundColor effects (27-28)
    27: "7 colors run alternately, 1 point with multi points background, from start to end",
    28: "7 colors run alternately, 1 point with multi points background, from end to start",
    # NoColor effects (29-44) - use preset rainbow colors
    29: "7 colors run alternately, 1 point from start to end",
    30: "7 colors run alternately, 1 point from end to start",
    31: "7 colors run alternately, multi points from start to end",
    32: "7 colors run alternately, multi points from end to start",
    33: "7 colors overlay, multi points from start to end",
    34: "7 colors overlay, multi points from end to start",
    35: "7 colors overlay, multi points from middle to both ends",
    36: "7 colors overlay, multi points from both ends to middle",
    37: "7 colors flow gradually, from start to end",
    38: "7 colors flow gradually, from end to start",
    39: "Fading out run, 7 colors from start to end",
    40: "Fading out run, 7 colors from end to start",
    41: "Runs in olivary, 7 colors from start to end",
    42: "Runs in olivary, 7 colors from end to start",
    43: "Fading out run, 7 colors start with white from start to end",
    44: "Fading out run, 7 colors start with white from end to start",
}

# Symphony effects that support FG+BG colors via 0x41 command
# Source: protocol_docs/14_symphony_background_colors.md
# UIType_ForegroundColor_BackgroundColor: effects 5-18
SYMPHONY_BG_COLOR_EFFECTS: Final = frozenset(range(5, 19))  # 5-18 inclusive

# Addressable 0x53 effects (Ring Lights) - 0x38 command, NO checksum
# Source: model_0x53.py EFFECTS_LIST_0x53
ADDRESSABLE_0x53_EFFECTS: Final = {
    1: "Gold Ring",
    2: "Red Magenta Fade",
    3: "Yellow Magenta Fade",
    4: "Green Yellow Fade",
    5: "Green Blue Spin",
    6: "Blue Spin",
    7: "Purple Pink Spin",
    8: "Color Fade",
    9: "Red Blue Flash",
    10: "CMRGB Spin",
    11: "RGBYMC Follow",
    12: "CMYRGB Spin",
    13: "RGB Chase",
    14: "RGB Tri Reverse Spin",
    15: "Red Fade",
    16: "Blue Yellow Quad Static",
    17: "Red Green Quad Static",
    18: "Cyan Magenta Quad Static",
    19: "Red Green Reverse Chase",
    20: "Blue Yellow Reverse Chase",
    21: "Cyan Magenta Reverse Chase",
    22: "Yellow RGB Reverse Spin",
    23: "Cyan RGB Reverse Spin",
    24: "Magenta RGB Reverse Spin",
    25: "RGB Reverse Spin",
    26: "RGBY Reverse Spin",
    27: "Magenta RGBY Reverse Spin",
    28: "Cyan RGBYMC Reverse Spin",
    29: "White RGBYMC Reverse Spin",
    30: "Red Green Reverse Chase 2",
    31: "Blue Yellow Reverse Chase 2",
    32: "Cyan Pink Reverse Chase",
    33: "White Strobe",
    34: "White Strobe 2",
    35: "Warm White Strobe",
    36: "Smooth Color Fade",
    37: "White Static",
    38: "Pinks Fade",
    39: "Cyans Fade",
    40: "Cyan Magenta Slow Fade",
    41: "Green Yellow Fade 2",
    42: "RGBCMY Slow Fade",
    43: "Whites Fade",
    44: "Pink Purple Fade",
    45: "Cyan Magenta Fade",
    46: "Cyan Blue Fade",
    47: "Yellow Cyan Fade",
    48: "Red Yellow Fade",
    49: "RGBCMY Strobe",
    50: "Warm Cool White Strobe",
    51: "Magenta Strobe",
    52: "Cyan Strobe",
    53: "Yellow Strobe",
    54: "Magenta Cyan Strobe",
    55: "Cyan Yellow Strobe",
    56: "Cool White Strobe Random",
    57: "Warm White Strobe Random",
    58: "Light Green Strobe Random",
    59: "Magenta Strobe Random",
    60: "Cyan Strobe Random",
    61: "Oranges Ring",
    62: "Blue Ring",
    63: "RMBCGY Loop",
    64: "Cyan Magenta Follow",
    65: "Yellow Green Follow",
    66: "Pink Blue Follow",
    67: "BGP Pastels Loop",
    68: "CYM Follow",
    69: "Pink Purple Demi Spinner",
    70: "Blue Pink Spinner",
    71: "Green Spinner",
    72: "Blue Yellow Tri Spinner",
    73: "Red Yellow Tri Spinner",
    74: "Pink Green Tri Spinner",
    75: "Red Blue Demi Spinner",
    76: "Yellow Green Demi Spinner",
    77: "RGB Tri Spinner",
    78: "Red Magenta Demi Spinner",
    79: "Cyan Magenta Demi Spinner",
    80: "RCBM Quad Spinner",
    81: "RGBCMY Spinner",
    82: "RGB Spinner",
    83: "CMB Spinner",
    84: "Red Blue Demi Spinner 2",
    85: "Cyan Magenta Demi Spinner 2",
    86: "Yellow Orange Demi Spinner",
    87: "Red Blue Striped Spinner",
    88: "Green Yellow Striped Spinner",
    89: "Red Pink Yellow Striped Spinner",
    90: "Cyan Blue Magenta Striped Spinner",
    91: "Pastels Striped Spinner",
    92: "Rainbow Spin",
    93: "Red Pink Blue Spinner",
    94: "Cyan Magenta Spinner",
    95: "Green Cyan Spinner",
    96: "Yellow Red Spinner",
    97: "Rainbow Strobe",
    98: "Magenta Strobe 2",
    99: "Yellow Orange Demi Strobe",
    100: "Yellow Cyan Demi Flash",
    101: "White Lightening Strobe",
    102: "Purple Lightening Strobe",
    103: "Magenta Lightening Strobe",
    104: "Yellow Lightening Strobe",
    105: "Blue With Sparkles",
    106: "Red With Sparkles",
    107: "Blue With Sparkles 2",
    108: "Yellow Dissolve",
    109: "Magenta Dissolve",
    110: "Cyan Dissolve",
    111: "Red Green Dissolve",
    112: "RGB Dissolve",
    113: "RGBCYM Dissolve",
    # 114-115 are "Nothing" effects
    255: "Cycle Through All Modes",  # Special effect ID 0xFF
}

# IOTBT effects (0xE0 0x02 command) - IDs 1-12
# Source: protocol_docs/17_device_configuration.md - Effect Command (0xE0 0x02)
# IOTBT devices (product_id=0x00/0x80, vendor curtain-light set) have 12 effects
IOTBT_EFFECTS: Final = {
    1: "Effect 1",
    2: "Effect 2",
    3: "Effect 3",
    4: "Effect 4",
    5: "Effect 5",
    6: "Effect 6",
    7: "Effect 7",
    8: "Effect 8",
    9: "Effect 9",
    10: "Effect 10",
    11: "Effect 11",
    12: "Effect 12",
}

# Number of 0xE0 0x02 effects offered for IOTBT (curtain-light set, "telink") devices.
IOTBT_DEFAULT_EFFECT_COUNT: Final = 12

# Real product IDs (advertisement bytes 8-9, see parse_service_data) whose 0xE0 0x02
# effect range is known to go past IOTBT_DEFAULT_EFFECT_COUNT. Like
# IOTBT_V3_PRODUCT_IDS, this keys on the advertised product ID because IOTBT
# devices resolve their capabilities as product 0x00.
#
# Product 194 (0xC2): LED curtain light sold with the Surplife app (advertises as
# IOTBT812, IOTBT925, ...). The app selects effects 1-17 with
# E0 02 00 <id> <speed> <brightness> (pcap/surplife.pcapng and
# pcap/surplife_after_upgrade.pcapng), and the device echoes the running ID in
# byte 8 of its 0xEA 0x81 state. 17 is the highest ID seen in those captures.
#
IOTBT_EFFECT_COUNT_BY_PRODUCT: Final = {194: 17}

# IOTBT products whose 0xE0 0x02 effects have their own IDs and names in the
# vendor app. These replace the numbered list (and the effect count above).
# Order is the app's list order.
#
# Product 73 (0x49): two-channel "C1/C2" string light (warm-white LEDs plus
# fixed-colour LEDs; database stateProtocol wifibleChristmasCC), advertises as
# IOTBTDEF. The app opens christmasCCPage for 71, 73, 96 and 99; 71 and 73 use
# the default list: Dazzle Bright
# flutter_component_library/src/christmas_cc/bean/dynamic_effect.dart:1206
# (getDefaultList), selected in christmas_cc_data_provider.dart:11 [asm].
# The command is E0 02 00 <id> <speed> <brightness> (scene_data_v3), confirmed on
# hardware for IDs 1-16 (PR #163). 0xA0 "Auto" is from the app only.
IOTBT_NAMED_EFFECTS_BY_PRODUCT: Final = {
    73: {
        0xA0: "Auto",
        1: "C1 Steady on",
        2: "C2 Steady on",
        4: "C1 Breath",
        5: "C2 Breath",
        13: "C1 Twinkle",
        14: "C2 Twinkle",
        3: "Mix (C1&C2 Steady on)",
        8: "C1&C2 Breath",
        9: "C1&C2 Gradation",
        15: "C1&C2 Flash",
        10: "C1&C2 Shift flash",
        11: "C1&C2 Chase twinkle",
        16: "C1&C2 Gradation wave",
        6: "C1 Shift twinkle",
        7: "C2 Shift twinkle",
        12: "C1&C2 Shift gradation wave",
    },
}

# Products of the curtain-light ("telink") family that have a warm-white channel
# and a fixed-colour channel and no settable colour. They ignore every colour
# and white command tried on hardware (E2 0B, E0 01 00 A1 / B1, E1 03, 3B B1,
# 31; see protocol_docs/19). Brightness is the only control: effect 1 is
# plain warm white, so a brightness change with no effect running sends
# E0 02 00 01 <speed> <brightness>. Product 73: IOTBTDEF, tested on hardware.
# Music uses the light's own mic with E0 10, not E1 05: see
# IOTBT_NAMED_MUSIC_BY_PRODUCT.
IOTBT_DUAL_COLOR_PRODUCT_IDS: Final = frozenset({73})

# IOTBT products whose music modes are the vendor app's device-mic modes sent
# with E0 10 <on 01/00> <mode> <sensitivity 0-200> 00x7 (12 bytes), not E1 05.
# Keys are mode << 8, like IOTBT_MUSIC_EFFECTS, so they cannot collide with the
# effect IDs. Names are the app's, prefixed "Music " because several match
# effect names.
#
# Product 73: christmas_cc music page, device-mic source (needs DP
# microphone_V2, which 73 has and 71 does not). Dazzle Bright asm:
# christmas_cc_biz_component/bean/music_effect_mode.dart:543 (getModeList),
# christmas_cc_music_biz_component/effect.dart:1027 (_onModeItemClick sends
# E0 10 01 <mode> <sens>), :4359 / :1267 (mic off), buildMicCommand
# command_protocol_lib/wifi&ble/common2.0_E0.dart:1770. Default sensitivity 100.
# Not yet tested on hardware.
IOTBT_NAMED_MUSIC_BY_PRODUCT: Final = {
    73: {
        0x600: "Music C1 Twinkle",
        0x700: "Music C2 Twinkle",
        0x800: "Music C1 Steady on C2 Twinkle",
        0x900: "Music C1 Twinkle C2 Steady on",
        0xA00: "Music C1&C2 Flash",
        0xB00: "Music C1 Breath",
        0xC00: "Music C2 Breath",
        0xD00: "Music C1 Steady on C2 Breath",
        0xE00: "Music C1 Breath C2 Steady on",
        0xF00: "Music C1&C2 Breath",
    },
}
IOTBT_MIC_E010_DEFAULT_SENSITIVITY: Final = 100


def get_iotbt_music_effects(product_id: int | None = None) -> dict[int, str]:
    """Return the IOTBT music effects (mode << 8 -> name) for a device."""
    if product_id in IOTBT_NAMED_MUSIC_BY_PRODUCT:
        return dict(IOTBT_NAMED_MUSIC_BY_PRODUCT[product_id])
    return dict(IOTBT_MUSIC_EFFECTS)


def get_iotbt_effects(
    effect_count: int = IOTBT_DEFAULT_EFFECT_COUNT,
    product_id: int | None = None,
) -> dict[int, str]:
    """Return the IOTBT 0xE0 0x02 effects (ID -> name) for a device.

    A product in IOTBT_NAMED_EFFECTS_BY_PRODUCT gets the vendor app's own IDs
    and names. Otherwise IDs 1-12 keep their IOTBT_EFFECTS names, higher IDs
    follow the same "Effect N" pattern, and never fewer than 12 are returned.
    """
    if product_id in IOTBT_NAMED_EFFECTS_BY_PRODUCT:
        return dict(IOTBT_NAMED_EFFECTS_BY_PRODUCT[product_id])
    count = max(len(IOTBT_EFFECTS), effect_count)
    return {eid: IOTBT_EFFECTS.get(eid, f"Effect {eid}") for eid in range(1, count + 1)}


# IOTBT music reactive effects (0xE1 0x05 command)
# Source: model_iotbt_0x80.py - Music mode uses effect IDs shifted by << 8
# These eight (1, 2, 3, 4, 7, 8, 12, 13) are the ones the old integration listed.
# The vendor app defines wire modes 1-26 (see IOTBT_SEGMENT_MUSIC_MODE_NAMES below),
# so the earlier note here that 5, 6, 9, 10 and 11 "don't exist" was wrong: they
# were just not in that list. The Telink family keeps this list unchanged.
# Effect IDs are encoded as (effect_num << 8) to distinguish from regular effects
IOTBT_MUSIC_EFFECTS: Final = {
    0x100: "Music 1",   # 1 << 8
    0x200: "Music 2",   # 2 << 8
    0x300: "Music 3",   # 3 << 8
    0x400: "Music 4",   # 4 << 8
    0x700: "Music 7",   # 7 << 8
    0x800: "Music 8",   # 8 << 8
    0xC00: "Music 12",  # 12 << 8
    0xD00: "Music 13",  # 13 << 8
}

# E1 05 music modes as the vendor app defines them: wire value (byte 4) -> name.
# Source: MusicTypeExt.value, magichome2_control_page/src/pages/view/music_preview/
# music_bean_dao.dart (Dazzle Bright app, blutter asm). The names are the app's
# MusicType enum identifiers split into words, not its translated UI strings.
# Several enum members share a wire value (5 is also "energy", 6 "billiant",
# 8 "jump", 9 "colorfulAmplification", 11 "joy", 12 "firefly", 13 "scroll");
# the first member is used. In the app 1-4 are the lamp modes, 5-14 the strip
# modes, 15-18 the fireworks-lamp modes and 19-26 the newer strip modes.
IOTBT_SEGMENT_MUSIC_MODE_NAMES: Final = {
    1: "Spectrum",
    2: "Lamp Star Burst",
    3: "Spectrum Rebound",
    4: "Spectrum Launch",
    5: "Star Burst",
    6: "Stroboscopic",
    7: "Start Flash",
    8: "Specific Flash",
    9: "Brightness Change",
    10: "Drums",
    11: "Flicker",
    12: "Music Water",
    13: "Segmented Flash",
    14: "Change Color",
    15: "Meteor Fireworks",
    16: "Gradient Meteor Fireworks",
    17: "Bridge Fireworks",
    18: "Monkey Fireworks",
    19: "Colorful Flashes",
    20: "Static Colorful Strobe",
    21: "Colorful Twinkling Stars",
    22: "Flowing Color Strobe",
    23: "Flowing Between",
    24: "Single Color Flashes",
    25: "Flowing Color Strobe Fixed",
    26: "Colorful Twinkling Stars Fixed",
}

# Music effects offered to the IOTBT segment family: all 26 app modes, keyed
# (mode << 8) like IOTBT_MUSIC_EFFECTS. The eight modes that were already listed
# keep their "Music N" names and ids so existing automations still resolve; the
# other eighteen carry the app's name as well. None of the eighteen has been
# seen on a real device, and which of them a given firmware accepts is unknown.
IOTBT_SEGMENT_MUSIC_EFFECTS: Final = {
    (mode << 8): IOTBT_MUSIC_EFFECTS.get(mode << 8, f"Music {mode} ({name})")
    for mode, name in IOTBT_SEGMENT_MUSIC_MODE_NAMES.items()
}

# Scene names for the E0 01 string-light family (0xE1 0x21 command, issue #126).
# 1-42 are the position in the Aurelux app list. 43-82 are the scenes the Dazzle
# Bright app has on top of those, in that app's order and with its English names.
# Templates live in protocol.IOTBT_E0_SCENES under the same keys.
# 83-118 are the scenes of the app's voiceControlPage list
# (SymphonyControl.defaultList) that are not byte-identical to one of 1-82, in
# that list's order and with its English names. Only products 87, 88, 100 and
# 195 are offered them (protocol.IOTBT_E0_SCENES_VOICE_CONTROL*). The list has
# "Warmth" twice and its "Halloween 2" / "Halloween 3" are not the scenes 5 and
# 6 above, so three names carry a suffix to stay unique: the icon name for the
# second Warmth, the animation engine for the two Halloween scenes.
# 119-127 are the white-LED scenes of the Ollny app (IOTBT226, product 134),
# captured from that app. Their palettes use the warm-white channel only (cctV),
# so they are offered to IOTBT_E0_WARM_WHITE_PRODUCT_IDS products alone; see
# IOTBT_E0_WHITE_SCENE_IDS. The Ollny list has "Velvet Dream Time" twice (fx 0B,
# and fx 01 which fades every LED in and out); the second carries a suffix.
IOTBT_E0_EFFECTS: Final = {
    1: 'Christmas 1',
    2: 'Christmas 2',
    3: 'Christmas 3',
    4: 'Halloween 1',
    5: 'Halloween 2',
    6: 'Halloween 3',
    7: "Valentine's Day",
    8: 'Thanksgiving',
    9: "Mother's Day",
    10: "Father's Day",
    11: 'Forest Day',
    12: 'New Year',
    13: "Children's Day",
    14: 'Easter',
    15: 'Birthday',
    16: "St. Patrick's Day",
    17: 'Pumpkin Festival',
    18: 'Puppet Festival',
    19: 'Easter Eggs',
    20: 'Candy Cane',
    21: 'Carnival',
    22: 'Lemon Festival',
    23: 'Beer Festival',
    24: 'Midsummer Festival',
    25: 'Meteor Shower',
    26: 'Fantasy Fireworks',
    27: 'Summer Wind',
    28: 'Moonlight',
    29: 'Journey to the Planet',
    30: 'Dynamic Rhythm',
    31: 'Champagne Party',
    32: 'Movie Night',
    33: 'Astral Summit',
    34: 'Star Shining',
    35: 'Meteoric Crest',
    36: 'Dynamic Flow Line',
    37: 'Science',
    38: 'Midnight City',
    39: 'Advertising',
    40: 'Fireworks Festival',
    41: 'Rainbow Water',
    42: 'Quality Stroke',
    43: "Late autumn",
    44: "Sea Wave",
    45: "Iceland Blue",
    46: "Glacier Express",
    47: "Night of fireflies",
    48: "Green Meadow",
    49: "Northern Lights",
    50: "Fantasy Meteor",
    51: "Early spring",
    52: "Volcanic Eruption",
    53: "Starry night sky",
    54: "Thunder and lightning",
    55: "Game",
    56: "Party",
    57: "Trend",
    58: "Holiday",
    59: "Bonfire Party",
    60: "Neon world",
    61: "Candlelight Dinner",
    62: "Confession Surprise",
    63: "Dating",
    64: "Wedding Vow",
    65: "Music Box Beats",
    66: "Rose Petal",
    67: "Garden Picnic",
    68: "Night Lamp",
    69: "Sunlight",
    70: "Cozy",
    71: "Sports",
    72: "Work",
    73: "Dinner",
    74: "Patio",
    75: "Night View",
    76: "Cloakroom",
    77: "Rest",
    78: "Read",
    79: "Outdoor Lighting",
    80: "Childlike",
    81: "Camping",
    82: "Meditation",
    83: "Candlelight",
    84: "Christmas",
    85: "Colorful jump",
    86: "Dynamic",
    87: "Colorful gradient",
    88: "Dreamlike",
    89: "Colorful strobe",
    90: "Firefly",
    91: "Stars",
    92: "Sparkling",
    93: "Blossom",
    94: "Fireworks",
    95: "Colorful shooting stars",
    96: "Building Blocks",
    97: "Future",
    98: "Dream realm",
    99: "Colorful",
    100: "Warning",
    101: "Christmas tree",
    102: "Warmth",
    103: "Falling snow",
    104: "Sublimation",
    105: "Collision",
    106: "Segmentation",
    107: "Gorgeous",
    108: "Warmth (Cozy)",
    109: "Halloween",
    110: "Halloween 2 (Filling Breathe)",
    111: "Halloween 3 (Interval)",
    112: "Frightened",
    113: "Accumulation",
    114: "Time Travel",
    115: "Tunnel",
    116: "Shine",
    117: "Flow",
    118: "Spark",
    119: "Gentle Candlelight",
    120: "Sunset Breeze",
    121: "Moonlight Trail",
    122: "Velvet Dream Time",
    123: "Velvet Dream Time 2",
    124: "Quiet Night Thoughts",
    125: "Gentle Moonlight",
    126: "Quiet Time",
    127: "Warm Afterglow",
}

# Music modes for the E0 01 string-light family (0xEC 0x03 command, device
# microphone). Keys are CmdMusicModeType << 8, the same encoding as
# IOTBT_MUSIC_EFFECTS, so they cannot collide with the scene IDs above. Mode
# numbers and names are from the vendor app; see
# protocol.build_iotbt_e0_music_command for what is assumed about the payload.
IOTBT_E0_MUSIC_EFFECTS: Final = {
    0x100: "Music: Sync Breath",
    0x200: "Music: Async Breath",
    0x300: "Music: Gradient",
    0x400: "Music: Jump",
    0x500: "Music: Strobe",
    0x600: "Music: Background Flicker",
    0x700: "Music: Columnar Rhythm",
    0x800: "Music: Water",
    0x900: "Music: Spectrum",
}

# Music modes sent with E1 24 ("music mode V2") by two of the family's three
# vendor pages. The keys are effect IDs only (0x2400 + position), chosen so
# that they cannot collide with the scene IDs or with the EC 03 keys above; the
# bytes each one sends are in protocol.IOTBT_E0_MUSIC_V2_MODES under the same
# keys. Which products see which list: IOTBT_E0_MUSIC_V2_*_PRODUCT_IDS.
#
# voiceControlPage (87, 88, 100, 195): the app's names for the eight entries of
# SymphonyControl.musicDefaultList (biz_control_page/src/bean/
# symphony_control.dart:99136), in the app's order.
IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS: Final = {
    0x2401: "Music: Breathe",
    0x2402: "Music: Cheerful",
    0x2403: "Music: Flow",
    0x2404: "Music: Energy",
    0x2405: "Music: Twinkle",
    0x2406: "Music: Relax",
    0x2407: "Music: Brisk",
    0x2408: "Music: Passion",
}
# voiceControlSymphonyPage (253, 514): the ten entries of that page's default
# list, in the app's order. The app shows an animated preview for each and no
# text, so the names are the app's MusicType enum identifiers split into words
# (starBurstMusic2, stroboScopic, startFlash, specificFlash,
# colorfulAmplification, drums, flicker2, musicWater2, segmentedFlash,
# changeColor), written like IOTBT_SEGMENT_MUSIC_MODE_NAMES.
IOTBT_E0_MUSIC_V2_SYMPHONY_EFFECTS: Final = {
    0x2411: "Music: Star Burst",
    0x2412: "Music: Stroboscopic",
    0x2413: "Music: Start Flash",
    0x2414: "Music: Specific Flash",
    0x2415: "Music: Colorful Amplification",
    0x2416: "Music: Drums",
    0x2417: "Music: Flicker",
    0x2418: "Music: Music Water",
    0x2419: "Music: Segmented Flash",
    0x241A: "Music: Change Color",
}
IOTBT_E0_MUSIC_V2_EFFECTS: Final = {
    **IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS,
    **IOTBT_E0_MUSIC_V2_SYMPHONY_EFFECTS,
}

# IOTBT Segment-based effects (0xE1 0x01 command)
# Source: User protocol capture (Dec 2025) - IOTBT devices with addressable segments
# These devices use 0xE1 0x03 for color, 0xE1 0x01 for effects, 0x3B for power
# Effects are numbered 1-99 (similar to addressable strip effects)
# IOTBT segment-based scene effects (0xE1 0x01 command).
# Names and ordering of 1-46 come from the Surplife/MagicHome app's built-in scene
# list, captured from an IOTBT6BA via GitHub issue #83. The integer key is the
# position in that list, NOT the device's internal scene byte (the app's
# performMode): that byte is not unique (e.g. several scenes share 0x03), so the
# full per-scene template lives in protocol.IOTBT_SEGMENT_EFFECT_SCENES, keyed by
# the same id. Keep the two dicts aligned (same keys, same order).
# 47 onwards are further presets from the vendor app's own table, not captured
# from a device (see the note in protocol.py). Names are the app's, written in
# the same style as 1-46 (title case, no apostrophes or full stops); the app's
# exact string is in the trailing comment where it differs. Do not renumber or
# rename 1-46: automations refer to them by name.
IOTBT_SEGMENT_EFFECTS: Final = {
    1: "Game",
    2: "Party",
    3: "Trend",
    4: "Sports",
    5: "Holiday",
    6: "Dating",
    7: "Meditation",
    8: "Work",
    9: "Birthday",
    10: "Dinner",
    11: "Iceland Blue",
    12: "Glacier Express",
    13: "Firefly Night",
    14: "Green Grass",
    15: "Northern Lights",
    16: "Dream Meteor",
    17: "Early Spring",
    18: "Late Autumn",
    19: "Midnight City",
    20: "Volcanic Eruption",
    21: "Starry Night Sky",
    22: "Lightning And Thunder",
    23: "Meteor Shower",
    24: "Dream Fireworks",
    25: "Christmas 1",
    26: "Christmas 2",
    27: "Halloween 1",
    28: "Halloween 2",
    29: "Valentines Day",
    30: "Thanksgiving",
    31: "Mothers Day",
    32: "Forest Day",
    33: "Fathers Day",
    34: "New Year",
    35: "Childrens Day",
    36: "Easter",
    37: "Summer Idyll",
    38: "Sea Dream",
    39: "Love And Dreams",
    40: "Spring Fishing",
    41: "Neon World",
    42: "Dreamland",
    43: "Summer Wind",
    44: "Planet Journey",
    45: "Warning",
    46: "Color Collision",
    # Atmosphere tab
    47: "Coffee Around",  # app: "Coffee around"
    48: "Alice In Wonderland",  # app: "Alice in Wonderland"
    49: "Disneyland",
    50: "Star Of Ocean",
    51: "Lighting Ceremony",  # app: "Lighting ceremony"
    52: "Angel",
    # Weather tab
    53: "Sunshine",
    54: "Starlit Sky",  # app: "Starlit sky"
    # Festival tab
    55: "Turkey Party",  # app: "Turkey party"
    56: "Pitchfork Music 1",
    57: "Pitchfork Music 2",
    58: "St Patricks Day",  # app: "St. Patrick's Day"
    59: "Pancake Day",  # app: "Pancake day"
    60: "Carnival",
    61: "Pumpkin Festival",
    62: "Puppet Festival",
    63: "Easter Eggs",  # app: "Easter eggs"
    64: "Candy Cane",
    65: "Carnival Day",
    66: "The Spring Festival",
    # Life tab
    67: "Go Home",
    68: "Inverted Image",
    69: "City Noise",  # app: "City noise"
    70: "Coffee Time",  # app: "Coffee time"
    71: "Tipsy",
    72: "Secret Corner",  # app: "Secret corner"
    73: "Fireworks On Earth",  # app: "Fireworks on Earth"
    74: "Visual Feast",  # app: "Visual feast"
    75: "Wall Lamp",  # app: "Wall lamp"
    76: "Market",
    77: "Graffiti Wall",
}

# ---------------------------------------------------------------------------
# Where the app's command choice is NOT followed, and the field evidence why.
#
# The integration follows the vendor app's per-product, per-version choice of
# command (ble_devices.json function lists and templates). A product is listed
# here only when a user or a capture confirmed the command the integration
# already sent, on a firmware for which the app's form has not been seen on
# the wire. Remove an entry when a capture of the app's form turns up.
# ---------------------------------------------------------------------------

# Power stays `3B 23/24` (switch_led_v2) at every version, instead of
# `71 23/24 0F` (switch_led) below the version the database gives.
#   0x33 (51): issue #86, two strips "working as expected" on 2.0.1-beta8.
#   0x35 (53): issue #71, bulbs turn on and take colours and effects on v2.
#   0x41 (65): issue #119, IOTWF1BB at LED version 4 (the database gives
#              switch_led_v2 from 8): power and brightness confirmed on beta24.
POWER_3B_FIELD_CONFIRMED_PRODUCT_IDS: Final = frozenset({0x33, 0x35, 0x41})

# Colour stays the 9-byte `31 R G B 00 00 F0 0F cks`, instead of the product's
# own 8-byte `colour_data` template.
#   0x33 (51): issue #86, as above. The app's form for 0x33 is
#              `31 R G B 00 00 0F cks` ([json] and [asm]); no capture of it.
COLOUR_0x31_9BYTE_FIELD_CONFIRMED_PRODUCT_IDS: Final = frozenset({0x33})

# RGBCW bulbs whose state (0x81 reply and advert state block) is decoded the
# way ZENGGE RGBCWBulbDeviceInfo does (issue #106). Products 0x35 and 0x0E use
# that class, and 0x1E, 0x29 and 0x3B extend the 0x35 class. White/CCT mode is
# a mode byte in RGBCW_BULB_WHITE_MODES with WW (byte 9) or CW (byte 11) above
# zero (RGBCWBulbDeviceInfo.o0()). Brightness is (WW + CW) / 255 and the colour
# temperature CW / (WW + CW) from 2700 K to 6500 K (BaseDeviceInfo, around
# line 586). Byte 4 is not a colour-mode flag on these bulbs (0x17 on a
# Bulb_RGBCW_R120 at LED version 9). Otherwise the frame is RGB from bytes 6-8.
RGBCW_BULB_STATE_PRODUCT_IDS: Final = frozenset({0x35, 0x0E, 0x1E, 0x29, 0x3B})
RGBCW_BULB_WHITE_MODES: Final = frozenset({0x61, 0x62, 0x63, 0xA1, 0xA2})

# Product 0xA1 (old Symphony): the `symp_scene` effect numbers, 100-399, shown
# as "Effect 1" to "Effect 300" (the old app's "Build" effects 1-300).
SYMP_SCENE_FIRST_MODEL: Final = 100
SYMP_SCENE_EFFECT_COUNT: Final = 300

# Product IDs with special speed encoding (inverted 0x01-0x1F scale)
# Source: model_0x54.py, protocol_docs/07a_effect_commands_by_device.md
# These devices use inverted speed where 0x01=fastest, 0x1F=slowest
# Note: Symphony devices (0xA1-0xAD) do NOT use inverted speed: the 0x42
# command (and 0xA1's 0x61) carries speed 1-100 (symp_scene_v2 / symp_scene)
INVERTED_SPEED_PRODUCT_IDS: Final = {
    0x54, 0x55, 0x62, 0x5B,  # Strip controllers
    # Ctrl_Mini_RGB_Mic. ble_devices.json declares scene_data_v2 with
    # speed min=1 max=31 for both product IDs, and we send effects via the
    # 0x38 command (38{model}{speed}{bright}) with the inverted 1-31 encoding.
    # The state the device reports back is therefore also 1-31, not 0-100.
    0x08, 0x3C,
}

# Product ID to capabilities mapping
# Source: protocol_docs/04_device_identification_capabilities.md
# Source: protocol_docs/09_effects_addressable_led_support.md
# Note: brightness_scale and speed_scale default to PERCENT if not specified
PRODUCT_CAPABILITIES: Final = {
    # Controllers with RGB + White (RGBWBoth / RGBCWBoth)
    4:   {"name": "Ctrl_RGBW_UFO", "has_rgb": True, "has_ww": True, "has_cw": False, "effect_type": EffectType.SIMPLE},
    6:   {"name": "Ctrl_Mini_RGBW", "has_rgb": True, "has_ww": True, "has_cw": False, "effect_type": EffectType.SIMPLE},
    7:   {"name": "Ctrl_Mini_RGBCW", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.SIMPLE},
    32:  {"name": "Ctrl_Mini_RGBW", "has_rgb": True, "has_ww": True, "has_cw": False, "effect_type": EffectType.SIMPLE},
    37:  {"name": "Ctrl_RGBCW_Both", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.SIMPLE},
    38:  {"name": "Ctrl_Mini_RGBW", "has_rgb": True, "has_ww": True, "has_cw": False, "effect_type": EffectType.SIMPLE},
    39:  {"name": "Ctrl_Mini_RGBW", "has_rgb": True, "has_ww": True, "has_cw": False, "effect_type": EffectType.SIMPLE, "uses_color_v2": True},
    72:  {"name": "Ctrl_Mini_RGBW_Mic", "has_rgb": True, "has_ww": True, "has_cw": False, "effect_type": EffectType.SIMPLE, "has_builtin_mic": True, "mic_cmd_format": "simple"},

    # Controllers with RGB only
    # Product 0x08 uses rgb_mini_mic protocol (NOT Symphony)
    # Color: 0x31 format, State: wifibleLightStandardV1 (mode 0x61)
    # Source: Expert research confirmed this is NOT a Symphony device
    8:   {"name": "Ctrl_Mini_RGB_Mic", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SIMPLE, "has_builtin_mic": True, "mic_cmd_format": "simple", "uses_0x38_effects": True, "has_candle_mode": True, "has_brightness_cmd": True},  # 0x08
    16:  {"name": "ChristmasLight", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SIMPLE},
    # 0x3C is the same Ctrl_Mini_RGB_Mic device as 0x08 - identical function
    # list in ble_devices.json (scene_data_v2, colour_data_v2, bright_value_v2,
    # candle_data, set_mic_info). Without this entry it fell through to the
    # unknown-product fallback, which assumes EffectType.SYMPHONY.
    60:  {"name": "Ctrl_Mini_RGB_Mic", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SIMPLE, "has_builtin_mic": True, "mic_cmd_format": "simple", "uses_0x38_effects": True, "has_candle_mode": True, "has_brightness_cmd": True},  # 0x3C
    51:  {"name": "Ctrl_Mini_RGB", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SIMPLE, "has_color_order": True, "uses_0x38_effects": True},

    # CCT only - no RGB
    9:   {"name": "Ctrl_Ceiling_CCT", "has_rgb": False, "has_ww": True, "has_cw": True, "effect_type": EffectType.NONE},
    22:  {"name": "Magnetic_CCT", "has_rgb": False, "has_ww": True, "has_cw": True, "effect_type": EffectType.NONE},
    28:  {"name": "TableLamp_CCT", "has_rgb": False, "has_ww": True, "has_cw": True, "effect_type": EffectType.NONE},
    82:  {"name": "Bulb_CCT", "has_rgb": False, "has_ww": True, "has_cw": True, "effect_type": EffectType.NONE},
    98:  {"name": "Ctrl_CCT", "has_rgb": False, "has_ww": True, "has_cw": True, "effect_type": EffectType.NONE},

    # Dimmer only
    23:  {"name": "Magnetic_Dim", "has_rgb": False, "has_ww": False, "has_cw": False, "has_dim": True, "effect_type": EffectType.NONE},
    33:  {"name": "Bulb_Dim", "has_rgb": False, "has_ww": False, "has_cw": False, "has_dim": True, "effect_type": EffectType.NONE},
    65:  {"name": "Ctrl_Dim", "has_rgb": False, "has_ww": False, "has_cw": False, "has_dim": True, "effect_type": EffectType.NONE},

    # Bulbs with RGBCW
    14:  {"name": "FloorLamp_RGBCW", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.SIMPLE},
    30:  {"name": "CeilingLight_RGBCW", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.SIMPLE},
    53:  {"name": "Bulb_RGBCW_R120", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.SIMPLE},
    59:  {"name": "Bulb_RGBCW", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.SIMPLE},
    68:  {"name": "Bulb_RGBW", "has_rgb": True, "has_ww": True, "has_cw": False, "effect_type": EffectType.SIMPLE},
    84:  {"name": "Downlight_RGBW", "has_rgb": True, "has_ww": True, "has_cw": False, "effect_type": EffectType.SIMPLE, "has_candle_mode": True, "uses_0x38_effects": True},  # 0x54
    # Product 0x5B (91): a SIMPLE strip with candle mode and `38` effects, as
    # in every release up to 2.0.1-beta34. beta35 re-typed it as an addressable
    # Symphony product (`3B A1` colour, `42` / `41` effects, `62` / `63` LED
    # settings) because the app database (Dazzle Bright, DB v43) gives 91 the
    # same row as 121 and 170: hc3, symphonyE1, wifibleSymphony, IC settings.
    # That change is reverted. The database functions for 91 are
    # custom_data_hc3 (E1 01), static_colorful_hc3 (E1 03) and set_wiring_v2
    # (E0 14), so `42` / `41` / `62` / `63` are not app commands for it
    # either, and what the app really sends cannot be read: no launcher
    # matches product 91 and it has no panel in this app build. With no
    # capture and no app page, the long-standing bytes stay. The typing itself
    # came from the v1 integration's model_0x5b.py, which v1 chose by
    # manufacturer data byte 0 and not by product ID, so it is not confirmed
    # on a real product 91 either.
    91:  {"name": "Strip_Controller", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SIMPLE, "has_candle_mode": True, "uses_0x38_effects": True},  # 0x5B

    # Switches and Sockets - not supported as lights
    11:  {"name": "Switch_1c", "is_switch": True, "effect_type": EffectType.NONE},
    147: {"name": "Switch_1C", "is_switch": True, "effect_type": EffectType.NONE},
    148: {"name": "Switch_1c_Watt", "is_switch": True, "effect_type": EffectType.NONE},
    149: {"name": "Switch_2c", "is_switch": True, "effect_type": EffectType.NONE},
    150: {"name": "Switch_4c", "is_switch": True, "effect_type": EffectType.NONE},
    151: {"name": "Socket_1c", "is_switch": True, "effect_type": EffectType.NONE},

    # Special devices
    26:  {"name": "ChristmasLight", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SIMPLE},
    27:  {"name": "SprayLight", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SIMPLE},
    29:  {"name": "FillLight", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.ADDRESSABLE_0x53, "has_segments": True},
    41:  {"name": "MirrorLight", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.SIMPLE},
    209: {"name": "Digital_Light", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True},

    # IOTBT devices (default family: the vendor curtain-light command set, which
    # this integration calls "telink"; see the naming note at IOTBT_PROTOCOL_AUTO)
    # Source: protocol_docs/17_device_configuration.md - IOTBT Command Reference
    # Uses different protocol: 0x71 power, 0xE2 hue-based color, 0xE0 0x02 effects, 0xE1 0x05 music
    0:   {"name": "IOTBT_Device", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.IOTBT, "is_iotbt": True, "has_builtin_mic": True, "mic_cmd_format": "iotbt"},

    # Ring/Strip lights with background color support
    # Note: product_id 0x53 (83) uses ADDRESSABLE_0x53 effect format (4 bytes, NO checksum)
    83:  {"name": "RingLight_0x53", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.ADDRESSABLE_0x53, "has_segments": True},  # 0x53
    86:  {"name": "RingLight_0x56", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_bg_color": True},  # 0x56
    128: {"name": "RingLight_0x80", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_bg_color": True},  # 0x80

    # Ceiling lights
    # Product 61 (0x3D): Briturn / Zengge ceiling lamp, issue #184. A white
    # centre panel (colour temperature) plus an addressable RGB ring, exclusive
    # of each other as they are in the vendor app. Power, colour and colour
    # temperature already worked through the unknown-product fallback, but that
    # fallback assumes EffectType.SYMPHONY without has_ic_config or
    # has_bg_color, so effects went out as the legacy 0x38 scene command, which
    # the lamp ignores.
    # The vendor database row is categoryCode hc3, protocol symphonyE1, state
    # protocol wifibleSymphonyCeilingLamp, with custom_data_hc3,
    # static_colorful_hc3, music_data_hc3 and smear_hc3. The Dazzle Bright app
    # routes 61 to ceilingLampHomePage (analysis/A_products_routing.md:66) and
    # that page's scenes component calls createSymphonyCustomCommandCommand,
    # which writes `E1 01 <isPreview> ...`
    # (app_common_command_lib/symphony_custom/builder.dart:6) with no channel
    # prefix: the same wire format as the IOTBT segment family, so the scene
    # table in protocol.IOTBT_SEGMENT_EFFECT_SCENES drives it as it stands.
    # Only effect_type is set to the segment family. The colour, colour
    # temperature and power paths key off has_rgb / has_ww / has_cw and are
    # left as they are, because they are confirmed working on hardware.
    # has_ceiling_channels: the lamp's two halves can be switched on and off
    # separately with E0 1A, the command behind the app's "Main light" and
    # "Secondary light" tabs, offered as the lednetwf_ble.set_channel_power
    # action. Ordinary turn_on / turn_off still send 3B 23, which works.
    61:  {"name": "CeilingLamp_Segment", "has_rgb": True, "has_ww": True, "has_cw": True, "effect_type": EffectType.IOTBT_SEGMENT, "has_ceiling_channels": True},  # 0x3D
    225: {"name": "Ctrl_Ceiling", "has_rgb": False, "has_ww": True, "has_cw": True, "effect_type": EffectType.NONE},
    226: {"name": "Ctrl_Ceiling_Assist", "has_rgb": False, "has_ww": True, "has_cw": True, "effect_type": EffectType.NONE},

    # Symphony controllers - addressable RGB with effects
    # Source: protocol_docs/14_symphony_background_colors.md - effects 5-18 support FG+BG colors via 0x41 command
    # Note: has_builtin_mic based on Java source - devices using MusicModeFragment have mic, MusicModeFragmentWithoutMic don't
    161: {"name": "Ctrl_RGB_Symphony", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True},
    162: {"name": "Ctrl_RGB_Symphony_new", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True, "has_builtin_mic": True, "mic_cmd_format": "symphony"},
    163: {"name": "Ctrl_RGB_Symphony_new", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True, "has_builtin_mic": True, "mic_cmd_format": "symphony"},
    164: {"name": "Ctrl_RGB_Symphony_new", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True},  # Uses phone mic, no built-in
    166: {"name": "Ctrl_RGB_Symphony_new", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True, "has_builtin_mic": True, "mic_cmd_format": "symphony"},
    167: {"name": "Ctrl_RGB_Symphony_new", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True, "has_builtin_mic": True, "mic_cmd_format": "symphony"},
    169: {"name": "Ctrl_RGB_Symphony_new", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True, "has_builtin_mic": True, "mic_cmd_format": "symphony"},

    # Symphony Line strips
    170: {"name": "Symphony_Line", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True},  # 0xAA
    171: {"name": "Symphony_Line", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True},  # 0xAB

    # LED Curtain Lights - matrix displays using Symphony protocol
    # Source: protocol_docs/13_led_curtain_lights.md
    172: {"name": "Symphony_Curtain", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True},  # 0xAC
    173: {"name": "Symphony_Curtain", "has_rgb": True, "has_ww": False, "has_cw": False, "effect_type": EffectType.SYMPHONY, "has_segments": True, "has_ic_config": True, "has_bg_color": True},  # 0xAD
}


def get_device_capabilities(product_id: int | None) -> dict:
    """Get device capabilities from product ID.

    For known devices, returns documented capabilities.
    For unknown devices, returns a stub indicating probing is needed.

    Source: protocol_docs/04_device_identification_capabilities.md
    """
    if product_id is None:
        caps = {
            "name": "Unknown",
            "has_rgb": None,
            "has_ww": None,
            "has_cw": None,
            "effect_type": EffectType.NONE,
            "needs_probing": True,
        }
        _LOGGER.debug(
            "Device capabilities for product_id=None: %s (probing required)",
            caps
        )
        return caps

    if product_id in PRODUCT_CAPABILITIES:
        caps = PRODUCT_CAPABILITIES[product_id].copy()
        caps["needs_probing"] = caps.get("is_stub", False)
        _LOGGER.debug(
            "Device capabilities for product_id=0x%02X (%d): name=%s, "
            "has_rgb=%s, has_ww=%s, has_cw=%s, effect_type=%s, needs_probing=%s",
            product_id, product_id,
            caps.get("name"),
            caps.get("has_rgb"),
            caps.get("has_ww"),
            caps.get("has_cw"),
            caps.get("effect_type"),
            caps.get("needs_probing"),
        )
        return caps

    # Unknown product ID - needs capability probing
    # Per protocol docs: "For devices with unknown Product ID (0x00) or stub classes, probe capabilities"
    caps = {
        "name": f"Unknown_0x{product_id:02X}",
        "has_rgb": None,
        "has_ww": None,
        "has_cw": None,
        "effect_type": EffectType.SYMPHONY,  # Assume modern device with Symphony support
        "needs_probing": True,
    }
    _LOGGER.debug(
        "Device capabilities for UNKNOWN product_id=0x%02X (%d): %s (probing required)",
        product_id, product_id, caps
    )
    return caps


def is_supported_device(product_id: int | None) -> bool:
    """Check if a device might be supported (not a known switch/socket).

    Unknown devices return True since they should be probed for capabilities.
    Only explicitly-known switches/sockets return False.

    Source: protocol_docs/04_device_identification_capabilities.md
    """
    if product_id is None:
        # Unknown product ID - allow and probe
        return True

    caps = PRODUCT_CAPABILITIES.get(product_id)
    if caps is None:
        # Unknown product ID - allow and probe
        return True

    # Only exclude known switches/sockets
    if caps.get("is_switch"):
        return False

    return True


def needs_capability_probing(product_id: int | None) -> bool:
    """Check if device needs capability probing.

    Returns True for unknown product IDs or stub device classes.

    Source: protocol_docs/04_device_identification_capabilities.md
    """
    if product_id is None:
        return True

    if product_id not in PRODUCT_CAPABILITIES:
        return True

    return PRODUCT_CAPABILITIES[product_id].get("is_stub", False)


def get_effect_list(
    effect_type: EffectType,
    has_bg_color: bool = False,
    has_ic_config: bool = False,
    has_builtin_mic: bool = False,
    has_candle_mode: bool = False,
    iotbt_effect_count: int = IOTBT_DEFAULT_EFFECT_COUNT,
    iotbt_e0_hidden_scenes: frozenset[int] = frozenset(),
    iotbt_music: bool = True,
    iotbt_product_id: int | None = None,
) -> list[str]:
    """Get list of effect names for the given effect type.

    Args:
        effect_type: The effect command type for the device
        has_bg_color: If True, include static effects that support background color
        has_ic_config: If True, device is a Symphony controller (0xA1-0xAD), not 0x56/0x80
        has_builtin_mic: If True, include "Sound Reactive" option for devices with built-in mic
        has_candle_mode: If True, include "Candle Mode" option (0x54, 0x5B devices)
        iotbt_effect_count: Number of 0xE0 0x02 effects for IOTBT devices
            (see IOTBT_EFFECT_COUNT_BY_PRODUCT)
        iotbt_e0_hidden_scenes: E1 21 scene and EC 03 / E1 24 music IDs to
            leave out for this product (see protocol.iotbt_e0_hidden_scenes)
        iotbt_music: IOTBT (Telink) only. If False, leave out the E1 05
            "Music N" effects. False for v3 devices (product 62 or the 'v3'
            override): their database row has no symphonyE1, music_data_hc3
            or microphone_V2, and the app sends E1 05 only from the symphony
            music pages.

    Returns:
        List of effect names
    """
    effects = []

    if effect_type == EffectType.SIMPLE:
        effects = list(SIMPLE_EFFECTS.values())
    elif effect_type == EffectType.SYMPHONY:
        if has_ic_config:
            # True Symphony devices (0xA1-0xAD):
            # - Settled Mode effects (1-10) via 0x41 command with FG+BG colors
            # - Function Mode effects (1-100) via 0x42 command
            effects = list(SYMPHONY_SETTLED_EFFECTS.values())
            effects.extend(list(SYMPHONY_EFFECTS.values()))
        elif has_bg_color:
            # 0x56/0x80 devices: Static effects + Regular effects. There are
            # no "Sound Reactive N" entries: no app has a 0x73 form for these
            # products, and the 15 that were listed sent nothing.
            effects = list(STATIC_EFFECTS_WITH_BG.values())
            effects.extend(list(STRIP_EFFECTS.values()))
            effects.append("Cycle Modes")
        else:
            # Fallback for unknown Symphony-type devices: numbered effects
            effects = list(SYMPHONY_EFFECTS.values())
    elif effect_type == EffectType.ADDRESSABLE_0x53:
        # 0x53 Ring Light effects (113 effects + Cycle All)
        effects = list(ADDRESSABLE_0x53_EFFECTS.values())
    elif effect_type == EffectType.IOTBT:
        # IOTBT devices have 12 effects via 0xE0 0x02 command (more on some
        # products, see IOTBT_EFFECT_COUNT_BY_PRODUCT)
        # Plus the music reactive effects via 0xE1 0x05 command, except on v3
        effects = list(get_iotbt_effects(iotbt_effect_count, iotbt_product_id).values())
        if iotbt_music:
            effects.extend(list(get_iotbt_music_effects(iotbt_product_id).values()))
    elif effect_type == EffectType.IOTBT_E0:
        effects = [
            name for eid, name in IOTBT_E0_EFFECTS.items()
            if eid not in iotbt_e0_hidden_scenes
        ]
        # EC 03 or E1 24 music modes, whichever the product's vendor page
        # sends. This family never gets the E1 05 "Music N" effects.
        effects.extend(
            name for eid, name in IOTBT_E0_MUSIC_EFFECTS.items()
            if eid not in iotbt_e0_hidden_scenes
        )
        effects.extend(
            name for eid, name in IOTBT_E0_MUSIC_V2_EFFECTS.items()
            if eid not in iotbt_e0_hidden_scenes
        )
        # EC 07 multi-colour presets (hidden except on
        # IOTBT_E0_MULTICOLOUR_PRODUCT_IDS, see protocol.iotbt_e0_hidden_scenes)
        effects.extend(
            name for eid, name in IOTBT_E0_MULTICOLOUR_EFFECTS.items()
            if eid not in iotbt_e0_hidden_scenes
        )
    elif effect_type == EffectType.IOTBT_SEGMENT:
        # IOTBT segment devices: scenes via 0xE1 0x01, music modes via 0xE1 0x05
        effects = list(IOTBT_SEGMENT_EFFECTS.values())
        effects.extend(list(IOTBT_SEGMENT_MUSIC_EFFECTS.values()))

    # Add sound reactive option for devices with built-in microphone (non-IOTBT)
    # IOTBT devices have specific music effects listed above instead
    if has_builtin_mic and effect_type not in _IOTBT_EFFECT_TYPES:
        effects.append("Sound Reactive")

    # Add candle mode option for devices that support it (0x54, 0x5B)
    if has_candle_mode:
        effects.append("Candle Mode")

    return effects


# IOTBT families use their own music effects (0xE1 0x05, or 0xEC 0x03 / 0xE1 0x24
# on the E0 01 family); the generic
# "Sound Reactive" (0x73) command does nothing on them.
_IOTBT_EFFECT_TYPES: Final = frozenset(
    {EffectType.IOTBT, EffectType.IOTBT_SEGMENT, EffectType.IOTBT_E0}
)

# Special marker for sound reactive mode (not a real effect ID)
SOUND_REACTIVE_MARKER: Final = 0xFFFF

# Special marker for candle mode (0x39 command, not a standard effect)
# Used by product IDs 0x54 and 0x5B
CANDLE_MODE_MARKER: Final = 0xFFFE


def get_effect_id(
    effect_name: str,
    effect_type: EffectType,
    has_bg_color: bool = False,
    has_ic_config: bool = False,
    has_builtin_mic: bool = False,
    has_candle_mode: bool = False,
    iotbt_effect_count: int = IOTBT_DEFAULT_EFFECT_COUNT,
    iotbt_e0_hidden_scenes: frozenset[int] = frozenset(),
    iotbt_music: bool = True,
    iotbt_product_id: int | None = None,
) -> int | None:
    """Get effect ID from name.

    Args:
        effect_name: Effect name to look up
        effect_type: The effect command type for the device
        has_bg_color: If True, check static effects that support background color
        has_ic_config: If True, device is a Symphony controller (0xA1-0xAD), not 0x56/0x80
        has_builtin_mic: If True, recognize "Sound Reactive" effect
        has_candle_mode: If True, recognize "Candle Mode" effect (0x54, 0x5B devices)
        iotbt_effect_count: Number of 0xE0 0x02 effects for IOTBT devices
            (see IOTBT_EFFECT_COUNT_BY_PRODUCT)
        iotbt_e0_hidden_scenes: E1 21 scene and EC 03 / E1 24 music IDs to
            leave out for this product (see protocol.iotbt_e0_hidden_scenes)
        iotbt_music: IOTBT (Telink) only. If False, leave out the E1 05
            "Music N" effects. False for v3 devices (product 62 or the 'v3'
            override): their database row has no symphonyE1, music_data_hc3
            or microphone_V2, and the app sends E1 05 only from the symphony
            music pages.

    Returns:
        Effect ID or None if not found.
        Returns SOUND_REACTIVE_MARKER (0xFFFF) for "Sound Reactive" effect.
        Returns CANDLE_MODE_MARKER (0xFFFE) for "Candle Mode" effect.
    """
    # Check for special modes first (not real effect IDs)
    if (effect_name == "Sound Reactive" and has_builtin_mic
            and effect_type not in _IOTBT_EFFECT_TYPES):
        return SOUND_REACTIVE_MARKER
    if effect_name == "Candle Mode" and has_candle_mode:
        return CANDLE_MODE_MARKER
    if effect_type == EffectType.SIMPLE:
        for eid, name in SIMPLE_EFFECTS.items():
            if name == effect_name:
                return eid
    elif effect_type == EffectType.SYMPHONY:
        if has_ic_config:
            # True Symphony devices (0xA1-0xAD):
            # - Settled Mode effects (1-10) via 0x41 command with FG+BG colors
            # - Function Mode effects (1-100) via 0x42 command
            # Check Settled Mode effects first (encode with << 8 to distinguish from Function Mode)
            for eid, name in SYMPHONY_SETTLED_EFFECTS.items():
                if name == effect_name:
                    # Encode Settled effects with << 8 to distinguish from Function Mode
                    return eid << 8
            # Then check Function Mode effects (1-100)
            for eid, name in SYMPHONY_EFFECTS.items():
                if name == effect_name:
                    return eid
        elif has_bg_color:
            # 0x56/0x80 devices: Check static effects and strip effects
            for eid, name in STATIC_EFFECTS_WITH_BG.items():
                if name == effect_name:
                    # Static effects use ID << 8 to distinguish from regular effects
                    return eid << 8
            for eid, name in STRIP_EFFECTS.items():
                if name == effect_name:
                    return eid
            if effect_name == "Cycle Modes":
                return 255
        else:
            # Fallback for unknown Symphony-type devices: numbered effects
            for eid, name in SYMPHONY_EFFECTS.items():
                if name == effect_name:
                    return eid
    elif effect_type == EffectType.ADDRESSABLE_0x53:
        for eid, name in ADDRESSABLE_0x53_EFFECTS.items():
            if name == effect_name:
                return eid
    elif effect_type == EffectType.IOTBT:
        # Regular effects (1-12, or more for products in IOTBT_EFFECT_COUNT_BY_PRODUCT)
        for eid, name in get_iotbt_effects(iotbt_effect_count, iotbt_product_id).items():
            if name == effect_name:
                return eid
        # Music reactive effects (encoded as effect_num << 8)
        if iotbt_music:
            for eid, name in get_iotbt_music_effects(iotbt_product_id).items():
                if name == effect_name:
                    return eid  # Already encoded (e.g., 0x100 for Music 1)
    elif effect_type == EffectType.IOTBT_E0:
        for eid, name in IOTBT_E0_EFFECTS.items():
            if name == effect_name and eid not in iotbt_e0_hidden_scenes:
                return eid
        for eid, name in IOTBT_E0_MUSIC_EFFECTS.items():
            if name == effect_name and eid not in iotbt_e0_hidden_scenes:
                return eid  # Already encoded (mode << 8)
        for eid, name in IOTBT_E0_MUSIC_V2_EFFECTS.items():
            if name == effect_name and eid not in iotbt_e0_hidden_scenes:
                return eid
        for eid, name in IOTBT_E0_MULTICOLOUR_EFFECTS.items():
            if name == effect_name and eid not in iotbt_e0_hidden_scenes:
                return eid
    elif effect_type == EffectType.IOTBT_SEGMENT:
        # Segment scenes via 0xE1 0x01 command
        for eid, name in IOTBT_SEGMENT_EFFECTS.items():
            if name == effect_name:
                return eid
        for eid, name in IOTBT_SEGMENT_MUSIC_EFFECTS.items():
            if name == effect_name:
                return eid  # Already encoded (e.g., 0x100 for Music 1)
    return None


def get_brightness_scale(product_id: int | None) -> ValueScale:
    """Get the brightness value scale for a product ID.

    Most devices report brightness as 0-100 percentage in manufacturer data.
    Some newer devices may report 0-255 directly.

    Args:
        product_id: Device product ID

    Returns:
        ValueScale indicating how to interpret brightness values
    """
    # Currently all known devices use percentage scale for brightness
    # The > 100 values we saw were likely bugs or malformed data
    # Per protocol docs and old integration, manufacturer data should be 0-100
    return ValueScale.PERCENT


def get_speed_scale(product_id: int | None) -> ValueScale:
    """Get the effect speed value scale for a product ID.

    Most devices report speed as 0-100 percentage.
    0x54, 0x55, 0x62, 0x5B devices use inverted 0x01-0x1F scale.

    Args:
        product_id: Device product ID

    Returns:
        ValueScale indicating how to interpret speed values
    """
    if product_id is not None and product_id in INVERTED_SPEED_PRODUCT_IDS:
        return ValueScale.INVERTED_31
    return ValueScale.PERCENT


def convert_brightness_from_adv(raw_value: int, product_id: int | None) -> int:
    """Convert advertisement brightness value to Home Assistant 0-255 scale.

    Args:
        raw_value: Raw brightness value from advertisement data
        product_id: Device product ID

    Returns:
        Brightness value in 0-255 range
    """
    scale = get_brightness_scale(product_id)

    if scale == ValueScale.RAW_255:
        # Value is already 0-255
        return max(0, min(255, raw_value))
    elif scale == ValueScale.PERCENT:
        # Value is 0-100 percentage, convert to 0-255
        # Handle potential overflow (device reporting 0-255 when we expect 0-100)
        if raw_value > 100:
            _LOGGER.debug(
                "Brightness %d exceeds expected 0-100 range for product_id=0x%02X, "
                "treating as raw 0-255 value",
                raw_value, product_id or 0
            )
            return max(0, min(255, raw_value))
        return int(raw_value * 255 / 100)

    return max(0, min(255, raw_value))


def convert_speed_to_inverted_31(speed_pct: int) -> int:
    """Convert a UI speed percentage (0-100) to the inverted 1-31 protocol byte.

    1 = fastest, 31 = slowest. Used by the 0x38/0x61 effect commands
    (scene_data_v2 / scene_data, both declare speed min=1 max=31).

    Integer arithmetic is deliberate: the float form
    ``1 + int(30 * (1.0 - pct / 100))`` truncates the wrong way for values
    such as 80% (30 * 0.19999999999999996 = 5.999... -> 5), which made the
    encoder disagree with convert_speed_from_adv() and let the speed drift
    on every state round-trip.
    """
    speed_pct = max(0, min(100, speed_pct))
    return max(1, min(31, 1 + (30 * (100 - speed_pct)) // 100))


def convert_speed_from_inverted_31(raw_value: int) -> int:
    """Convert the inverted 1-31 protocol speed byte to a 0-100 percentage.

    0x01 = 100% (fastest), 0x1F = slowest.

    This must be the exact inverse of convert_speed_to_inverted_31():
        raw = 1 + (30 * (100 - pct)) // 100
    Otherwise the value drifts every time state is read back and fed into
    the next effect command.

    Inverting that: raw-1 <= 0.3 * (100 - pct) < raw, so any pct in
    (100 - 10*raw/3, 100 - 10*(raw-1)/3] encodes back to the same byte.
    Take the top of that interval so decode(encode(pct)) is a fixed point.
    """
    raw_value = max(0x01, min(0x1F, raw_value))
    speed_pct = int(100 - 10 * (raw_value - 1) / 3)
    # Floor at 1, kept from when set_effect() treated a stored speed of 0 as
    # "unset". It no longer does, but changing the floor changes what every
    # inverted product reads back, so it is left for a separate fix.
    return max(1, min(100, speed_pct))


def convert_speed_from_adv(raw_value: int, product_id: int | None) -> int:
    """Convert advertisement speed value to 0-100 percentage scale.

    Args:
        raw_value: Raw speed value from advertisement data
        product_id: Device product ID

    Returns:
        Speed value in 0-100 range
    """
    scale = get_speed_scale(product_id)

    if scale == ValueScale.INVERTED_31:
        # 0x08/0x3C/0x54/0x55/0x62/0x5B: inverted 0x01-0x1F scale
        return convert_speed_from_inverted_31(raw_value)
    elif scale == ValueScale.PERCENT:
        # Value is 0-100 percentage
        # Handle potential overflow (device reporting 0-255 when we expect 0-100)
        if raw_value > 100:
            _LOGGER.debug(
                "Speed %d exceeds expected 0-100 range for product_id=0x%02X, "
                "converting from 0-255 to 0-100",
                raw_value, product_id or 0
            )
            return int(raw_value * 100 / 255)
        return max(0, min(100, raw_value))

    return max(0, min(100, raw_value))
