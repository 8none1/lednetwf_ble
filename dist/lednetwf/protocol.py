"""Protocol layer for LEDnetWF BLE devices.

This module handles:
- Transport layer wrapping (header + payload)
- Command building (power, color, effects, settings)
- Response parsing

Based on protocol documentation in protocol_docs/
"""
from __future__ import annotations

import colorsys
import logging
from functools import lru_cache
from typing import Final, Iterable, Tuple

from .const import (
    EffectType,
    IOTBT_DEFAULT_EFFECT_COUNT,
    IOTBT_E0_EFFECTS,
    IOTBT_E0_MAX_FX_BY_PRODUCT,
    IOTBT_E0_MUSIC_EFFECTS,
    IOTBT_E0_HIDDEN_MUSIC_BY_PRODUCT,
    IOTBT_E0_MULTICOLOUR_PRESETS,
    IOTBT_E0_MULTICOLOUR_PRODUCT_IDS,
    IOTBT_E0_MUSIC_V2_EFFECTS,
    IOTBT_E0_MUSIC_V2_SYMPHONY_EFFECTS,
    IOTBT_E0_MUSIC_V2_SYMPHONY_PRODUCT_IDS,
    IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS,
    IOTBT_E0_MUSIC_V2_VOICE_CONTROL_PRODUCT_IDS,
    IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT,
    IOTBT_E0_WARM_WHITE_PRODUCT_IDS,
    IOTBT_E0_WHITE_SCENE_IDS,
    MIN_KELVIN,
    MAX_KELVIN,
    RGBCW_BULB_STATE_PRODUCT_IDS,
    RGBCW_BULB_WHITE_MODES,
    SYMPHONY_BG_COLOR_EFFECTS,
    get_device_capabilities,
    SOUND_REACTIVE_MARKER,
    CANDLE_MODE_MARKER,
    convert_speed_to_inverted_31,
)

_LOGGER = logging.getLogger(__name__)


# =============================================================================
# CHECKSUM
# =============================================================================

# Unified 0x3B commands carry a 24-bit transition time in bytes 7-9, in 10 ms units
# (bright_value_v2's {delay}). Measured on product 0x27: 300 fades red -> blue in ~3 s,
# with the reported output stepping linearly. A non-zero 16-bit {gradient} in bytes
# 10-11 of 0xA1 made the device ignore the command, so keep it zero.
V2_DELAY_UNIT_S = 0.01
V2_DELAY_MAX = 0xFFFFFF


def transition_to_v2_delay(seconds: float) -> int:
    """Convert a transition in seconds to the unified-protocol delay field (10 ms units)."""
    return max(0, min(round(seconds / V2_DELAY_UNIT_S), V2_DELAY_MAX))


def _v2_delay_bytes(delay: int) -> list[int]:
    delay = max(0, min(int(delay), V2_DELAY_MAX))
    return [(delay >> 16) & 0xFF, (delay >> 8) & 0xFF, delay & 0xFF]


def calculate_checksum(data: bytes) -> int:
    """Calculate checksum (sum of all bytes & 0xFF)."""
    return sum(data) & 0xFF


# =============================================================================
# TRANSPORT LAYER
# =============================================================================

def wrap_command(raw_payload: bytes, cmd_family: int = 0x0b, seq: int = 0) -> bytearray:
    """
    Wrap a raw command payload in the transport layer format.

    Header format (8 bytes):
      - Byte 0: Header flags (0x00 for version 0, not segmented)
      - Byte 1: Sequence number (0-255, will be updated by caller)
      - Bytes 2-3: Frag Control (0x80, 0x00 = single complete segment)
      - Bytes 4-5: Total payload length (big-endian)
      - Byte 6: Payload length + 1 (for cmdId)
      - Byte 7: cmdId (0x0a = expects response, 0x0b = no response)

    Args:
        raw_payload: Raw command bytes (including checksum)
        cmd_family: 0x0a for queries, 0x0b for commands
        seq: Sequence number (will be overwritten by device class)

    Returns:
        Complete wrapped packet ready to send
    """
    payload_len = len(raw_payload)

    packet = bytearray(8 + payload_len)
    packet[0] = 0x00                       # Header: version 0, not segmented
    packet[1] = seq & 0xFF                 # Sequence number
    packet[2] = 0x80                       # Frag control high byte
    packet[3] = 0x00                       # Frag control low byte
    packet[4] = (payload_len >> 8) & 0xFF  # Total length high byte
    packet[5] = payload_len & 0xFF         # Total length low byte
    packet[6] = (payload_len + 1) & 0xFF   # Payload length + 1
    packet[7] = cmd_family                 # cmdId

    packet[8:] = raw_payload
    return packet


# Largest packet (segment) the apps build, by header version: the cap in
# getTransportMaxLength. The v0 continuation header has a one-byte length, so
# the v0 cap also keeps that byte in range.
SEGMENT_MAX_V0: Final = 255
SEGMENT_MAX_V1: Final = 512
# The ATT MTU the vendor apps ask for (186 below BLE version 8) and what they
# subtract from the negotiated MTU to get the packet size.
APP_REQUESTED_MTU: Final = 186
APP_MTU_OVERHEAD: Final = 4


def segment_size_for_mtu(mtu: int | None, version: int = 0) -> int:
    """Packet size the vendor apps would split at for an ATT MTU.

    Both apps: packetSize = min(MTU field, 255), or 512 for the v1 header
    (ZGHBWriteUtils.getTransportMaxLength), where the MTU field is the
    negotiated ATT MTU - 4 (HBConnectionImpl.onMtuChanged).

    mtu None or 23 (the BLE default, and what bleak's BlueZ backend reports
    before it has read the real value) means unknown: the apps never write on
    an unnegotiated link (a failed MTU exchange disconnects), so the app's own
    request of 186 is assumed, which gives 182. Unsplit frames of up to 232
    bytes (EC 13 with 30 zones) already work, so the real links carry at least
    that much in one write.
    """
    cap = SEGMENT_MAX_V1 if version == 1 else SEGMENT_MAX_V0
    if mtu is None or mtu <= 23:
        mtu = APP_REQUESTED_MTU
    return min(mtu - APP_MTU_OVERHEAD, cap)


def segment_command(
    raw_payload: bytes,
    cmd_family: int = 0x0B,
    seq: int = 0,
    max_segment: int = APP_REQUESTED_MTU - APP_MTU_OVERHEAD,
    version: int = 0,
) -> list[bytearray]:
    """Split a payload into the apps' lower-transport-layer packets.

    A port of LowerTransportLayerEncoder.generator (v0) and generatorV1 (v1),
    identical in both vendor apps' Java layers: ZENGGE
    com/zengge/hagallbjarkan/protocol/zgble/LowerTransportLayerEncoder.java:36-79
    (v1 :81-124, headers :126-164), Dazzle Bright the same file :35-78. The
    Dazzle Bright Dart stack has the same layout
    (zg_ble_protocol/src/transport_protocol.dart createGattSendPackages,
    createPackageHeader, createSubPackageHeader).

    max_segment is the largest packet, header included (the apps' packetSize).

    A payload of at most max_segment - 8 bytes (v0) is one packet, byte for
    byte what wrap_command builds. A longer one is split:

      first:  40 SS 00 00 TH TL (max-7) CC + payload[0 : max-8]
      next:   40 SS IH IL LL + up to max-5 payload bytes
      last:   as next, with 0x8000 OR'd into the index

    40 is the control byte with the segmented bit (bit 6) set; protect and ack
    bits are clear, as in ZGHBWriteUtils.write. SS is the same sequence number
    in every packet of the frame. TH TL is the whole payload length, IH IL the
    segment index (1, 2, ...), LL the payload bytes in that packet. The first
    packet's byte 6 is its payload bytes + 1, as in the unsplit header.

    v1 (BLE version 8 and above in the apps): 9-byte first header with a
    two-byte segment length (`41 SS 00 00 TH TL (max-8)H (max-8)L CC`), 6-byte
    continuation header with a two-byte length (`41 SS IH IL LH LL`).
    """
    if version not in (0, 1):
        raise ValueError(f"transport version {version} is not 0 or 1")
    head = 8 if version == 0 else 9  # first / single packet header
    sub = 5 if version == 0 else 6  # continuation header
    cap = SEGMENT_MAX_V0 if version == 0 else SEGMENT_MAX_V1
    if not head < max_segment <= cap:
        raise ValueError(f"max_segment {max_segment} is outside {head + 1}..{cap}")
    payload = bytes(raw_payload)
    total = len(payload)
    seq &= 0xFF
    ver = version & 0x03

    def first_header(segmented: bool, frag: int, seg_len: int) -> bytearray:
        hdr = bytearray([(0x40 if segmented else 0x00) | ver, seq, frag >> 8, frag & 0xFF,
                         (total >> 8) & 0xFF, total & 0xFF])
        if version == 0:
            hdr.append(seg_len & 0xFF)
        else:
            hdr += bytes([(seg_len >> 8) & 0xFF, seg_len & 0xFF])
        hdr.append(cmd_family & 0xFF)
        return hdr

    first_cap = max_segment - head
    if total <= first_cap:
        return [first_header(False, 0x8000, total + 1) + payload]

    # The first packet is exactly max_segment long; seg_len = its bytes + 1.
    packets = [first_header(True, 0x0000, first_cap + 1) + payload[:first_cap]]
    step = max_segment - sub
    offsets = list(range(first_cap, total, step))
    for index, start in enumerate(offsets, start=1):
        chunk = payload[start:start + step]
        frag = index | 0x8000 if index == len(offsets) else index
        hdr = bytearray([0x40 | ver, seq, frag >> 8, frag & 0xFF])
        if version == 0:
            hdr.append(len(chunk))
        else:
            hdr += bytes([len(chunk) >> 8, len(chunk) & 0xFF])
        packets.append(hdr + chunk)
    return packets


def unwrap_response(data: bytes) -> bytes | None:
    """
    Extract payload from transport layer response.

    Returns the raw payload without the 8-byte header, or None if invalid.
    """
    if len(data) < 8:
        return None
    # Payload starts at byte 8
    return data[8:]


# =============================================================================
# COLOR CONVERSION
# =============================================================================

def rgb_to_hsv(r: int, g: int, b: int) -> Tuple[int, int, int]:
    """
    Convert RGB (0-255) to HSV (hue 0-360, sat 0-100, val 0-100).
    """
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    return (int(h * 360), int(s * 100), int(v * 100))


def hsv_to_rgb(h: int, s: int, v: int) -> Tuple[int, int, int]:
    """
    Convert HSV (hue 0-360, sat 0-100, val 0-100) to RGB (0-255).
    """
    r, g, b = colorsys.hsv_to_rgb(h / 360.0, s / 100.0, v / 100.0)
    return (int(r * 255), int(g * 255), int(b * 255))


def kelvin_to_ww_cw(kelvin: int, brightness: int = 255) -> Tuple[int, int]:
    """
    Convert Kelvin color temperature to WW/CW channel values.

    Args:
        kelvin: Color temperature (2700-6500K)
        brightness: Overall brightness (0-255)

    Returns:
        Tuple of (warm_white, cool_white) values (0-255)
    """
    kelvin = max(MIN_KELVIN, min(MAX_KELVIN, kelvin))
    cool_ratio = (kelvin - MIN_KELVIN) / (MAX_KELVIN - MIN_KELVIN)
    warm_ratio = 1.0 - cool_ratio

    ww = int(warm_ratio * brightness)
    cw = int(cool_ratio * brightness)
    return (ww, cw)


def decode_rgbcw_bulb_white(
    product_id: int | None, mode_type: int, ww: int, cw: int
) -> Tuple[int, int] | None:
    """
    Decode white/CCT state for the RGBCW bulbs in RGBCW_BULB_STATE_PRODUCT_IDS.

    Source: ZENGGE RGBCWBulbDeviceInfo.o0() (white when the mode byte is
    0x61/0x62/0x63/0xA1/0xA2 and WW or CW is above zero), brightness
    (WW + CW) / 255, colour temperature CW / (WW + CW) mapped linearly from
    2700 K to 6500 K (BaseDeviceInfo). Issue #106.

    Returns (brightness 0-255, kelvin) in white mode, or None when the product
    is not one of these bulbs or the frame is RGB (WW = CW = 0 included).
    """
    if product_id not in RGBCW_BULB_STATE_PRODUCT_IDS:
        return None
    if mode_type not in RGBCW_BULB_WHITE_MODES:
        return None
    total = ww + cw
    if total <= 0:
        return None
    brightness = min(255, total)
    kelvin = int(MIN_KELVIN + (MAX_KELVIN - MIN_KELVIN) * cw / total)
    return (brightness, kelvin)


# =============================================================================
# POWER COMMANDS
# =============================================================================

def build_power_command_0x3B(turn_on: bool, delay: int = 0x32) -> bytearray:
    """
    Build power command using 0x3B format (BLE v5+).

    Format: [0x3B, mode, 0, 0, 0, 0, 0, delay(3), 0, 0, checksum]
    Mode: 0x23 = ON, 0x24 = OFF
    delay: fade time in 10 ms units (see transition_to_v2_delay); the default 0x32
           is the 0.5 s soft on/off this command has always used.
    """
    mode = 0x23 if turn_on else 0x24
    raw_cmd = bytearray([
        0x3B, mode,
        0x00, 0x00, 0x00,  # HSV placeholder
        0x00, 0x00,        # Params
        *_v2_delay_bytes(delay),
        0x00, 0x00
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_brightness_command_0x3B(brightness_pct: int, delay: int = 0) -> bytearray:
    """
    Build standalone brightness command using 0x3B format.

    Source: ble_dp_cmd.json - bright_value_v2
    Format: [0x3B, 0x01, 0, 0, bright, 0, bright, delay(3), gradient(2), checksum]
    Brightness is 0-100 (percent). delay is in 10 ms units (see transition_to_v2_delay).
    """
    brightness_pct = max(0, min(100, brightness_pct))
    raw_cmd = bytearray([
        0x3B, 0x01,
        0x00, 0x00,
        brightness_pct & 0xFF,
        0x00,
        brightness_pct & 0xFF,
        *_v2_delay_bytes(delay),  # Delay (24-bit big-endian)
        0x00, 0x00          # Gradient (16-bit big-endian)
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_power_command_0x71(turn_on: bool) -> bytearray:
    """
    Build power command using 0x71 format (the app's `switch_led`).

    Format: [0x71, state, 0x0F, checksum]
    State: 0x23 = ON, 0x24 = OFF

    Source: app template `switch_led` = 71{open}0f with checksum
    (wifi_dp_cmd.json). Every product in ble_devices.json lists switch_led
    from version 0. The app sends it to a product that has no switch_led_v2
    (0x3B power) at the device's version: 0x44, 0x54, 0xA1, 0xA2, 0xE1, 0xE2 at
    every version, the others below the version given for switch_led_v2.
    See LEDNetWFDevice.uses_switch_led_power for the choice.
    """
    state = 0x23 if turn_on else 0x24
    raw_cmd = bytearray([0x71, state, 0x0F])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


# =============================================================================
# IOTBT COMMANDS (product_id=0x00). The vendor app's curtain-light command set
# (curtainLightE2 + common2_0), called "telink" in this integration. It is not a
# Telink mesh protocol; see the naming note at const.IOTBT_PROTOCOL_AUTO.
# =============================================================================

def build_iotbt_power_command(turn_on: bool) -> bytearray:
    """
    Build IOTBT power command (0x71 format, no checksum).

    Source: protocol_docs/17_device_configuration.md - IOTBT Command Reference

    Format: [0x71, state] - NO checksum, NO 0x0F terminator
    State: 0x23 = ON, 0x24 = OFF
    Uses cmd_family=0x0a (expects response)
    """
    state = 0x23 if turn_on else 0x24
    raw_cmd = bytearray([0x71, state])
    return wrap_command(raw_cmd, cmd_family=0x0a)


def iotbt_pack_hsv(r: int, g: int, b: int, brightness: int = 100) -> int:
    """
    Pack a colour into the 16-bit word of the curtain-light E2 0B command.

    Source: buildHEXColorFulSingleColorCmd, blutter asm
    magichome2_send_command/src/curtain_light/builder.dart:6952-7210. The app
    takes HSVColor.fromColor(colour) and scales each part with
    UtilsTools.countValueFromRangeMin, then num.toInt() (truncation; the same
    dispatch slot is `toInt()` in the open-source `image` package's
    PixelUint8.setRgba):

        H7 = toInt(hue        * 120 / 360)    hue 0-360  -> 0-120, 3 degree steps
        S4 = toInt(saturation *  15 / 100)    sat 0-100  -> 0-15
        V5 = toInt(value      *  31 / 100)    value 0-100 -> 0-31, linear
        word = ((H7 & 0x7F) << 9) | ((S4 & 0x0F) << 5) | (V5 & 0x1F)

    The hue and saturation come from r, g, b (Flutter's HSVColor formulas, done
    here in integers so that 120 degrees is exactly 40). The value comes from
    `brightness` (0-100), because the integration keeps brightness apart from
    the colour.

    One difference from the app: a brightness above 0 never gives V5 = 0. The
    app sends V5 = 0 at the bottom of its slider (capture: e2 0b 01 e0), which
    is a dark light; Home Assistant would show it as on.

    Captures (pcap/surplife.pcapng, the app driving IOTBT812, product 194):
    e2 0b 51 ff = green (H7 40, S4 15, V5 31), e2 0b a1 ff = blue (H7 80),
    e2 0b 01 e0..ff = red at V5 0-31.
    """
    r, g, b = (max(0, min(255, int(c))) for c in (r, g, b))
    high = max(r, g, b)
    delta = high - min(r, g, b)

    if delta == 0:
        hue7 = 0          # Flutter: NaN hue becomes 0
    elif high == r:
        hue7 = ((20 * (g - b)) % (120 * delta)) // delta
    elif high == g:
        hue7 = (20 * (b - r) + 40 * delta) // delta
    else:
        hue7 = (20 * (r - g) + 80 * delta) // delta
    sat4 = 0 if high == 0 else (15 * delta) // high

    brightness = max(0, min(100, int(brightness)))
    val5 = (31 * brightness) // 100
    if brightness > 0:
        val5 = max(1, val5)

    return ((hue7 & 0x7F) << 9) | ((sat4 & 0x0F) << 5) | (val5 & 0x1F)


def build_iotbt_color_command(r: int, g: int, b: int, brightness: int = 100) -> bytearray:
    """
    Build the curtain-light colour command (E2 0B), the default IOTBT family.

    Format: [0xE2, 0x0B, word_hi, word_lo], no checksum. The word is 7-bit
    hue, 4-bit saturation and 5-bit value, see iotbt_pack_hsv.

    Until 2.0.1-beta35 this sent `E2 0B <hue 1-240> <0xE0 | level>`: byte 3's
    0xE0 is the low three saturation bits, so colours were always fully
    saturated (pastels were not possible), white went out as hue 0 at
    saturation 7/15 (a pink), the hue was snapped to 15 degree steps and the
    level followed a gamma 2.2 curve the app does not use. The six primary and
    secondary colours give the same two bytes as before at full brightness.

    Args:
        r, g, b: colour 0-255 (hue and saturation are taken from it)
        brightness: 0-100

    Uses cmd_family=0x0a (expects response)
    """
    word = iotbt_pack_hsv(r, g, b, brightness)
    raw_cmd = bytearray([0xE2, 0x0B, (word >> 8) & 0xFF, word & 0xFF])
    return wrap_command(raw_cmd, cmd_family=0x0a)


# =============================================================================
# IOTBT E0 01 string-light family (issue #126, product 197)
# =============================================================================

def build_iotbt_e0_power_command(turn_on: bool) -> bytearray:
    """Power command for the E0 01 string-light family.

    E0 01 00 <23 on | 24 off> then 10 zero bytes. Source: issue #126 capture
    (the app also sends 71 24 on a final power-off; E0 01 is the primary form).
    cmd_family 0x0A matches every write in that capture.
    """
    raw_cmd = bytearray([0xE0, 0x01, 0x00, 0x23 if turn_on else 0x24]) + bytearray(10)
    return wrap_command(raw_cmd, cmd_family=0x0A)


def build_iotbt_e0_color_command(r: int, g: int, b: int, brightness: int = 100) -> bytearray:
    """Solid colour for the E0 01 string-light family.

    E0 01 00 C1 <hue/2> <sat | hue bit 0 << 7> <V> <CT> <W> 00 00 14 00 00.
    The hue/sat bytes are the same packing as pack_hue_saturation. CT and W are
    0 for every captured preset colour (the app only mirrors V into W on its RGB
    picker), so they are left at 0. Brightness is the V byte; there is no
    separate brightness command. Source: issue #126 capture.
    """
    h, s, v = rgb_to_hsv(r, g, b)
    hs_hi, hs_lo = pack_hue_saturation(h, s)
    val = max(1, min(100, round(brightness * v / 100)))
    raw_cmd = bytearray([0xE0, 0x01, 0x00, 0xC1, hs_hi, hs_lo, val,
                         0x00, 0x00, 0x00, 0x00, 0x14, 0x00, 0x00])
    return wrap_command(raw_cmd, cmd_family=0x0A)


def build_iotbt_e0_white_command(brightness: int = 100) -> bytearray:
    """Warm white for the E0 01 products that have a white channel.

        E0 01 00 C1 00 00 00 <cct 00> <cctV> 00 00 14 00 00

    The same C1 command as build_iotbt_e0_color_command, with the colour value
    V at 0 and the white level in cctV (byte 8), 1-100.

    Byte roles are from the vendor app (Dazzle Bright). Both voice-control
    colour pages send colour and white in one command: onSendMixColorCommand
    (not in the blutter dump; libapp.so 0x35af68c for voiceControlPage,
    0x306d850 for voiceControlIIPage and voiceControlSymphonyPage) logs its
    arguments as h, s, v, cct, cctV and passes them by name to
    buildStaticHEXCommon with mode C1 and preview false
    (command_protocol_lib/wifi&ble/common2.0_E0.dart:321), which writes cct to
    byte 7 and cctV to byte 8. On voiceControlPage the two levels come from
    one mix ratio r: V = v * r and cctV = cctV * (1 - r)
    (voice_control_home_biz_component/effect.dart, _onSendRGBColor), so white
    alone is V 0 with the level in cctV.

    Assumed, not read from the app: the value of cct. These products are the
    app's "RGBW" mix type (one warm-white channel, no colour temperature), and
    which cct the app's white tab holds for that type was not traced. 0 is sent,
    the warm end, as in the one capture of a fixed warm white
    (build_iotbt_segment_white_command, issue #114). The fade bytes 00 00 14
    are those of the colour command.

    Not confirmed against a device or a capture.
    """
    level = max(1, min(100, brightness))
    raw_cmd = bytearray([0xE0, 0x01, 0x00, 0xC1, 0x00, 0x00, 0x00,
                         0x00, level, 0x00, 0x00, 0x14, 0x00, 0x00])
    return wrap_command(raw_cmd, cmd_family=0x0A)


def build_iotbt_e0_smear_command(
    colors: list[tuple[int, ...]],
    animation: int = 0x13,
    speed: int = 75,
    brightness: int = 100,
) -> bytearray:
    """Per-zone colours (EC 13, the app's "smudge" / Smear page), E0 01 family.

        EC 13 01 <animation> 00 x8 <speed> <n>
              n * [zone hs_hi hs_lo V cct cctV 00]

    From an Ollny app capture against an IOTBT226 (product 134, firmware 0x31,
    which reports 16 LEDs), and confirmed by direct writes:
    - animation (byte 3): 0x13-0x19, see const.IOTBT_E0_ZONE_EFFECTS (the
      vendor app's CmdSmearSingleEffectType enum, which also has fixed 0x1A).
    - speed (byte 12): 1-100, the page's slider (default 75 = 0x4B). Writes at
      1 and 100 were visibly slower and faster.
    - zone is 1-based. hs_hi/hs_lo/V are the colour as in the E1 21 palettes,
      cct/cctV the white channel. cctV 100 with cct 0 and V 0 lit the zones pure
      warm white; cct 100 with cctV 0 left them off. Byte 6 of each entry is 0
      in every capture.
    - n: one entry per LED the controller reports, not a constant. The app
      builds its colour list with exactly pointCount entries, the palette
      repeated across all of them (_generateList, edit_smear_page/effect.dart
      :3631), and writes len(list) into this byte (buildSmearBgDataHEXCommand,
      voice_control/builder.dart:1069). pointCount comes from the device's own
      EA 81 reply, bytes 25-26, which parse_iotbt_e0_tail already reads. The
      16 in the Ollny capture was that controller's point count. Fewer entries
      are accepted; the controller spreads the listed colours along the string,
      and leaves the LEDs past the last entry showing whatever they held, which
      is what lit a 50-point string white on 16 entries (issue #191).
    - byte 2 is 01 in every capture.

    colors: (r, g, b) or (r, g, b, w), each 0-255. brightness 0-100 scales both
    the colour value and the white level. cmd_family 0x0A, as every write in
    the capture.
    """
    return wrap_command(
        build_iotbt_e0_smear_payload(colors, animation, speed, brightness),
        cmd_family=0x0A,
    )


def fill_zone_colours(
    colors: list[tuple[int, ...]], zones: int
) -> list[tuple[int, ...]]:
    """Repeat a palette across every zone an EC 13 frame addresses.

    The vendor app never sends a short list. Its _generateList
    (edit_smear_page/effect.dart:3631) loops exactly `total` times and takes
    entry i from src[(i % (len * repeat)) // repeat], so at the page's default
    repeat of 1 the palette tiles along the whole string. The one EC 13 builder
    in the app, buildSmearBgDataHEXCommand (voice_control/builder.dart:1069),
    then writes len(list) into the entry-count byte and walks the whole list.
    The same builder serves the fixed effect and the seven animations: the
    effect is an argument, so the list is built the same way for all eight.

    A palette longer than `zones` is truncated, as _generateList's bound does.

    zones is the controller's own point count (EA 81 bytes 25-26), which
    device.e0_zone_count resolves. Zones past the last entry keep whatever they
    were showing, which is what lit a 50-point string white (issue #191).
    """
    if zones < 1 or not colors:
        return list(colors)
    return [colors[idx % len(colors)] for idx in range(zones)]


def build_iotbt_e0_smear_payload(
    colors: list[tuple[int, ...]],
    animation: int = 0x13,
    speed: int = 75,
    brightness: int = 100,
) -> bytearray:
    """build_iotbt_e0_smear_command's packet without the transport header.

    For device._send_command_segmented, which splits a frame that does not fit
    one write and writes it exactly as the app's createGattSendPackages would.
    One entry per LED is 7 bytes, so a 50-LED string is 364 bytes: past what a
    single v0 packet can carry, and past what its one-byte payload-length field
    can even describe (issue #191).
    """
    raw_cmd = bytearray([0xEC, 0x13, 0x01, animation & 0xFF]) + bytearray(8)
    raw_cmd += bytearray([max(1, min(100, speed)), len(colors) & 0xFF])
    bright = max(0, min(100, brightness))
    for zone, colour in enumerate(colors, start=1):
        r, g, b = colour[:3]
        w = colour[3] if len(colour) > 3 else 0
        h, s, v = rgb_to_hsv(r, g, b)
        hs_hi, hs_lo = pack_hue_saturation(h, s)
        val = round(bright * v / 100)
        white = round(bright * max(0, min(255, w)) / 255)
        raw_cmd += bytearray([zone & 0xFF, hs_hi, hs_lo, val, 0x00, white, 0x00])
    return raw_cmd


def build_iotbt_e0_fixed_command(
    colors: list[tuple[int, ...]], brightness: int = 100, zones: int = 16
) -> bytearray:
    """Static per-zone colours: EC 13 with the app's "fixed" effect (0x1A).

    The vendor app's single-frame smear page applies its eighth effect, fixed,
    with EC 13 (_onSendCommand -> sendSmearSingleFrameCommand ->
    buildSmearSingleFrameBgHexCommand). The Ollny app's eighth button sent
    EC 13 01 1A ... 4B 10 on product 134, and direct writes held the zones still
    and through E0 01 power off/on, with pure warm white from cctV (issue #155).

    A shorter colour list is repeated to fill the zones, like the pattern
    repeating along the string, which is what the app's _generateList does at
    its default repeat of 1. Speed is the app's default 75 (0x4B), which the
    state reply echoes; it has no visible effect on a fixed pattern.

    zones should be the LED count the controller reports, not a constant: the
    LEDs past the last entry keep whatever they were showing (issue #191).
    """
    return wrap_command(
        build_iotbt_e0_fixed_payload(colors, brightness, zones), cmd_family=0x0A
    )


def build_iotbt_e0_fixed_payload(
    colors: list[tuple[int, ...]], brightness: int = 100, zones: int = 16
) -> bytearray:
    """build_iotbt_e0_fixed_command's packet without the transport header."""
    filled = fill_zone_colours(colors, zones)
    return build_iotbt_e0_smear_payload(filled, 0x1A, 75, brightness)


def build_iotbt_e0_paint_command(
    colors: list[tuple[int, ...]], brightness: int = 100, zones: int = 16
) -> bytearray:
    """Static per-zone colours (E1 23, the app's multi-frame paint preview).

    Not sent by the integration since 2.0.1-beta38 (build_iotbt_e0_fixed_command
    replaced it); kept with its tests as the record of the captured layout.

        E1 23 01 1A 00 00 64 00 <n> n * [00 hs_hi hs_lo V cct cctV 00]

    The Ollny app sends this while its multi-frame "smear" page is being edited:
    every colour tap resends all 16 entries (that controller's LED count), and the zones hold still. Captured
    against an IOTBT226 (product 134, fw 0x31) and replayed byte-identically;
    the zones stayed as set for minutes and through E0 01 power off/on. Byte 2
    00 also worked (the app sends 01). Entries with cctV 100 and the colour at 0
    lit pure warm white, so the entry layout is the EC 13 one with the zone
    byte left at 0. Bytes 3-7 are sent as captured; byte 3 0x1A is "fixed" in
    the vendor app's CmdSmearSingleEffectType enum. The vendor app builds this
    command too (buildSmearHEXV2Command, symphony2.0_E1.dart:6).

    colors: (r, g, b) or (r, g, b, w), 0-255; a shorter list is repeated to fill
    the zones, like the pattern repeating along the string. brightness 0-100
    scales the colour value and the white level.
    """
    raw_cmd = bytearray([0xE1, 0x23, 0x01, 0x1A, 0x00, 0x00, 0x64, 0x00, zones & 0xFF])
    bright = max(0, min(100, brightness))
    for idx in range(zones):
        colour = colors[idx % len(colors)]
        r, g, b = colour[:3]
        w = colour[3] if len(colour) > 3 else 0
        h, s, v = rgb_to_hsv(r, g, b)
        hs_hi, hs_lo = pack_hue_saturation(h, s)
        val = round(bright * v / 100)
        white = round(bright * max(0, min(255, w)) / 255)
        raw_cmd += bytearray([0x00, hs_hi, hs_lo, val, 0x00, white, 0x00])
    return wrap_command(raw_cmd, cmd_family=0x0A)


def build_iotbt_e0_multicolour_command(
    colors: list[tuple[int, int, int]] | tuple[tuple[int, int, int], ...],
    brightness: int = 100,
) -> bytearray:
    """Static multi-colour preset (EC 07) for the E0 01 family.

        EC 07 00 <brightness 1-100> <n> n * [hs_hi hs_lo V cct cctV]

    hs = ((hue & 0x1FF) << 7) | (sat & 0x7F), hue 0-359, sat and V 0-100, cct
    and cctV 0. No checksum. From buildP3StaticColorfulRandomCmd in both
    vendor apps (Dazzle Bright :279, ZENGGE
    command_protocol_lib/wifi&ble/P3_1314_EC.dart:265). Confirmed on product
    197 (issue #126): EC 07 00 64 02 05 64 64 00 00 87 64 64 00 00 lit the
    string orange and purple (hue 10 and 270, sat 100).

    colors: (r, g, b), 0-255. Each entry's V is the colour's own value (100
    for a fully saturated or white colour); the overall level goes in byte 3.
    cmd_family 0x0A, as EC 13 for this family.
    """
    raw_cmd = bytearray([0xEC, 0x07, 0x00, max(1, min(100, brightness)), len(colors) & 0xFF])
    for r, g, b in colors:
        h, s, v = rgb_to_hsv(r, g, b)
        hs_hi, hs_lo = pack_hue_saturation(h % 360, max(0, min(100, s)))
        raw_cmd += bytearray([hs_hi, hs_lo, max(0, min(100, v)), 0x00, 0x00])
    return wrap_command(raw_cmd, cmd_family=0x0A)


def parse_iotbt_e0_state2(data: bytes) -> dict | None:
    """Read the mode, colour and speed fields of an E0 01 family EA 81 reply.

    Layout (both vendor apps, Dazzle Bright analysis/C_state_parsing.md 3.1-3.3):
    6 power, 7 mode, 8 mode value (fx), 9 speed, 10 colour type, 11-12 packed
    hue/sat (hue = b11 << 1 | b12 >> 7, sat = b12 & 0x7F), 13 V 0-100, 14 cct,
    15 cctV. What byte 7 means is per product (const.IOTBT_E0_READBACK_MODES).
    None if the frame is too short.
    """
    if len(data) < 16 or data[0] != 0xEA or data[1] != 0x81:
        return None
    return {
        "mode": data[7],
        "fx": data[8],
        "speed": data[9],
        "hue": ((data[11] << 1) | (data[12] >> 7)) % 360,
        "saturation": min(100, data[12] & 0x7F),
        "value": min(100, data[13]),
        "cct": data[14],
        "cct_value": data[15],
    }


def parse_iotbt_e0_tail(data: bytes) -> dict | None:
    """Read the tail fields of an E0 01 family EA 81 reply.

    Products 100, 134 and 197 are wifibleCarrierWaveSymphony in the vendor app's
    database, and that parser reads two fields past the colour (Dazzle Bright
    analysis C_state_parsing.md 3.2, 3.3):

        [19:23] fixture shape, a u32 big-endian bitmask: 1 << the index of
                SymphonyControlSceneType (1 = light strip, 2 = light pipe,
                4 = light tree, and so on). The app picks which scene list to
                show from it.
        [25:27] point count (LED count), big-endian.

    Confirmed on a product 197 string light (issue #126, gthrift's debug log):
    EA 81 00 00 C5 08 23 25 14 32 00 18 01 64 00 00 00 00 19 00 00 00 01 3B 01
    00 19, shape mask 1 (light strip) and 25 points, for a 25-bulb string.

    Returns None if the frame is too short to carry them.
    """
    if len(data) < 27 or data[0] != 0xEA or data[1] != 0x81:
        return None
    return {
        "shape_mask": int.from_bytes(data[19:23], "big"),
        "point_count": (data[25] << 8) | data[26],
    }


# Scene payloads (E1 21 ...) for the same family. Keyed like const.IOTBT_E0_EFFECTS.
#
#   E1 21 <preview> <bright> <fx> <otherMode> <dir> <density> <speed> <rotate>
#         <bg: hs_hi hs_lo V cct cctV> <n> n*[hs_hi hs_lo V cct cctV]
#
# Layout from the vendor app's buildCustomModeHEXCommand (Dazzle Bright,
# app_common_command_lib/voice_control_ii/builder.dart). fx (byte 4) is the
# animation engine, SymphonyControlType 1-61. Byte 3 is the overall brightness
# (0x64 in every template) and is replaced with the requested brightness; byte 8
# is the speed.
#
# 1-42: captured verbatim from the Aurelux app on product 197 (issue #126). Do
#   not regenerate these: users' automations use the names, and products 100,
#   197 and 253 are confirmed on these bytes. 31 of the 33 scenes the Dazzle
#   Bright app also has come out byte-identical from its scene data (see
#   IOTBT_E0_APP_SCENES). The two that differ are Astral Summit (33) and
#   Meteoric Crest (35): the app data has otherMode 02, the capture has 00. The
#   captured 00 is kept because it is the value known to work on a real device.
#   16-24 are Aurelux-only festival scenes, absent from the Dazzle Bright list.
# 43-82: the other 40 scenes of the app's 73-scene SymphonyControl.tabList,
#   in app order, built from the app's scene data. Not captured from a device.
IOTBT_E0_SCENES: Final = {
    1: "e121006402000150500000000000000300646400003c646400000000640000",  # Christmas 1
    2: "e12100641d000164500000000000000405646400003c646400001e646400000000640000",  # Christmas 2
    3: "e1210064140001646400000000000004000064000000646400003c646400001e64640000",  # Christmas 3
    4: "e1210064130001505000000000000002016464000087e4640000",  # Halloween 1
    5: "e121006416000164500000000000000396646400005a646400000e64640000",  # Halloween 2
    6: "e12100641d000150500000000000000402e464000087e46400003c643700003c64640000",  # Halloween 3
    7: "e1210064210001644e00000000000006b0e4640000b0e4640000aecb640000aecb640000b0e4640000b0e4640000",  # Valentine's Day
    8: "e12100641a000164500000000000000204e46400001048640000",  # Thanksgiving
    9: "e12100641c000150500000000000000208646400000e64640000",  # Mother's Day
    10: "e12100641c00015050000000000000037864640000695a6400005a50640000",  # Father's Day
    11: "e12100641100015050000000000000043c646400001e646400000e646400005a64640000",  # Forest Day
    12: "e121006420000164500000000000000300646400000ee464000005e4640000",  # New Year
    13: "e12100641600016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Children's Day
    14: "e1210064040001645000000000000003006464000007646400000000640000",  # Easter
    15: "e12100640100016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Birthday
    16: "e12100642100016450000000000000063c64640000383264000000006400003c646400003850640000383c640000",  # St. Patrick's Day
    17: "e12100641100016450000000000000080adf64000000000000000adf64000000000000000adf64000000000000000adf6400000000000000",  # Pumpkin Festival
    18: "e121006419000164500000000000000500646400007864640000000064000000646400001e64640000",  # Puppet Festival
    19: "e12100641400016450000000000000043c6464000087646400001e646400000be4640000",  # Easter Eggs
    20: "e12100640a000164500000000000000800646400001e6464000000646400001e6464000000646400001e6464000000646400001e64640000",  # Candy Cane
    21: "e12100640b00016450000000000000040064640000000064000000000000007864640000",  # Carnival
    22: "e12100640200016450000000000000021e646400000ee4640000",  # Lemon Festival
    23: "e1210064200001645000000000000003786464000000006400007864640000",  # Beer Festival
    24: "e12100640d0001645000000000000004006464000017e46400008764590000a564590000",  # Midsummer Festival
    25: "e12100640b00056450007864640000011e64640000",  # Meteor Shower
    26: "e12100640a000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Fantasy Fireworks
    27: "e12100640e00016450000000000000035a646400003c646400001e64640000",  # Summer Wind
    28: "e12100640e00016450000000000000020ee46400000000640000",  # Moonlight
    29: "e121006425000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Journey to the Planet
    30: "e12100640a000164500000006400000678646400003c6464000000646400005a6464000096646400001e64640000",  # Dynamic Rhythm
    31: "e121006411000150500000000000000600006400009664640000006464000078646400005a646400001e64640000",  # Champagne Party
    32: "e121006419000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Movie Night
    33: "e12100640d00050350007264640000010000640000",  # Astral Summit
    34: "e121006409000164500000000000000268e46400007864640000",  # Star Shining
    35: "e12100640d000503500000006400000111e4640000",  # Meteoric Crest
    36: "e12100640d01010350000000000000035a646400003c646400001e64640000",  # Dynamic Flow Line
    37: "e12100641f00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Science
    38: "e12100642300056450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Midnight City
    39: "e121006416000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Advertising
    40: "e121006424000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Fireworks Festival
    41: "e12100640e00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Rainbow Water
    42: "e12100640b00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Quality Stroke
    43: "e12100640f00016450000000000000020ee46400000564640000",  # Late autumn (app #16, cover)
    44: "e12100640e000164500000000000000578646400004b646400000f5a6400004b646400007864640000",  # Sea Wave (app #17, runningWater)
    45: "e12100640f0001645000000000000003786464000068e46400005a64640000",  # Iceland Blue (app #18, cover)
    46: "e12100640f000164500000000000000278646400001464640000",  # Glacier Express (app #19, cover)
    47: "e12100640200015050000000000000010964640000",  # Night of fireflies (app #20, asyncBreathe)
    48: "e12100641d00016450000000000000023c646400001e64640000",  # Green Meadow (app #21, segmentationAsyncJump)
    49: "e12100640d02010363000000000000010ee4640000",  # Northern Lights (app #22, meteor)
    50: "e12100640d00010350000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Fantasy Meteor (app #23, meteor)
    51: "e12100641400016450000000000000023c646400001e64640000",  # Early spring (app #24, colorfulAlwaysOn)
    52: "e12100640b000164500000000000000300646400001e646400000000640000",  # Volcanic Eruption (app #25, marquee)
    53: "e121006420000164500000000000000378646400001e646400007864640000",  # Starry night sky (app #26, flickerTransform)
    54: "e12100640700016450000000000000025a646400000000640000",  # Thunder and lightning (app #27, syncStrobe)
    55: "e12100642000016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Game (app #32, flickerTransform)
    56: "e12100642200016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Party (app #33, colorAsyncFlicker)
    57: "e12100640f00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Trend (app #34, cover)
    58: "e12100642100016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Holiday (app #35, squirm)
    59: "e12100641b0001645000000000000004000064000000646400000ee46400001e64640000",  # Bonfire Party (app #36, gorgeous)
    60: "e12100640400016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Neon world (app #37, asyncJump)
    61: "e121006402000150500000000000000108e4640000",  # Candlelight Dinner (app #52, asyncBreathe)
    62: "e1210064160001645000000000000002a5646400000ee4640000",  # Confession Surprise (app #53, colorfulBreathe)
    63: "e1210064060001645000000000000003a56464000096646400000000640000",  # Dating (app #54, asyncGradient)
    64: "e12100640f0005645000000000000003a5646400000000640000a564640000",  # Wedding Vow (app #55, cover)
    65: "e12100640600016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Music Box Beats (app #56, asyncGradient)
    66: "e12100641400016450000000000000030064640000a5646400009664640000",  # Rose Petal (app #57, colorfulAlwaysOn)
    67: "e12100641d00016450000000000000045a646400003c646400001e64640000a564640000",  # Garden Picnic (app #58, segmentationAsyncJump)
    68: "e121006414000164500000000000000208e46400000000640000",  # Night Lamp (app #59, colorfulAlwaysOn)
    69: "e12100641a0001645000000000000002000064000008e4640000",  # Sunlight (app #60, interval)
    70: "e12100640d000505500000000000000108e4640000",  # Cozy (app #61, meteor)
    71: "e12100641a000164500000000000000200006400007864640000",  # Sports (app #62, interval)
    72: "e1210064130001645000000000000002000064000008e4640000",  # Work (app #63, fillingBreathe)
    73: "e12100641f000164500000000000000208e46400000000640000",  # Dinner (app #64, colorfulMarquee)
    74: "e121006402000150500000000000000208e46400000000640000",  # Patio (app #65, asyncBreathe)
    75: "e121006414000164500000000000000278646400000000640000",  # Night View (app #66, colorfulAlwaysOn)
    76: "e1210064010001645000000000000002000064000008e4640000",  # Cloakroom (app #67, syncBreathe)
    77: "e121006421000164500000000000000508e4640000000064000008e4640000000064000008e4640000",  # Rest (app #68, squirm)
    78: "e121006413000164500000000000000108e4640000",  # Read (app #69, fillingBreathe)
    79: "e12100641300015050000000000000010000640000",  # Outdoor Lighting (app #70, fillingBreathe)
    80: "e12100641d000164500000000000000208e46400000000640000",  # Childlike (app #71, segmentationAsyncJump)
    81: "e121006416000164500000000000000278646400000000640000",  # Camping (app #72, colorfulBreathe)
    82: "e121006411000150500000000000000208e46400000000640000",  # Meditation (app #73, fillingGradient)
    # 119-127: the Ollny app's white-LED scenes, captured from that app against
    # an IOTBT226 (product 134, firmware 0x31). Every palette colour is
    # 00 00 00 00 64 (warm-white channel at 100, cctV) or 00 00 64 00 00 (RGB
    # white). Confirmed on that device.
    119: "e12100640200015027000000000000010000000064",  # Gentle Candlelight
    120: "e12100640a00016450000000000000010000000064",  # Sunset Breeze
    121: "e121006412000150250000000000000200000000640000640000",  # Moonlight Trail
    122: "e12100640b00056450000000000000010000000064",  # Velvet Dream Time
    123: "e12100640100016450000000000000010000000064",  # Velvet Dream Time 2
    124: "e12100641a00016450000000000000010000000064",  # Quiet Night Thoughts
    125: "e121006421000164500000000000000200000000640000640000",  # Gentle Moonlight
    126: "e12100640d01010513000000000000010000000064",  # Quiet Time
    127: "e12100640f000164140000000000000200000000640000640000",  # Warm Afterglow
}

# What the Dazzle Bright app's scene data produces for the 33 scenes it shares
# with the captured templates above, keyed by the same IDs. Only used to check the
# captures against the app (tests); nothing is sent from this table.
IOTBT_E0_APP_SCENES: Final = {
    15: "e12100640100016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Birthday
    14: "e1210064040001645000000000000003006464000007646400000000640000",  # Easter
    13: "e12100641600016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Children's Day
    12: "e121006420000164500000000000000300646400000ee464000005e4640000",  # New Year
    11: "e12100641100015050000000000000043c646400001e646400000e646400005a64640000",  # Forest day
    10: "e12100641c00015050000000000000037864640000695a6400005a50640000",  # Father's Day
    9: "e12100641c000150500000000000000208646400000e64640000",  # Mother's Day
    8: "e12100641a000164500000000000000204e46400001048640000",  # Thanksgiving
    7: "e1210064210001644e00000000000006b0e4640000b0e4640000aecb640000aecb640000b0e4640000b0e4640000",  # Valentine's Day
    6: "e12100641d000150500000000000000402e464000087e46400003c643700003c64640000",  # Halloween 3
    5: "e121006416000164500000000000000396646400005a646400000e64640000",  # Halloween 2
    4: "e1210064130001505000000000000002016464000087e4640000",  # Halloween 1
    3: "e1210064140001646400000000000004000064000000646400003c646400001e64640000",  # Christmas 3
    2: "e12100641d000164500000000000000405646400003c646400001e646400000000640000",  # Christmas 2
    1: "e121006402000150500000000000000300646400003c646400000000640000",  # Christmas 1
    25: "e12100640b00056450007864640000011e64640000",  # Meteor shower
    26: "e12100640a000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Fantasy fireworks
    27: "e12100640e00016450000000000000035a646400003c646400001e64640000",  # Summer Wind
    28: "e12100640e00016450000000000000020ee46400000000640000",  # Moonlight
    29: "e121006425000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Journey to the planet
    30: "e12100640a000164500000006400000678646400003c6464000000646400005a6464000096646400001e64640000",  # Dynamic rhythm
    31: "e121006411000150500000000000000600006400009664640000006464000078646400005a646400001e64640000",  # Champagne party
    32: "e121006419000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Movie night
    33: "e12100640d02050350007264640000010000640000",  # Astral summit
    34: "e121006409000164500000000000000268e46400007864640000",  # Star shining
    35: "e12100640d020503500000006400000111e4640000",  # Meteoric crest
    36: "e12100640d01010350000000000000035a646400003c646400001e64640000",  # Dynamic flow line
    37: "e12100641f00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Science
    38: "e12100642300056450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Midnight city
    39: "e121006416000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Advertising
    40: "e121006424000164500000000000000700646400003c6464000078646400001e6464000096646400005a646400000000640000",  # Fireworks festival
    41: "e12100640e00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Rainbow water
    42: "e12100640b00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Quality stroke
}

# Scenes where the capture and the app data disagree, and the byte that differs
# (offset 5, otherMode: capture 00, app 02).
IOTBT_E0_APP_SCENE_DIFFS: Final = {33: 5, 35: 5}

# Products 231 and 232 ("JunXin" in the app, VoiceControlIIUtils.isJunXin) get a
# different list: the same 73 names, but other engines, speed 75 and palettes
# built from eight plain colours. Keyed by the same IDs as IOTBT_E0_SCENES; the
# nine Aurelux-only scenes (16-24) have no entry and are hidden on these products.
# From the app's scene data, not captured from a device, and neither product
# has been confirmed on hardware.
IOTBT_E0_SCENES_JUNXIN: Final = {
    1: "e1210064010001504b0000000000000200646400003c64640000",  # Christmas 1 (syncBreathe)
    2: "e1210064040001644b0000000000000300646400003c646400001e64640000",  # Christmas 2 (asyncJump)
    3: "e1210064140001646400000000000004000064000000646400001e646400003c64640000",  # Christmas 3 (colorfulAlwaysOn)
    4: "e1210064090001504b00000000000003006464000078646400003c64640000",  # Halloween 1 (starFlicker)
    5: "e1210064050001644b0000000000000296646400005a64640000",  # Halloween 2 (syncGradient)
    6: "e12100640f0001504b00000000000003006464000096646400003c64640000",  # Halloween 3 (cover)
    7: "e1210064220001644e0000000000000200646400009664640000",  # Valentine's Day (colorAsyncFlicker)
    8: "e12100641a0001644b0000000000000200646400001e64640000",  # Thanksgiving (interval)
    9: "e1210064140001504b00000000000003006464000000000000001e64640000",  # Mother's Day (colorfulAlwaysOn)
    10: "e1210064140001504b0000000000000378646400005a646400000000000000",  # Father's Day (colorfulAlwaysOn)
    11: "e1210064120001504b000000000000035a646400003c646400000000000000",  # Forest day (fillingJump)
    12: "e1210064200001644b0000000000000300646400001e646400009664640000",  # New Year (flickerTransform)
    13: "e12100640b0001644b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Children's Day (marquee)
    14: "e1210064040001644b0000000000000200646400000000640000",  # Easter (asyncJump)
    15: "e1210064010001644b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Birthday (syncBreathe)
    25: "e12100640b0005644b007864640000011e64640000",  # Meteor shower (marquee)
    26: "e12100640a0001644b0000000000000200646400003c64640000",  # Fantasy fireworks (blossom)
    27: "e12100640b0001644b000000000000021e646400005a64640000",  # Summer Wind (marquee)
    28: "e12100640a0001644b0000000000000200006400000000000000",  # Moonlight (blossom)
    29: "e12100640a0001644b00000000000004006464000000006400003c646400005a64640000",  # Journey to the planet (blossom)
    30: "e12100640a0001644b0000006400000378646400005a646400009664640000",  # Dynamic rhythm (blossom)
    31: "e1210064200001504b0000000000000696646400000000640000786464000000646400005a646400001e64640000",  # Champagne party (flickerTransform)
    32: "e12100640b0001644b00000000000005006464000078646400003c6464000000006400000000000000",  # Movie night (marquee)
    33: "e1210064090205034b007264640000010000640000",  # Astral summit (starFlicker)
    34: "e1210064090001644b0000000000000278646400000000640000",  # Star shining (starFlicker)
    35: "e12100640a0205034b0000006400000200000000000000640000",  # Meteoric crest (blossom)
    36: "e12100640b0101034b0000000000000300006400005a646400000000000000",  # Dynamic flow line (marquee)
    37: "e12100640b0001644b00000000000006006464000078646400003c6464000000006400005a646400000000000000",  # Science (marquee)
    38: "e1210064230005644b00000000000005006464000078646400003c6464000000006400005a64640000",  # Midnight city (accumulation)
    39: "e1210064030001644b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Advertising (syncJump)
    40: "e1210064090001644b0000000000000200006400007864640000",  # Fireworks festival (starFlicker)
    41: "e1210064050001644b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Rainbow water (syncGradient)
    42: "e12100640b0001644b00000000000003006464000096646400007864640000",  # Quality stroke (marquee)
    43: "e12100640f0001644b0000000000000200646400000000000000",  # Late autumn (cover)
    44: "e12100640b0001644b0000000000000278646400003c64640000",  # Sea Wave (marquee)
    45: "e12100640f0001644b0000000000000278646400005a64640000",  # Iceland Blue (cover)
    46: "e12100640f0001644b0000000000000278646400001e64640000",  # Glacier Express (cover)
    47: "e1210064010001504b0000000000000200000000001e64640000",  # Night of fireflies (syncBreathe)
    48: "e1210064040001644b000000000000013c64640000",  # Green Meadow (asyncJump)
    49: "e12100640102010363000000000000045a6464000000000000005a646400000000000000",  # Northern Lights (syncBreathe)
    50: "e12100640b0001034b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Fantasy Meteor (marquee)
    51: "e1210064140001644b000000000000025a646400001e64640000",  # Early spring (colorfulAlwaysOn)
    52: "e12100640b0001644b0000000000000200646400001e64640000",  # Volcanic Eruption (marquee)
    53: "e1210064200001644b0000000000000378646400001e646400000000640000",  # Starry night sky (flickerTransform)
    54: "e1210064070001644b000000000000025a646400000000640000",  # Thunder and lightning (syncStrobe)
    55: "e1210064200001644b00000000000003006464000096646400000000640000",  # Game (flickerTransform)
    56: "e1210064220001644b00000000000003006464000078646400009664640000",  # Party (colorAsyncFlicker)
    57: "e12100640f0001644b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Trend (cover)
    58: "e12100640b0001644b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Holiday (marquee)
    59: "e1210064200001644b0000000000000400646400001e646400003c646400000000640000",  # Bonfire Party (flickerTransform)
    60: "e1210064040001644b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Neon world (asyncJump)
    61: "e12100640a0001504b000000000000010000640000",  # Candlelight Dinner (blossom)
    62: "e1210064050001644b0000000000000296646400000000640000",  # Confession Surprise (syncGradient)
    63: "e1210064090001644b0000000000000200006400009664640000",  # Dating (starFlicker)
    64: "e12100640f0005644b0000000000000296646400000000640000",  # Wedding Vow (cover)
    65: "e1210064080001644b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Music Box Beats (asyncStrobe)
    66: "e1210064140001644b0000000000000200646400009664640000",  # Rose Petal (colorfulAlwaysOn)
    67: "e1210064090001644b0000000000000496646400003c646400001e646400005a64640000",  # Garden Picnic (starFlicker)
    68: "e1210064140001644b0000000000000200000000000000640000",  # Night Lamp (colorfulAlwaysOn)
    69: "e12100641a0001644b0000000000000200000000000000640000",  # Sunlight (interval)
    70: "e12100640b0005054b0000000000000300000000005a646400000000640000",  # Cozy (marquee)
    71: "e12100641a0001644b0000000000000200000000000000640000",  # Sports (interval)
    72: "e1210064050001644b0000000000000200000000000000640000",  # Work (syncGradient)
    73: "e12100640b0001644b0000000000000200006400001e64640000",  # Dinner (marquee)
    74: "e1210064140001504b000000000000013c64640000",  # Patio (colorfulAlwaysOn)
    75: "e1210064140001644b0000000000000278646400000000640000",  # Night View (colorfulAlwaysOn)
    76: "e1210064010001644b0000000000000200006400000000000000",  # Cloakroom (syncBreathe)
    77: "e1210064090001644b000000000000025a646400003c64640000",  # Rest (starFlicker)
    78: "e12100640a0001644b000000000000010000640000",  # Read (blossom)
    79: "e1210064050001504b0000000000000200006400000000000000",  # Outdoor Lighting (syncGradient)
    80: "e1210064230001644b00000000000007000064000000646400001e646400003c646400005a6464000078646400009664640000",  # Childlike (accumulation)
    81: "e1210064010001644b0000000000000278646400000000640000",  # Camping (syncBreathe)
    82: "e1210064230001504b000000000000023c646400000000640000",  # Meditation (accumulation)
}

# The voiceControlPage products (87, 88, 100, 195) get the scene list of that
# page, SymphonyControl.defaultList (biz_control_page/src/bean/
# symphony_control.dart:9613), not the 73-scene tabList the tables above come
# from. The page reads the list through VoiceControlDataImpl.getDefaultList
# (magichome2_control_page/framework/data/voice_control/
# voice_control_data_impl.dart:11), which prefers a list the user has edited
# and then a remote "PresetSceneConfig", and falls back to this built-in list.
# The scenes go out as E1 21 with the same 10-byte header
# (createSymphonyCustomV2Command, app_common_command_lib/voice_control/
# builder.dart:6).
#
# Payloads were produced by replaying the function's disassembly
# (analysis/E_tools/deflist.py in the decompile tree); the Christmas scene was
# also read by hand from the asm. Not captured from a device.
#
# IDs: seven scenes of the product-100 list are byte-identical to one of the
# templates above (5, 11, 15, 37, 41, 42, 57). Those keep the existing ID and
# name, so an automation that names one keeps sending the same bytes. The
# others are 83-118 (const.IOTBT_E0_EFFECTS).
#
# Two variants, chosen in the app by SymphonyControl._noSupport(productId)
# (symphony_control.dart:7827, a product list holding 100 and 195 and not 87
# or 88):
# - 100, 195: default speed 80, and no Fireworks (fx 12), Falling snow (23) or
#   Sublimation (24).
# - 87, 88: default speed 60 with other speeds on some scenes, and all three.
# The last four scenes (Streamer, Shine, Flow, Spark: fx 31-34) are added only
# when defaultList's second argument is 2 or more; see
# IOTBT_E0_VOICE_CONTROL_VERSIONED_SCENES.
IOTBT_E0_SCENES_VOICE_CONTROL: Final = {
    15: "e12100640100016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Birthday (syncBreathe, app name "Colorful breath")
    83: "e121006402000150500000000000000300006400001e646400000e64640000",  # Candlelight (asyncBreathe)
    84: "e1210064020001505000000000000003000064000000646400003c64640000",  # Christmas (asyncBreathe)
    85: "e12100640300016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful jump (syncJump)
    86: "e12100640400016450000000000000040000640000966464000087e46400005a64640000",  # Dynamic (asyncJump)
    87: "e12100640500016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful gradient (syncGradient)
    88: "e1210064060001645000000000000005000064000000646400003c646400001e646400000e64640000",  # Dreamlike (asyncGradient)
    89: "e12100640700016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful strobe (syncStrobe)
    90: "e121006408000150500000000000000300006400003c646400001e64640000",  # Firefly (asyncStrobe)
    91: "e12100640900015050000000000000031e64640000786464000087e4640000",  # Stars (starFlicker)
    92: "e1210064090001505000000000000003000064000067e46400007864640000",  # Sparkling (starFlicker)
    93: "e12100640a00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Blossom (blossom)
    42: "e12100640b00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Quality Stroke (marquee, app name "Marquee")
    95: "e12100640d00015050000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful shooting stars (meteor)
    41: "e12100640e00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Rainbow Water (runningWater, app name "Rainbow")
    57: "e12100640f00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Trend (cover, app name "Cover")
    96: "e12100641000016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Building Blocks (buildingBlocks)
    11: "e12100641100015050000000000000043c646400001e646400000e646400005a64640000",  # Forest Day (fillingGradient, app name "Four seasons")
    97: "e121006412000150500000000000000300006400001e646400000e64640000",  # Future (fillingJump)
    98: "e1210064130001505000000000000004786464000087e4640000ad636300005a64640000",  # Dream realm (fillingBreathe)
    99: "e12100641400016464000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful (colorfulAlwaysOn)
    100: "e1210064150001645000000000000003000064000078646400000064640000",  # Warning (colorfulFlicker)
    101: "e1210064150001645000000000000004000064000000646400003c646400001e64640000",  # Christmas tree (colorfulFlicker)
    102: "e121006416000164500000000000000300646400000e646400001e64640000",  # Warmth (colorfulBreathe)
    5: "e121006416000164500000000000000396646400005a646400000e64640000",  # Halloween 2 (colorfulBreathe, app name "Weird")
    105: "e1210064190001645000000000000004006464000078646400003c646400001e64640000",  # Collision (collision)
    106: "e12100641a00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Segmentation (interval)
    107: "e12100641b00015050000000000000010000640000",  # Gorgeous (gorgeous)
    108: "e12100641c00015050000000000000021e646400000e64640000",  # Warmth (Cozy) (segmentationAsyncBreathe, app name "Warmth")
    109: "e12100641d00015050000000000000040e6464000087e46400003c643700003c64640000",  # Halloween (segmentationAsyncJump)
    110: "e12100641300015050000000000000020e6464000087e4640000",  # Halloween 2 (Filling Breathe) (fillingBreathe, app name "Halloween 2")
    111: "e12100641a00016450000000000000020adf64000087d0640000",  # Halloween 3 (Interval) (interval, app name "Halloween 3")
    112: "e12100641e000150500000000000000487e46400005a646400001e646400000e64640000",  # Frightened (segmentationAsyncStrobe)
    113: "e12100642300016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Accumulation (accumulation)
    114: "e12100642400016450000000000000010000640000",  # Time Travel (shuttle)
    115: "e12100642500016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Tunnel (shuttle2)
    37: "e12100641f00016450000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Science (colorfulMarquee, app name "Streamer")
    116: "e12100642000015050000000000000010000640000",  # Shine (flickerTransform)
    117: "e12100642100016450000000000000070064640000966464000078646400005a646400003c646400001e646400000064640000",  # Flow (squirm)
    118: "e12100642200015050000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Spark (colorAsyncFlicker)
}

IOTBT_E0_SCENES_VOICE_CONTROL_87_88: Final = {
    15: "e1210064010001643c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Birthday (syncBreathe, app name "Colorful breath")
    83: "e1210064020001503c0000000000000300006400001e646400000e64640000",  # Candlelight (asyncBreathe)
    84: "e1210064020001503c00000000000003000064000000646400003c64640000",  # Christmas (asyncBreathe)
    85: "e1210064030001643c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful jump (syncJump)
    86: "e1210064040001643c000000000000040000640000966464000087e46400005a64640000",  # Dynamic (asyncJump)
    87: "e1210064050001643c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful gradient (syncGradient)
    88: "e1210064060001643c00000000000005000064000000646400003c646400001e646400000e64640000",  # Dreamlike (asyncGradient)
    89: "e1210064070001645a000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful strobe (syncStrobe)
    90: "e1210064080001503c0000000000000300006400003c646400001e64640000",  # Firefly (asyncStrobe)
    91: "e1210064090001500a000000000000031e64640000786464000087e4640000",  # Stars (starFlicker)
    92: "e1210064090001500a00000000000003000064000067e46400007864640000",  # Sparkling (starFlicker)
    93: "e12100640a0001643c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Blossom (blossom)
    42: "e12100640b0001643c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Quality Stroke (marquee, app name "Marquee")
    94: "e12100640c0001503c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Fireworks (fireworks)
    95: "e12100640d0001503c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful shooting stars (meteor)
    41: "e12100640e0001641e000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Rainbow Water (runningWater, app name "Rainbow")
    57: "e12100640f00016414000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Trend (cover, app name "Cover")
    96: "e12100641000016414000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Building Blocks (buildingBlocks)
    11: "e12100641100015064000000000000043c646400001e646400000e646400005a64640000",  # Forest Day (fillingGradient, app name "Four seasons")
    97: "e121006412000150640000000000000300006400001e646400000e64640000",  # Future (fillingJump)
    98: "e1210064130001506400000000000004786464000087e4640000ad636300005a64640000",  # Dream realm (fillingBreathe)
    99: "e12100641400016464000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Colorful (colorfulAlwaysOn)
    100: "e1210064150001645a00000000000003000064000078646400000064640000",  # Warning (colorfulFlicker)
    101: "e1210064150001645a00000000000004000064000000646400003c646400001e64640000",  # Christmas tree (colorfulFlicker)
    102: "e121006416000164280000000000000300646400000e646400001e64640000",  # Warmth (colorfulBreathe)
    5: "e121006416000164280000000000000396646400005a646400000e64640000",  # Halloween 2 (colorfulBreathe, app name "Weird")
    103: "e1210064170001503c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Falling snow (fallingSnow, app name "FallingSnow")
    104: "e1210064180001503c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Sublimation (sublimation)
    105: "e1210064190001641400000000000004006464000078646400003c646400001e64640000",  # Collision (collision)
    106: "e12100641a0001643c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Segmentation (interval)
    107: "e12100641b0001503c000000000000010000640000",  # Gorgeous (gorgeous)
    108: "e12100641c0001503c000000000000021e646400000e64640000",  # Warmth (Cozy) (segmentationAsyncBreathe, app name "Warmth")
    109: "e12100641d0001503c000000000000040e6464000087e46400003c643700003c64640000",  # Halloween (segmentationAsyncJump)
    110: "e1210064130001503c000000000000020e6464000087e4640000",  # Halloween 2 (Filling Breathe) (fillingBreathe, app name "Halloween 2")
    111: "e12100641a0001643c000000000000020adf64000087d0640000",  # Halloween 3 (Interval) (interval, app name "Halloween 3")
    112: "e12100641e0001503c0000000000000487e46400005a646400001e646400000e64640000",  # Frightened (segmentationAsyncStrobe)
    113: "e1210064230001643c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Accumulation (accumulation)
    114: "e1210064240001643c000000000000010000640000",  # Time Travel (shuttle)
    115: "e1210064250001643c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Tunnel (shuttle2)
    37: "e12100641f0001645a000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Science (colorfulMarquee, app name "Streamer")
    116: "e1210064200001503c000000000000010000640000",  # Shine (flickerTransform)
    117: "e1210064210001643c000000000000070064640000966464000078646400005a646400003c646400001e646400000064640000",  # Flow (squirm)
    118: "e1210064220001503c000000000000060064640000966464000078646400005a646400003c646400001e64640000",  # Spark (colorAsyncFlicker)
}

# Scenes of the two voiceControlPage tables that the app adds only when the
# second argument of SymphonyControl.defaultList is 2 or more
# (symphony_control.dart, "cmp x0, #2" at 0x2a1b1d0). The caller passes a value
# read from the device's state object, 1 when it is missing
# (voice_control_scene_biz_component/effect.dart:6224,
# voice_control_data_impl.dart:1018). Which state field that is was not
# resolved by name; it is taken to be the firmware (LED) version, the only
# version a state reply carries. The scenes are offered when the LED version is
# known and at least IOTBT_E0_VOICE_CONTROL_VERSIONED_SCENES_MIN_VERSION. A
# product 100 seen in the field advertises LED version 5.
IOTBT_E0_VOICE_CONTROL_VERSIONED_SCENES: Final = frozenset({37, 116, 117, 118})
IOTBT_E0_VOICE_CONTROL_VERSIONED_SCENES_MIN_VERSION: Final = 2

IOTBT_E0_SCENES_BY_PRODUCT: Final = {
    231: IOTBT_E0_SCENES_JUNXIN,
    232: IOTBT_E0_SCENES_JUNXIN,
    100: IOTBT_E0_SCENES_VOICE_CONTROL,
    195: IOTBT_E0_SCENES_VOICE_CONTROL,
    87: IOTBT_E0_SCENES_VOICE_CONTROL_87_88,
    88: IOTBT_E0_SCENES_VOICE_CONTROL_87_88,
}


def iotbt_e0_scene_table(product_id: int | None) -> dict[int, str]:
    """Return the E1 21 scene templates for a product (default table if no variant)."""
    return IOTBT_E0_SCENES_BY_PRODUCT.get(product_id, IOTBT_E0_SCENES)


def iotbt_e0_music_effects(product_id: int | None) -> dict[int, str]:
    """Return the music effects (ID -> name) a product of the E0 01 family is offered.

    The vendor app has one music page per control page, and each sends its own
    command: E1 24 with the voiceControlPage list, E1 24 with the
    voiceControlSymphonyPage list, or EC 03 (voiceControlIIPage, and any
    product not known to be on one of the other two pages).
    """
    if product_id in IOTBT_E0_MUSIC_V2_VOICE_CONTROL_PRODUCT_IDS:
        return IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS
    if product_id in IOTBT_E0_MUSIC_V2_SYMPHONY_PRODUCT_IDS:
        return IOTBT_E0_MUSIC_V2_SYMPHONY_EFFECTS
    return IOTBT_E0_MUSIC_EFFECTS


@lru_cache(maxsize=128)
def iotbt_e0_hidden_scenes(
    product_id: int | None, led_version: int | None = None
) -> frozenset[int]:
    """Return the effect IDs a product is not offered, worked out from fx.

    A scene is hidden when the product's table has no template for it, when its
    fx byte is above const.IOTBT_E0_MAX_FX_BY_PRODUCT, or when its fx byte is in
    const.IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT. Working from the fx byte means
    scenes added later are covered without listing IDs by hand.

    On the voiceControlPage tables the scenes in
    IOTBT_E0_VOICE_CONTROL_VERSIONED_SCENES are also hidden until led_version is
    known and high enough. led_version is not used for any other product.

    Music: a product is offered one of three lists (EC 03, or one of the two
    E1 24 lists, see iotbt_e0_music_effects), and the IDs of the other two are
    hidden.
    """
    table = iotbt_e0_scene_table(product_id)
    max_fx = IOTBT_E0_MAX_FX_BY_PRODUCT.get(product_id)
    bad_fx = IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT.get(product_id, frozenset())
    hidden = set(IOTBT_E0_MUSIC_EFFECTS) | set(IOTBT_E0_MUSIC_V2_EFFECTS)
    hidden.difference_update(iotbt_e0_music_effects(product_id))
    hidden.update(IOTBT_E0_HIDDEN_MUSIC_BY_PRODUCT.get(product_id, frozenset()))
    versioned: frozenset[int] = frozenset()
    is_voice_control_table = (
        table is IOTBT_E0_SCENES_VOICE_CONTROL
        or table is IOTBT_E0_SCENES_VOICE_CONTROL_87_88
    )
    if is_voice_control_table and (
        led_version is None
        or led_version < IOTBT_E0_VOICE_CONTROL_VERSIONED_SCENES_MIN_VERSION
    ):
        versioned = IOTBT_E0_VOICE_CONTROL_VERSIONED_SCENES
    if product_id not in IOTBT_E0_WARM_WHITE_PRODUCT_IDS:
        # White-LED scenes show nothing without a warm-white channel.
        hidden.update(IOTBT_E0_WHITE_SCENE_IDS)
    if product_id not in IOTBT_E0_MULTICOLOUR_PRODUCT_IDS:
        # EC 07 multi-colour presets: only the products the vendor app sends
        # them to.
        hidden.update(IOTBT_E0_MULTICOLOUR_PRESETS)
    for eid in IOTBT_E0_EFFECTS:
        template = table.get(eid)
        if template is None or eid in versioned:
            hidden.add(eid)
            continue
        fx = int(template[8:10], 16)
        if (max_fx is not None and fx > max_fx) or fx in bad_fx:
            hidden.add(eid)
    return frozenset(hidden)


def iotbt_e0_scene_speed(effect_id: int, product_id: int | None = None) -> int | None:
    """Return the speed a scene's own preset carries (byte 8), or None.

    None for an ID that is not an E1 21 scene of the product's table (music
    modes, unknown IDs). The app stores a speed with every preset (80 in most,
    75 on products 231 / 232, 60 on 87 / 88, other values on a few scenes) and
    sends that value when a preset is tapped.
    """
    template = iotbt_e0_scene_table(product_id).get(effect_id)
    if template is None:
        return None
    return int(template[16:18], 16)


def build_iotbt_e0_effect_command(
    effect_id: int, brightness: int = 100, speed: int | None = None,
    product_id: int | None = None,
) -> bytearray | None:
    """Scene command (E1 21) for the E0 01 string-light family, or None if unknown.

    product_id selects a per-product scene table (IOTBT_E0_SCENES_BY_PRODUCT);
    every other product, and None, uses IOTBT_E0_SCENES.

    brightness is 0-100 and goes in byte 3 (E1 21 00 <bright> <fx> ...), the field
    the issue #126 capture notes label as overall brightness. At 100 the payload is
    the captured template unchanged.

    speed is 0-100 and goes in byte 8 (... <opt2> <speed> 00 <bg> ...), clamped to
    the app's 1-100 range; higher is faster. A #126 tester confirmed the byte by
    sending different values and seeing the state reply echo each one. None keeps
    the captured value (0x50 in nearly every template).
    """
    template = iotbt_e0_scene_table(product_id).get(effect_id)
    if template is None:
        return None
    raw_cmd = bytearray.fromhex(template)
    raw_cmd[3] = max(1, min(100, brightness))
    if speed is not None:
        raw_cmd[8] = max(1, min(100, speed))
    return wrap_command(raw_cmd, cmd_family=0x0A)


# Default colours of the app's music page (VoiceControlIIMusicBizState._getColor):
# red, yellow, green, cyan, blue, magenta, as [hs_hi hs_lo V cct cctV].
_IOTBT_E0_MUSIC_COLOURS: Final = bytes.fromhex(
    "0064640000" "1e64640000" "3c64640000" "5a64640000" "7864640000" "9664640000"
)


def build_iotbt_e0_music_command(
    mode: int, brightness: int = 100, sensitivity: int = 50
) -> bytearray | None:
    """Music mode (EC 03) for the E0 01 string-light family, device microphone.

        EC 03 <micOpen> <brightness> <mode> <afterglow> <sensitivity> <n>
              n*[hs_hi hs_lo V cct cctV]

    Layout and field names are from the vendor app (Dazzle Bright):
    buildMusicModeHEXCommand (app_common_command_lib/voice_control_ii/builder.dart)
    and its caller VoiceControlIICommandHandlerMixin.sendMusicModeCommand, which
    logs the arguments as micOpen, allBrightness, cmdMusicModeType,
    remnantLightOpen, sensitivity and colors. mode is CmdMusicModeType 1-9 (see
    const.IOTBT_E0_MUSIC_EFFECTS). The command goes out through the same
    sendNoResponse path as E1 21, so cmd_family is 0x0A like the scenes.

    Not confirmed against a device or a capture. What is taken from the app and
    what is assumed:
    - micOpen (byte 2): the app sends 0 for its "app music" and "phone mic"
      sources and the device-mic switch state for the "device mic" source. 1 is
      sent here because the device microphone is the only source Home Assistant
      can use. That 1 means "listen on the built-in mic" is read from the field
      name, not seen on the wire.
    - afterglow (byte 5): the per-mode "enableAfterglow" flag, false in every
      default mode of the app, so 0.
    - brightness and sensitivity are 0-100; the app's defaults for the device
      mic are 100 and 50.
    - colours: the six default colours of the app's music page. Whether each
      mode's own default list is those same six could not be read from the
      binary (the list's initialiser is not in the disassembly).
    Returns None for a mode outside 1-9.
    """
    if not 1 <= mode <= 9:
        return None
    colours = _IOTBT_E0_MUSIC_COLOURS
    raw_cmd = bytearray([
        0xEC, 0x03,
        0x01,                               # micOpen: device microphone
        max(1, min(100, brightness)),
        mode,
        0x00,                               # afterglow off
        max(0, min(100, sensitivity)),
        len(colours) // 5,
    ]) + colours
    return wrap_command(raw_cmd, cmd_family=0x0A)


# E1 24 music modes, keyed like const.IOTBT_E0_MUSIC_V2_EFFECTS:
#   effect ID -> (performMode, otherMode, direction, colours)
#
# voiceControlPage list (0x2401-0x2408): SymphonyControl.musicDefaultList
# (biz_control_page/src/bean/symphony_control.dart:99136). performMode is the
# SymphonyControlType value, the same numbering as the fx byte of E1 21:
# 1 syncBreathe, 2 asyncBreathe, 5 syncGradient, 6 asyncGradient, 8 asyncStrobe,
# 28 segmentationAsyncBreathe, 30 segmentationAsyncStrobe, 21 colorfulFlicker.
# Every entry has direction "up" (SymphonyControlDirectionType value 1) and
# the same six colours: red, magenta, blue, cyan, green, yellow. The page's
# handler passes otherMode 0.
_IOTBT_E0_MUSIC_V2_VOICE_CONTROL_COLOURS: Final = bytes.fromhex(
    "0064640000" "9664640000" "7864640000" "5a64640000" "3c64640000" "1e64640000"
)
# voiceControlSymphonyPage list (0x2411-0x241A): _defaultWireLightList
# (.../voice_control_symphony_biz_component/component/music_biz_component/bean/
# local_music_data.dart:296). performMode is that page's MusicType value, the
# numbering of the E1 05 strip modes (5-14), not SymphonyControlType. Every
# entry has direction "right" (MusicDirectionType value 1), drop point "none"
# (pointMode 0) and the colours red, yellow, green, cyan, blue, magenta. Only
# colorfulAmplification (9) has an otherMode, 2.
_IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS: Final = bytes.fromhex(
    "0064640000" "1e64640000" "3c64640000" "5a64640000" "7864640000" "9664640000"
)
IOTBT_E0_MUSIC_V2_MODES: Final = {
    0x2401: (1, 0, 1, _IOTBT_E0_MUSIC_V2_VOICE_CONTROL_COLOURS),   # Breathe
    0x2402: (2, 0, 1, _IOTBT_E0_MUSIC_V2_VOICE_CONTROL_COLOURS),   # Cheerful
    0x2403: (5, 0, 1, _IOTBT_E0_MUSIC_V2_VOICE_CONTROL_COLOURS),   # Flow
    0x2404: (6, 0, 1, _IOTBT_E0_MUSIC_V2_VOICE_CONTROL_COLOURS),   # Energy
    0x2405: (8, 0, 1, _IOTBT_E0_MUSIC_V2_VOICE_CONTROL_COLOURS),   # Twinkle
    0x2406: (28, 0, 1, _IOTBT_E0_MUSIC_V2_VOICE_CONTROL_COLOURS),  # Relax
    0x2407: (30, 0, 1, _IOTBT_E0_MUSIC_V2_VOICE_CONTROL_COLOURS),  # Brisk
    0x2408: (21, 0, 1, _IOTBT_E0_MUSIC_V2_VOICE_CONTROL_COLOURS),  # Passion
    0x2411: (5, 0, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),        # Star Burst
    0x2412: (6, 0, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),        # Stroboscopic
    0x2413: (7, 0, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),        # Start Flash
    0x2414: (8, 0, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),        # Specific Flash
    0x2415: (9, 2, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),        # Colorful Amplification
    0x2416: (10, 0, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),       # Drums
    0x2417: (11, 0, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),       # Flicker
    0x2418: (12, 0, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),       # Music Water
    0x2419: (13, 0, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),       # Segmented Flash
    0x241A: (14, 0, 1, _IOTBT_E0_MUSIC_V2_SYMPHONY_COLOURS),       # Change Color
}


def build_iotbt_e0_music_v2_command(
    effect_id: int, brightness: int = 100, sensitivity: int = 100
) -> bytearray | None:
    """Music mode (E1 24) for the E0 01 string-light family, device microphone.

        E1 24 <isOpen> <allBrightness> <performMode> <otherMode> <direction>
              <sensitivity> 00 x16 <pointMode> <bg: hs_hi hs_lo V cct cctV>
              <n> n*[hs_hi hs_lo V cct cctV]

    61 bytes with six colours. Layout from the vendor app (Dazzle Bright):
    createSymphonyMusicModeV2Command, app_common_command_lib/voice_control/
    builder.dart:841. The field names are the keys of the argument map its two
    callers log (sendVoiceControlMusicModeV2Command, not in the blutter dump,
    disassembled from libapp.so at 0x358f2b0 for voiceControlPage and 0x2e65510
    for voiceControlSymphonyPage), matched to the builder's registers:
    byte 2 isOpen, 3 allBrightness, 4 performMode, 5 otherMode, 6 direction,
    7 sensitivity, 24 pointMode, then the background colour, the colour count
    and the colours. The command goes out through the same sendNoResponse call
    as the E1 21 scenes, so cmd_family is 0x0A like the scenes.

    effect_id is a key of IOTBT_E0_MUSIC_V2_MODES. Not confirmed against a
    device or a capture. What is taken from the app and what is assumed:
    - isOpen (byte 2): both pages send false for their "app music" and "phone
      mic" sources and the device-mic switch state for the "device mic" source.
      1 is sent here because the device microphone is the only source Home
      Assistant can use. That 1 means "listen on the built-in mic" is read from
      the field name, not seen on the wire.
    - brightness and sensitivity are 0-100. For the device mic the app sends the
      two values the page holds for that source, 100 each when it holds none.
    - background colour: both pages send black (five zero bytes).
    - performMode, otherMode, direction and colours: each mode's defaults in
      the app's list (IOTBT_E0_MUSIC_V2_MODES).
    Returns None for an unknown effect_id.
    """
    spec = IOTBT_E0_MUSIC_V2_MODES.get(effect_id)
    if spec is None:
        return None
    perform_mode, other_mode, direction, colours = spec
    raw_cmd = bytearray([
        0xE1, 0x24,
        0x01,                               # isOpen: device microphone
        max(1, min(100, brightness)),
        perform_mode,
        other_mode,
        direction,
        max(0, min(100, sensitivity)),
    ]) + bytearray(16) + bytearray([0x00]) + bytearray(5) + bytearray(
        [len(colours) // 5]
    ) + colours
    return wrap_command(raw_cmd, cmd_family=0x0A)


def build_iotbt_v3_color_command(r: int, g: int, b: int, brightness: int = 100) -> bytearray:
    """
    Build IOTBT "v3" color command (0xE0 0x01 format).

    A third IOTBT variant, distinct from both the Telink 0xE2 command
    and the segment 0xE1 0x03 command. Confirmed via a real BLE traffic
    capture from the vendor app (Briturn) against a product_id=0x00
    device that does not respond to 0xE2, 0x3B, or 0x31.

    Despite looking different at first, this uses the SAME packed
    hue+saturation encoding as build_color_command_0x3B (see
    pack_hue_saturation) - just wrapped in what the vendor app's own
    command templates (wifi_dp_cmd.json) call the "v3" envelope:

        switch_led_v3: e001{preview}3b{open}0000000000{gradient}{gradient}{gradient}{delay}{delay}

    Format: [0xE0, 0x01, 0x00, 0xA1, hs_hi, hs_lo, val, 0,0,0,0, time, 0,0]
    - hs_hi/hs_lo: packed hue+saturation, see pack_hue_saturation()
    - val: brightness/value 0-100
    - time: transition/gradient time; 0x14 observed in the capture,
      matches the position of temp_value_v2's gradient field

    cmd_family=0x0a confirmed directly from the captured packet header
    (byte 7), not assumed - the vendor app's needChecksum:false for the
    e0 family does not imply cmd_family=0x0b here.

    Verified against real hardware across the full hue range (red 0deg,
    yellow 60deg, blue 240deg) and brightness 5-100%.
    """
    h, s, v = rgb_to_hsv(r, g, b)
    hs_hi, hs_lo = pack_hue_saturation(h, s)
    # Match the segment builder's brightness*v/100 scaling (protocol.py,
    # build_iotbt_segment_color_command) rather than dropping the HSV
    # value component, since the caller passes unscaled RGB plus a
    # separate brightness percentage.
    val = max(1, min(100, round(brightness * v / 100)))
    raw_cmd = bytearray([0xE0, 0x01, 0x00, 0xA1, hs_hi, hs_lo, val,
                          0x00, 0x00, 0x00, 0x00, 0x14, 0x00, 0x00])
    return wrap_command(raw_cmd, cmd_family=0x0a)


def build_iotbt_white_command(brightness: int = 100) -> bytearray:
    """
    Build the curtain-light white command: E2 0B with saturation 0.

    The app has no separate white command for this family; white is the
    colour command with saturation 0 (`E2 0B 00 <V5>`), see iotbt_pack_hsv.

    Args:
        brightness: Brightness percentage (0-100)

    Returns:
        Command packet for white
    """
    return build_iotbt_color_command(255, 255, 255, brightness)


def build_iotbt_segment_white_command(brightness: int = 100) -> bytearray:
    """
    Build the segment-family white mode command (0xE0 0x01 0x00 0xB1).

    Source: issue #114 btsnoop capture, Surplife app white button on IOTBTC68
    (product 170). The white LEDs are a single fixed warm-white channel, so only
    brightness is carried.

    Format: [E0 01 00 B1 00 00 00 00 <brightness 0-100> 00 00 14 00 00]

    Args:
        brightness: Brightness percentage (0-100)
    """
    level = max(0, min(100, int(brightness)))
    raw_cmd = bytearray([0xE0, 0x01, 0x00, 0xB1, 0x00, 0x00, 0x00, 0x00,
                         level, 0x00, 0x00, 0x14, 0x00, 0x00])
    return wrap_command(raw_cmd, cmd_family=0x0a)


def build_iotbt_effect_command(
    effect_id: int,
    speed: int = 50,
    brightness: int = 100,
    max_effect_id: int = IOTBT_DEFAULT_EFFECT_COUNT,
) -> bytearray:
    """
    Build IOTBT effect command (0xE0 0x02 format).

    Source: protocol_docs/17_device_configuration.md - Effect Command (0xE0 0x02)
    Source: model_iotbt_0x80.py - set_effect() method

    Format: [0xE0, 0x02, 0x00, effect_id, speed, brightness] - 6 bytes!
    - 0x00: Constant byte (required!)
    - effect_id: 1-max_effect_id (12 on most IOTBT devices; see
      IOTBT_EFFECT_COUNT_BY_PRODUCT for products with more)
    - speed: 1-100
    - brightness: 1-100 (percentage)

    Uses cmd_family=0x0a (expects response)
    """
    effect_id = max(1, min(max(IOTBT_DEFAULT_EFFECT_COUNT, max_effect_id), effect_id))
    speed = max(1, min(100, speed))
    brightness = max(1, min(100, brightness))

    # Note: The 0x00 byte after 0x02 is REQUIRED - old integration shows 6-byte payload
    raw_cmd = bytearray([0xE0, 0x02, 0x00, effect_id & 0xFF, speed & 0xFF, brightness & 0xFF])
    return wrap_command(raw_cmd, cmd_family=0x0a)


def build_iotbt_music_command(
    effect_id: int, brightness: int = 100, sensitivity: int = 100,
    color_order: str = "RGB",
) -> bytearray:
    """
    Build IOTBT music reactive command (0xE1 0x05 format).

    Source: protocol_docs/17_device_configuration.md - Music Mode Command (0xE1 0x05)
    Source: model_iotbt_0x80.py - set_effect() method for music mode
    Source: vendor app asm, buildSymphonyMusicHEXCommand
        (magichome2_send_command/src/music/builder.dart) and its call site in
        music_mic_v2_page/symphony/mic/device/effect.dart

    This is a 62-byte packet (8-byte transport header + 54-byte payload) that
    enables music reactive mode with a specific effect.

    Args:
        effect_id: Music mode, 1-26. This is the wire value itself: the app
            puts MusicTypeExt.value(preset.type) in byte 4, not the preset's
            list id (traced through CommandSymphonyMusicParams, third
            positional argument of the builder). Names for all 26 are in
            const.IOTBT_SEGMENT_MUSIC_MODE_NAMES. The old integration only
            listed 1, 2, 3, 4, 7, 8, 12 and 13, which is what
            const.IOTBT_MUSIC_EFFECTS still offers the Telink family; the
            others exist in the app, and which of them a given firmware
            accepts is not known.
        brightness: Brightness percentage (0-100)
        sensitivity: Mic sensitivity percentage (0-100)
        color_order: the strip's data order, see reorder_hue_for_strip; the six
            palette colours are mapped to it. "RGB" changes nothing.

    Packet structure (raw payload, 54 bytes):
        Byte 0: 0xE1 - Music mode opcode
        Byte 1: 0x05 - Sub-command
        Byte 2: 0x01 - Enable
        Byte 3: brightness (0-100)
        Byte 4: music mode (1-26)
        Byte 5: a per-preset value in the app (meaning unknown); 0x00 here
        Byte 6: direction in the app (1-4); 0x00 here
        Byte 7: sensitivity (0-100)
        Bytes 8-23: 0x00
        Byte 24: a per-preset value in the app (meaning unknown); 0x00 here
        Bytes 25-28: A1 + background colour (black)
        Byte 29: palette length (6)
        Bytes 30-53: 6 x (A1 hs_hi hs_lo v)

    Bytes 5, 6 and 24 stay at 0x00, as in the capture this template came from:
    that is what the working devices are sent today, and no capture shows the
    app's values for them.

    Uses cmd_family=0x0a (expects response)
    """
    effect_id = max(1, min(26, effect_id))
    brightness = max(1, min(100, brightness))
    sensitivity = max(1, min(100, sensitivity))

    # Base packet from old integration (54 bytes raw payload)
    # The full wrapped packet is 62 bytes (8-byte header + 54-byte payload)
    raw_cmd = bytearray.fromhex(
        "e1 05 01 64 08 00 00 64 "
        "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 "
        "a1 00 00 00 06 a1 00 64 64 a1 96 64 64 a1 78 64 64 "
        "a1 5a 64 64 a1 3c 64 64 a1 1e 64 64"
    )

    # Set the variable bytes
    raw_cmd[3] = brightness & 0xFF    # Brightness at offset 3
    raw_cmd[4] = effect_id & 0xFF     # Effect ID at offset 4
    raw_cmd[7] = sensitivity & 0xFF   # Sensitivity at offset 7

    # Palette entries are A1 hs_hi hs_lo V from offset 30
    if color_order != "RGB":
        for offset in range(30, 54, 4):
            raw_cmd[offset + 1], raw_cmd[offset + 2] = reorder_hs_for_strip(
                raw_cmd[offset + 1], raw_cmd[offset + 2], color_order
            )

    return wrap_command(raw_cmd, cmd_family=0x0a)


# Device-mic sensitivity each IOTBT music command starts at when nothing has
# been sent yet, as the vendor apps do:
# - E1 05: 80. The device-mic page's SymphonyMicInfo starts at brightness 80
#   and sensitivity 80 in both apps (Dazzle Bright music_mic_v2_page/symphony/
#   mic/device/state.dart:539 and symphony_music_dao.dart:352; ZENGGE
#   symphony_rhythm_page/mic/device/rgb/state.dart:203).
# - EC 03: 50, the app's default for the device mic (see
#   build_iotbt_e0_music_command).
# - E1 24: 100, what both voice-control pages send when they hold no value
#   (see build_iotbt_e0_music_v2_command).
IOTBT_MUSIC_DEFAULT_SENSITIVITY: Final = 80
IOTBT_E0_MUSIC_DEFAULT_SENSITIVITY: Final = 50
IOTBT_E0_MUSIC_V2_DEFAULT_SENSITIVITY: Final = 100


def iotbt_music_default_sensitivity(effect_type: EffectType, effect_id: int) -> int | None:
    """Return the default mic sensitivity of an IOTBT music effect, or None.

    None when effect_id is not a music effect of the family, so this also
    tells music apart from scenes. The ID ranges are the ones
    build_effect_command routes to E1 05, EC 03 and E1 24. In those commands
    the sensitivity travels in the speed argument, but it is a separate value
    in both apps and must not be taken from, or written back to, the effect
    speed.
    """
    if effect_id in (SOUND_REACTIVE_MARKER, CANDLE_MODE_MARKER):
        return None
    if effect_type == EffectType.IOTBT_E0:
        if effect_id in IOTBT_E0_MULTICOLOUR_PRESETS:
            return None
        if effect_id in IOTBT_E0_MUSIC_V2_MODES:
            return IOTBT_E0_MUSIC_V2_DEFAULT_SENSITIVITY
        if effect_id >= 0x100:
            return IOTBT_E0_MUSIC_DEFAULT_SENSITIVITY
        return None
    if effect_type in (EffectType.IOTBT, EffectType.IOTBT_SEGMENT) and effect_id >= 0x100:
        return IOTBT_MUSIC_DEFAULT_SENSITIVITY
    return None


def build_iotbt_mic_e010_command(
    mode: int, sensitivity: int = 100, mic_on: bool = True
) -> bytearray:
    """
    Build the device-mic music command (0xE0 0x10), 12 bytes, no checksum.

        E0 10 <01 on / 00 off> <mode> <sensitivity 0-200> 00 00 00 00 00 00 00

    Source: Dazzle Bright buildMicCommand,
    command_protocol_lib/wifi&ble/common2.0_E0.dart:1770 [asm]; sent with no
    response by the christmas_cc music page for product 73
    (christmas_cc_music_biz_component/effect.dart:1027 on a mode tap, :4359 and
    :1267 for mic off). cmd_family 0x0A, as the E0 02 effects that work on 73.
    Not yet tested on hardware.
    """
    sensitivity = max(0, min(200, sensitivity))
    raw_cmd = bytearray([
        0xE0, 0x10, 0x01 if mic_on else 0x00, mode & 0xFF, sensitivity & 0xFF,
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    ])
    return wrap_command(raw_cmd, cmd_family=0x0a)


def build_iotbt_state_query() -> bytearray:
    """
    Build IOTBT state query command (0xEA format for firmware >= 11).

    Source: protocol_docs/17_device_configuration.md - Query Command: 0xEA

    Format: [0xEA, 0x81, 0x8A, 0x8B] - NO checksum
    Response will be DeviceState2 format (0xEA 0x81 magic header)

    Uses cmd_family=0x0a (expects response)
    """
    raw_cmd = bytearray([0xEA, 0x81, 0x8A, 0x8B])
    return wrap_command(raw_cmd, cmd_family=0x0a)


# =============================================================================
# IOTBT SEGMENT-BASED COMMANDS (IOTBT devices with addressable segments)
# These devices use 0xE1 0x03 for color (not 0xE2) and 0x3B for power (not 0x71)
# =============================================================================

def reorder_rgb_for_strip(r: int, g: int, b: int, color_order: str = "RGB") -> tuple[int, int, int]:
    """Pre-permute a colour for a strip whose data order is not what the lamp assumes.

    color_order is the strip's data order ("GRB": the lamp's first channel
    drives the strip's green LED). To show (r, g, b) the lamp has to output
    the requested value of each strip position's LED, so GRB gives (g, r, b)
    and BRG gives (b, r, g). "RGB" (and anything unknown) is a no-op.
    """
    if color_order == "RGB" or sorted(color_order) != ["B", "G", "R"]:
        return r, g, b
    channels = {"R": r, "G": g, "B": b}
    return channels[color_order[0]], channels[color_order[1]], channels[color_order[2]]


def unorder_rgb_for_strip(r: int, g: int, b: int, color_order: str = "RGB") -> tuple[int, int, int]:
    """Inverse of reorder_rgb_for_strip: recover the requested RGB from wire RGB.

    For involutions (RGB, GRB, RBG, BGR) this equals reorder_rgb_for_strip; for
    the 3-cycles BRG and GBR it applies the inverse permutation.
    """
    if color_order == "RGB" or sorted(color_order) != ["B", "G", "R"]:
        return r, g, b
    channels = {color_order[0]: r, color_order[1]: g, color_order[2]: b}
    return channels["R"], channels["G"], channels["B"]


def reorder_hue_for_strip(hue: int, color_order: str = "RGB") -> int:
    """Hue (degrees) that makes a hue-based command show `hue` on a strip of this order.

    Permuting the channels of a colour moves its hue by an exact affine map
    (hue -> base +/- hue, mod 360) and leaves saturation and value alone: a
    swap of two channels mirrors the hue circle, a rotation of three shifts it
    by 120. The map is read off reorder_rgb_for_strip: where it sends pure red
    gives the base, where it sends pure green gives the sign. For GRB that is
    120 - hue (red 0 -> green 120, green 120 -> red 0, blue 240 -> 240). "RGB"
    and unknown orders return the hue unchanged.
    """
    if color_order == "RGB" or sorted(color_order) != ["B", "G", "R"]:
        return hue
    red = reorder_rgb_for_strip(255, 0, 0, color_order)
    green = reorder_rgb_for_strip(0, 255, 0, color_order)
    base = 120 * red.index(255)
    sign = 1 if 120 * green.index(255) == (base + 120) % 360 else -1
    return (base + sign * hue) % 360


def reorder_hs_for_strip(hs_hi: int, hs_lo: int, color_order: str = "RGB") -> Tuple[int, int]:
    """reorder_hue_for_strip on a packed (hue << 7) | saturation byte pair.

    hs_hi is hue // 2 and bit 7 of hs_lo is the odd-hue bit (pack_hue_saturation),
    so the map is done on the full 9-bit hue, not on hs_hi alone. A pair with
    saturation 0 (white, grey, black) has no hue and is returned unchanged.
    """
    if color_order == "RGB" or sorted(color_order) != ["B", "G", "R"]:
        return hs_hi, hs_lo
    packed = ((hs_hi & 0xFF) << 8) | (hs_lo & 0xFF)
    hue, sat = packed >> 7, packed & 0x7F
    if sat == 0 or hue >= 360:
        return hs_hi, hs_lo
    return pack_hue_saturation(reorder_hue_for_strip(hue, color_order), sat)


IOTBT_SEGMENT_MAX_ZONES: Final = 20


def build_iotbt_segment_zones_command(
    colors: list[tuple[int, ...]] | tuple[tuple[int, ...], ...],
    brightness: int = 100,
    segment_count: int = IOTBT_SEGMENT_MAX_ZONES,
    color_order: str = "RGB",
) -> bytearray:
    """Build IOTBT segment-family E1 03 command with up to 20 zone colours.

    Format matches build_iotbt_segment_color_command:
        E1 03 <preview 00> <count> 00 00 <count> + count * [A1 hs_hi hs_lo V]

    A colour list shorter than segment_count is repeated via fill_zone_colours;
    a longer list is truncated to segment_count (capped at 20). Each colour is
    mapped through reorder_rgb_for_strip before HSV conversion, and V keeps the
    same brightness * vf rounding as build_iotbt_segment_color_command.
    """
    if not colors:
        raise ValueError("colors must not be empty")
    count = max(1, min(IOTBT_SEGMENT_MAX_ZONES, segment_count))
    filled = fill_zone_colours(list(colors), count)

    raw_cmd = bytearray([
        0xE1, 0x03,
        0x00,             # preview flag (00 = commit)
        count & 0xFF,     # constant 0x14 in the app (20 by default here)
        0x00, 0x00,       # flag, then 00
        count & 0xFF,     # entry count (max 20)
    ])

    for colour in filled:
        r, g, b = colour[:3]
        r, g, b = reorder_rgb_for_strip(r, g, b, color_order)
        # HSV as floats (hue 0-1, sat 0-1, value 0-1), then rounded like the app.
        # int(x + 0.5) is Dart's round() for the non-negative values here; Python's
        # round() would send halves to the even neighbour instead.
        hf, sf, vf = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        h = int(hf * 360 + 0.5) & 0x1FF
        s = max(0, min(100, int(sf * 100 + 0.5)))
        hs_hi, hs_lo = pack_hue_saturation(h, s)
        combined_bright = max(1, min(100, int(brightness * vf + 0.5)))
        raw_cmd.extend([0xA1, hs_hi, hs_lo, combined_bright & 0xFF])

    # No checksum for this command format.
    # cmd_family 0x0B matches the app capture (issue #83 findings: `0B E1 03 ...`);
    # the app uses 0x0A only for queries.
    return wrap_command(raw_cmd, cmd_family=0x0B)


def build_iotbt_segment_color_command(
    r: int = 0, g: int = 0, b: int = 0, brightness: int = 100,
    segment_count: int = IOTBT_SEGMENT_MAX_ZONES,
    color_order: str = "RGB",
    *,
    colors: list[tuple[int, ...]] | tuple[tuple[int, ...], ...] | None = None,
) -> bytearray:
    """
    Build IOTBT segment-based color command (0xE1 0x03 format).

    Source: User protocol capture (Dec 2025) - IOTBT devices with addressable segments.
    Source: issue #114 capture (IOTBTC68) and the vendor app's toColorTypeProtocol
        (command_protocol_lib/wifi&ble/symphony2.0_E1.dart).

    Header: E1 03 <preview 00> <14> <flag 00> 00 <n>, then n colour entries.
    In the app (Dazzle Bright buildHEXMultiCmd, magichome2_send_command/src/
    symphony_scene/builder.dart:4169) byte 2 is the preview flag, byte 3 is the constant 0x14, byte 4 is a flag, byte 5 is 00
    and byte 6 is the entry count (at most 20). This builder puts segment_count
    in both byte 3 and byte 6, so only the default of 20 matches the app.

    Each segment (4 bytes): [0xA1, hs_hi, hs_lo, brightness]
    - 0xA1: colour entry marker
    - hs_hi, hs_lo: hue (0-360) and saturation (0-100) packed as
      (hue << 7) | sat, big-endian, see pack_hue_saturation. hs_hi equals
      hue // 2; hs_lo is the saturation, plus 128 when the hue is odd. The
      #114 capture has the app sending `a1 4b e4 64` (hue 151, sat 100).
    - brightness: 0-100 (0=off, 100=full)

    Hue, saturation and value are rounded to the nearest whole number (halves
    away from zero), as Dazzle Bright's buildHEXMultiCmd does: round(hue) AND
    0x1FF, round(sat * 100) AND 0x7F, round(value * 100). A hue that rounds up
    to 360 is masked, not wrapped to 0, also as the app does. ZENGGE truncates
    V; Dazzle is followed here. The value is scaled by brightness before it is
    rounded, so at brightness 100 the byte is the app's round(value * 100).

    When colors is None, sets all segments to (r, g, b). When colors is given,
    passes that list through build_iotbt_segment_zones_command.

    Args:
        r, g, b: RGB color values (0-255)
        brightness: Overall brightness percentage (0-100)
        segment_count: Number of segments (default 20, max 20)
        color_order: the strip's data order, see reorder_rgb_for_strip. Applied
            to the colour before the HSV conversion; "RGB" changes nothing.
        colors: Optional list of (r, g, b) tuples for per-zone colours.

    Returns:
        Wrapped command packet
    """
    zone_colors = colors if colors is not None else [(r, g, b)]
    return build_iotbt_segment_zones_command(
        zone_colors,
        brightness=brightness,
        segment_count=segment_count,
        color_order=color_order,
    )

    
# Per-scene templates for the IOTBT segment effect list (0xE1 0x01 command).
# Source for 1-46: GitHub issue #83 BLE capture (IOTBT6BA) of the app's full
# built-in scene list. Keyed by effect id, matching the keys/order of
# const.IOTBT_SEGMENT_EFFECTS (keep the two aligned). Field names follow the
# vendor app (SymphonyPresetModel / CommandSceneCustomParams). Each entry carries:
#   perform_mode - the animation type (the app's SymphonyType modeValue, e.g.
#                  1 wave, 2 meteor, 3 streamer). NOT unique across scenes.
#   other_mode   - the app's otherModeValue, a per-type variant (was "m1")
#   direction    - the app's DirectionType value: 1 right, 2 left, 3 open,
#                  4 close, 5 fRightLeft, 6 fOpenClose (was "m2")
#   density      - optional, 0-100; 100 when absent (every capture has 0x64)
#   speed        - optional, 1-100; IOTBT_SEGMENT_DEFAULT_SCENE_SPEED (80) when
#                  absent. The preset's own speed, which the app sends when the
#                  scene is selected (see iotbt_segment_scene_speed)
#   palette - list of (b1, b2, b3) triples sent as `A1 b1 b2 b3` segment entries.
#             b1/b2 are the standard packed hue+sat pair, `(hue << 7) | sat`
#             big-endian, exactly as in build_color_command_0x3B; b3 is
#             brightness 0-100. So b1 == hue // 2 for any sat <= 100, and b2 is
#             sat + 128 on odd hues, which is why 76 of the 166 entries have
#             b2 > 100. (There is no "anchor flag" in the high bit - that was an
#             earlier misreading. All 166 entries decode to a valid hue 0-340 and
#             sat 0-100 under the packed reading. See ai_instructions/DISCOVERIES.md.)
# All 46 templates round-trip byte-exact against the capture, so every scene
# reproduces the app exactly. The #83 capture paired the Festival tab (25-36)
# with names shifted by four places; issue #139 (IOTBTD82, a scene-by-scene
# capture with the app's names) fixed that pairing, and its 46 payloads are
# pinned in tests/test_iotbt_segment_scenes.py. Speed is supplied by the caller
# (build_iotbt_segment_effect_command's speed argument). The "speed" key is only
# the speed a scene starts at when it is selected: in all 46 #139 captures byte 8
# equals the app table's speed for that scene (80 for most, 65, 60, 50 or 40 for
# a few). Devices with the p18_symphony_light data point get 30 (or 50, 35) for
# some breathe / jump / flash presets in the app; that data point is not known
# here, so the table carries the speeds of devices without it, as captured.
#
# The app's own preset table (SymphonySceneFunctionDao.getMap in
# magichome2_control_page/src/datebase/symphony_scene_dao.dart, copied into
# tests/data/iotbt_segment_app_scenes.json) regenerates 44 of the 46 captured
# payloads byte for byte. The two exceptions are Game (1), where the capture has
# a fourth leading colour the app table lacks, and Volcanic Eruption (20), where
# the app table has one colour and direction 2 against three colours and
# direction 1 in the capture. Both keep the captured bytes: they came from real
# devices and are confirmed working.
#
# 47 onwards are NOT captured. They are the remaining presets in the same app
# table, generated with the same conversion that reproduces the 44, and need a
# tester. Every perform_mode they use already appears in 1-46; directions 4 and
# 6 and a density other than 100 (Pitchfork Music 2) do not appear in any capture.
# Left out: the firecracker types (an extra firecrackerValue field whose wire
# position is not traced), the `life` presets built from CCT whites, and the
# lists the app only shows for specific products or firmware.
IOTBT_SEGMENT_EFFECT_SCENES: dict[int, dict] = {
    1: {"perform_mode": 0x01, "other_mode": 0x00, "direction": 0x01, "palette": [(0x58, 0xDE, 0x61), (0x3C, 0x64, 0x64), (0x68, 0xE4, 0x64), (0x96, 0x64, 0x64)]},  # Game
    2: {"perform_mode": 0x03, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0C, 0x64, 0x64), (0x1E, 0x64, 0x64), (0x5A, 0x64, 0x64), (0x6C, 0xE4, 0x64), (0x96, 0x64, 0x64)]},  # Party
    3: {"perform_mode": 0x14, "other_mode": 0x00, "direction": 0x01, "speed": 65, "palette": [(0x50, 0x64, 0x64), (0x5D, 0x64, 0x64), (0x87, 0x64, 0x64)]},  # Trend
    4: {"perform_mode": 0x05, "other_mode": 0x00, "direction": 0x01, "palette": [(0x85, 0x64, 0x64), (0x96, 0xE4, 0x50), (0x6B, 0xD8, 0x64), (0x59, 0xE4, 0x64)]},  # Sports
    5: {"perform_mode": 0x02, "other_mode": 0x02, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x0F, 0x64, 0x64), (0x1E, 0x64, 0x64), (0x3C, 0x64, 0x64), (0x5A, 0x64, 0x64), (0x78, 0x64, 0x64), (0x88, 0xE4, 0x64)]},  # Holiday
    6: {"perform_mode": 0x09, "other_mode": 0x00, "direction": 0x01, "palette": [(0x1C, 0xE4, 0x64), (0x9A, 0x63, 0x64), (0xAA, 0x64, 0x64), (0x64, 0xE4, 0x64)]},  # Dating
    7: {"perform_mode": 0x02, "other_mode": 0x00, "direction": 0x01, "palette": [(0x46, 0xE3, 0x64), (0x65, 0xE4, 0x64)]},  # Meditation
    8: {"perform_mode": 0x03, "other_mode": 0x00, "direction": 0x01, "palette": [(0x5A, 0x37, 0x64), (0x00, 0x00, 0x64)]},  # Work
    9: {"perform_mode": 0x08, "other_mode": 0x00, "direction": 0x01, "speed": 40, "palette": [(0x00, 0x64, 0x64), (0x0F, 0xE4, 0x64), (0x1E, 0x64, 0x64)]},  # Birthday
    10: {"perform_mode": 0x06, "other_mode": 0x00, "direction": 0x01, "palette": [(0x1C, 0x64, 0x64), (0x13, 0x64, 0x64), (0xA8, 0x64, 0x64)]},  # Dinner
    11: {"perform_mode": 0x03, "other_mode": 0x00, "direction": 0x01, "palette": [(0x5A, 0xE4, 0x64), (0x67, 0x64, 0x64), (0x63, 0xAC, 0x64)]},  # Iceland Blue
    12: {"perform_mode": 0x06, "other_mode": 0x00, "direction": 0x01, "palette": [(0x5C, 0xE4, 0x64), (0x4C, 0xE4, 0x64)]},  # Glacier Express
    13: {"perform_mode": 0x0C, "other_mode": 0x01, "direction": 0x01, "speed": 60, "palette": [(0x67, 0xE4, 0x64), (0x82, 0xE4, 0x64)]},  # Firefly Night
    14: {"perform_mode": 0x09, "other_mode": 0x00, "direction": 0x01, "palette": [(0x3C, 0xE4, 0x64), (0x2D, 0x64, 0x64)]},  # Green Grass
    15: {"perform_mode": 0x02, "other_mode": 0x00, "direction": 0x01, "palette": [(0x70, 0xE4, 0x64), (0x5F, 0xE4, 0x64), (0x47, 0xE4, 0x64)]},  # Northern Lights
    16: {"perform_mode": 0x12, "other_mode": 0x01, "direction": 0x01, "palette": [(0x22, 0x64, 0x64), (0x09, 0xE4, 0x64), (0x5D, 0xE4, 0x64), (0x8C, 0x64, 0x64), (0x00, 0x00, 0x64)]},  # Dream Meteor
    17: {"perform_mode": 0x16, "other_mode": 0x00, "direction": 0x01, "palette": [(0x64, 0x64, 0x64), (0x4F, 0x64, 0x64), (0x3C, 0xE4, 0x64)]},  # Early Spring
    18: {"perform_mode": 0x16, "other_mode": 0x00, "direction": 0x01, "palette": [(0x10, 0xE2, 0x64), (0x1E, 0x64, 0x64), (0x01, 0x64, 0x64)]},  # Late Autumn
    19: {"perform_mode": 0x14, "other_mode": 0x00, "direction": 0x02, "speed": 65, "palette": [(0x18, 0xE4, 0x64), (0x03, 0xE3, 0x64), (0xA2, 0x64, 0x64), (0x86, 0xE4, 0x64)]},  # Midnight City
    20: {"perform_mode": 0x13, "other_mode": 0x00, "direction": 0x01, "palette": [(0x1D, 0xE3, 0x64), (0x10, 0x5F, 0x64), (0x00, 0x64, 0x64)]},  # Volcanic Eruption
    21: {"perform_mode": 0x0D, "other_mode": 0x02, "direction": 0x01, "speed": 60, "palette": [(0x1E, 0x64, 0x64), (0x00, 0x00, 0x64)]},  # Starry Night Sky
    22: {"perform_mode": 0x0B, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x00, 0x64), (0x64, 0x64, 0x64)]},  # Lightning And Thunder
    23: {"perform_mode": 0x11, "other_mode": 0x01, "direction": 0x01, "palette": [(0x1A, 0x64, 0x64), (0x00, 0x00, 0x64)]},  # Meteor Shower
    24: {"perform_mode": 0x10, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x1E, 0x64, 0x64), (0x3C, 0x64, 0x64), (0x5A, 0x64, 0x64), (0x94, 0x64, 0x64), (0x00, 0x00, 0x64)]},  # Dream Fireworks
    25: {"perform_mode": 0x03, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x19, 0xE4, 0x64), (0x3B, 0xE4, 0x64), (0x66, 0xE4, 0x64), (0x85, 0x64, 0x64)]},  # Christmas 1
    26: {"perform_mode": 0x66, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x00, 0x00, 0x64), (0x3C, 0x64, 0x64), (0x00, 0x00, 0x64)]},  # Christmas 2
    27: {"perform_mode": 0x15, "other_mode": 0x00, "direction": 0x01, "palette": [(0x59, 0xE4, 0x64), (0x43, 0x64, 0x64), (0x0B, 0xE4, 0x64), (0x86, 0xE4, 0x64), (0x79, 0xE4, 0x64)]},  # Halloween 1
    28: {"perform_mode": 0x65, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x0C, 0x64, 0x64), (0x7C, 0xE4, 0x64), (0x45, 0xE4, 0x64)]},  # Halloween 2
    29: {"perform_mode": 0x08, "other_mode": 0x00, "direction": 0x01, "speed": 40, "palette": [(0xAA, 0x64, 0x64), (0x91, 0xE4, 0x64)]},  # Valentines Day
    30: {"perform_mode": 0x06, "other_mode": 0x00, "direction": 0x01, "palette": [(0x1D, 0xE4, 0x64), (0x0D, 0xE4, 0x64), (0x61, 0xE4, 0x64), (0x8B, 0xE4, 0x64)]},  # Thanksgiving
    31: {"perform_mode": 0x02, "other_mode": 0x00, "direction": 0x01, "palette": [(0xA0, 0x64, 0x64), (0xA4, 0x15, 0x64), (0x88, 0xE4, 0x64)]},  # Mothers Day
    32: {"perform_mode": 0x09, "other_mode": 0x00, "direction": 0x01, "palette": [(0x52, 0xE4, 0x64), (0x39, 0xE4, 0x64), (0x28, 0x64, 0x64)]},  # Forest Day
    33: {"perform_mode": 0x0A, "other_mode": 0x00, "direction": 0x01, "speed": 50, "palette": [(0x68, 0x64, 0x64), (0x5E, 0xE4, 0x64)]},  # Fathers Day
    34: {"perform_mode": 0x03, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x1E, 0x64, 0x64), (0x9D, 0x64, 0x64)]},  # New Year
    35: {"perform_mode": 0x07, "other_mode": 0x00, "direction": 0x01, "palette": [(0x07, 0x64, 0x64), (0x07, 0x64, 0x64), (0x20, 0xE4, 0x64), (0x20, 0xE4, 0x64), (0x43, 0x64, 0x64), (0x43, 0x64, 0x64), (0x65, 0xE4, 0x64), (0x65, 0xE4, 0x64)]},  # Childrens Day
    36: {"perform_mode": 0x06, "other_mode": 0x00, "direction": 0x01, "palette": [(0x3C, 0xE4, 0x64), (0x14, 0x64, 0x64), (0x00, 0x64, 0x64), (0x8E, 0x64, 0x64), (0x6C, 0xE4, 0x64)]},  # Easter
    37: {"perform_mode": 0x09, "other_mode": 0x00, "direction": 0x01, "palette": [(0x44, 0x64, 0x64), (0x57, 0xE4, 0x50), (0x1E, 0xE0, 0x64)]},  # Summer Idyll
    38: {"perform_mode": 0x01, "other_mode": 0x00, "direction": 0x01, "palette": [(0x90, 0xDF, 0x64), (0x9F, 0xDC, 0x64), (0x6C, 0x64, 0x64), (0x63, 0x64, 0x64)]},  # Sea Dream
    39: {"perform_mode": 0x0F, "other_mode": 0x00, "direction": 0x01, "palette": [(0xA2, 0xE4, 0x64), (0x00, 0x64, 0x64), (0x8B, 0xE4, 0x64)]},  # Love And Dreams
    40: {"perform_mode": 0x0A, "other_mode": 0x00, "direction": 0x01, "speed": 50, "palette": [(0x2F, 0x64, 0x64), (0x1A, 0xE4, 0x64), (0x0D, 0xE4, 0x64)]},  # Spring Fishing
    41: {"perform_mode": 0x0F, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0E, 0x64, 0x64), (0x22, 0x64, 0x64), (0x50, 0x64, 0x64), (0x75, 0xE4, 0x64), (0x91, 0x64, 0x64)]},  # Neon World
    42: {"perform_mode": 0x0A, "other_mode": 0x00, "direction": 0x01, "speed": 50, "palette": [(0x1C, 0x64, 0x64), (0x0D, 0xE4, 0x64), (0xA6, 0xE4, 0x64), (0x93, 0x64, 0x64), (0x8A, 0x64, 0x64)]},  # Dreamland
    43: {"perform_mode": 0x06, "other_mode": 0x00, "direction": 0x01, "palette": [(0x23, 0x64, 0x64), (0x23, 0x64, 0x64), (0x3F, 0xE4, 0x64), (0x3F, 0xE4, 0x64), (0x3F, 0xE4, 0x64), (0x5B, 0xE4, 0x64), (0x5B, 0xE4, 0x64), (0x5B, 0xE4, 0x64)]},  # Summer Wind
    44: {"perform_mode": 0x12, "other_mode": 0x00, "direction": 0x01, "palette": [(0x87, 0xE4, 0x64), (0x9A, 0xE4, 0x64), (0x5D, 0xE4, 0x64), (0x6E, 0x64, 0x64)]},  # Planet Journey
    45: {"perform_mode": 0x0E, "other_mode": 0x00, "direction": 0x01, "speed": 50, "palette": [(0x00, 0x64, 0x64), (0x73, 0xE4, 0x64)]},  # Warning
    46: {"perform_mode": 0x04, "other_mode": 0x01, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x73, 0xE4, 0x64)]},  # Color Collision
    # From the app's preset table, not captured (see the note above).
    47: {"perform_mode": 0x66, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0B, 0x5F, 0x64), (0x0B, 0x52, 0x64), (0x12, 0x52, 0x64)]},  # Coffee Around
    48: {"perform_mode": 0x06, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x13, 0xE4, 0x64), (0x1E, 0x64, 0x64), (0x3C, 0x64, 0x64), (0x78, 0x64, 0x64), (0x69, 0x64, 0x64), (0x88, 0xE4, 0x64)]},  # Alice In Wonderland
    49: {"perform_mode": 0x08, "other_mode": 0x00, "direction": 0x01, "speed": 40, "palette": [(0x00, 0x64, 0x64), (0x13, 0xE4, 0x64), (0x1E, 0x64, 0x64), (0x3C, 0x64, 0x64), (0x78, 0x64, 0x64), (0x69, 0x64, 0x64), (0x88, 0xE4, 0x64)]},  # Disneyland
    50: {"perform_mode": 0x12, "other_mode": 0x00, "direction": 0x04, "speed": 50, "palette": [(0x78, 0x64, 0x64), (0x78, 0x5A, 0x64), (0x78, 0x50, 0x64), (0x78, 0x46, 0x64), (0x0F, 0x64, 0x64), (0x0F, 0x5A, 0x64), (0x0F, 0x50, 0x64)]},  # Star Of Ocean
    51: {"perform_mode": 0x04, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x00, 0x64), (0x0F, 0x32, 0x64), (0x0E, 0xBC, 0x64), (0x0F, 0x46, 0x64), (0x0F, 0x50, 0x64), (0x0F, 0x5A, 0x64), (0x0F, 0x64, 0x64), (0x0C, 0x64, 0x64)]},  # Lighting Ceremony
    52: {"perform_mode": 0x65, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x00, 0x64), (0x00, 0x00, 0x41), (0x00, 0x00, 0x0A), (0x00, 0x00, 0x0C), (0x00, 0x00, 0x00), (0x00, 0x00, 0x00), (0x00, 0x00, 0x00), (0x00, 0x00, 0x15)]},  # Angel
    53: {"perform_mode": 0x65, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0B, 0x60, 0x64), (0x22, 0x5F, 0x4F)]},  # Sunshine
    54: {"perform_mode": 0x0C, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x00, 0x64), (0x00, 0x00, 0x00), (0x00, 0x00, 0x64), (0x00, 0x00, 0x00), (0x00, 0x00, 0x00)]},  # Starlit Sky
    55: {"perform_mode": 0x02, "other_mode": 0x00, "direction": 0x06, "palette": [(0x0A, 0xDE, 0x64), (0x68, 0xD0, 0x15), (0x0A, 0xDE, 0x64), (0x68, 0xD0, 0x15), (0x68, 0xD0, 0x15), (0x0A, 0xDE, 0x64), (0x0A, 0xDE, 0x64)]},  # Turkey Party
    56: {"perform_mode": 0x0B, "other_mode": 0x00, "direction": 0x01, "speed": 90, "palette": [(0xA5, 0x64, 0x64), (0x87, 0x64, 0x64), (0x0A, 0xDF, 0x64), (0xAA, 0x51, 0x64), (0x0A, 0xDF, 0x64), (0x96, 0x64, 0x64)]},  # Pitchfork Music 1
    57: {"perform_mode": 0x0B, "other_mode": 0x00, "direction": 0x01, "density": 0x0F, "speed": 58, "palette": [(0x00, 0x64, 0x64), (0x00, 0x00, 0x64), (0x0B, 0x5F, 0x64), (0x2D, 0x64, 0x64)]},  # Pitchfork Music 2
    58: {"perform_mode": 0x01, "other_mode": 0x00, "direction": 0x01, "palette": [(0x3C, 0x64, 0x64), (0x38, 0x32, 0x64), (0x00, 0x00, 0x64), (0x3C, 0x64, 0x64), (0x38, 0x50, 0x64), (0x38, 0x3C, 0x64)]},  # St Patricks Day
    59: {"perform_mode": 0x14, "other_mode": 0x00, "direction": 0x01, "palette": [(0x08, 0xE4, 0x64), (0x08, 0x57, 0x64), (0x09, 0xE4, 0x64), (0x0A, 0xE4, 0x64)]},  # Pancake Day
    60: {"perform_mode": 0x08, "other_mode": 0x00, "direction": 0x01, "speed": 40, "palette": [(0x00, 0x64, 0x64), (0x13, 0xE4, 0x64), (0x1E, 0x64, 0x64), (0x3C, 0x64, 0x64), (0x78, 0x64, 0x64), (0x69, 0x64, 0x64), (0x88, 0xE4, 0x64)]},  # Carnival
    61: {"perform_mode": 0x65, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0B, 0x5F, 0x64), (0x00, 0x00, 0x00), (0x0B, 0x5F, 0x64), (0x00, 0x00, 0x00), (0x0B, 0x5F, 0x64), (0x00, 0x00, 0x00), (0x0B, 0x5F, 0x64), (0x00, 0x00, 0x00)]},  # Pumpkin Festival
    62: {"perform_mode": 0x0F, "other_mode": 0x01, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x78, 0x64, 0x64), (0x00, 0x00, 0x64), (0x00, 0x64, 0x64), (0x1E, 0x64, 0x64)]},  # Puppet Festival
    63: {"perform_mode": 0x66, "other_mode": 0x00, "direction": 0x01, "palette": [(0x3C, 0x64, 0x64), (0x87, 0x64, 0x64), (0x1E, 0x64, 0x64), (0x0B, 0xE4, 0x64)]},  # Easter Eggs
    64: {"perform_mode": 0x06, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x1E, 0x64, 0x64), (0x00, 0x64, 0x64), (0x1E, 0x64, 0x64), (0x00, 0x64, 0x64), (0x1E, 0x64, 0x64), (0x00, 0x64, 0x64), (0x1E, 0x64, 0x64)]},  # Candy Cane
    65: {"perform_mode": 0x07, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x00, 0x00, 0x64), (0x00, 0x00, 0x00), (0x78, 0x64, 0x64)]},  # Carnival Day
    66: {"perform_mode": 0x03, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x64, 0x64), (0x1E, 0x64, 0x64), (0x00, 0x64, 0x64), (0x00, 0x64, 0x64), (0x1E, 0x64, 0x64)]},  # The Spring Festival
    67: {"perform_mode": 0x65, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0A, 0xDE, 0x41), (0x09, 0x5C, 0x32), (0x0B, 0x4D, 0x38)]},  # Go Home
    68: {"perform_mode": 0x03, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x00, 0x05), (0x00, 0x00, 0x07), (0x00, 0x00, 0x05), (0x69, 0x5A, 0x0C), (0x69, 0x5A, 0x0C), (0x00, 0x00, 0x05), (0x00, 0x00, 0x08), (0x00, 0x00, 0x05)]},  # Inverted Image
    69: {"perform_mode": 0x16, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0E, 0x60, 0x5C), (0x78, 0x09, 0x38), (0x78, 0x09, 0x38), (0x78, 0x09, 0x38), (0x78, 0x09, 0x38), (0x0E, 0x60, 0x5C), (0x0E, 0x60, 0x5C), (0x78, 0x09, 0x38)]},  # City Noise
    70: {"perform_mode": 0x65, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0A, 0x64, 0x4A), (0x00, 0x00, 0x24), (0x00, 0x00, 0x24)]},  # Coffee Time
    71: {"perform_mode": 0x0D, "other_mode": 0x00, "direction": 0x01, "speed": 1, "palette": [(0x0B, 0x5F, 0x64)]},  # Tipsy (speed 1 is passed explicitly in the app table)
    72: {"perform_mode": 0x65, "other_mode": 0x00, "direction": 0x01, "palette": [(0x08, 0x55, 0x0A)]},  # Secret Corner
    73: {"perform_mode": 0x10, "other_mode": 0x00, "direction": 0x01, "palette": [(0x1E, 0x64, 0x64), (0x0B, 0x5F, 0x64)]},  # Fireworks On Earth
    74: {"perform_mode": 0x13, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0B, 0x5F, 0x64)]},  # Visual Feast
    75: {"perform_mode": 0x66, "other_mode": 0x00, "direction": 0x01, "palette": [(0x00, 0x00, 0x64)]},  # Wall Lamp
    76: {"perform_mode": 0x15, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0B, 0x5F, 0x64), (0x00, 0x00, 0x64)]},  # Market
    77: {"perform_mode": 0x01, "other_mode": 0x00, "direction": 0x01, "palette": [(0x0B, 0x5F, 0x64), (0x00, 0x00, 0x00), (0x0B, 0x5F, 0x64), (0x00, 0x00, 0x00)]},  # Graffiti Wall
}

# Fallback template for an out-of-range effect id (should not happen in practice;
# the effect list and id lookups are both driven from the same id range).
DEFAULT_SEGMENT_SCENE: dict = {
    "perform_mode": 0x01, "other_mode": 0x00, "direction": 0x01,
    "palette": [(0x00, 0x64, 0x64), (0x3C, 0x64, 0x64), (0x78, 0x64, 0x64)],
}

# Speed of a scene whose entry above has no "speed" key: the app's
# SymphonyPresetModel default, and byte 8 of most #139 captures (0x50).
IOTBT_SEGMENT_DEFAULT_SCENE_SPEED: Final = 80


def iotbt_segment_scene_speed(effect_id: int) -> int | None:
    """Return the speed a segment scene's own preset carries, or None.

    None for an ID that is not a scene of IOTBT_SEGMENT_EFFECT_SCENES (the
    E1 05 music IDs, unknown IDs). The app sends this speed in byte 8 of E1 01
    when a scene is tapped, not the speed slider's value (issue #139 captures).
    """
    scene = IOTBT_SEGMENT_EFFECT_SCENES.get(effect_id)
    if scene is None:
        return None
    return scene.get("speed", IOTBT_SEGMENT_DEFAULT_SCENE_SPEED)


def build_iotbt_segment_effect_command(
    effect_id: int, speed: int = 50, brightness: int = 100, segment_count: int = 100,
    color_order: str = "RGB",
) -> bytearray:
    """
    Build IOTBT segment effect (scene) command (0xE1 0x01 format).

    Source: GitHub issue #83 BLE capture (IOTBT6BA). Field names from the vendor
    app's builder (buildHEXSceneCustomCmd, magichome2_send_command/src/
    symphony_scene/builder.dart). Payload layout:
        E1 01 [isPreview=00] [brightness] [performMode] [otherMode] [direction]
        [density] [speed] [rotate=00]
        A1 00 00 00 [palette_len] {A1 hs_hi hs_lo v} * palette_len
    The `A1 00 00 00` before the count is the background colour slot (always black).

    effect_id selects a scene by its key in IOTBT_SEGMENT_EFFECT_SCENES (and the
    matching const.IOTBT_SEGMENT_EFFECTS name). This is NOT written to the wire
    directly: performMode, otherMode, direction, density and the palette all come
    from the template, because performMode is not unique across the list.

    speed: 1-100 (sent directly; the device is NOT inverted-speed).
    brightness: 1-100, scene brightness in byte 3. Every app capture has 0x64
        here; the issue #139 reporter confirmed by eye that 20 visibly dims a
        running scene and 100 restores it.
    segment_count: unused (kept for signature compatibility).
    color_order: the strip's data order, see reorder_hue_for_strip. The palette
        is hue and saturation, so every colour entry's hue is mapped to the one
        that shows the template's colour on that strip; "RGB" changes nothing.
    """
    speed = max(1, min(100, speed))
    brightness = max(1, min(100, brightness))

    scene = IOTBT_SEGMENT_EFFECT_SCENES.get(effect_id, DEFAULT_SEGMENT_SCENE)
    palette = scene["palette"]

    payload = bytearray([
        0xE1, 0x01,
        0x00,
        brightness & 0xFF,       # scene brightness 1-100 (issue #139)
        scene["perform_mode"] & 0xFF,      # performMode (from template, not effect_id)
        scene["other_mode"] & 0xFF,        # otherMode (per-type variant)
        scene["direction"] & 0xFF,         # direction (1 right, 2 left, 3 open, 4 close, ...)
        scene.get("density", 0x64) & 0xFF, # density, 100 unless the preset says otherwise
        speed & 0xFF,            # speed
        0x00,                    # rotate (always 0)
        0xA1, 0x00, 0x00, 0x00,  # background colour (black)
        len(palette) & 0xFF,     # palette length
    ])
    for b1, b2, b3 in palette:
        if color_order != "RGB":
            b1, b2 = reorder_hs_for_strip(b1, b2, color_order)
        payload.extend([0xA1, b1 & 0xFF, b2 & 0xFF, b3 & 0xFF])

    # cmd_family 0x0B (no response) matches the app captures (issues #83, #97).
    # The app reserves 0x0A for queries (e.g. the 0xEA 0x81 state read); on at
    # least the IOTBT4B0 (issue #97) an 0x0A-wrapped 0xE1 0x01 has no effect.
    return wrap_command(payload, cmd_family=0x0B)


def build_iotbt_segment_led_settings_command(
    leds_per_segment: int, segment_count: int
) -> bytearray:
    """
    Build IOTBT segment LED/length configuration command (0xE1 0x08 format).

    Source: GitHub issue #83 BLE capture (IOTBT6BA), the app's "Number of LEDs
    per segment" setting. Payload layout (14 bytes):
        E1 08 FF 00 [leds_per_segment] 00 64 3C 64 78 64 00 00 [segment_count]

    Only the LEDs-per-segment bytes and the trailing segment-count byte vary; the
    middle block (00 64 3C 64 78 64 00 00) was constant across every captured
    value and is sent verbatim.

    App layout (buildEffectLengthHEXCommand, symphony2.0_E1.dart, blutter asm):
        E1 08 <FF> <len_hi> <len_lo> <4 x packed (hue << 7 | sat) colour> <last>
    The length is 16-bit big-endian: the byte before the count is its high
    byte, not a constant 00. The middle block is the four preview colours
    (red, green, blue, none).

    leds_per_segment: number of physical LEDs in one segment (1-65535).
    segment_count: number of segments (1-255). Total LEDs = the two multiplied.
    """
    leds_per_segment = max(1, min(0xFFFF, leds_per_segment))
    segment_count = max(1, min(255, segment_count))

    raw_cmd = bytearray([
        0xE1, 0x08, 0xFF,
        (leds_per_segment >> 8) & 0xFF,
        leds_per_segment & 0xFF,
        0x00, 0x64, 0x3C, 0x64, 0x78, 0x64, 0x00, 0x00,
        segment_count & 0xFF,
    ])
    # cmd_family 0x0B (no response) matches the app's capture for this write.
    return wrap_command(raw_cmd, cmd_family=0x0B)


def build_iotbt_segment_led_commit_command(
    leds_per_segment: int, segment_count: int
) -> bytearray:
    """
    Build the IOTBT segment LED-length COMMIT command (0xE0 0x14 format).

    Source: GitHub issue #83 (samoswall) HCI capture. The app sends 0xE1 0x08 on
    every keystroke as a *live preview*, then a single 0xE0 0x14 command when the
    user taps *Save*, carrying the final values:
        E0 14 01 00 00 [leds_per_segment] [segment_count] 00
    Sending only the 0xE1 0x08 preview did not persist the value (the value didn't
    change and the device froze); this commit is the missing half. Confirmed
    byte-for-byte against the capture (E0 14 01 00 00 3C 01 00 for 60 LEDs / 1
    segment) and confirmed working on the device by the reporter.

    App layout (buildLEDSettingsCommand, common2.0_E0.dart, blutter asm):
        E0 14 01 00 <points_hi> <points_lo> <segments> 00
    The LED count is 16-bit big-endian; the byte before it in the capture is
    the high byte.
    """
    leds_per_segment = max(1, min(0xFFFF, leds_per_segment))
    segment_count = max(1, min(255, segment_count))

    raw_cmd = bytearray([
        0xE0, 0x14, 0x01, 0x00,
        (leds_per_segment >> 8) & 0xFF,
        leds_per_segment & 0xFF,
        segment_count & 0xFF,
        0x00,
    ])
    return wrap_command(raw_cmd, cmd_family=0x0B)


# =============================================================================
# Ceiling lamp two-channel power (product 61, issue #184)
# =============================================================================

# Per-channel bytes of the 0xE0 0x1A command. The on and off values are the
# same pair every Zengge power command uses.
CEILING_CHANNEL_ON = 0x23
CEILING_CHANNEL_OFF = 0x24
CEILING_CHANNEL_UNCHANGED = 0x00

CEILING_CHANNEL_BYTES = {
    "on": CEILING_CHANNEL_ON,
    "off": CEILING_CHANNEL_OFF,
    "unchanged": CEILING_CHANNEL_UNCHANGED,
}


def build_ceiling_lamp_power_command(
    main: str = "unchanged", secondary: str = "unchanged"
) -> bytearray:
    """Switch a ceiling lamp's two channels independently (0xE0 0x1A).

        E0 1A <isPreview 00> 02 <main> <secondary>

    Each channel byte is 0x23 on, 0x24 off, or 0x00 to leave the channel as
    it is. "main" is the white centre panel, "secondary" the RGB ring, the
    two tabs the vendor app shows for these lamps.

    Source: createCeilingLampPowerCommand, Dazzle Bright
    app_common_command_lib/power/builder.dart:6. The builder writes a
    six-element list whose first two entries are the constants 448/2 = 0xE0
    and 52/2 = 0x1A, a bool at index 2, the constant 4/2 = 0x02 at index 3,
    and its two int arguments at 4 and 5. The call site
    (magichome2_control_page/src/common/build_hex_command.dart:19036-19055)
    computes each int argument from the scene's CeilingSceneType: a bool
    chooses 0x23 or 0x24 for the channel that type names, and the other
    channel gets 0. Not confirmed on hardware.

    main and secondary are keys of CEILING_CHANNEL_BYTES.
    """
    raw_cmd = bytearray([
        0xE0, 0x1A, 0x00, 0x02,
        CEILING_CHANNEL_BYTES[main],
        CEILING_CHANNEL_BYTES[secondary],
    ])
    # 0x0B (no response), as the other E1/E0 writes this product takes.
    return wrap_command(raw_cmd, cmd_family=0x0B)


# Fixed bytes of the 0xE1 0x0D paint command, as the vendor app sends them.
IOTBT_SEGMENT_PAINT_COMMAND = bytes([0xE1, 0x0D])
# Motion settings the app sends while the picture stands still
IOTBT_SEGMENT_PAINT_STILL = 0x00
IOTBT_SEGMENT_PAINT_DIRECTION = 0x01
IOTBT_SEGMENT_PAINT_DENSITY = 0x50
IOTBT_SEGMENT_PAINT_SPEED = 0x64
IOTBT_SEGMENT_PAINT_TAIL = 0x64
# The wrapper's length + 1 byte is one byte wide, so the payload is at most 254
# bytes: 11 fixed bytes and a mask of up to 243 bytes.
IOTBT_SEGMENT_PAINT_MAX_LEDS = (254 - 11) * 8


def build_iotbt_segment_paint_command(
    leds: Iterable[int],
    led_count: int,
    hue: int,
    saturation: int,
    value: int,
    *,
    motion: int = IOTBT_SEGMENT_PAINT_STILL,
    direction: int = IOTBT_SEGMENT_PAINT_DIRECTION,
    density: int = IOTBT_SEGMENT_PAINT_DENSITY,
    speed: int = IOTBT_SEGMENT_PAINT_SPEED,
    color_order: str = "RGB",
) -> bytearray:
    """
    Build the segment-family paint command (0xE1 0x0D): one colour on chosen LEDs.

    Source: HCI capture of the vendor app (Magic Home Pro 1.6.5) on its paint
    page ("Smear", database function smear_hc3), lamp IOTBTB6D, product 170,
    200 LEDs. Payload:
        E1 0D <motion> <direction> <density> <speed> 00 <hs_hi> <hs_lo> <V> 64 <mask>
    - motion: how the lamp animates the whole picture. 0 still. The app's
      motion list as numbers: see paint.MOTIONS. The app sends the current
      motion in every paint command, so a command with motion 0 stops it.
    - direction: 1 or 2. 2 reverses accumulation (motion 8), tested on the
      lamp. The flowing motions have a number for each direction instead.
    - density, speed: 0-100, the app's sliders (defaults 80 and 100).
    - hs_hi hs_lo: (hue << 7) | sat, the colour encoding of 0xE1 0x01 and
      0xE1 0x03. The capture only has saturated even hues (00, 1E, 3C), so
      the packing is inferred from the rest of the family.
    - V: value 0-100. V = 0 turns the masked LEDs off (tested on the lamp).
    - mask: one bit per LED, LED 1 = bit 7 of the first byte, ceil(led_count / 8)
      bytes. The app sends 25 bytes for 200 LEDs.
    - Byte 6 and the 64 after V were the same in every frame; their meaning
      is not known.

    One command paints one colour. LEDs outside the mask keep their colour, so
    a picture takes one command per colour. The app's command for a colour
    carries every LED of that colour on its canvas, not only the ones just
    touched. cmdId 0x0A, as in the capture.

    color_order: the strip's data order, see reorder_hue_for_strip. The colour
    is hue and saturation, so the hue is mapped to the one that shows the
    requested colour on that strip (not for saturation 0); "RGB" changes nothing.
    """
    if not 1 <= led_count <= IOTBT_SEGMENT_PAINT_MAX_LEDS:
        raise ValueError(f"led_count {led_count} outside 1-{IOTBT_SEGMENT_PAINT_MAX_LEDS}")
    mask = bytearray((led_count + 7) // 8)
    for led in leds:
        if 1 <= led <= led_count:
            mask[(led - 1) // 8] |= 0x80 >> ((led - 1) % 8)
    saturation = max(0, min(100, saturation))
    hue %= 360
    if saturation and color_order != "RGB":
        hue = reorder_hue_for_strip(hue, color_order)
    hs_hi, hs_lo = pack_hue_saturation(hue, saturation)
    payload = bytearray(IOTBT_SEGMENT_PAINT_COMMAND)
    payload += bytes([
        motion & 0xFF,
        direction & 0xFF,
        max(0, min(100, density)),
        max(0, min(100, speed)),
        0x00,
    ])
    payload += bytes([hs_hi, hs_lo, max(0, min(100, value)), IOTBT_SEGMENT_PAINT_TAIL])
    payload += mask
    return wrap_command(payload, cmd_family=0x0A)


# Whole-picture paint frames (0x59): one RGB triple per LED, LED 1 first.
# Both are returned without the transport header; send them with
# device._send_command_segmented (cmdId 0x0B), which splits a frame that is
# longer than one write.
PAINT_59_COMMAND: Final = 0x59
# FillLight (0x1D): the LED count is one byte in its 62/63 LED settings.
FILLLIGHT_PAINT_MAX_LEDS: Final = 255
# 0xA3 family: the frame length field is two bytes (3N + 9 <= 0xFFFF).
SYMPHONY_PAINT_MAX_LEDS: Final = (0xFFFF - 9) // 3


def _rgb_bytes(colours_rgb: Iterable[Iterable[int]]) -> bytearray:
    out = bytearray()
    for colour in colours_rgb:
        red, green, blue = (max(0, min(255, int(c))) for c in colour)
        out += bytes([red, green, blue])
    return out


def build_filllight_paint_command(
    colours_rgb: Iterable[Iterable[int]],
    mode: int = 1,
    speed: int = 50,
    brightness: int = 100,
    clockwise: int = 1,
) -> bytes:
    """
    Build the FillLight (product 0x1D) whole-picture paint frame (0x59).

    Source: ZENGGE Flutter app, SmearFillLightCommand.getCommandData
    (blutter-out/asm/flutter_control_pages/command/comman_for_fill_light.dart:2663-3312),
    sent by the "Smear" tab (pages/fill_light/smear/effect.dart) on every change.
    Raw payload, returned without the transport header:
        59 {R G B} x N <mode> <speed> <brightness> <clockwise> <cks>
    - R G B: plain 8-bit colour per LED (Color.red/green/blue, :2700-2950),
      LED 1 first. No mask, no index.
    - mode: field_f of the command, the mode list's value (state.dart initState
      :215-412, ValueModel field_13): 1 Static, 2 Stream, 3 Strobe, 4 Jump. The
      app lists Stream twice, once clockwise and once anticlockwise; choosing a
      mode also sets the clockwise flag (lighting_effects.dart:1747-1831,
      smear/view.dart closure 0x19658d0 -> onChangeClockwise).
    - speed: BaseTools.countValueFromRangeMin(0, 100, 1, 100, uiSpeed) (:3018,
      base_tools.dart:224-340) = 1 + 99 * ui / 100, clamped to 1-100. Not
      inverted. Taken here as the wire value 1-100.
    - brightness: graffitiBrightness (cmd field_1f), app default 50.
    - clockwise: bool -> 1 / 0 (tst #0x10; cset ne, :3149). 1 is clockwise.
    - cks: sum of all previous bytes & 0xFF (:3186-3240).

    Verified on the maintainer's FillLight (9 Dec 2026): 59 + 60 x RGB +
    01 32 64 01 + cks, cmdId 0x0B, painted LED 1-N in order. A shorter frame
    (40 RGB of 48 LEDs) painted only those 40 and left the rest unchanged.
    """
    payload = bytearray([PAINT_59_COMMAND])
    payload += _rgb_bytes(colours_rgb)
    payload += bytes([
        mode & 0xFF,
        max(1, min(100, int(speed))),
        max(0, min(100, int(brightness))),
        1 if clockwise else 0,
    ])
    payload.append(calculate_checksum(payload))
    return bytes(payload)


def build_symphony_static_colourful_command(
    colours_rgb: Iterable[Iterable[int]],
    mode: int = 1,
    speed: int = 100,
    direction: int = 1,
) -> bytes:
    """
    Build the 0xA3-family "static colourful" whole-picture frame (0x59).

    Source: ZENGGE / LEDnetWF Java app, COMM/Protocol/e.java:15-55, reached from
    the "static colourful" tab (n7) of Ctrl_Mini_RGB_Symphony_new_0xA3 and its
    subclasses 0xA4, 0xA7, 0xA9 (Device/Type/*.java). Raw payload, returned
    without the transport header:
        59 <L_hi L_lo> {R G B} x N <N_hi N_lo> <mode> <speed> <direction> <cks>
    - L = 3N + 9, the whole frame including 0x59 and the checksum (:32-38).
    - R G B: plain 8-bit colour per LED, LED 1 first (:40-46).
    - mode: StaticColorfulMode.commandType, 1 Static, 2 Running, 3 Strobe,
      4 Jump, 5 Breathe, 6 Twinkly (Model/colorful/StaticColorfulMode.java).
      The app's mode picker never offers Breathe and offers Twinkly only on
      0xA9 (ActivityStaticColorfulSetting.k1).
    - speed: 1-100, app default 100.
    - direction: 0 or 1, app default 1; the app has no control for it, only
      presets (StaticColorful.java:76-136). 0 taken as reverse.
    - cks: low byte of the sum of the 3N + 8 bytes before it (b.b, :54).
    The app sends it with cmdId 0x0B. N is the device's LED count (0x81 bytes
    11-12, which the app sets to points x segments), 150 on 0xA7 (:21).

    Verified on the maintainer's 0xA3 (9 Dec 2026): N = 90, a 279-byte frame
    sent through device._send_command_segmented painted correctly.
    """
    rgb = _rgb_bytes(colours_rgb)
    count = len(rgb) // 3
    length = 3 * count + 9
    payload = bytearray([PAINT_59_COMMAND, (length >> 8) & 0xFF, length & 0xFF])
    payload += rgb
    payload += bytes([
        (count >> 8) & 0xFF,
        count & 0xFF,
        mode & 0xFF,
        max(1, min(100, int(speed))),
        direction & 0xFF,
    ])
    payload.append(calculate_checksum(payload))
    return bytes(payload)


def build_ring_led_settings_command(
    led_count: int, chip_type: int, color_order: int
) -> bytearray:
    """
    Build LED settings command for ADDRESSABLE_0x53 ring / FillLight devices.

    Source: v1 integration (lednetwf.py set_led_settings, RING_LIGHT_MODEL branch),
    which is what worked on these devices before the v2 rewrite. Payload (6 bytes):
        62 00 [led_count] [chip_type] [color_order] [checksum]

    Note vs. the strip/Symphony LED-settings commands: this is a short, single-byte
    led_count payload and supports only one segment. chip_type uses the ring-specific
    numbering (const.RingLedType), NOT the strip LedType enum.

    The checksum sums the whole payload including color_order (the v1 code summed
    only up to chip_type; for the common RGB order the two are identical).

    led_count: total LEDs (single byte, 1-255).
    chip_type: RingLedType value.
    color_order: ColorOrder value.
    """
    led_count = max(1, min(255, led_count))

    raw_cmd = bytearray([
        0x62, 0x00,
        led_count & 0xFF,
        chip_type & 0xFF,
        color_order & 0xFF,
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    # cmd_family 0x0A (expects response) matches the v1 ring packet.
    return wrap_command(raw_cmd, cmd_family=0x0A)


# =============================================================================
# COLOR COMMANDS
# =============================================================================

def pack_hue_saturation(h: int, s: int) -> Tuple[int, int]:
    """
    Pack hue (0-360) and saturation (0-100) into two bytes as used by
    both the standard 0x3B command and the IOTBT v3 (0xE0 0x01) command.

    packed = (hue << 7) | saturation, split into hi/lo bytes.
    Since saturation is always < 128, the hi byte is always exactly
    hue // 2 (floor), and the lo byte carries saturation plus, for odd
    hue values, a +128 offset. Shared here so the two callers can't
    drift apart - see PR discussion for how build_iotbt_v3_color_command
    was originally (and incorrectly) reimplemented as a standalone
    "hue/2" encoding before this was recognised as the same packing.
    """
    packed = (h << 7) | s
    hs_hi = (packed >> 8) & 0xFF
    hs_lo = packed & 0xFF
    return hs_hi, hs_lo


def build_color_command_0x3B(r: int, g: int, b: int, brightness: int = 100) -> bytearray:
    """
    Build color command using 0x3B format (BLE v5+, Symphony).

    Layout: 3B A1 <hs_hi> <hs_lo> <V 0-100> 00 00 <fade 24-bit> <delay 16-bit> <cks>.
    Brightness is 0-100 (percentage).

    Bytes 7-9 used to carry R, G, B as a "fallback". The vendor app has no such
    form: buildColorV2HEXCommand (Dazzle Bright decompile, magichome2_send_command
    color/builder.dart:1053) always writes a 24-bit fade time in 10 ms units
    there. Firmware that honours the field turned RGB into fades of minutes or
    hours (product 0x27, see build_color_command_v2). Firmware that ignores it
    (0xA3, checked 2 Dec 2026) behaves the same with zeros. So zeros now: an
    instant change, byte for byte what build_color_command_v2 sends with delay 0.
    """
    h, s, v = rgb_to_hsv(r, g, b)
    # Use provided brightness, capped to 100
    brightness = min(brightness, 100)

    hs_hi, hs_lo = pack_hue_saturation(h, s)

    raw_cmd = bytearray([
        0x3B,                  # Command opcode
        0xA1,                  # Mode: solid color
        hs_hi, hs_lo,          # Packed hue + saturation
        brightness & 0xFF,     # Brightness (0-100)
        0x00, 0x00,            # Params
        0x00, 0x00, 0x00,      # Fade time, 24-bit, 10 ms units (0 = instant)
        0x00, 0x00,            # Delay, 16-bit (0 = none)
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_color_command_v2(r: int, g: int, b: int, brightness: int = 100, delay: int = 0) -> bytearray:
    """
    Build the unified-protocol colour command (colour_data_v2) for SIMPLE devices on BLE v5+.

    Same opcode, mode and packed hue+sat as build_color_command_0x3B, but bytes 7-9 are a
    24-bit big-endian transition time in 10 ms units (bright_value_v2's {delay}), not
    redundant RGB, and bytes 10-11 are the gradient. Verified on product 0x27
    (Ctrl_Mini_RGBW, BLE v5, fw 14.01): the device fades to the new colour over that
    time, which is why RGB in bytes 7-9 made blue lag a couple of seconds, green take
    minutes and any red colour hours. Brightness is 0-100; the device stores the colour pre-scaled by it.
    """
    h, s, _ = rgb_to_hsv(r, g, b)
    hs_hi, hs_lo = pack_hue_saturation(h, s)
    raw_cmd = bytearray([
        0x3B,                       # Command opcode
        0xA1,                       # Mode: solid color
        hs_hi, hs_lo,               # Packed hue + saturation
        min(brightness, 100) & 0xFF,  # Brightness (0-100)
        0x00, 0x00,                 # Params
        *_v2_delay_bytes(delay),    # Transition (10 ms units)
        0x00, 0x00,                 # Gradient
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_color_command_0x31(r: int, g: int, b: int, ww: int = 0, cw: int = 0) -> bytearray:
    """
    Build color command using 0x31 format (9-byte format with WW+CW).

    Source: protocol_docs/07_control_commands.md

    Format (9 bytes): [0x31, R, G, B, WW, CW, mode, persist, checksum]

    Mode byte values:
    - 0xF0 = RGB only mode (whites ignored) - tc.b.t()
    - 0x0F = White only mode (RGB ignored) - tc.b.f()
    - 0x5A = RGBCW mode (all channels) - tc.b.s()

    This function selects the appropriate mode based on channel values.
    """
    # Determine mode based on which channels are active
    has_rgb = (r > 0 or g > 0 or b > 0)
    has_white = (ww > 0 or cw > 0)

    if has_rgb and has_white:
        mode = 0x5A  # RGBCW mode - all channels active
    elif has_white:
        mode = 0x0F  # White only mode
    else:
        mode = 0xF0  # RGB only mode (default)

    raw_cmd = bytearray([
        0x31,
        r & 0xFF, g & 0xFF, b & 0xFF,
        ww & 0xFF, cw & 0xFF,
        mode,
        0x0F,      # Don't persist
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_white_command(ww: int, cw: int) -> bytearray:
    """
    Build white temperature command using 0x31 format (9-byte format).

    Source: protocol_docs/07_control_commands.md - "9-Byte White/CCT Format - tc.b.f()"

    Format: [0x31, 0x00, 0x00, 0x00, WW, CW, 0x0F, persist, checksum]

    Mode byte 0x0F = White only mode (RGB ignored).
    """
    raw_cmd = bytearray([
        0x31,
        0x00, 0x00, 0x00,      # RGB = 0
        ww & 0xFF, cw & 0xFF,  # WW/CW values
        0x0F,                   # Mode: 0x0F = White only mode
        0x0F,                   # Don't persist
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_cct_command_0x3B(temp_percent: int, brightness_percent: int,
                          duration: int = 0, delay: int = 0) -> bytearray:
    """
    Build CCT temperature command using 0x3B format with mode 0xB1.

    Source: vendor app buildCCTHEXCommand (magichome2_send_command/src/cct/
    builder.dart) and the `temp_value_v2` template
    3bb1000000{cct}{bright}00001e0000.

    This format is used by Ring Lights (model_0x53) and Symphony devices.
    Alternative to the 0x35 CCT command used by some ceiling lights.

    Format (13 bytes):
    [0x3B, 0xB1, 0x00, 0x00, 0x00, temp%, bright%, fade x3, time_hi, time_lo, checksum]

    Args:
        temp_percent: 0-100 (0 = warm / 2700 K, 100 = cool / 6500 K). This is
            what set_color_temp sends and what the v1 integration sent. The
            state reply agrees: the app computes cct% as CW / (WW + CW).
        brightness_percent: 0-100
        duration: Bytes 10-11 (default 0 = instant, matches working old code)
        delay: Fade time in 10 ms units, bytes 7-9 (the app's default is 0x1E)

    Returns:
        13-byte command packet wrapped in transport layer
    """
    temp_percent = max(0, min(100, temp_percent))
    brightness_percent = max(0, min(100, brightness_percent))

    raw_cmd = bytearray([
        0x3B,                      # Command opcode
        0xB1,                      # Mode: CCT temperature
        0x00, 0x00,                # Hue/Sat (unused)
        0x00,                      # Brightness param (unused for CCT)
        temp_percent & 0xFF,       # Temperature %
        brightness_percent & 0xFF, # Brightness %
        *_v2_delay_bytes(delay),   # RGB (unused) / unified-protocol transition
        (duration >> 8) & 0xFF,    # Time high byte
        duration & 0xFF,           # Time low byte
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_cct_command_0x35(temp_percent: int, brightness_percent: int) -> bytearray:
    """
    Build CCT temperature command using 0x35 format.

    Format (9 bytes): [0x35, 0xB1, temp%, brightness%, 0x00, 0x00, 0x00, 0x01, checksum]

    Source: the `temp_value_v2` template in the database rows of products
    9 (Ctrl_Ceiling_CCT), 28 (TableLamp_CCT) and 55:
    35b1{cct}{bright}00000001 with checksum (ble_devices.json hexCmdForms).

    NOT SENT by the integration. The app's CCT control pages send 0x3B B1
    (buildCCTHEXCommand) to these products; no Dart builder emits 0x35, and
    the template is only read by the timer, device-test and SIG-mesh code.
    Kept to document the layout.

    Args:
        temp_percent: 0-100 (0 = warm / 2700 K, 100 = cool / 6500 K, the same
            direction as build_cct_command_0x3B)
        brightness_percent: 0-100
    """
    temp_percent = max(0, min(100, temp_percent))
    brightness_percent = max(0, min(100, brightness_percent))

    raw_cmd = bytearray([
        0x35,                          # Command opcode
        0xB1,                          # Sub-command
        temp_percent & 0xFF,           # Temperature percentage
        brightness_percent & 0xFF,     # Brightness percentage
        0x00, 0x00, 0x00, 0x01,        # Constants in the app's template
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


# =============================================================================
# STATIC EFFECT COMMANDS (with background color support)
# =============================================================================

def build_static_effect_command_0x41(
    effect_id: int,
    fg_rgb: tuple[int, int, int],
    bg_rgb: tuple[int, int, int],
    speed: int = 50,
) -> bytearray:
    """
    Build static effect command with foreground and background colors.

    Used for 0x56 and 0x80 devices that support background color.
    This command format includes both foreground and background RGB colors.

    Source: model_0x56.py set_color() and set_effect() methods

    Format (13 bytes + checksum):
    [0x41, effect_id, FG_R, FG_G, FG_B, BG_R, BG_G, BG_B, speed, 0x00, 0x00, 0xF0, checksum]

    Static Effect IDs:
    - 0 = No change to current effect (useful for just changing colors)
    - 1 = Solid Color (foreground only, no background)
    - 2-10 = Static Effects with foreground + background

    Args:
        effect_id: Static effect ID (0-10)
        fg_rgb: Foreground RGB color tuple (0-255)
        bg_rgb: Background RGB color tuple (0-255)
        speed: Effect speed (0-100)

    Returns:
        Complete command packet wrapped in transport layer
    """
    fg_r, fg_g, fg_b = fg_rgb
    bg_r, bg_g, bg_b = bg_rgb
    speed = max(0, min(100, speed))

    raw_cmd = bytearray([
        0x41,                      # Command opcode
        effect_id & 0xFF,          # Static effect ID (0-10)
        fg_r & 0xFF,               # Foreground R
        fg_g & 0xFF,               # Foreground G
        fg_b & 0xFF,               # Foreground B
        bg_r & 0xFF,               # Background R
        bg_g & 0xFF,               # Background G
        bg_b & 0xFF,               # Background B
        speed & 0xFF,              # Effect speed
        0x00, 0x00,                # Reserved/unknown
        0xF0,                      # Mode flag
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_bg_color_command_0x41(
    fg_rgb: tuple[int, int, int],
    bg_rgb: tuple[int, int, int],
    speed: int = 50,
) -> bytearray:
    """
    Build background color command (0x41 with effect_id=0).

    This sets the background color without changing the current static effect.
    Effect ID 0 means "keep current effect, just update colors".

    Args:
        fg_rgb: Foreground RGB color tuple (0-255)
        bg_rgb: Background RGB color tuple (0-255)
        speed: Effect speed (0-100)

    Returns:
        Complete command packet wrapped in transport layer
    """
    return build_static_effect_command_0x41(0, fg_rgb, bg_rgb, speed)


# =============================================================================
# EFFECT COMMANDS
# =============================================================================

def build_effect_command_0x53(effect_id: int, speed: int = 50, brightness: int = 100) -> bytearray:
    """
    Build addressable effect command for 0x53 devices (Ring Lights, FillLight).

    IMPORTANT: This format uses NO CHECKSUM - only 4 bytes!
    Source: model_0x53.py set_effect() method
    Source: protocol_docs/07_control_commands.md - Variant 2

    Format: [0x38, effect_id, speed, brightness] - NO checksum!
    - effect_id: 1-113 (or 0xFF for cycle all)
    - speed: 1-100 (direct, no conversion). The vendor app's FillLight preset
      command maps its slider onto 1-100 (ZENGGE
      flutter_control_pages/command/comman_for_fill_light.dart,
      countValueFromRangeMin(.., 1, 100) at 0x1b3735c), so 0 is never sent
    - brightness: 0-100 (percentage)

    Product IDs using this format: 29 (FillLight) and 83 (ADDRESSABLE_0x53 in
    PRODUCT_CAPABILITIES). Product 0 does not use it.
    """
    # Speed 1-100 and brightness 0-100, sent directly (no conversion)
    speed = max(1, min(100, speed))
    brightness = max(0, min(100, brightness))

    raw_cmd = bytearray([
        0x38,
        effect_id & 0xFF,
        speed & 0xFF,
        brightness & 0xFF,  # Brightness 0-100, NOT a checksum!
    ])
    # NO checksum for 0x53 devices!
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_effect_command_0x61(effect_id: int, speed: int = 16, persist: bool = False) -> bytearray:
    """
    Build legacy effect command (0x61).

    Used for non-Symphony RGB devices (e.g., product_id 0x33).
    Effect IDs: 37-56 (20 effects)

    Format: [0x61, effect_id, speed, persist, checksum]

    Args:
        effect_id: Effect ID (37-56)
        speed: Protocol speed value 1-31 (INVERTED: 1=fastest, 31=slowest)
               Convert from UI percentage: speed = 1 + int(30 * (1.0 - ui_pct/100))
        persist: If True, save to flash (0xF0), else temporary (0x0F)

    Note: There is NO brightness byte in this command format.
          Brightness must be controlled separately via color commands.
    """
    raw_cmd = bytearray([
        0x61,
        effect_id & 0xFF,
        speed & 0xFF,
        0xF0 if persist else 0x0F,
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_effect_command_0x61_symphony(model: int, speed: int = 50) -> bytearray:
    """
    Build the old Symphony (product 0xA1) built-in effect command.

    Format (6 bytes): [0x61, model_hi, model_lo, speed, 0x0F, checksum]

    Source: product 161's `symp_scene` template in ble_devices.json,
    61{model}{model}{speed}0f with checksum; fields model 100-400 (16-bit,
    big-endian) and speed 1-100. Product 161 has no symp_scene_v2 (the 0x42
    command of 0xA2 and later). The old Zengge app shows the same effects as
    numbers 100-399 ("Build" effects 1-300, protocol_docs/07_effect_names.md).

    Args:
        model: Effect number 100-400
        speed: 1-100, not inverted
    """
    model = max(100, min(400, model))
    speed = max(1, min(100, speed))
    raw_cmd = bytearray([0x61, (model >> 8) & 0xFF, model & 0xFF, speed & 0xFF, 0x0F])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_candle_command(
    r: int, g: int, b: int, speed: int = 50, brightness: int = 100, extent: int = 3
) -> bytearray:
    """
    Build candle flicker effect command (0x39).

    Used for products with has_candle_mode (0x08, 0x3C, 0x54).

    Format (9 bytes): [0x39, 0xD1, R, G, B, speed, brightness, extent, checksum]

    Sources:
    - Vendor app capture in issue #24. The device is product 0x08 (its
      info reply gives lver 62_0008_25_05; the v1 integration called it
      "model 0x54" after manufacturer data byte 0):
        39 d1 ff 00 00 01 64 01 6f   candle "low", full speed, 100%
        39 d1 ff 00 00 01 64 03 71   candle "high"
        39 d1 ff 00 00 18 2e 03 52   candle "high", slower, 46%
    - App JSON `candle_data`: 39{exeType}{exeValue x3}{speed}{bright}{extent},
      speed 1-31, bright 1-100, extent 1-3.
    - App asm (magichome2_send_command/src/candle/builder.dart): exeType is
      0xD1 for a colour and 0xB1 for white.
    - The v1 integration (models/model_0x54.py) sent the same `39 d1 .. 03`
      to that device.

    Args:
        r, g, b: Candle color (0-255)
        speed: Flicker speed 0-100 (converted to inverted 1-31 range)
        brightness: Brightness 0-100
        extent: Flicker amplitude, 1 low, 2 medium, 3 high (the app's range).
            3 is what the v1 integration sent.

    Note: Speed is inverted like SIMPLE effects: 1=fastest, 31=slowest
    """
    # Convert UI speed (0-100, 100=fast) to protocol speed (1-31, 1=fast)
    speed_byte = convert_speed_to_inverted_31(speed)

    brightness = max(1, min(100, brightness))
    extent = max(1, min(3, extent))

    raw_cmd = bytearray([
        0x39,
        0xD1,  # exeType: colour (0xB1 would be white)
        r & 0xFF,
        g & 0xFF,
        b & 0xFF,
        speed_byte & 0xFF,
        brightness & 0xFF,
        extent & 0xFF,  # Flicker amplitude 1-3
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_effect_command_0x42(effect_id: int, speed: int = 50, brightness: int = 100) -> bytearray:
    """
    Build effect command (0x42) for Symphony and strip devices.

    Used for:
    - Symphony Function Mode effects (0xA1-0xAD): IDs 1-100 (numbered only, no names)
    - 0x56/0x80 strip effects: IDs 1-99, or 255 for cycle modes

    Source: FunctionModeFragment.java - Protocol.m class

    Format (5 bytes): [0x42, effect_id, speed, brightness, checksum]

    Args:
        effect_id: Effect ID (1-100 for Symphony, 1-99 or 255 for strips)
        speed: Effect speed 1-100, not inverted. ble_devices.json declares
            symp_scene_v2 speed min=1 max=100, so 0 is sent as 1.
        brightness: Effect brightness (0-100)
    """
    speed = max(1, min(100, speed))
    brightness = max(1, min(100, brightness))

    raw_cmd = bytearray([
        0x42,
        effect_id & 0xFF,
        speed & 0xFF,
        brightness & 0xFF,
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_effect_command_0x38(
    effect_id: int, speed: int = 50, brightness: int = 100
) -> bytearray:
    """
    Build effect command (0x38) for addressable strip devices (0x54, 0x5B, etc.).

    Used for devices that support SIMPLE effects (IDs 37-56) but use the 0x38
    command format WITH brightness, unlike the 0x61 format.

    Source: User's working implementation for 0x54 devices

    Also the fallback for SYMPHONY products with neither has_ic_config nor
    has_bg_color (0xD1, and products not in PRODUCT_CAPABILITIES). This file
    used to hold a second function of the same name above this one (speed
    1-31 not inverted, IDs limited to 1-44). Python kept only this definition,
    so that one never ran in any 2.x release and was removed. The fallback
    bytes are unchanged; which speed direction 0xD1 wants is not known (no
    capture, and the product is not in the app's database).

    Format (5 bytes): [0x38, effect_id, speed, brightness, checksum]

    Args:
        effect_id: Effect ID (37-56 for SIMPLE effects)
        speed: Effect speed 0-100 (converted to inverted 1-31 range)
        brightness: Effect brightness (0-100)

    Note: Speed is inverted like 0x61: 1=fastest, 31=slowest
    """
    # Convert UI speed (0-100, 100=fast) to protocol speed (1-31, 1=fast)
    speed_byte = convert_speed_to_inverted_31(speed)

    brightness = max(1, min(100, brightness))

    raw_cmd = bytearray([
        0x38,
        effect_id & 0xFF,
        speed_byte & 0xFF,
        brightness & 0xFF,
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_effect_command(
    effect_type: EffectType,
    effect_id: int,
    speed: int = 50,
    brightness: int = 100,
    has_bg_color: bool = False,
    has_ic_config: bool = False,
    uses_0x38_effects: bool = False,
    fg_rgb: tuple[int, int, int] | None = None,
    bg_rgb: tuple[int, int, int] | None = None,
    iotbt_effect_count: int = IOTBT_DEFAULT_EFFECT_COUNT,
    iotbt_e0_product_id: int | None = None,
    iotbt_named_effect: bool = False,
    iotbt_mic_e010: bool = False,
    iotbt_color_order: str = "RGB",
) -> bytearray | None:
    """
    Build effect command based on device effect type.

    Args:
        effect_type: SIMPLE, SYMPHONY, ADDRESSABLE_0x53, or IOTBT
        effect_id: Effect ID (can be encoded for special effect types)
        speed: Effect speed (0-100)
        uses_0x38_effects: If True, use 0x38 command for SIMPLE effects (0x54, 0x5B devices)
        brightness: Effect brightness (0-100)
        has_bg_color: If True, device supports background colors
        has_ic_config: If True, device is a true Symphony controller (0xA1-0xAD)
        fg_rgb: Foreground RGB for static effects (optional)
        bg_rgb: Background RGB for static effects (optional)
        iotbt_effect_count: Highest 0xE0 0x02 effect ID for IOTBT devices
        iotbt_e0_product_id: Advertised product ID of an E0 01 family device,
            for products with their own E1 21 scene table

    Returns:
        Command packet or None if effect type is NONE

    Effect ID encoding for 0x56/0x80 devices (has_bg_color but not has_ic_config):
        - Static effects: (effect_id >> 8) where result is 2-10
        - Sound reactive: (effect_id >> 8) where result is 0x33-0x41
        - Regular effects: effect_id directly (1-99, 255)

    IOTBT devices (product_id=0x00):
        - Regular effects (1-iotbt_effect_count, default 12): 0xE0 0x02 command format
        - Music effects (encoded as effect_num << 8): 0xE1 0x05 command format
          Speed parameter is used as mic sensitivity for music mode
    """
    if effect_type == EffectType.IOTBT_E0:
        if effect_id in IOTBT_E0_MULTICOLOUR_PRESETS:
            # EC 07 multi-colour preset; no speed.
            return build_iotbt_e0_multicolour_command(
                IOTBT_E0_MULTICOLOUR_PRESETS[effect_id], brightness
            )
        if effect_id in IOTBT_E0_MUSIC_V2_MODES:
            # E1 24 music mode; speed carries the mic sensitivity here too.
            return build_iotbt_e0_music_v2_command(effect_id, brightness, speed)
        if effect_id >= 0x100:
            # EC 03 music mode (mode << 8); speed carries the mic sensitivity,
            # as it does for the E1 05 music effects of the other IOTBT families.
            return build_iotbt_e0_music_command(effect_id >> 8, brightness, speed)
        return build_iotbt_e0_effect_command(
            effect_id, brightness, speed, product_id=iotbt_e0_product_id
        )
    if effect_type == EffectType.IOTBT_SEGMENT:
        # Standard IOTBT devices use different commands for regular effects vs music effects
        if effect_id >= 0x100:
            # Music reactive effect (encoded as effect_num << 8)
            # Decode the effect ID and use music command
            music_effect_id = effect_id >> 8
            # Speed is used as sensitivity for music mode
            return build_iotbt_music_command(
                music_effect_id, brightness, speed, color_order=iotbt_color_order
            )
        else:
            # Regular effect (1-100) via 0xE0 0x02 command
            return build_iotbt_segment_effect_command(
                effect_id, speed, brightness, color_order=iotbt_color_order
            )
    elif effect_type == EffectType.IOTBT:
        # Standard IOTBT devices use different commands for regular effects vs music effects
        if effect_id >= 0x100 and iotbt_mic_e010:
            # Device-mic music (product 73): E0 10, speed carries the sensitivity
            return build_iotbt_mic_e010_command(effect_id >> 8, speed)
        if effect_id >= 0x100:
            # Music reactive effect (encoded as effect_num << 8)
            # Decode the effect ID and use music command
            music_effect_id = effect_id >> 8
            # Speed is used as sensitivity for music mode
            return build_iotbt_music_command(music_effect_id, brightness, speed)
        else:
            # Regular effect (1-12, or up to iotbt_effect_count) via 0xE0 0x02 command
            # A vendor-named ID (e.g. 0xA0 "Auto" on product 73) is sent as is.
            return build_iotbt_effect_command(
                effect_id, speed, brightness,
                max_effect_id=0xFF if iotbt_named_effect else iotbt_effect_count,
            )
    elif effect_type == EffectType.ADDRESSABLE_0x53:
        # 4 bytes, NO checksum - brightness is critical!
        return build_effect_command_0x53(effect_id, speed, brightness)
    elif effect_type == EffectType.SYMPHONY:
        # True Symphony devices (0xA1-0xAD) with has_ic_config=True
        if has_ic_config:
            if effect_id >= 0x100:
                # Settled Mode effect (encoded with << 8 to distinguish from Function Mode)
                # Decode and route to 0x41 command with FG+BG colors
                decoded_id = effect_id >> 8
                if fg_rgb is None:
                    fg_rgb = (255, 255, 255)  # Default white
                if bg_rgb is None:
                    bg_rgb = (0, 0, 0)  # Default black
                return build_static_effect_command_0x41(
                    decoded_id, fg_rgb, bg_rgb, speed
                )
            else:
                # Symphony Function Mode effects (1-100) use 0x42 command
                # Source: FunctionModeFragment.java - effects are numbered 1-100
                # Format: [0x42, effect_id, speed, brightness, checksum]
                return build_effect_command_0x42(effect_id, speed, brightness)
        # 0x56/0x80 devices (has_bg_color but not has_ic_config)
        elif has_bg_color and effect_id >= 0x100:
            # Encoded effect ID for 0x56/0x80 devices (static effects use ID << 8)
            decoded_id = effect_id >> 8
            if decoded_id <= 10:
                # Static effect (2-10) - use 0x41 command
                # These effects need FG and BG colors
                if fg_rgb is None:
                    fg_rgb = (255, 255, 255)  # Default white
                if bg_rgb is None:
                    bg_rgb = (0, 0, 0)  # Default black
                return build_static_effect_command_0x41(
                    decoded_id, fg_rgb, bg_rgb, speed
                )
            elif decoded_id >= 0x33:
                # Sound reactive effect - would need 0x73 command
                # For now, just log and return None (not yet implemented)
                _LOGGER.warning(
                    "Sound reactive effects not yet implemented (id=%d)",
                    effect_id
                )
                return None
        elif has_bg_color:
            # Regular strip effect (1-99 or 255) for 0x56/0x80 - use 0x42 command
            return build_effect_command_0x42(effect_id, speed, brightness)
        else:
            # Fallback for unknown Symphony devices - use 0x38 command
            # (inverted 1-31 speed, effect ID not clamped; see the docstring)
            return build_effect_command_0x38(effect_id, speed, brightness)
    elif effect_type == EffectType.SIMPLE:
        if uses_0x38_effects:
            # 0x38 command for devices like 0x54, 0x5B that support brightness in effects
            # Speed is still inverted 1-31 range, but brightness is included
            return build_effect_command_0x38(effect_id, speed, brightness)
        else:
            # 0x61 command - speed uses INVERTED 1-31 range, NO brightness
            # Formula from ad/e.java: protocol_speed = 1 + (30 * (1.0 - ui_speed/100))
            # 100% UI speed (fast) → 1 (fastest protocol value)
            # 0% UI speed (slow) → 31 (slowest protocol value)
            speed_byte = convert_speed_to_inverted_31(speed)
            return build_effect_command_0x61(effect_id, speed_byte)
    return None


# =============================================================================
# QUERY COMMANDS
# =============================================================================

def build_state_query() -> bytearray:
    """
    Build state query command.

    Returns device state including power, color, effect, etc.
    Response is 0x81 format.
    """
    raw_cmd = bytearray([0x81, 0x8A, 0x8B])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0a)


def build_led_settings_query() -> bytearray:
    """
    Build LED settings query command.

    Returns LED count, IC type, color order for addressable strips.
    Response is 0x63 format.
    """
    raw_cmd = bytearray([0x63, 0x12, 0x21, 0xF0])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0a)


def build_fill_light_led_settings_query() -> bytearray:
    """
    Build the LED settings query of the FillLight (product 0x1D).

    Source: ZENGGE comman_for_fill_light.dart:3471-3560 (and
    device_data_repository.dart:232-383): 63 12 21 plus checksum, 4 bytes
    (63 12 21 96), without the F0 of build_led_settings_query.
    """
    raw_cmd = bytearray([0x63, 0x12, 0x21])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0a)


def build_led_settings_query_a1() -> bytearray:
    """
    Build the LED settings query of the old Symphony controller (product 0xA1).

    Source: product 161's `get_symp_config` template in ble_devices.json:
    63122336, no added checksum (0x36 is not a sum of the first three bytes;
    the template says needChecksum false).
    """
    return wrap_command(bytearray([0x63, 0x12, 0x23, 0x36]), cmd_family=0x0a)


# =============================================================================
# LED SETTINGS COMMANDS
# =============================================================================

def build_led_settings_command(
    led_count: int,
    led_type: int,
    color_order: int,
    param_d: int = 0,
    param_e: int = 0,
    param_f: int = 0,
) -> bytearray:
    """
    Build LED configuration command (0x62 - Original format).

    Sets LED count, IC type, and color order for addressable strips.

    Format: [0x62, count_hi, count_lo, ic_type, color_order, d, e, f, freq_hi, freq_lo, param, persist, checksum]
    Source: tc/b.java method B() lines 519-536

    Note: Java uses g2.c.c() which returns [lo, hi], then reverses order:
      bArr[1] = bArrC[1]  (high byte)
      bArr[2] = bArrC[0]  (low byte)
    So the wire format is big-endian (high byte first).
    """
    raw_cmd = bytearray([
        0x62,
        (led_count >> 8) & 0xFF,   # LED count high byte
        led_count & 0xFF,          # LED count low byte
        led_type & 0xFF,
        color_order & 0xFF,
        param_d & 0xFF,
        param_e & 0xFF,
        param_f & 0xFF,
        0x00, 0x00,                # Frequency (0 = default, big-endian)
        0x00,                       # Reserved param
        0xF0,                       # Persist
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_led_settings_command_a3(
    led_count: int,
    segments: int,
    led_type: int,
    color_order: int,
    music_led_count: int = 30,
    music_segments: int = 10,
) -> bytearray:
    """
    Build LED configuration command (0x62 - A3+ format).

    For newer A3+ Symphony devices with segment support.

    Format: [0x62, count_hi, count_lo, seg_hi, seg_lo, ic_type, color_order, music_count, music_seg, persist, checksum]
    Source: tc/b.java method C() lines 539-555

    music_led_count / music_segments: the app writes points/segments here when
    they fit its music limits and otherwise the device's own music layout
    (see LEDNetWFDevice._symphony_music_layout). The 30/10 defaults are the
    app's fallback for a device that reports no layout.

    Note: Java uses g2.c.c() which returns [lo, hi], then reverses order:
      bArr[1] = bArrC[1]  (high byte)
      bArr[2] = bArrC[0]  (low byte)
    So the wire format is big-endian (high byte first).
    """
    raw_cmd = bytearray([
        0x62,
        (led_count >> 8) & 0xFF,   # LED count high byte
        led_count & 0xFF,          # LED count low byte
        (segments >> 8) & 0xFF,    # Segments high byte
        segments & 0xFF,           # Segments low byte
        led_type & 0xFF,
        color_order & 0xFF,
        music_led_count & 0xFF,
        music_segments & 0xFF,
        0xF0,                      # Persist
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_led_settings_query_a3() -> bytearray:
    """
    Build LED settings query command for A3+ devices.

    Response is 0x44 format with segment and music settings.
    Source: tc/b.java method d0() lines 1336-1343
    """
    raw_cmd = bytearray([0x44, 0x4A, 0x4B, 0xF0])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0a)


def build_color_order_command_simple(color_order: int) -> bytearray:
    """
    Build color order command for SIMPLE devices (0x33, etc.).

    This is a simplified 0x62 command that only sets color order.
    For SIMPLE devices, ic_type should be 0.

    Source: protocol_docs/17_color_order_settings.md

    Args:
        color_order: 1=RGB, 2=GRB, 3=BRG

    Format: [0x62, ic_type, color_order, 0x0F, checksum]
    """
    raw_cmd = bytearray([
        0x62,
        0x00,                      # IC type (0 for SIMPLE devices)
        color_order & 0xFF,
        0x0F,                      # Terminator
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)


def build_sound_reactive_simple(enable: bool, sensitivity: int = 50) -> bytearray:
    """
    Build simple 5-byte sound reactive command for 0x08, 0x48 devices.

    Only for devices with built-in microphones using the simple command format.
    When enabled, the device listens to ambient sound via its built-in mic
    and adjusts LED colors/patterns autonomously.

    Source: Packet capture analysis (micmode.csv)
    Source: protocol_docs/18_sound_reactive_music_mode.md

    Args:
        enable: True to enable sound reactive mode, False to disable
        sensitivity: Microphone sensitivity 1-100 (default 50)

    Format: [0x73, enable, sensitivity, 0x0F, checksum]
        - 0x73: Command ID
        - enable: 0x01 = on, 0x00 = off
        - sensitivity: 1-100 (mic gain level)
        - 0x0F: Fixed byte
        - checksum: Sum of bytes 0-3 & 0xFF

    Examples from packet capture:
        73 01 21 0f a4  - enable with sensitivity 33
        73 01 64 0f e7  - enable with sensitivity 100 (max)
        73 01 01 0f 84  - enable with sensitivity 1 (min)
    """
    sensitivity = max(1, min(100, sensitivity))
    raw_cmd = bytearray([
        0x73,                      # Command ID
        0x01 if enable else 0x00,  # Enable/disable
        sensitivity,               # Sensitivity 1-100
        0x0F,                      # Fixed byte
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)  # 0x0b for commands


def build_sound_reactive_symphony(
    enable: bool,
    effect_id: int = 1,
    fg_rgb: tuple[int, int, int] = (255, 0, 0),
    bg_rgb: tuple[int, int, int] = (0, 0, 255),
    sensitivity: int = 50,
    brightness: int = 100,
) -> bytearray:
    """
    Build 13-byte sound reactive command for Symphony devices (0xA2, 0xA3, etc).

    For Symphony devices with built-in microphones. These devices support
    effect selection, colors, and sensitivity parameters.

    Source: com/zengge/wifi/COMM/Protocol/z.java
    Source: MusicModeFragment.java method K2()
    Source: protocol_docs/18_sound_reactive_music_mode.md

    Args:
        enable: True to enable device mic, False to disable
        effect_id: Effect number (1-255, 255 = all colors mode)
        fg_rgb: Foreground color tuple (0-255)
        bg_rgb: Background color tuple (0-255)
        sensitivity: Microphone sensitivity 0-100
        brightness: Brightness percentage 0-100

    Format: [0x73, enable, mode, effect_id, FG_R, FG_G, FG_B, BG_R, BG_G, BG_B, sensitivity, brightness, checksum]
        - Byte 0: 0x73 (Command ID)
        - Byte 1: 0x01 = enable, 0x00 = disable
        - Byte 2: 0x27 = device mic mode, 0x26 = app mic mode (we use device mic)
        - Byte 3: effect_id (1-255)
        - Bytes 4-6: Foreground RGB
        - Bytes 7-9: Background RGB
        - Byte 10: Sensitivity (0-100)
        - Byte 11: Brightness (0-100)
        - Byte 12: Checksum
    """
    sensitivity = max(0, min(100, sensitivity))
    brightness = max(0, min(100, brightness))
    effect_id = max(1, min(255, effect_id))

    raw_cmd = bytearray([
        0x73,                           # Command ID
        0x01 if enable else 0x00,       # Enable/disable
        0x27,                           # Device mic mode (0x27)
        effect_id & 0xFF,               # Effect ID
        fg_rgb[0] & 0xFF,               # FG Red
        fg_rgb[1] & 0xFF,               # FG Green
        fg_rgb[2] & 0xFF,               # FG Blue
        bg_rgb[0] & 0xFF,               # BG Red
        bg_rgb[1] & 0xFF,               # BG Green
        bg_rgb[2] & 0xFF,               # BG Blue
        sensitivity & 0xFF,             # Sensitivity
        brightness & 0xFF,              # Brightness
    ])
    raw_cmd.append(calculate_checksum(raw_cmd))
    return wrap_command(raw_cmd, cmd_family=0x0b)  # 0x0b for commands


# =============================================================================
# RESPONSE PARSING
# =============================================================================

def parse_state_response(
    data: bytes, simple_effects: bool = False, unified_color: bool = False
) -> dict | None:
    """
    Parse state query response (0x81 format).

    Args:
        data: Raw 0x81 response
        simple_effects: True when the device uses SIMPLE effects (IDs 37-56).
            Those devices report the running effect ID directly in the mode_type
            byte instead of using the 0x25 "effect mode" marker with the ID in
            sub_mode. Effect 37 is 0x25, so the two encodings collide on the
            first effect in the list and must be disambiguated by device type.
        unified_color: True for unified-protocol devices (``uses_color_v2``:
            product 0x27 on BLE v5), which carry the colour-mode flag in byte 12
            (0xF0 = RGB, 0x0F = white) instead of in sub_mode. Byte 12 means other
            things on other devices (0xF0 on product 0x08), so it is only decoded
            when this is set.

    Source: tc/b.java method c() lines 47-62, DeviceState.java
    Source: protocol_docs/08_state_query_response_parsing.md

    Response format (14 bytes):
        Byte 0: Header (0x81)
        Byte 1: Product ID, 8-bit (the old Java field f23859c was labelled "Mode")
        Byte 2: Power State (0x23 = ON) (f23858b)
        Byte 3: Mode Type (0x61=static, 0x25=effect) (f23862f)
        Byte 4: Sub-mode (0xF0/0x0B=RGB, 0x0F=white, or effect ID) (f23863g)
        Byte 5: Value1 (brightness 0-100 for white mode) (f23864h)
        Byte 6-8: RGB (f23865j, f23866k, f23867l)
        Byte 9: Warm White / Color Temp (f23868m)
        Byte 10: LED Version - NOT brightness! (f23860d via i())
        Byte 11: Cool White (f23869n)
        Byte 12: Reserved (f23870p)
        Byte 13: Checksum

    Byte 1 is the product ID, not a mode: the app reads it as the product ID
    from a real reply (parserWifiBleV1LightStandardState) and writes the
    advertised product ID there when it rebuilds a frame from an advert.
    LEDNetWFDevice._parse_state_response uses it as such.

    Brightness derivation (mode-dependent per Java source):
        - RGB mode: derive from RGB via HSV (V component)
        - White mode: from value1 (byte 5), scaled 0-100 → 0-255
        - Effect mode: from byte 6 (R position), scaled 0-100 → 0-255
          (not on SIMPLE devices: there byte 5 is the speed and brightness
          is not reported, issue #99)

    Returns dict with:
        - is_on: bool
        - mode_type: int (0x61=static, 0x25=effect)
        - sub_mode: int (0xF0/0x0B=RGB, 0x0F=white, or effect ID)
        - value1: int (byte 5 - brightness for white mode, 0-100)
        - r, g, b: int (0-255)
        - ww, cw: int (0-255)
        - led_version: int (byte 10 - firmware version, NOT brightness)
        - effect_id: int | None (if in effect mode)
        - is_effect_mode: bool
        - is_rgb_mode: bool
        - is_white_mode: bool
    """
    if len(data) < 14 or data[0] != 0x81:
        return None

    # Byte 2: Power state (0x23 = on)
    is_on = data[2] == 0x23

    # Byte 3: Mode type
    # 0x61 (97) = static color/white mode
    # 0x25 (37) = effect mode (Symphony/Addressable - effect ID is in sub_mode)
    # 37-56    = SIMPLE effect mode - mode_type IS the effect ID
    mode_type = data[3]

    # SIMPLE devices report the effect ID in mode_type. Only trust that reading
    # when the caller told us this is a SIMPLE device, otherwise 0x25 keeps its
    # original meaning for Symphony/Addressable devices.
    is_simple_effect_mode = simple_effects and 37 <= mode_type <= 56
    is_effect_mode = is_simple_effect_mode or (
        not simple_effects and mode_type == 0x25
    )

    # Byte 4: Sub-mode
    # In static mode: 0xF0/0x01/0x0B = RGB, 0x0F = white
    # In effect mode: effect ID
    # For SIMPLE devices with has_color_order: upper nibble contains color order
    sub_mode = data[4]

    # Extract color order from upper nibble (for SIMPLE devices like 0x33)
    # Source: protocol_docs/17_color_order_settings.md
    # Values: 1=RGB, 2=GRB, 3=BRG
    color_order_nibble = (data[4] & 0xF0) >> 4

    # Determine color mode from sub_mode (when in static mode)
    is_rgb_mode = False
    is_white_mode = False
    # Unified-state (wifibleLightStandardV2) devices put something else in byte 4
    # (0x16 on product 0x27 fw 14.01) and carry the colour mode flag in byte 12
    # instead: 0xF0 = RGB, 0x0F = white, with the white level in byte 9.
    unified_flag = data[12] if len(data) > 12 else None
    is_unified_static = (
        unified_color
        and mode_type == 0x61
        and sub_mode not in (0xF0, 0x01, 0x0B, 0x0F)
        and unified_flag in (0xF0, 0x0F)
    )
    if mode_type == 0x61:  # Static mode
        if sub_mode in (0xF0, 0x01, 0x0B):
            is_rgb_mode = True
        elif sub_mode == 0x0F:
            is_white_mode = True
        elif is_unified_static:
            is_rgb_mode = unified_flag == 0xF0
            is_white_mode = unified_flag == 0x0F

    # Byte 5: Value1 (brightness 0-100 for white mode, other uses for RGB)
    value1 = data[5]
    if is_unified_static and is_white_mode:
        # value1 is constant there; the white channel level (0-255) is the brightness
        value1 = round(data[9] * 100 / 255)

    # Bytes 6-8: RGB (or brightness/speed in effect mode)
    r, g, b = data[6], data[7], data[8]

    # Byte 9: WW / Color Temp, Byte 10: LED Version (NOT brightness!), Byte 11: CW
    ww = data[9]
    led_version = data[10]  # This is LED/firmware version, NOT brightness
    cw = data[11]
    if is_unified_static and is_white_mode:
        # Byte 9 is the single white channel's level, not a colour temperature
        ww = 0

    # Effect ID is sub_mode when in effect mode, except for SIMPLE devices
    # where mode_type itself is the effect ID
    if is_simple_effect_mode:
        effect_id = mode_type
    elif is_effect_mode:
        effect_id = sub_mode
    else:
        effect_id = None

    return {
        "is_on": is_on,
        "mode_type": mode_type,
        "sub_mode": sub_mode,
        "is_simple_effect_mode": is_simple_effect_mode,
        "value1": value1,
        "r": r,
        "g": g,
        "b": b,
        "ww": ww,
        "cw": cw,
        "led_version": led_version,  # NOT brightness - it's firmware version
        "effect_id": effect_id,
        "is_effect_mode": is_effect_mode,
        "is_rgb_mode": is_rgb_mode,
        "is_white_mode": is_white_mode,
        "color_order_nibble": color_order_nibble,  # For SIMPLE devices with has_color_order
    }


def parse_ring_led_settings_response(data: bytes) -> dict | None:
    """
    Parse the 0x63 LED settings response for ADDRESSABLE_0x53 ring / FillLight devices.

    Source: v1 integration (RING_LIGHT_MODEL branch) and ZENGGE FillLight,
    which reads the count as 16 bits. The ring response packs the values
    differently to the Symphony format below:
        Byte 0: header (0x63)
        Byte 1-2: led_count, big-endian (these devices have one segment)
        Byte 3: chip_type (RingLedType numbering)
        Byte 4: color_order (ColorOrder numbering)

    Returns dict with led_count / ic_type / color_order / segments, or None if invalid.
    """
    if len(data) < 5 or data[0] != 0x63:
        return None
    return {
        "led_count": ((data[1] & 0xFF) << 8) | (data[2] & 0xFF),
        "ic_type": data[3] & 0xFF,
        "color_order": data[4] & 0xFF,
        "segments": 1,
    }


def parse_led_settings_response(data: bytes) -> dict | None:
    """
    Parse LED settings response (0x63 format - IC Settings).

    Source: protocol_docs/16_query_formats_0x63_vs_0x44.md
    Used only for a bare 63 reply from 0xAA-0xAD. 0xA1 replies are parsed by
    parse_led_settings_response_a1 and the 00/01 63 replies of 0xA2-0xA9 by
    parse_led_settings_response_a3. The layout below is unverified: the A2-A9
    reply has big-endian points and segments, and its first byte is the RGBW
    firmware flag, not a direction.

    Response format (10 bytes):
        Byte 0: Header (0x63)
        Byte 1: Direction (0 = forward, 1 = reverse)
        Byte 2-3: LED count per segment (little-endian uint16)
        Byte 4: Segments (single byte)
        Byte 5: IC Type (WS2812B=1, etc.)
        Byte 6: Color Order (RGB=0, RBG=1, GRB=2, etc.)
        Byte 7: Music Point
        Byte 8: Music Part
        Byte 9: Checksum (if present)

    Note: Total LED count = led_count × segments

    Returns dict with:
        - led_count: int
        - segments: int
        - ic_type: int
        - color_order: int
        - direction: int (0 = forward, 1 = reverse)
        - music_point: int
    """
    if len(data) < 10:
        _LOGGER.debug("LED settings response too short: %d bytes (need 10)", len(data))
        return None
    if data[0] != 0x63:
        _LOGGER.debug("LED settings response wrong header: 0x%02X (expected 0x63)", data[0])
        return None

    # Log raw bytes for debugging format issues
    # Different devices may have different formats - see protocol_docs/16_query_formats_0x63_vs_0x44.md
    raw_hex = ' '.join(f'0x{b:02X}' for b in data[:10])
    _LOGGER.debug("LED settings raw bytes: %s", raw_hex)

    direction = data[1]
    # LED count: bytes 2-3 little-endian (LEDs per segment, not total)
    led_count = data[2] | (data[3] << 8)
    # Segments: byte 4 only (single byte, NOT 16-bit!)
    # Total LEDs = led_count × segments
    segments = data[4]
    # IC Type: byte 5
    ic_type = data[5]
    # Color Order: byte 6
    color_order = data[6]
    # Music point/part: bytes 7-8
    music_point = data[7]
    music_part = data[8] if len(data) > 8 else 0

    # Log parsed values for verification
    _LOGGER.debug(
        "LED settings parsed: dir=%d, count=%d, seg=%d, ic=%d, order=%d, music=%d/%d",
        direction, led_count, segments, ic_type, color_order, music_point, music_part
    )

    # Sanity check: color_order should be 0-5 for addressable, 1-3 for SIMPLE
    if color_order > 5:
        _LOGGER.warning(
            "LED settings color_order=%d is outside expected range (0-5). "
            "Response format may differ from expected - check raw bytes above.",
            color_order
        )

    return {
        "led_count": led_count,
        "segments": segments,
        "ic_type": ic_type,
        "color_order": color_order,
        "direction": direction,
        "music_point": music_point,
    }


def parse_led_settings_response_a3(data: bytes) -> dict | None:
    """
    Parse the A2-A9 LED settings reply (00/01 63, answer to 63 12 21 F0).

    Source: ZENGGE SymphonySettingForA3.java:126-140 and
    NewSymphonyActivity.java:216-227. Capture (protocol_docs/17):
    00 63 00 1E 00 0A 01 00 1E 0A B4 = 30 points x 10 segments, IC 1, order 0,
    music 30 x 10.

    Reply format (pass the whole payload, status byte included):
        Byte 0: 00 = RGB firmware, 01 = RGBW firmware
        Byte 1: 0x63
        Byte 2-3: points (LEDs per segment), big-endian
        Byte 4-5: segments, big-endian
        Byte 6: IC Type (per-product names, const.symphony_ic_type_names)
        Byte 7: Color Order
        Byte 8: Music points
        Byte 9: Music segments
        Byte 10: checksum

    Returns dict with:
        - has_rgbw: bool
        - led_count: int
        - segments: int
        - ic_type: int
        - color_order: int
        - music_led_count: int
        - music_segments: int
    """
    if len(data) < 10 or data[0] not in (0x00, 0x01) or data[1] != 0x63:
        return None

    has_rgbw = data[0] == 1
    # Java: m2.c.a(new byte[]{bArr[3], bArr[2]}) takes [lo, hi], so byte 2 is high
    led_count = (data[2] << 8) | data[3]
    segments = (data[4] << 8) | data[5]
    ic_type = data[6] & 0xFF
    color_order = data[7] & 0xFF
    music_led_count = data[8] & 0xFF
    music_segments = data[9] & 0xFF

    return {
        "has_rgbw": has_rgbw,
        "led_count": led_count,
        "segments": segments,
        "ic_type": ic_type,
        "color_order": color_order,
        "music_led_count": music_led_count,
        "music_segments": music_segments,
    }


def parse_led_settings_response_a1(data: bytes) -> dict | None:
    """
    Parse the 12-byte LED settings reply of the old Symphony controller (0xA1).

    Source: ZENGGE b.java:158-171 g() and r5.java:251-255:
        Byte 0: 0x63
        Byte 1-2: LED count, big-endian
        Byte 3: IC type (const.symphony_ic_type_names, A1 table)
        Byte 4-7: IC timing T1-T4
        Byte 8-9: frequency, big-endian
        Byte 10: colour order
        Byte 11: checksum of bytes 0-10

    No 0xA1 capture exists, and we send Dazzle's query (63 12 23 36), not
    ZENGGE's (63 12 21 36), so a reply that does not checksum is ignored.
    """
    if len(data) < 12 or data[0] != 0x63:
        return None
    if calculate_checksum(data[:11]) != data[11]:
        _LOGGER.debug("0xA1 LED settings reply checksum mismatch: %s", bytes(data).hex())
        return None
    return {
        "led_count": (data[1] << 8) | data[2],
        "segments": 1,
        "ic_type": data[3] & 0xFF,
        "color_order": data[10] & 0xFF,
    }


def known_product_id_from_name(device_name: str | None) -> int | None:
    """The product ID in a device name, when it names a device we know.

    product_id_from_name reads the ID out of the name, which can be a
    misparse. This returns it only when the capability table holds a real
    entry for it, so a caller that gets None can probe instead of acting on a
    wrong ID. IOTBT (0x00) is always valid: those devices resolve their
    capabilities from the advertised product ID at runtime.
    """
    product_id = product_id_from_name(device_name)
    if product_id in (None, 0x00):
        return product_id
    caps = get_device_capabilities(product_id)
    if not caps or str(caps.get("name", "")).startswith("Unknown"):
        return None
    return product_id


def product_id_from_name(device_name: str | None) -> int | None:
    """
    Best-effort product_id from the advertised device name.

    Used when an advertisement carries no manufacturer data (e.g. passive
    scanning, or service-data-only IOTBT devices), so the device can still be
    identified at discovery instead of being silently rejected.

    Two name conventions are handled:
      - IOTBT* -> product_id 0x00 (IOTBT family; the segment-vs-Telink variant is
        detected at runtime from service/manufacturer data, not the name).
      - LEDnetWF long form "LEDnetWF" + 2-char generation + 4-hex product_id +
        6-hex MAC suffix (20 chars total), e.g. "LEDnetWF02001D0CDA81" -> 0x1D.
        The 4 hex chars at offset 10:14 match manufacturer-data bytes 8-9.

    Returns the product_id, or None if the name yields nothing recognisable (the
    caller can then fall back to capability probing).
    """
    if not device_name:
        return None

    # Some lights pad the advertised name to the full GAP field with NULs, and
    # Home Assistant keeps the padding: issue #209 reported a dimmer called
    # "LEDnetWF020041605CF7" followed by six 0x00, which failed the 20-character
    # check below and so was set up with no product ID at all. Strip the padding
    # (and any surrounding space) before measuring the name.
    device_name = device_name.replace("\x00", "").strip()
    if not device_name:
        return None

    upper = device_name.upper()

    # IOTBT family: identified purely by name prefix (same rule as the manufacturer
    # data path below), product_id is always 0x00.
    if upper.startswith("IOTBT"):
        return 0x00

    # LEDnetWF long-name form carries the product_id in the name itself.
    if upper.startswith("LEDNETWF") and len(device_name) == 20:
        try:
            return int(device_name[10:14], 16)
        except ValueError:
            return None

    return None


# AD types that carry data this integration reads from adverts.
# Manufacturer data company IDs the vendor apps accept: high byte 0x5A, 0x5B or
# 0x5C. Bleak gives the company ID as the dict key, so the range is
# 0x5A00-0x5CFF. Both apps' native scanner (hagallbjarkan ZGHBDevice.java
# getManufacturer, Dazzle Bright and ZENGGE builds) checks the high byte for 90,
# 91 and 92 and nothing else. Service data UUIDs are matched more widely
# (0x5A-0x5E, see get_service_data_from_advertisement).
ZENGGE_COMPANY_ID_MIN: Final = 0x5A00
ZENGGE_COMPANY_ID_MAX: Final = 0x5CFF


def is_zengge_company_id(company_id: int) -> bool:
    """Return True for a manufacturer data company ID the vendor apps accept."""
    return ZENGGE_COMPANY_ID_MIN <= company_id <= ZENGGE_COMPANY_ID_MAX


def advert_v2_state(
    manu_data: dict[int, bytes] | None,
    has_service_data: bool,
    ble_version: int | None,
) -> bytes | None:
    """Return the V2 state array of a BLE v6+ state-only advert, or None.

    When an advert also carries service data, the manufacturer data holds state
    only (no MAC, no product ID). The native scanner (ZGHBDevice.java, service
    data branch) takes the state from it as follows, in Bleak offsets (company
    ID stripped):

    - BLE v7 and later: data[1:26], 25 bytes, needing 26 bytes or more. A
      27th byte, when present, is the icon flag and is not state.
    - BLE v6: data[1:], all of it.

    The app then prepends EA 81 00 <pid hi> <pid lo> <led ver> and runs the same
    state parser as for notifications (Dazzle Bright
    DeviceStateBusiness._onBLEChannelDeviceUpdate, business.dart:8539 and
    8757-8840). So data[1 + c] is EA 81 byte c + 6.

    BLE v5 and older adverts are not V2 state and return None: their decode is
    in parse_manufacturer_data. Byte 1 must be a power marker (0x23 / 0x24),
    the same test parse_manufacturer_data uses to tell state-only manufacturer
    data from Format B identity data.
    """
    if not manu_data or not has_service_data or ble_version is None or ble_version < 6:
        return None
    for company_id, data in manu_data.items():
        if not is_zengge_company_id(company_id) or len(data) < 2:
            continue
        if (data[1] & 0xFF) not in (0x23, 0x24):
            continue
        if ble_version >= 7:
            if len(data) < 26:
                continue
            return bytes(data[1:26])
        return bytes(data[1:])
    return None


def build_advert_state_frame(state: bytes, product_id: int, led_version: int) -> bytes:
    """Build the EA 81 frame the vendor apps make from an advert's V2 state.

    EA 81 00 <pid hi> <pid lo> <led ver> + state (business.dart:8757-8840).
    """
    return bytes([
        0xEA, 0x81, 0x00, (product_id >> 8) & 0xFF, product_id & 0xFF, led_version & 0xFF,
    ]) + bytes(state)


def advert_v2_fields(frame: bytes) -> dict | None:
    """Return the shared V2 fields of an advert EA 81 frame, for the debug log.

    power [6], mode [7], fx [8], speed [9], colour type [10], hue/sat [11:13],
    V [13], cct [14], cctV [15]. None if the frame is too short.
    """
    fields = parse_iotbt_e0_state2(frame)
    if fields is None:
        return None
    fields["power"] = frame[6]
    fields["colour_type"] = frame[10]
    return fields


_AD_TYPE_MANUFACTURER = 0xFF
_AD_TYPES_SERVICE_DATA = frozenset({0x16, 0x20, 0x21})  # 16-, 32-, 128-bit UUID


def raw_advert_ad_fields(raw: bytes | None) -> tuple[bool, bool] | None:
    """Say which data fields a raw advert packet itself carries.

    Returns (has_manufacturer_data, has_service_data): True for the first if
    the packet holds an AD structure of type 0xFF, True for the second if it
    holds one of type 0x16 / 0x20 / 0x21. Returns None when raw is None (local
    adapters through BlueZ give no raw packet), so nothing can be checked.
    """
    if raw is None:
        return None
    has_manufacturer = False
    has_service = False
    i = 0
    n = len(raw)
    while i < n:
        length = raw[i]
        if length == 0:
            break
        if i + 1 < n:
            ad_type = raw[i + 1]
            if ad_type == _AD_TYPE_MANUFACTURER:
                has_manufacturer = True
            elif ad_type in _AD_TYPES_SERVICE_DATA:
                has_service = True
        i += 1 + length
    return has_manufacturer, has_service


def raw_advert_has_state(raw: bytes | None) -> bool:
    """Return False if a raw advert packet carries no manufacturer or service data.

    These lights alternate two advert packets: a short one with only flags and
    the name, and a full one with the manufacturer data (and service data on
    newer firmware) holding the state. When a scanner receives the short one,
    Home Assistant's Bluetooth layer (habluetooth base_scanner) keeps that
    scanner's previous manufacturer and service data and dispatches it with a
    fresh time and RSSI. Each proxy's previous data is whatever full packet it
    last caught, which can be hours old (it even survives a restart through
    .storage/bluetooth.remote_scanners), so applying it shows old states.

    Seen live on 2 Dec 2026 on product 0xA3: nine ESPHome proxies heard the
    light within the same second; eight had a name-only last packet and held
    two different stale states, one had a full packet with the current state.

    raw is None when the scanner gives no raw packet (local adapters through
    BlueZ); then nothing can be checked and the advert is treated as real.

    A True here does not mean the manufacturer data is fresh: a packet with
    service data only passes. Use fresh_advert_data to pick what to apply.
    """
    fields = raw_advert_ad_fields(raw)
    if fields is None:
        return True
    return fields[0] or fields[1]


def fresh_advert_data(
    raw: bytes | None,
    manufacturer_data: dict[int, bytes],
    service_data: dict[str, bytes] | None,
) -> tuple[dict[int, bytes], dict[str, bytes] | None] | None:
    """Pick the advert data that may be applied for one received packet.

    Home Assistant hands over the scanner's merged view: the fields of the
    packet just received plus that scanner's stored copy of every field the
    packet did not carry. The stored copy can be hours old (see
    raw_advert_has_state).

    - raw is None: no check is possible, both dicts are returned as they are.
    - The packet has neither manufacturer nor service data (name-only): None,
      apply nothing.
    - The packet has no manufacturer data (type 0xFF): the manufacturer data
      is the stored copy and is dropped. This is the BLE v7 case: flags plus a
      14-byte service data value (21 bytes) and the 27 to 29-byte state
      manufacturer data (29 to 31 bytes) cannot share one 31-byte packet, so
      identity and state arrive in separate packets, and the identity packet
      used to re-apply the stored state.
    - The packet has manufacturer data: it is fresh and is returned.

    Service data is returned whenever the merged view has it, also when this
    packet did not carry it. It holds identity only (product ID, versions,
    flags), which does not go out of date the way state does, and
    parse_manufacturer_data needs to know that the device advertises service
    data to read BLE v7 manufacturer data as state. Dropping it for a
    state-only packet would make that packet parse as the older identity
    layout.
    """
    fields = raw_advert_ad_fields(raw)
    if fields is None:
        return manufacturer_data, service_data
    has_manufacturer, has_service = fields
    if not has_manufacturer and not has_service:
        return None
    if not has_manufacturer:
        return {}, service_data
    return manufacturer_data, service_data


def parse_manufacturer_data(
    manu_data: dict[int, bytes],
    device_name: str | None = None,
    simple_effects: bool = False,
    unified_color: bool = False,
    has_service_data: bool = False,
) -> dict | None:
    """
    Parse manufacturer data from BLE advertisement (Format B - bleak).

    has_service_data: True when the same advertisement also carried 0x5Axx
    service data. Needed to recognise BLE v7+ state-only manufacturer data
    (issue #119), which has no product_id of its own.

    Source: protocol_docs/03_manufacturer_data_parsing.md

    Format B layout (27 bytes, company ID is dict key):
        Byte 0: sta (status byte)
        Byte 1: ble_version
        Bytes 2-7: mac_address
        Bytes 8-9: product_id (big-endian)
        Byte 10: firmware_ver
        Byte 11: led_version
        Byte 12: check_key_flag
        Byte 13: firmware_flag
        Bytes 14-24: state_data (if ble_version >= 5)
        Bytes 25-26: rfu

    Args:
        manu_data: Manufacturer data dict from BLE advertisement
        device_name: Optional device name for log message context
        simple_effects: True when the device uses SIMPLE effects (IDs 37-56),
            which report the running effect ID in the mode_type byte rather
            than via the 0x25 effect-mode marker. Effect 37 is 0x25, so the
            encodings collide and must be disambiguated by device type.
        unified_color: True for unified-protocol devices (``uses_color_v2``),
            which carry the colour-mode flag in byte 24 (0xF0 = RGB, 0x0F =
            white). Only then is that byte decoded.

    Returns dict with:
        - product_id: int
        - power_state: bool | None
        - ble_version: int
        - fw_version: str
        - manu_id: int (company ID)
    """
    # Log prefix for device identification
    log_prefix = f"[{device_name}] " if device_name else ""
    if not manu_data:
        return None

    # IOTBT name-based detection (highest priority)
    # Device names starting with "IOTBT" are definitely IOTBT devices regardless of
    # manufacturer data format. This handles cases where the advertisement data
    # doesn't match expected IOTBT patterns (e.g., service data UUID 0x5A00 with
    # non-standard format that causes product_id misdetection).
    if device_name and device_name.upper().startswith("IOTBT"):
        _LOGGER.debug(
            "%sIOTBT device detected by name prefix, forcing product_id=0x00",
            log_prefix
        )
        # Try to extract power state from manufacturer data if available
        power_state = None
        for manu_id, data in manu_data.items():
            if len(data) >= 2:
                byte1 = data[1] & 0xFF
                if byte1 == 0x23:
                    power_state = True
                    break
                elif byte1 == 0x24:
                    power_state = False
                    break

        # Format B manufacturer data (byte 1 is the BLE version, not a power
        # marker) carries the device's own product ID in bytes 8-9. When the
        # advert has no service data, this is the only place the ID can come
        # from. ZENGGE's ZGHBDevice.newDevice takes the identity from the
        # 29-byte manufacturer entry when there is no service data (bleak drops
        # the 2-byte company ID, so its offsets 3/10-11/16 are our 1/8-9/14),
        # and reads the state block (power at our byte 14) when BLE version >= 5.
        # product_id stays 0x00, because IOTBT capabilities are resolved as
        # product 0; the ID is reported separately for the family tables.
        advertised_product_id = None
        if not has_service_data:
            for manu_id, data in manu_data.items():
                if not is_zengge_company_id(manu_id) or len(data) != 27:
                    continue
                if (data[1] & 0xFF) in (0x23, 0x24):
                    continue  # State-only frame, no identity in it
                pid = (data[8] << 8) | data[9]
                if pid:
                    advertised_product_id = pid
                if power_state is None and data[1] >= 5:
                    if data[14] == 0x23:
                        power_state = True
                    elif data[14] == 0x24:
                        power_state = False
                _LOGGER.debug(
                    "%sIOTBT Format B manufacturer data: product_id=%s, power=%s",
                    log_prefix, advertised_product_id, power_state,
                )
                break

        return {
            "product_id": 0x00,  # IOTBT device
            "advertised_product_id": advertised_product_id,
            "power_state": power_state,
            "format": "iotbt_name",  # Detected by device name prefix
            "manu_id": list(manu_data.keys())[0] if manu_data else None,
            "ble_version": None,
            "fw_version": None,
            "sta": None,
            "color_mode": None,
            "rgb": None,
            "color_temp_percent": None,
            "brightness_percent": None,
            "effect_id": None,
            "effect_speed": None,
        }

    # Check for Telink BLE Mesh format (Company ID 4354)
    # Source: protocol_docs/17_device_configuration.md
    # Used by IOTBT devices (product_id=0x00/0x80)
    TELINK_COMPANY_ID = 4354  # 0x1102

    if TELINK_COMPANY_ID in manu_data:
        data = manu_data[TELINK_COMPANY_ID]

        # IOTBT devices use a CUSTOM format (NOT standard Telink BLE Mesh)
        # Source: old integration model_iotbt_0x80.py _parse_state_from_manu_data()
        # Format (bleak - company ID is dict key, not in data):
        #   Byte 0: unknown (sta or mesh prefix)
        #   Byte 1: power state (0x23=ON, 0x24=OFF)
        #   Byte 2: mode (0x66=solid color, 0x67=effect, 0x69=music)
        #   Byte 3: effect_id (when in effect/music mode)

        if len(data) >= 4:
            # Detect IOTBT custom format by checking byte 1 for power markers
            byte1 = data[1] & 0xFF
            if byte1 in (0x23, 0x24):
                # IOTBT custom format detected
                power_on = (byte1 == 0x23)
                mode = data[2] & 0xFF
                effect_id = data[3] & 0xFF if len(data) > 3 else None

                # Determine color mode from mode byte
                color_mode = None
                if mode == 0x66:
                    color_mode = 'rgb'  # Solid color mode
                elif mode == 0x67:
                    color_mode = 'effect'  # Regular effect mode
                elif mode == 0x69:
                    color_mode = 'music'  # Music reactive mode
                    # For music mode, effect_id is shifted
                    if effect_id is not None:
                        effect_id = effect_id << 8

                _LOGGER.debug(
                    "%sParsed IOTBT manu data: power=%s, mode=0x%02X (%s), effect_id=%s",
                    log_prefix, "ON" if power_on else "OFF", mode,
                    color_mode or "unknown", effect_id
                )

                return {
                    "product_id": 0x00,  # IOTBT device - use 0x00 (const.py defines IOTBT at product_id=0)
                    "power_state": power_on,
                    "format": "iotbt",
                    "manu_id": TELINK_COMPANY_ID,
                    "ble_version": None,  # IOTBT doesn't use BLE version in advertisement
                    "fw_version": None,   # Firmware version not in advertisement
                    "sta": data[0] & 0xFF,
                    "color_mode": color_mode,
                    "rgb": None,  # IOTBT doesn't include RGB in advertisement
                    "color_temp_percent": None,
                    "brightness_percent": None,
                    "effect_id": effect_id,
                    "effect_speed": None,
                }
            else:
                # Standard Telink BLE Mesh format (fallback)
                # Raw offsets: mesh_uuid@2-3, product_uuid@8-9, status@10, mesh_addr@11-12
                # Bleak offsets (subtract 2): mesh_uuid@0-1, product_uuid@6-7, status@8
                if len(data) >= 11:
                    status = data[8] & 0xFF
                    power_on = status > 0
                    mesh_address = (data[10] << 8) | data[9]

                    _LOGGER.debug(
                        "%sParsed Telink mesh manu data: status=%d, power=%s, mesh_addr=0x%04X",
                        log_prefix, status, "ON" if power_on else "OFF", mesh_address
                    )

                    return {
                        "product_id": 0x00,  # IOTBT device - use 0x00 (const.py defines IOTBT at product_id=0)
                        "power_state": power_on,
                        "format": "telink_mesh",
                        "manu_id": TELINK_COMPANY_ID,
                        "mesh_address": mesh_address,
                        "status": status,
                        "ble_version": None,
                        "fw_version": None,
                        "sta": None,
                        "color_mode": None,
                        "rgb": None,
                        "color_temp_percent": None,
                        "brightness_percent": None,
                        "effect_id": None,
                        "effect_speed": None,
                    }
        else:
            _LOGGER.debug(
                "%sTelink data too short: %d bytes (expected 4+)",
                log_prefix, len(data)
            )

    # Find a valid company ID, 0x5A00-0x5CFF (ZGHBDevice.java getManufacturer:
    # high byte 0x5A, 0x5B or 0x5C). Source: protocol_docs/02_manufacturer_data.md
    for manu_id, data in manu_data.items():
        if not is_zengge_company_id(manu_id):
            continue

        # Format B identity data is exactly 27 bytes. State-only data (service
        # data in the same advert, power marker in byte 1) needs 26 or more:
        # the app copies 25 state bytes from byte 1 and reads a 27th byte, the
        # icon flag, only when it is there (ZGHBDevice.java, service data branch).
        state_only = has_service_data and len(data) >= 2 and (data[1] & 0xFF) in (0x23, 0x24)
        if (state_only and len(data) < 26) or (not state_only and len(data) != 27):
            _LOGGER.debug(
                "Manufacturer data wrong length: %d bytes (expected %s), company_id=0x%04X",
                len(data), "26 or more" if state_only else "27", manu_id
            )
            continue

        # Old "IOTBT with a 0x5Axx company ID" layout (from the old integration's
        # model_iotbt_0x80.py): power marker (0x23/0x24) at byte 1 and zero in
        # bytes 8-9. IOTBT-named devices never get here (the name branch above
        # returns first), so only non-IOTBT names reach this branch.
        byte1 = data[1] & 0xFF
        bytes8_9_product = (data[8] << 8) | data[9]

        # Not when service data is present: that is a BLE v7 state-only frame
        # (handled next), where bytes 8-9 are the colour value and the colour
        # temperature %, and both are 0 for a light in warm white.
        if bytes8_9_product == 0x00 and byte1 in (0x23, 0x24) and not has_service_data:
            # Byte 1 = power state (0x23=ON, 0x24=OFF)
            # Byte 2 = mode (0x66=solid, 0x67=effect, 0x69=music)
            # Byte 3 = effect_id
            #
            # The zero in bytes 8-9 is not a product ID. A BLE v7 light (for
            # example 0x41 IOTWF1BB) sends state-only manufacturer data in which
            # bytes 8-9 are the colour value and the colour temperature %, both 0
            # in warm white. When the service data that normally comes with it is
            # missing from the advert, that frame lands here. Neither vendor app
            # routes on product 0 from such a frame (the Dazzle Bright scanner
            # needs 14-byte service data), so report no product ID and let the
            # config flow fall back to the name or to probing, instead of setting
            # the light up as an IOTBT lamp.
            power_on = (byte1 == 0x23)
            mode = data[2] & 0xFF if len(data) > 2 else 0
            iotbt_effect_id = data[3] & 0xFF if len(data) > 3 else None

            color_mode = None
            if mode == 0x66:
                color_mode = 'rgb'
            elif mode == 0x67:
                color_mode = 'effect'
            elif mode == 0x69:
                color_mode = 'music'
                if iotbt_effect_id is not None:
                    iotbt_effect_id = iotbt_effect_id << 8

            _LOGGER.debug(
                "%sDetected IOTBT device (0x5Axx company ID): power=%s, mode=0x%02X (%s), effect=%s",
                log_prefix, "ON" if power_on else "OFF", mode, color_mode or "unknown", iotbt_effect_id
            )

            return {
                "product_id": None,  # Not in this frame, see above
                "power_state": power_on,
                "format": "iotbt_5axx",  # IOTBT format with 0x5Axx company ID
                "manu_id": manu_id,
                "ble_version": None,  # IOTBT doesn't use standard BLE version
                "fw_version": None,   # Firmware version not in advertisement
                "sta": data[0] & 0xFF,
                "color_mode": color_mode,
                "rgb": None,
                "color_temp_percent": None,
                "brightness_percent": None,
                "effect_id": iotbt_effect_id,
                "effect_speed": None,
            }

        # BLE v7+ state-only manufacturer data (issue #119, IOTWF1BB / product 0x41).
        # When service data is also advertised, the manufacturer data carries the
        # 25-byte state array from byte 1 instead of Format B (no MAC, no
        # product_id). Byte 1 is then the power marker 0x23/0x24, which is never a
        # real Format B ble_version. The product_id comes from service data.
        # Layout (from the issue capture): data[1]=power, data[2]=mode (0x61),
        # data[5]=channel flag (0x0F white/dimmer, 0xF0 RGB), data[10]=dimmer %.
        # Only the dimmer case is decoded; other v7 devices get power state only.
        if has_service_data and byte1 in (0x23, 0x24):
            power_on = (byte1 == 0x23)
            color_mode = None
            brightness_percent = None
            if (data[2] & 0xFF) == 0x61 and (data[5] & 0xFF) == 0x0F:
                color_mode = "cct"
                brightness_percent = data[10] & 0xFF
            _LOGGER.debug(
                "%sBLE v7 state-only manu data: power=%s, mode=0x%02X, channel=0x%02X, bright_pct=%s",
                log_prefix, "ON" if power_on else "OFF", data[2], data[5], brightness_percent
            )
            return {
                "product_id": None,  # Comes from service data
                "power_state": power_on,
                "format": "v7_state",
                "manu_id": manu_id,
                "ble_version": None,
                "fw_version": None,
                "sta": data[0] & 0xFF,
                "color_mode": color_mode,
                "rgb": None,
                "color_temp_percent": None,
                "brightness_percent": brightness_percent,
                "effect_id": None,
                "effect_speed": None,
            }

        # Parse Format B fields (standard ZengGe format)
        sta = data[0]
        ble_version = data[1]

        # Product ID is bytes 8-9 (big-endian)
        product_id = (data[8] << 8) | data[9]

        # Firmware version from byte 10
        firmware_ver = data[10]
        led_version = data[11]
        fw_version = f"{firmware_ver:02X}.{led_version:02X}"
        # Firmware number and feature flags as the app reads them from a
        # manufacturer-data-only advert (Surplife ZGHBDevice.setDeviceInfo,
        # offsets there are +2 for the company ID): low byte 10, and from BLE
        # v6 the high bits in byte 12 >> 2. Flags are byte 13 bits 0-4.
        firmware_number = firmware_ver
        if ble_version >= 6:
            firmware_number |= (data[12] >> 2) << 8
        firmware_flag = data[13] & 0x1F

        # Power state is byte 14 of state_data (0x23 = on, 0x24 = off)
        # Only available if ble_version >= 5
        power_state = None
        if ble_version >= 5 and len(data) > 14:
            if data[14] == 0x23:
                power_state = True
            elif data[14] == 0x24:
                power_state = False

        # Parse state_data (bytes 14-24) for color/mode/brightness
        # Source: model_0x53.py model_specific_manu_data()
        # Byte 15 = mode type (0x61=color/white, 0x25=effect)
        # Byte 16 = sub-mode (0xF0/0x01/0x0B=RGB, 0x0F=white) or effect ID
        # Byte 17 = brightness % (white mode)
        # Bytes 18-20 = RGB or brightness+speed (effect mode)
        # Byte 21 = color temp % (white mode)
        color_mode = None  # 'rgb', 'cct', 'effect'
        rgb = None
        color_temp_percent = None
        brightness_percent = None
        effect_id = None
        effect_speed = None

        # RGBCW bulbs (RGBCW_BULB_STATE_PRODUCT_IDS) in white mode: brightness
        # 0-255 and kelvin, same decode as the 0x81 reply (issue #106)
        white_brightness = None
        white_kelvin = None

        if ble_version >= 5 and len(data) >= 22:
            mode_type = data[15]  # 0x61=color/white, 0x25=effect
            sub_mode = data[16]

            # The state block mirrors the 0x81 reply from byte 2: WW is
            # data[21] and CW data[23]
            rgbcw_white = None
            if len(data) >= 24:
                rgbcw_white = decode_rgbcw_bulb_white(
                    product_id, mode_type, data[21], data[23]
                )

            if rgbcw_white is not None:
                white_brightness, white_kelvin = rgbcw_white
                color_mode = 'cct'
                brightness_percent = round(white_brightness * 100 / 255)
                color_temp_percent = round(
                    (white_kelvin - MIN_KELVIN) * 100 / (MAX_KELVIN - MIN_KELVIN)
                )
                _LOGGER.debug(
                    "%sManu data RGBCW bulb white (0x%02X/0x%02X): WW=%d CW=%d -> "
                    "brightness=%d, %dK",
                    log_prefix, mode_type, sub_mode, data[21], data[23],
                    white_brightness, white_kelvin,
                )
            elif mode_type == 0x61:
                # Color or white mode
                if simple_effects and sub_mode == 0x23:
                    # SIMPLE devices echo the power state into sub_mode instead
                    # of a colour-mode marker, so 0x61 + 0x23 is solid colour
                    # with the RGB in bytes 18-20, not standby.
                    # Confirmed against a device capture (issue #99).
                    # Power state comes from data[14] and is handled separately.
                    # 0x24 (off) is left to the existing handling below - the
                    # colour bytes are not meaningful with the light off.
                    color_mode = 'rgb'
                    rgb = (data[18], data[19], data[20])
                    _LOGGER.debug(
                        "%sManu data SIMPLE solid colour (0x61/0x%02X): rgb=%s",
                        log_prefix, sub_mode, rgb
                    )
                elif sub_mode in (0xF0, 0x01, 0x0B):
                    # RGB mode (0xF0=RGB, 0x01/0x0B may be effects/music mode but show as RGB)
                    color_mode = 'rgb'
                    rgb = (data[18], data[19], data[20])
                    _LOGGER.debug("%sManu data RGB mode: rgb=%s", log_prefix, rgb)
                elif sub_mode == 0x0F:
                    # White/CCT mode
                    color_mode = 'cct'
                    brightness_percent = data[17]  # 0-100
                    color_temp_percent = data[21]  # 0-100 (0=2700K, 100=6500K)
                    _LOGGER.debug("%sManu data CCT mode: temp_pct=%d, bright_pct=%d",
                                  log_prefix, color_temp_percent, brightness_percent)
                elif sub_mode == 0x23:
                    # Power ON state - device on but no specific color mode
                    # 0x23 (35) = PowerType_PowerON per protocol docs
                    color_mode = 'standby'
                    _LOGGER.debug("%sManu data standby mode (0x23 power on)", log_prefix)
                elif sub_mode == 0x24:
                    # Power OFF state
                    # 0x24 (36) = PowerType_PowerOFF per protocol docs
                    color_mode = 'off'
                    _LOGGER.debug("%sManu data power off mode (0x24)", log_prefix)
                elif 1 <= sub_mode <= 10:
                    # Settled Mode effect (Symphony devices has_ic_config)
                    # mode_type=0x61 with sub_mode=1-10 indicates Settled effect
                    # RGB is in bytes 18-20 (foreground color)
                    # Speed is in byte 17
                    color_mode = 'settled'
                    effect_id = sub_mode  # Settled effect 1-10
                    rgb = (data[18], data[19], data[20])
                    effect_speed = data[17]  # Speed for settled effects
                    _LOGGER.debug(
                        "%sManu data Settled Mode effect: id=%d, rgb=%s, speed=%d",
                        log_prefix, effect_id, rgb, effect_speed
                    )
                elif unified_color and len(data) > 24 and data[24] in (0xF0, 0x0F):
                    # Unified-state (wifibleLightStandardV2) devices put another value in
                    # byte 16 (0x16 on product 0x27 fw 14.01) and carry the colour mode
                    # flag in byte 24: 0xF0 = RGB, 0x0F = white, white level in byte 21.
                    if data[24] == 0xF0:
                        color_mode = 'rgb'
                        rgb = (data[18], data[19], data[20])
                    else:
                        color_mode = 'cct'
                        brightness_percent = round(data[21] * 100 / 255)
                        color_temp_percent = 0  # single white channel
                    _LOGGER.debug(
                        "%sManu data unified state (0x61/0x%02X, flag 0x%02X): mode=%s rgb=%s",
                        log_prefix, sub_mode, data[24], color_mode, rgb
                    )
                elif product_id in RGBCW_BULB_STATE_PRODUCT_IDS:
                    # RGBCW bulbs: byte 16 is not a colour-mode flag (0x17 on
                    # 0x35, issue #106). WW and CW are zero here, so this is RGB
                    # (ZENGGE RGBCWBulbDeviceInfo.o0()).
                    color_mode = 'rgb'
                    rgb = (data[18], data[19], data[20])
                    _LOGGER.debug(
                        "%sManu data RGBCW bulb RGB (0x61/0x%02X): rgb=%s",
                        log_prefix, sub_mode, rgb
                    )
                else:
                    # Log full state bytes for debugging unknown sub-modes
                    state_bytes = ' '.join(f'{b:02X}' for b in data[14:min(25, len(data))])
                    _LOGGER.debug(
                        "%sManu data unknown sub-mode: 0x%02X (mode_type=0x61), "
                        "state_bytes[14:24]: %s",
                        log_prefix, sub_mode, state_bytes
                    )
            elif simple_effects and 37 <= mode_type <= 56:
                # SIMPLE effect mode - mode_type IS the effect ID (37-56).
                # Checked before the 0x25 branch below because effect 37 is
                # 0x25 and would otherwise be decoded as "effect mode" with the
                # ID taken from sub_mode (which is not an effect ID here).
                #
                # Layout confirmed against a device capture (issue #99). The
                # advertisement state block mirrors the 0x81 response from
                # byte 2 onwards:
                #   data[16] = sub_mode, always an echo of the power state
                #              (0x23=ON, 0x24=OFF), NOT the speed
                #   data[17] = value1 = effect speed, inverted 1-31
                #   data[18:21] = the live colour the effect is currently
                #              showing, NOT brightness/speed parameters
                # Brightness is not reported at all while an effect runs.
                color_mode = 'effect'
                effect_id = mode_type
                brightness_percent = None
                effect_speed = data[17]

                state_bytes = ' '.join(f'{b:02X}' for b in data[14:min(25, len(data))])
                _LOGGER.debug(
                    "%sManu data SIMPLE effect mode: id=%d (0x%02X), sub_mode=0x%02X, "
                    "raw_speed=%d, live_rgb=(%d,%d,%d), state_bytes[14:24]: %s",
                    log_prefix, effect_id, mode_type, sub_mode, effect_speed,
                    data[18], data[19], data[20], state_bytes
                )
            elif mode_type == 0x25:
                # Effect mode - interpretation depends on device type
                # For Symphony/Addressable: sub_mode is the effect ID directly
                # For SIMPLE devices: sub_mode may be offset by 20 from actual effect ID (37-56)
                color_mode = 'effect'
                effect_id = sub_mode  # Effect ID in sub_mode byte

                # Check if this might be a SIMPLE effect (offset by 20)
                # SIMPLE effects are 37-56, so sub_mode 17-36 → effect_id 37-56
                if 17 <= sub_mode <= 36:
                    # Could be SIMPLE effect with 20 offset
                    possible_simple_id = sub_mode + 20
                    _LOGGER.debug("%sManu data effect mode (0x25): sub_mode=%d, "
                                  "possible_simple_id=%d, bright_pct=%d, speed=%d",
                                  log_prefix, sub_mode, possible_simple_id, data[18], data[19])
                    effect_id = possible_simple_id
                else:
                    _LOGGER.debug("%sManu data effect mode (0x25): id=%d, bright_pct=%d, speed=%d",
                                  log_prefix, effect_id, data[18], data[19])

                brightness_percent = data[18]  # 0-100
                effect_speed = data[19]  # 0-100
            elif 37 <= mode_type <= 56:
                # SIMPLE effect mode (0x61 command) - mode_type IS the effect ID (37-56)
                # For SIMPLE devices (0x33, etc.), when running effects like
                # "Yellow gradual change" (41), the mode_type contains the effect ID directly
                # Reached when the caller did not say the device uses SIMPLE
                # effects (IDs 38-56; 37 is 0x25 and is taken by the branch
                # above). Same layout as the simple_effects branch (issue #99
                # capture): data[16] echoes the power state, data[17] is the
                # speed (inverted 1-31), and brightness is not reported.
                color_mode = 'effect'
                effect_id = mode_type  # Effect ID is in mode_type, not sub_mode
                brightness_percent = None
                effect_speed = data[17]
                _LOGGER.debug("%sManu data SIMPLE effect mode: id=%d (0x%02X), "
                              "sub_mode=0x%02X, raw_speed=%d",
                              log_prefix, effect_id, mode_type, sub_mode, effect_speed)
            elif mode_type in (0x5D, 0x62):
                # Sound reactive mode (built-in microphone)
                # 0x5D (93) - SIMPLE devices with mic (e.g., product 0x08 Ctrl_Mini_RGB_Mic)
                # 0x62 (98) - Symphony devices with mic
                color_mode = 'sound_reactive'
                effect_id = 0x100  # Special ID for Sound Reactive (same as IOTBT_MUSIC_EFFECTS)
                # Byte 17: SENSITIVITY, 1-100, the value the 0x73 command sent.
                # Brightness is NOT available in sound reactive advertisement data
                # The value is used as it is. The app sends and reads sensitivity
                # raw (set_mic_info range 0-100 in the JSON; E0 10 / E0 12 in the
                # asm). An earlier rule multiplied 1-31 by 100/31 as an "IR
                # remote scale"; no capture or app code supported that, and a
                # sensitivity of 20 came back as 64.
                sensitivity_raw = data[17] if len(data) > 17 else 0
                if sensitivity_raw <= 0:
                    effect_speed = 50  # Default if invalid
                else:
                    effect_speed = min(100, sensitivity_raw)
                # Bytes 18-20: real-time RGB color (changes with sound) - often 0,0,0 when idle
                if len(data) > 20:
                    rgb = (data[18], data[19], data[20])
                state_bytes = ' '.join(f'{b:02X}' for b in data[14:min(25, len(data))])
                _LOGGER.debug("%sManu data sound reactive mode: mode_type=0x%02X, sensitivity_raw=%d, speed=%d%%, rgb=%s, state_bytes[14:24]: %s",
                              log_prefix, mode_type, sensitivity_raw, effect_speed, rgb, state_bytes)
            else:
                # Log full state bytes for debugging unknown modes
                state_bytes = ' '.join(f'{b:02X}' for b in data[14:min(25, len(data))])
                _LOGGER.debug(
                    "%sManu data unknown mode_type: 0x%02X, sub_mode: 0x%02X, "
                    "state_bytes[14:24]: %s",
                    log_prefix, mode_type, sub_mode, state_bytes
                )

        result = {
            "product_id": product_id,
            "power_state": power_state,
            "ble_version": ble_version,
            "led_version": led_version,
            "fw_version": fw_version,
            "firmware_ver": firmware_number,
            "firmware_flag": firmware_flag,
            "manu_id": manu_id,
            "sta": sta,
            # State fields from bytes 15-21
            "color_mode": color_mode,
            "rgb": rgb,
            "color_temp_percent": color_temp_percent,
            "brightness_percent": brightness_percent,
            "effect_id": effect_id,
            "effect_speed": effect_speed,
            # RGBCW bulb white mode only (issue #106), else None
            "white_brightness": white_brightness,
            "white_kelvin": white_kelvin,
        }

        # Log comprehensive summary of parsed manufacturer data
        _LOGGER.debug(
            "%sParsed manu data: product_id=0x%02X (%d), ble_version=%d, "
            "fw=%s, power=%s, mode=%s",
            log_prefix, product_id, product_id, ble_version, fw_version,
            "ON" if power_state else ("OFF" if power_state is False else "unknown"),
            color_mode or "unknown",
        )
        if color_mode == "rgb":
            _LOGGER.debug("%s  RGB state: rgb=%s", log_prefix, rgb)
        elif color_mode == "cct":
            _LOGGER.debug("%s  CCT state: temp_pct=%s%%, bright_pct=%s%%",
                          log_prefix, color_temp_percent, brightness_percent)
        elif color_mode == "effect":
            _LOGGER.debug("%s  Effect state: id=%s, speed=%s, bright_pct=%s%%",
                          log_prefix, effect_id, effect_speed, brightness_percent)
        elif color_mode == "sound_reactive":
            _LOGGER.debug("%s  Sound reactive state: sensitivity/speed=%s%%, rgb=%s",
                          log_prefix, effect_speed, rgb)

        return result

    # No valid manufacturer data found
    _LOGGER.debug("%sNo valid LEDnetWF manufacturer data found in: %s",
                  log_prefix, {hex(k): len(v) for k, v in manu_data.items()})
    return None


# =============================================================================
# SERVICE DATA PARSING (BLE v5+)
# =============================================================================

# Service UUID for LEDnetWF devices
SERVICE_UUID_FFFF = "0000ffff-0000-1000-8000-00805f9b34fb"
SERVICE_UUID_SHORT = 0xFFFF


def parse_service_data(service_data: bytes) -> dict | None:
    """
    Parse LEDnetWF service data (16 or 29 bytes).

    Source: protocol_docs/17_device_configuration.md - Service Data Format

    Service data provides device identification and version information.
    For BLE v5+ devices, service data contains firmware version, LED version,
    and other device-specific information.

    Args:
        service_data: Raw service data bytes (16 or 29 bytes)

    Returns:
        Dict with device identification and version info, or None if invalid

    Two layouts are accepted:

    - 14 or 27 bytes, as Bleak delivers service data (UUID stripped):
      [sta][ble_ver][MAC x6][product_id x2][fw_ver][led_ver][flags][flags2].
      Only the first 14 bytes are read.
    - 16 bytes or more with 0x5A / 0x5B in byte 1: the raw AD structure with
      the 2-byte UUID still in front (layout below). Bleak never delivers
      this; the branch is kept for callers that pass a raw AD.

    Format (raw AD, 16-byte minimum):
        Byte 0: sta - Status byte (255 = OTA mode)
        Byte 1: mfr_hi - Manufacturer prefix (0x5A or 0x5B)
        Byte 2: mfr_lo - Manufacturer low byte
        Byte 3: ble_version - BLE protocol version
        Byte 4-9: mac_address - Device MAC (6 bytes)
        Byte 10-11: product_id - Product ID (big-endian)
        Byte 12: firmware_ver_lo - Firmware version low byte
        Byte 13: led_version - LED/hardware version
        Byte 14: check_key + fw_hi - Bits 0-1: check_key, Bits 2-7: firmware high (BLE v6+)
        Byte 15: firmware_flag - Feature flags (bits 0-4)
    """
    # Handle IOTBT 14-byte format.
    #
    # This is the standard ZengGe advertisement layout, NOT a bespoke Telink one.
    # parse_manufacturer_data's "Format B" branch already reads exactly these
    # offsets correctly (product ID at bytes 8-9, firmware at byte 10, LED version
    # at byte 11); this branch used to label the same bytes "mesh_addr", "led_ver"
    # and "mode", which is where a long run of IOTBT detection trouble came from.
    #
    # Evidence for the relabelling (see ai_instructions/iotbt_variant_findings.md):
    #  - Byte 10 moved 0x0E -> 0x1D (14 -> 29) on a device that had a firmware
    #    update, which is what a firmware version does and an LED hardware version
    #    does not.
    #  - Bytes 8-9 carry the same value as bytes 3-4 of the device's own 0xEA 0x81
    #    state response, and that value resolves to a real product in the vendor's
    #    ble_devices.json whose declared commands match what the device actually
    #    speaks (product 62 declares colour_data_v3, and that device needs the
    #    0xE0 0x01 colour command).
    #
    # Format: [sta][ble_ver][MAC 6 bytes][product_id 2 bytes][fw_ver][led_ver][flags][flags2]
    # Status byte can be 0x80 (standard), 0x56 (segment variant) or 0x5B, among others.
    # The 14-byte length with UUID 0x5A00 is the distinctive marker.
    #
    # Lengths: the app's Dart scanner takes a value of exactly 14 bytes
    # (ble_stack.dart _isZGBleDevice); its Java scanner takes a raw AD of 16 or
    # 29 bytes including the 2-byte UUID (ZGHBDevice.java), which is 14 or 27
    # bytes here. Both read identity from the first 14 bytes, and neither reads
    # state from service data. A 27-byte value is therefore parsed the same way
    # (it used to fall through to the raw-AD branch below and return None).
    # The raw-AD layout cannot be mistaken for it: there byte 1 is 0x5A / 0x5B,
    # which is never a BLE version.
    if len(service_data) == 14 or (
        len(service_data) == 27 and (service_data[1] & 0xFF) not in (0x5A, 0x5B)
    ):
        sta = service_data[0] & 0xFF
        ble_version = service_data[1] & 0xFF
        mac_bytes = service_data[2:8]
        advertised_product_id = (service_data[8] << 8) | service_data[9]
        firmware_ver = service_data[10] & 0xFF
        led_version = service_data[11] & 0xFF
        flags = service_data[12] & 0xFF
        flags2 = service_data[13] & 0xFF
        # From BLE v6 the high bits of the firmware number are byte 12 >> 2,
        # as in the raw-AD branch below and both apps (doc 02).
        if ble_version >= 6:
            firmware_ver |= (flags >> 2) << 8

        mac_address = ":".join(f"{b:02X}" for b in mac_bytes)

        _LOGGER.debug(
            "Parsed IOTBT service data (14-byte format): sta=0x%02X, ble_v=%d, mac=%s, "
            "advertised_product_id=0x%02X (%d), fw_ver=%d, led_ver=%d, "
            "flags=0x%02X, flags2=0x%02X",
            sta, ble_version, mac_address, advertised_product_id,
            advertised_product_id, firmware_ver, led_version, flags, flags2
        )

        return {
            "sta": sta,
            "is_ota_mode": False,
            "is_iotbt": True,
            "ble_version": ble_version,
            "mac_address": mac_address,
            # The device's real product ID, reported separately from "product_id"
            # below. Capability lookup still uses 0x00 for these devices: honouring
            # the real ID would change the resolved capabilities (and therefore the
            # command family) for every IOTBT device at once, including ones that
            # work today. See the note in iotbt_variant_findings.md.
            "advertised_product_id": advertised_product_id,
            # Kept under the old name as well: these are the same two bytes, and
            # anything still reading "mesh_address" should keep working.
            "mesh_address": advertised_product_id,
            "led_version": led_version,
            "flags2": flags2,
            "firmware_ver": firmware_ver,
            "firmware_ver_str": str(firmware_ver),
            # The apps keep bits 0-4 of byte 12 as the firmware flag (fwTag);
            # bits 0-1 are also the check-key flag and bits 2-7 the firmware
            # version high part (Dazzle Bright ble_stack.dart _parseZGBleDevice).
            "firmware_flag": flags & 0x1F,
            "product_id": 0,  # Capability lookup key, deliberately not the real ID
        }

    if len(service_data) < 16:
        _LOGGER.debug("Service data too short: %d bytes (need 16)", len(service_data))
        return None

    # Check manufacturer prefix (0x5A or 0x5B) for standard ZengGe format
    mfr_hi = service_data[1] & 0xFF
    if mfr_hi not in (0x5A, 0x5B):
        _LOGGER.debug("Service data invalid manufacturer prefix: 0x%02X", mfr_hi)
        return None

    sta = service_data[0] & 0xFF
    manufacturer = (mfr_hi << 8) | (service_data[2] & 0xFF)
    ble_version = service_data[3] & 0xFF
    mac_bytes = service_data[4:10]
    product_id = (service_data[10] << 8) | service_data[11]
    firmware_ver_lo = service_data[12] & 0xFF
    led_version = service_data[13] & 0xFF

    # Extended firmware version for BLE v6+
    firmware_ver = firmware_ver_lo
    check_key_flag = 0
    firmware_flag = 0

    if ble_version >= 6 and len(service_data) >= 16:
        byte14 = service_data[14] & 0xFF
        byte15 = service_data[15] & 0xFF
        check_key_flag = byte14 & 0x03        # bits 0-1
        firmware_ver_hi = (byte14 >> 2) & 0x3F  # bits 2-7
        firmware_ver = firmware_ver_lo | (firmware_ver_hi << 8)
        firmware_flag = byte15 & 0x1F         # bits 0-4

    # Format MAC address for display
    mac_address = ":".join(f"{b:02X}" for b in mac_bytes)

    # Format firmware version string
    fw_version_str = f"{firmware_ver}"
    if ble_version >= 6 and firmware_ver > 255:
        fw_version_str = f"{firmware_ver >> 8}.{firmware_ver & 0xFF}"

    _LOGGER.debug(
        "Parsed service data: sta=%d, mfr=0x%04X, ble_v=%d, mac=%s, "
        "product_id=0x%02X (%d), fw=%s, led_ver=%d",
        sta, manufacturer, ble_version, mac_address,
        product_id, product_id, fw_version_str, led_version
    )

    return {
        "sta": sta,
        "is_ota_mode": sta == 0xFF,
        "manufacturer": manufacturer,
        "ble_version": ble_version,
        "mac_address": mac_address,
        "product_id": product_id,
        "firmware_ver": firmware_ver,
        "firmware_ver_str": fw_version_str,
        "led_version": led_version,
        "check_key_flag": check_key_flag,
        "firmware_flag": firmware_flag,
    }


def parse_service_data_with_state(service_data: bytes) -> dict | None:
    """
    Parse 29-byte service data that includes power state.

    Source: protocol_docs/17_device_configuration.md - 29-byte Service Data

    When service data is 29 bytes, byte 16 contains power state:
        Byte 16: power - 0x23 = ON, 0x24 = OFF

    Args:
        service_data: Raw service data (29 bytes)

    Returns:
        Dict with device info and power state, or None if invalid
    """
    if len(service_data) < 29:
        return parse_service_data(service_data)

    result = parse_service_data(service_data)
    if result is None:
        return None

    # Extract power state from byte 16
    power_byte = service_data[16] & 0xFF
    if power_byte == 0x23:
        result["power_on"] = True
    elif power_byte == 0x24:
        result["power_on"] = False
    else:
        result["power_on"] = None

    _LOGGER.debug(
        "Service data (29-byte): power=%s (byte16=0x%02X)",
        "ON" if result.get("power_on") else "OFF" if result.get("power_on") is False else "unknown",
        power_byte
    )

    return result


def get_service_data_from_advertisement(
    service_data_dict: dict[str, bytes]
) -> bytes | None:
    """
    Extract LEDnetWF service data from advertisement service data dict.

    Home Assistant's BluetoothServiceInfoBleak provides service_data as a dict
    mapping UUID strings to bytes.

    LEDnetWF devices may use different service UUIDs:
    - 0xFFFF: Standard service UUID
    - 0x5A00-0x5EFF: ZengGe manufacturer-specific (seen on IOTBT devices).
      The vendor app (ZGHBDevice.newDevice / getManufacturer) accepts any
      16-bit UUID whose high byte is 0x5A-0x5E; the low byte is the device's
      status byte and varies between devices and over time (0x5A00, 0x5A02,
      0x5B00, ...).

    Args:
        service_data_dict: Dict from BluetoothServiceInfoBleak.service_data

    Returns:
        Service data bytes if found, or None
    """
    # Try full UUID (0xFFFF)
    if SERVICE_UUID_FFFF in service_data_dict:
        return service_data_dict[SERVICE_UUID_FFFF]

    # Try short UUID as string (some platforms use this format)
    short_uuid_str = f"0000{SERVICE_UUID_SHORT:04x}-0000-1000-8000-00805f9b34fb"
    if short_uuid_str in service_data_dict:
        return service_data_dict[short_uuid_str]

    # Try ZengGe manufacturer-specific UUIDs (0x5A00, 0x5B00)
    # These are used by IOTBT and possibly other devices
    for prefix in ("5a00", "5b00"):
        uuid_str = f"0000{prefix}-0000-1000-8000-00805f9b34fb"
        if uuid_str in service_data_dict:
            return service_data_dict[uuid_str]

    # Any other ZengGe UUID in 0x5A00-0x5EFF (e.g. 0x5A02 on an IOTBT925 LED
    # curtain). Missing it leaves flags2 unknown, and the manufacturer-data
    # fallback in update_from_advertisement() then wrongly picks the segment
    # command set for Telink-style devices.
    for key, data in service_data_dict.items():
        k = key.lower()
        if (
            k.startswith("0000")
            and k.endswith("-0000-1000-8000-00805f9b34fb")
            and k[4:6] in ("5a", "5b", "5c", "5d", "5e")
        ):
            return data

    # Try just "ffff" or "FFFF" as fallback
    for key in service_data_dict:
        if "ffff" in key.lower():
            return service_data_dict[key]

    return None


def is_iotbt_segment_variant(service_data_dict: dict[str, bytes]) -> bool:
    """
    Check if device is an IOTBT segment-based variant.

    Segment-based IOTBT devices are identified by:
    - Service UUID 0x5A00 (ZengGe manufacturer-specific)
    - Status byte (byte 0) is 0x56

    Standard IOTBT devices (status byte 0x80) use the "telink" command set (the
    vendor curtain-light set, not a Telink mesh protocol).
    Unknown status bytes default to that set for safety.

    Segment-based variants (status 0x56) use different commands:
    - Power: 0x3B (standard LEDnetWF, not the curtain-light 0x71)
    - Color: 0xE1 0x03 (segment-based HSB, not 0xE2 hue)
    - Effects: 0xE1 0x01 (palette-based, not 0xE0 0x02)

    Args:
        service_data_dict: Dict from BluetoothServiceInfoBleak.service_data

    Returns:
        True if segment-based IOTBT variant (status 0x56), False otherwise
    """
    uuid_5a00 = "00005a00-0000-1000-8000-00805f9b34fb"
    if uuid_5a00 not in service_data_dict:
        return False

    data = service_data_dict[uuid_5a00]
    if len(data) < 1:
        return False

    # Status byte 0x80 = standard IOTBT ("telink" = vendor curtain-light set) - DEFAULT
    # Status byte 0x56 = segment-based variant
    # Unknown values default to that set for safety
    status_byte = data[0] & 0xFF
    return status_byte == 0x56


def is_iotbt_segment_from_manu_data(manu_data: dict[int, bytes]) -> bool:
    """
    Check if an IOTBT device is a segment-based variant from its manufacturer data.

    IOTBT-named devices come in two protocol families:
    - Old Telink BLE Mesh: advertise company ID 0x1102 (4354), use 0x71 power /
      0xE2 hue color / 0xE0 0x02 effects.
    - Newer segment variant: advertise a ZengGe company ID (0x5A00-0x5CFF) with the
      standard wrapped 0x81 protocol, use 0x3B power / 0xE1 0x03 color / 0xE1 0x01
      effects.

    Some segment devices expose this via service data with status byte 0x56 (see
    is_iotbt_segment_variant), but others (e.g. issue #83, IOTBT6BA) only advertise
    manufacturer data under a 0x5A** company ID with status byte 0x80. The reliable
    discriminator is the company ID: presence of a 0x5A** entry and absence of the
    Telink 0x1102 entry indicates the segment variant.

    Source: GitHub issue #83 BLE capture (IOTBT6BA, company ID 0x5A00).

    Args:
        manu_data: Manufacturer data dict from the BLE advertisement.

    Returns:
        True if the manufacturer data indicates a segment-based IOTBT variant.
    """
    if not manu_data:
        return False

    TELINK_COMPANY_ID = 0x1102      # 4354

    if TELINK_COMPANY_ID in manu_data:
        # Genuine Telink BLE Mesh IOTBT - not a segment variant.
        return False

    # ZengGe company IDs 0x5A00-0x5CFF, the range the vendor apps accept
    return any(is_zengge_company_id(cid) for cid in manu_data)


# Bit in service-data flags2 (byte 13) that distinguishes the segment command set
# from the Telink command set within the 0x5A00 IOTBT family.
IOTBT_SEGMENT_FLAGS2_BIT = 0x08


def is_iotbt_segment_from_flags2(flags2: int | None) -> bool:
    """
    Best-effort: decide whether a 0x5A00 IOTBT device uses the segment command set,
    from the service-data flags2 byte (byte 13).

    Both families advertise company/service ID 0x5A00 with status byte 0x80, and the
    fields that looked promising (led_version, mode, ble_version) all shift when the
    device's firmware is updated, so they are unreliable. flags2 is the one field that
    stayed stable across a firmware update on the one Telink device we have data for:

      - IOTBT6BA (segment, issue #83): flags2 = 0x0D  (bit 0x08 set)
      - IOTBT812 (Telink): flags2 = 0x05 pre- AND post-firmware  (bit 0x08 clear)

    So bit 0x08 is treated as "segment command set". This is a 2-device heuristic; the
    manual protocol override is the authoritative mechanism when this guesses wrong.

    Returns False when flags2 is unknown (default to the Telink/standard command set).
    """
    if flags2 is None:
        return False
    return bool(flags2 & IOTBT_SEGMENT_FLAGS2_BIT)


# Byte 7 of a segment-family 0xEA 0x81 state frame: which kind of output is running.
IOTBT_SEGMENT_STATE_STATIC = 0x24  # static colour (0xE1 0x03); byte 8 reads 0x01
IOTBT_SEGMENT_STATE_MODE = 0x25    # white mode or a scene, told apart by byte 8
IOTBT_SEGMENT_STATE_PAINT = 0x66   # paint (0xE1 0x0D); product 170 capture, byte 8 reads 0x01
# Byte 8 value for white mode (0xE0 0x01 ... <brightness>) when byte 7 is 0x25.
IOTBT_SEGMENT_STATE_WHITE = 0x6F


def parse_iotbt_segment_state2(data: bytes) -> dict | None:
    """
    Parse the state fields of a segment-family 0xEA 0x81 (DeviceState2) frame.

    Only meaningful for IOTBT segment devices; on Telink IOTBT the same bytes mean
    something else. Layout, verified against an IOTBTC68 capture (issue #114) and
    consistent with the IOTBT6BA manufacturer-data state from issue #83:

        [0:2]   EA 81
        [3:5]   product ID (big-endian)
        [6]     power: 0x23 on, 0x24 off
        [7]     0x24 static colour, 0x25 white mode or scene, 0x66 paint
        [8]     0x01 for static colour; with [7] = 0x25: 0x6F white mode,
                otherwise the device scene byte (0x01 is also a valid scene byte,
                so [7] is what tells static colour and scene 0x01 apart)
        [9]     effect speed 1-100
        [11:13] packed hue + saturation, (hue << 7) | sat, the same encoding the
                0xE1 0x03 and 0xE1 0x01 commands use (0xE4 = hue bit 0 + sat 100)
        [13]    colour value 0-100
        [15]    white-mode brightness 0-100
        [16]    IC type id, [17:19] LEDs per segment, [23] segment count
                (parsed by the caller)

    The colour fields ([11:14]) lag by one command: after an 0xE1 0x03 the frame
    still carries the colour from the command before it. [7], [8], [9] and [15]
    update straight away. In scene mode [11:14] hold the scene's first palette
    colour, not a user-chosen colour.

    Returns None if the frame is too short to carry these fields.
    """
    if len(data) < 16 or data[0] != 0xEA or data[1] != 0x81:
        return None

    output = data[7] & 0xFF
    scene = data[8] & 0xFF
    packed = (data[11] << 8) | data[12]
    return {
        "is_on": data[6] == 0x23,
        "is_static_colour": output == IOTBT_SEGMENT_STATE_STATIC,
        "is_white_mode": output == IOTBT_SEGMENT_STATE_MODE and scene == IOTBT_SEGMENT_STATE_WHITE,
        "is_scene_mode": output == IOTBT_SEGMENT_STATE_MODE and scene != IOTBT_SEGMENT_STATE_WHITE,
        "is_paint_mode": output == IOTBT_SEGMENT_STATE_PAINT,
        "scene": scene,
        "speed": data[9] & 0xFF,
        "hue": packed >> 7,
        "saturation": data[12] & 0x7F,
        "value": data[13] & 0xFF,
        "white_brightness": data[15] & 0xFF,
    }


# Byte 16 of a ceiling lamp's 0xEA 0x81 frame: one bit per channel.
CEILING_STATE_MAIN_BIT = 0x01       # white centre panel
CEILING_STATE_SECONDARY_BIT = 0x02  # RGB ring
# Byte 10, the colour-type flag, which tracks the same thing. The app applies
# colour from a frame only when this byte is 0xF0 or 0x5A.
CEILING_STATE_COLOUR_MAIN = 0x0F
CEILING_STATE_COLOUR_SECONDARY = 0xF0
CEILING_STATE_COLOUR_BOTH = 0x5A
# Byte 8, modeValue in the vendor app's shared V2 prefix, which the app stores
# raw without decoding it. On a ceiling lamp it tracks what the ring is doing:
# 0x61 after a 0x3B 0xA1 static colour, 0x71 after an 0xE1 0x01 scene, and
# unchanged by the panel's own 0x3B 0xB1 and by E0 1A (issue #184).
CEILING_RING_MODE_COLOUR = 0x61
CEILING_RING_MODE_SCENE = 0x71


def parse_ceiling_lamp_state2(data: bytes) -> dict | None:
    """
    Parse the state fields of a ceiling lamp's 0xEA 0x81 (DeviceState2) frame.

    Only meaningful for products on the vendor app's wifibleSymphonyCeilingLamp
    state protocol, which is product 61 alone. Layout, confirmed against a log
    from two lamps covering power, both channels, colour and colour temperature
    (issue #184):

        [0:2]   EA 81
        [3:5]   product ID (big-endian)
        [6]     power: 0x23 on, 0x24 off
        [8]     the ring's mode: 0x61 static colour, 0x71 scene
        [10]    colour type: 0x0F centre panel, 0xF0 ring, 0x5A both
        [11:13] the ring's packed hue + saturation, (hue << 7) | sat, the same
                encoding the 0x3B 0xA1 colour command uses
        [13]    the ring's colour value 0-100. Held while the ring is off, so
                [16] is what says whether the ring is lit
        [14]    the centre panel's colour temperature 0-100 (0 warm, 100 cool),
                the byte the 0x3B 0xB1 command carries
        [15]    the centre panel's brightness 0-100
        [16]    channel bits: bit 0 the centre panel, bit 1 the ring. 0x00 when
                the lamp is off

    The two channels are exclusive in the vendor app and on the lamp when you
    set a colour or a colour temperature, but E0 1A can light both at once,
    and then this byte reads 0x03.

    ring_scene matters because a scene puts no colour of its own in the frame:
    [11:13] and [13] all read 0 while one runs, so a lamp with both halves lit
    looks like a panel-only lamp and reported the panel's brightness over the
    scene's (issue #184). The byte is read as a mode rather than decoded by the
    app, so the two values here are what the log showed, not an app enum.

    Returns None if the frame is too short to carry these fields.
    """
    if len(data) < 17 or data[0] != 0xEA or data[1] != 0x81:
        return None

    channels = data[16] & 0xFF
    packed = (data[11] << 8) | data[12]
    return {
        "is_on": data[6] == 0x23,
        "main_on": bool(channels & CEILING_STATE_MAIN_BIT),
        "secondary_on": bool(channels & CEILING_STATE_SECONDARY_BIT),
        "channels": channels,
        "ring_mode": data[8] & 0xFF,
        "ring_scene": (data[8] & 0xFF) == CEILING_RING_MODE_SCENE,
        "colour_type": data[10] & 0xFF,
        "hue": packed >> 7,
        "saturation": data[12] & 0x7F,
        "value": data[13] & 0xFF,
        "cct_percent": data[14] & 0xFF,
        "white_brightness": data[15] & 0xFF,
    }


# Byte 7 of the 0xEA 0x81 state frame of a dual-colour IOTBT light (product 73)
IOTBT_DUAL_COLOR_STATE_MODE = 0x70


def parse_iotbt_dual_color_state2(data: bytes) -> dict | None:
    """
    Parse the state fields of a dual-colour IOTBT 0xEA 0x81 frame (product 73).

    Layout from IOTBTDEF on hardware, for example
    EA 81 01 00 49 09 23 70 01 32 64 64 after E0 02 00 01 32 64:

        [0:2]   EA 81
        [3:5]   product ID (big-endian), 0x0049
        [5]     version
        [6]     power: 0x23 on, 0x24 off
        [7]     0x70
        [8]     running 0xE0 0x02 effect ID
        [9]     effect speed 1-100
        [10]    brightness 1-100
        [11]    0x64 in every frame seen; not read

    Returns None if the frame is too short or byte 7 is not 0x70.
    """
    if len(data) < 11 or data[0] != 0xEA or data[1] != 0x81:
        return None
    if data[7] != IOTBT_DUAL_COLOR_STATE_MODE:
        return None
    return {
        "is_on": data[6] == 0x23,
        "effect_id": data[8] & 0xFF,
        "speed": data[9] & 0xFF,
        "brightness": data[10] & 0xFF,
    }


# Byte 7 of the 0xEA 0x81 state frame of a curtain-light family IOTBT device
# (the "telink" default: products 172, 194 and the rest of the vendor app's
# curtain launcher). Same values as the old pre-BLE-v7 manufacturer data.
IOTBT_CURTAIN_STATE_STATIC = 0x66  # showing a plain colour
IOTBT_CURTAIN_STATE_EFFECT = 0x67  # an 0xE0 0x02 effect is running
IOTBT_CURTAIN_STATE_MUSIC = 0x69   # a music mode is running


def parse_iotbt_curtain_state2(data: bytes) -> dict | None:
    """
    Parse the state fields of a curtain-light family 0xEA 0x81 frame.

    Layout:

        [0:2]   EA 81
        [3:5]   product ID (big-endian)
        [5]     version
        [6]     power: 0x23 on, 0x24 off
        [7]     0x66 plain colour, 0x67 effect running, 0x69 music mode
        [8]     running 0xE0 0x02 effect ID, or the music mode when [7] = 0x69
        [9]     effect speed 1-100

    Evidence: a product 194 capture (protocol_docs/19_iotbt_families_and_routing.md)
    and a product 172 advert from issue #181, 80 23 67 02 32 ... with effect 2 at
    speed 50 running, which became 80 23 66 01 32 ... on a plain colour.

    The colour and brightness bytes that follow are zero on product 172 whatever
    the light is showing, so this returns neither.

    The music mode is shifted left by 8 bits to match the IDs the effect list
    uses for music (const.get_iotbt_music_effects), as the pre-BLE-v7
    manufacturer-data path does.

    Returns None if the frame is too short or byte 7 is none of the three.
    """
    if len(data) < 10 or data[0] != 0xEA or data[1] != 0x81:
        return None
    mode = data[7] & 0xFF
    if mode not in (
        IOTBT_CURTAIN_STATE_STATIC,
        IOTBT_CURTAIN_STATE_EFFECT,
        IOTBT_CURTAIN_STATE_MUSIC,
    ):
        return None
    effect_id = data[8] & 0xFF
    is_music = mode == IOTBT_CURTAIN_STATE_MUSIC
    return {
        "is_on": data[6] == 0x23,
        "mode": mode,
        "is_static_colour": mode == IOTBT_CURTAIN_STATE_STATIC,
        "is_effect": mode == IOTBT_CURTAIN_STATE_EFFECT,
        "is_music": is_music,
        "effect_id": (effect_id << 8) if is_music else effect_id,
        "speed": data[9] & 0xFF,
    }
