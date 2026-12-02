# Device-Specific Notes

This document covers device-specific quirks and variations not covered in the main protocol docs.

---

## LED Curtain Lights (Product IDs 172, 173)

**Protocol**: Same as Symphony devices (hc3 category)

These are matrix/panel LED devices that display effects in a 2D grid pattern.

### Identification

| Product ID | Type | Protocol |
|------------|------|----------|
| 172 (0xAC) | symphony_curtain | curtainLightE2 |
| 173 (0xAD) | symphony_curtain | curtainLightE2 |

### Supported Matrix Sizes

| Dimensions | LEDs | Dimensions | LEDs |
|------------|------|------------|------|
| 13 × 10 | 130 | 20 × 20 | 400 |
| 15 × 17 | 255 | 20 × 28 | 560 |
| 15 × 19 | 285 | 24 × 22 | 528 |
| 15 × 24 | 360 | 30 × 15 | 450 |
| 18 × 12 | 216 | 30 × 30 | 900 |
| 20 × 13 | 260 | | |

### Commands

Use standard Symphony commands:
- **Power**: 0x3B with 0x23/0x24
- **Color**: 0x3B with mode 0xA1 (HSV)
- **Effects**: 0x38 (5-byte with checksum, 1-31 inverted speed)
- **State**: 0x81 query

### Effects

Same effects as Symphony devices (Scene 1-44, Build 1-300). Effects render on 2D matrix instead of linear strip.

### NOT Supported (in this integration)

- Text display
- Image gallery
- DIY animations
- Multi-panel splicing

---

## Ring Lights / Fill Lights (Product ID 0x1D)

See [06_effect_commands.md](06_effect_commands.md) Format A.

**Key difference**: 4-byte effect command with NO checksum.

---

## Legacy RGB Controllers (0x33, 0x06, 0x04)

See [06_effect_commands.md](06_effect_commands.md) Format E.

**Key differences**:
- Use 0x61 command for effects (not 0x38)
- Speed is 1-31 inverted (same as Symphony)
- Only 20 simple effects (IDs 37-56)

---

## Music-Reactive Strips (0x56, 0x80)

See [06_effect_commands.md](06_effect_commands.md) Format D.

**Key difference**: Use 0x42 opcode instead of 0x38 for effects.

---

## CCT-Only Devices (0x52, 0x09, 0x1C)

No effect support. Use:
- 0x35 command for CCT control
- 0x3B with mode 0xB1 for Symphony-style CCT

---

## Product ID Quick Reference

### Symphony Family (Addressable LEDs)
- 0xA1-0xA9 (161-169): Mini RGB Symphony controllers
- 0xAA-0xAB (170-171): Symphony strips
- 0xAC-0xAD (172-173): LED curtain lights
- 0x08 (8): Mini RGB with mic

### Standard RGB
- 0x33 (51): Mini RGB
- 0x06 (6): Mini RGBW
- 0x04 (4): RGBW UFO
- 0x44 (68): RGBW Bulb

### Addressable Strips
- 0x1D (29): Fill Light / Ring Light
- 0x54, 0x55: LED strips
- 0x56, 0x80: Music strips
- 0x5B: Strip controller

### CCT / Dimmer
- 0x52 (82): CCT Bulb
- 0x41 (65): Dimmer
- 0x09, 0x1C: CCT controllers

### Switches
- 0x93-0x97: Various switch devices

---

**For detailed command formats, see [06_effect_commands.md](06_effect_commands.md)**

## IOTBT E0 01 string lights (products 0xC5, 0x64, 0xFD; issues #126, #130)

Minetom IR + Bluetooth Christmas String Lights (`IOTBT6E0`, Aurelux app). Advertises
service data `5B 07 <mac> 00 C5 42 08 01 2A` (status byte 0x5B, flags2 0x2A, so the
flags2 segment heuristic would wrongly pick the segment command set; the product ID
takes precedence). Product 197 is not in the vendor `ble_devices.json`.

A second product 197 device was tested on 2.0.1-beta26 (issue #126): string lights sold
with the Surplife app (`IOTBT26B`, `IOTBT499`), firmware 43, ble_version 7, flags2 0x07.
Power, `C1` colour and the `E1 21` scenes work there with no override, so routing on
the product ID alone holds across both firmwares.

Product 100 (0x64), Christmas string lights sold with the Surplife app, uses the same
commands. It advertises service data `5B 07 <mac> 00 64 26 05 01 05` (flags2 0x05, so
the heuristic would pick Telink, where only power works). Confirmed by writing the
payloads below directly and reading the state back with `EA 81 8A 8B`. The JSON reply's
payload was `EA 81 00 00 64 05 <23 on | 24 off> <71 scene | A3 solid> <fx> <speed> 00
<hue/2> <sat> <V> ...`, with the fx and speed bytes matching the scene just sent.

Product 253 (0xFD), a Surplife Christmas tree star (`IOTBTAF1`, about 30 pixels, issue
#130), uses the same commands. Its state reply is `EA 81 00 00 FD 07 <23 on | 24 off>
<25 scene | 24 solid> <fx> <speed> 00 <hue/2> <sat> <V> ...`, the same layout as product
197; `E0 02 00 <id> <speed> <bright>` effects are ignored. A tester on 2.0.1-beta27
confirmed `E0 01 00 23/24` power, `C1` colour and brightness, and 27 of the 42 `E1 21`
scenes. The 15 scenes that do nothing on the star (2, 6, 7, 8, 9, 10, 12, 16, 18, 23,
29, 32, 37, 38, 40) are exactly the ones whose fx byte is 0x19 or above; every scene
with fx 0x16 or below works. The star echoes the unsupported fx in its state reply
anyway. Those scenes are hidden from the star's effect list
(`const.IOTBT_E0_MAX_FX_BY_PRODUCT`, turned into scene IDs by
`protocol.iotbt_e0_hidden_scenes`). IR remote presses reported fx ids 0x03,
0x05, 0x06, 0x07, 0x09 and 0x0A (0x03, 0x05, 0x06 and 0x07 are not used by the 42 named
scenes). Dimming a running scene from the IR remote does not change any byte of the
`EA 81` reply, so scene brightness cannot be read back.

Transport is the standard wrapper with cmd_family 0x0A. Payloads (after the 8-byte header):

| Action | Payload |
|---|---|
| Power | `E0 01 00 23` (on) / `E0 01 00 24` (off) + 10 zero bytes |
| Solid colour | `E0 01 00 C1 <hue/2> <sat or hue bit 0 << 7> <V> <CT> <W> 00 00 14 00 00` |
| Multi-colour static | `EC 07 00 <bright 01-64> <count> <count x 5-byte colour>` (not implemented; state then reports mode 0x24) |
| Scene | `E1 21 00 <bright> <fx> <dir> <opt1> <opt2> <speed> 00 <5-byte bg> <count> <count x 5-byte colour>` |
| Music mode (device mic) | `EC 03 <micOpen> <bright> <mode 01-09> <afterglow> <sensitivity> <count> <count x 5-byte colour>` (from the app, not captured) |

**Scenes 43-82 and the vendor app's field names.** The Dazzle Bright app (a Surplife
white label) builds `E1 21` in `buildCustomModeHEXCommand` as
`E1 21 <preview> <bright> <type> <otherMode> <direction> <density> <speed> <rotate> <bg> <n> <colours>`,
so the capture's dir/opt1/opt2 are otherMode/direction/density. Its 73-scene
`SymphonyControl.tabList` shares 33 scenes with the 42 captured ones: 31 come out byte
for byte identical, and Astral Summit and Meteoric Crest differ only in otherMode
(capture `00`, app `02`; the captured value is kept). The other 40 app scenes are IDs
43-82, built from the app's data and not captured from a device. Scenes 16-24 are
Aurelux-only. Per-product lists in the app: product 224 drops fx 1, 3, 7 and 16
(`const.IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT`), and products 231/232 use a separate
73-scene table (`protocol.IOTBT_E0_SCENES_JUNXIN`). None of 224, 231, 232 has been
confirmed on hardware.

**Music modes.** `EC 03` is the app's `buildMusicModeHEXCommand`; its caller names the
arguments micOpen, allBrightness, cmdMusicModeType, remnantLightOpen and sensitivity.
Modes: 1 sync breath, 2 async breath, 3 gradient, 4 jump, 5 strobe, 6 background colour
flicker, 7 columnar rhythm, 8 water, 9 spectrum. The integration sends micOpen `01`,
afterglow `00`, the speed slider as sensitivity (default 50) and the six default colours
of the app's music page (red, yellow, green, cyan, blue, magenta). The micOpen value,
the colour list and whether every product accepts all nine modes are assumptions: the
command has not been captured or tested on a device. This family is never sent the
`E1 05` music command. In the app `EC 03` belongs to the voiceControlIIPage and
voiceControlSymphonyPage pages; the voiceControlPage products (87, 88, 100, 195) use
`E1 24` instead, which is not implemented, so they are not offered the music modes
(`const.IOTBT_E0_NO_EC03_MUSIC_PRODUCT_IDS`).

Brightness is the V byte of the colour tuple. The 42 captured scene payloads are stored verbatim
(`protocol.IOTBT_E0_SCENES`) apart from byte 3, which the integration replaces with the
requested brightness (`0x01`-`0x64`; the captures all have `0x64`). The #126 capture
notes label byte 3 as overall brightness; the effect is not yet confirmed by eye. Since
2.0.1-beta29 byte 8 carries the speed slider value (`0x01`-`0x64`, higher is faster;
the captures all have `0x50`), so moving the slider resends the scene at the new speed.
The speed byte position is confirmed: a tester on product 197 (firmware 43)
sent `E1 21` frames with different speed values, the state reply echoed each one, and
`0xC8` (above the app's maximum of `0x64`) was accepted and visibly faster. The
dir/opt1/opt2 bytes are still unconfirmed.

State notifications arrive as JSON-wrapped `EA 81` frames. The integration does not
parse them for this family yet, so IR remote and app changes are not reflected in Home
Assistant. Observed layout:

`EA 81 00 00 <product> <fw> <23 on | 24 off> <mode> <fx> <speed> 00 <hue/2> <sat> <V> ...`

| Product | Mode byte, solid colour | Mode byte, scene |
|---|---|---|
| 197 (0xC5) | `0x24` (fx byte `0x14` solid, `0x01` multi-colour static) | `0x25` |
| 253 (0xFD) | `0x24` | `0x25` |
| 100 (0x64) | `0xA3` | `0x71` |

Other findings reported by the product 197 (firmware 43) tester, by eye on the lights:

- `E0 01 00 A1 ...` (the v3 colour form) sets a solid colour as well as `C1`.
- The `E1 21` and `EC 07` colour list is a palette, not a bulb map. Padding the list
  with "off" entries does not address individual bulbs; the controller scatters the
  palette along the string.
- Animations repeat per section of the string. No segment setting has been found.
- No effect on this product: `E0 02` effects, the `E1 03` / `E1 01` segment commands,
  and the `52 5A 5B` custom query (no reply).
