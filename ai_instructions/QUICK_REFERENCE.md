# Quick Reference: Product IDs and Commands

**Updated**: 11 December 2026. Full detail and evidence: `protocol_docs/INDEX.md`.

## Product ID Quick Lookup

### Simple RGB Controllers (0x31 command)

| ID | Hex | Name | Has Mic | Notes |
|----|-----|------|---------|-------|
| 8 | 0x08 | Ctrl_Mini_RGB_Mic | Yes | rgb_mini_mic protocol |
| 51 | 0x33 | Ctrl_Mini_RGB | No | rgb_mini protocol |
| 60 | 0x3C | Ctrl_Mini_RGB_Mic | Yes | rgb_mini_mic protocol |

### Simple RGBW Controllers (0x31 command)

| ID | Hex | Name | Has Mic | Notes |
|----|-----|------|---------|-------|
| 6 | 0x06 | Ctrl_Mini_RGBW | No | Has CCT (temp_value) |
| 39 | 0x27 | Ctrl_Mini_RGBW | No | **Not in ble_devices.json.** Sold as "sunset lamp" (issue #75). BLE v5 firmware ignores 0x31; colour/white/effects need unified 0x3B and 0x38 (PR #104) |
| 68 | 0x44 | Bulb_RGBW | No | warm_value only |
| 72 | 0x48 | Ctrl_Mini_RGBW_Mic | Yes | rgb_mini_mic protocol |
| 84 | 0x54 | Downlight_RGBW | No | |

### RGBCW Controllers (0x31 command)

| ID | Hex | Name | Notes |
|----|-----|------|-------|
| 7 | 0x07 | Ctrl_Mini_RGBCW | |
| 14 | 0x0E | FloorLamp_RGBCW | |
| 30 | 0x1E | CeilingLight_RGBCW | |
| 53 | 0x35 | Bulb_RGBCW | |

### Symphony Controllers

"App colour cmd" is the vendor app's template. Since 2.0.1-beta35 the integration sends the app's colour command to 0xA1 and 0xA2, `61` effects to 0xA1 and `42` effects to the rest. Under a `LEDnetWF` name the `symphonyE1` products (0xAA-0xAD) get `3B A1` and `42`, not the app's `E1` commands (see `protocol_docs/INDEX.md`, "Where the code and the app disagree").

| ID | Hex | Name | App colour cmd | Mic in integration | Notes |
|----|-----|------|-----|---------|-------|
| 161 | 0xA1 | Symphony (old) | `31 R G B 00 00 0F` | No | `71` power, `61 <hi> <lo> <speed> 0F` effects 100-399, query `63 12 23 36` |
| 162 | 0xA2 | Symphony_new | `46 R G B 00 00 cks` | Yes | |
| 163 | 0xA3 | Symphony_new | `3B A1` (`colour_data_v2`) | Yes | |
| 164 | 0xA4 | Symphony_new | `3B A1` | No | JSON lists `symp_mic_info`; unresolved |
| 166 | 0xA6 | Symphony_new | `3B A1` | Yes | |
| 91 | 0x5B | Strip_Controller | `E1 03` in the app (`symphonyE1`) | No | Same database row as 121 and 170, but no launcher and no panel. The integration treats it as a SIMPLE strip (`31` colour, `38` effects, candle); beta35 alone typed it as Symphony. No capture |
| 170 | 0xAA | Symphony_Line | `E1 03` in the app (`symphonyE1`) | No | App: device mic via `E1 05`. Named `IOTBT`: segment family |
| 171 | 0xAB | Symphony_Line | `E1 03` in the app | No | As 170 |
| 172 | 0xAC | Symphony_Curtain | curtain launcher | No | |
| 173 | 0xAD | Symphony_Curtain | curtain launcher | No | Named `IOTBT`: segment family (issue #83) |

### Ceiling lamps

| ID | Hex | Name | Colour | Effects | Notes |
|----|-----|------|--------|---------|-------|
| 61 | 0x3D | CeilingLamp_Segment | `3B A1` ring, `3B B1` centre panel | `E1 01` scenes, `E1 05` music | Briturn lamp (issue #184). Database `hc3` / `symphonyE1` / `wifibleSymphonyCeilingLamp`; app page `ceilingLampHomePage`. Not an IOTBT device: the segment family is set through `effect_type` alone, so colour stays on `3B` |

Two channels: main (white centre panel) and secondary (RGB ring), switched by `E0 1A 00 02 <main> <secondary>`, each byte `23` on / `24` off / `00` leave alone (`lednetwf_ble.set_channel_power`). Ordinary power stays on `3B 23` / `3B 24`. State frame (`parse_ceiling_lamp_state2`): byte 6 power, byte 10 colour type (`0F` panel, `F0` ring, `5A` both), bytes 11-13 the ring's hue/sat/value, byte 14 the panel's colour temperature, byte 15 its brightness, byte 16 the channel bits (bit 0 panel, bit 1 ring, `00` when off) and byte 8 the ring's mode (`61` static colour, `71` scene). A scene zeroes bytes 11-13, so byte 8 is what says the ring is lit by one, and then the frame's brightness bytes describe the other half and are ignored. All confirmed on hardware, issue #184.

### CCT Only

All of these take `3B B1` for white, which is what the app's CCT pages send (`buildCCTHEXCommand`). Products 9 and 28 also have a `35 B1 <cct> <bright> 00 00 00 01 cks` template (`temp_value_v2`) that the pages do not use; beta35 alone sent it.

| ID | Hex | Name |
|----|-----|------|
| 9 | 0x09 | Ceiling_CCT |
| 22 | 0x16 | Magnetic_CCT |
| 28 | 0x1C | TableLamp_CCT |
| 82 | 0x52 | Bulb_CCT |
| 98 | 0x62 | Ctrl_CCT |

### Dimmer Only

| ID | Hex | Name |
|----|-----|------|
| 23 | 0x17 | Magnetic_Dim |
| 33 | 0x21 | Bulb_Dim |
| 65 | 0x41 | Ctrl_Dim |

Brightness goes out as `3B 01` (0-100 percent) at every version. It comes back in byte 6 of the 14-byte
`81` reply on two scales, by declared state protocol: 0-127 on `wifibleBrightness` (below LED version 4,
issue #214) and the percentage on `wifibleLightStandardV2` (version 4 and up, issue #119, which answers in
an `EA 81` reply instead). `LEDNetWFDevice._dimmer_state_scale` picks between them.

### IOTBT devices

`IOTBT` is a Bluetooth name prefix, not a product. Capabilities resolve as product `0x00`; the advertised product ID (service data bytes 8-9, or `EA 81` bytes 3-4) selects the family. `0x80` is not an IOTBT product ID or status byte, and none of this is Telink mesh. Some older devices advertise under Telink's company ID `0x1102`; that says nothing about the command set.

Known families:

| Family | Power | Colour | Effects | Music |
|--------|-------|--------|---------|-------|
| "telink" = vendor curtain-light set (product 194: IOTBT812) | `71 23/24` | `E2 0B` + 16-bit word: 7-bit hue, 4-bit saturation, 5-bit value | `E0 02`, 12 (17 on 194; 73 has its own list) | `E1 05`, 8 modes |
| Curtain-light set, dual colour (product 73: IOTBTDEF) | `71 23/24` | None: warm-white and fixed-colour LEDs. Brightness via effect 1 (`E0 02 00 01 ...`) | `E0 02`, the app's 17 (IDs 1-16 and `A0`) | `E0 10` device mic, the app's 10 modes |
| Segment (products 121, 170, 173 and the `symphonyTabBarsPage` group) | `3B 23/24` | `E1 03` + `A1` entries; single LEDs `E1 0D` | `E1 01`, 77 scenes | `E1 05`, 26 modes |
| v3 (product 62: ZJ-BBLA-RGBWW, PR #101) | `71 23/24` | `E0 01 00 A1 ...` | `E0 02` (unconfirmed) | `E1 05`, 8 modes |
| E0 01 string lights (products 100, 197, 253 and the voice-control page group) | `E0 01 00 23/24` | `E0 01 00 C1 ...` | `E1 21`, 82 scenes | `EC 03`, 9 modes (not on 87, 88, 100, 195) |

E0 01 family members confirmed on hardware (`const.IOTBT_E0_PRODUCT_IDS` holds 29 IDs in all; the rest come from the app's launcher tables):

| Product | Device | Status |
|---------|--------|--------|
| 197 (0xC5) | Minetom / Aurelux string lights, also Surplife-app string lights (#126) | Confirmed on firmware 0x08 (flags2 0x2A) and firmware 43 (flags2 0x07) |
| 100 (0x64) | Surplife-app Christmas string lights (PR #129) | Confirmed by direct writes |
| 253 (0xFD) | Surplife Christmas tree star, IOTBTAF1 (#130) | Confirmed on 2.0.1-beta27 (power, colour, brightness, 27 of 42 scenes). Scenes with fx above 0x16 hidden since beta28 |
| 134 (0x86) | Dazzle Bright Christmas tree, IOTBT549 (#137) | On test. Moved from v3 in beta33 |

Detection order: a manual `CONF_IOTBT_PROTOCOL` override (`telink` / `segment` / `v3`)
wins, then the advertised product ID lists (`IOTBT_E0_PRODUCT_IDS`,
`IOTBT_V3_PRODUCT_IDS`, `IOTBT_SEGMENT_PRODUCT_IDS`), then the heuristic on
service-data `flags2` bit `0x08`. See `protocol_docs/19_iotbt_families_and_routing.md`.

Signs that an unknown IOTBT device belongs to the E0 01 family: `E0 02` effects are
ignored with no state reply, `E0 01 00 A1 ...` colour works under the `v3` override,
and the `EA 81` reply has byte 7 = `0x24` (solid) / `0x25` (scene) with the fx id in
byte 8 and speed in byte 9.

Debug logs (releases after 2.0.1-beta27): the first command of each debug session is preceded by a
`Device identity for <name>: ...` line giving both product IDs, flags2, versions, the
protocol override, the effect type and the raw service data. Advertisement parse lines
are usually absent from bug-report logs because a connected device stops advertising.

## Command Formats

### 0x31 RGB Command Variants

```
# RGB only (0x08, 0x33, 0x3C, 0xA1). The integration keeps the 9-byte form on 0x33 (issue #86).
31 {R} {G} {B} 00 00 0F [checksum]

# RGBW (0x06, 0x44, 0x48, 0x54)
31 {R} {G} {B} 00 F0 0F [checksum]
  or
31 {R} {G} {B} {W} mode persist [checksum]

# RGBCW (0x07, 0x35, 0x53)
31 {R} {G} {B} 00 00 F0 0F [checksum]
```

### 0x3B colour (v2)

```
3B A1 {hs_hi} {hs_lo} {V} 00 00 {fade x3, 10 ms units} 00 00 [checksum]
```

Bytes 7-9 are a fade time, never RGB.

### 0xE1 0x05 IOTBT music command

```
E1 05 01 {brightness} {musicType 1-26} 00 00 {sensitivity} 00 x17 A1 00 00 00 06 {6 x A1 hs_hi hs_lo V}   (54 bytes)
```

### 0xE0 "v3" Command Wrapper

```
E0 {sub} {preview} {v2 payload}     # no checksum on any E0 command
```

`E0` is the app's third-generation command prefix, **not** a Telink opcode.
`switch_led_v3` = `e001{preview}` + the entire `switch_led_v2` form proves it.
Our "IOTBT effect" command `E0 02 00 {id} {speed} {bright}` is really the app's
generic `scene_data_v3`. Full table in
`protocol_docs/19_iotbt_families_and_routing.md`.

### Packed hue+sat (0x3B colour, and everything derived from it)

```
packed  = (hue << 7) | sat          # hue 0-360, sat 0-100
byte_hi = packed >> 8               # == hue // 2 for any sat <= 100
byte_lo = packed & 0xFF             # == sat, or sat + 128 on odd hues
```

**Trap**: for saturated colours this is indistinguishable from "hue in
half-degree units, then saturation". Test a desaturated colour on an odd hue
before writing down a new encoding. This encoding turns up in the `0x3B` colour
command, the `E0 01` colour command, and every `IOTBT_SEGMENT_EFFECT_SCENES`
palette entry.

## State Response Parsing

```
81 [product_id] [power] [mode_type] [sub_mode] [value1] [R] [G] [B] [WW] [version] [CW] [colour type] [checksum]
EA 81 xx [product_id hi lo] [version] [power] [mode] [mode value] [speed] [colour type] [hs_hi hs_lo] [V] [cct] [cctV] [family tail]

power: 0x23=ON, 0x24=OFF
```

Query: `81 8A 8B 96` or `EA 81 8A 8B`. Detail: `protocol_docs/08_state_query_response_parsing.md`.

## BLE Advertisement Company IDs

| Company ID | Format | Devices |
|------------|--------|---------|
| 0x5A00-0x5AFF | ZengGe | Most LED controllers |
| 0x1102 | Telink company ID | Some older IOTBT devices |

## Mic Detection

```python
# has_builtin_mic in PRODUCT_CAPABILITIES
SIMPLE_MIC = {0x08, 0x3C, 0x48}                   # 73 <on> <sens> 0F cks
SYMPHONY_MIC = {0xA2, 0xA3, 0xA6, 0xA7, 0xA9}     # 13-byte 73
# Not flagged: 0xA1, 0xA4, 0xAA-0xAD
# IOTBT families use music effects (E1 05 / EC 03), not "Sound Reactive"
```

Sensitivity is 0-100 on the wire and is not inverted.

## File Paths

```
# Protocol docs
/home/will/source/lednetwf_ble/protocol_docs/

# Integration code
/home/will/source/lednetwf_ble/custom_components/lednetwf_ble/

# Decompiled Flutter app (blutter asm, analysis reports, tools)
/home/will/source/jadx/projects/dazzlebright/

# Decompiled app - Java sources
/home/will/source/jadx/projects/surplife/sources/sources/com/zengge/

# Decompiled app - JSON configs
/home/will/source/jadx/projects/surplife/assets/flutter_assets/packages/magichome2_home_data_provide/assets/
```
