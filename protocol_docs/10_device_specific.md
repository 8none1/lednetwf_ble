# Device-Specific Notes

This document covers device-specific quirks and variations not covered in the main protocol docs.

---

## LED Curtain Lights (Product IDs 172, 173 and the curtain launcher group)

Curtain lights are matrix devices. In the vendor app the curtain launcher covers products 97, 111, 112, 113, 117, 123, 136, 137, 138, 172, 173, 179, 194, 199, 230, 234, 235, 236 and a number of launcher-only IDs. The database protocol is `curtainLightE2`.

**The command set depends on how the device is named and on the product**, not on the "curtain" label:

| Device | Commands | Evidence |
|---|---|---|
| Named `LEDnetWF...`, product 172 or 173 | Symphony controller commands: `3B` power and colour, `42` effects | `PRODUCT_CAPABILITIES`. Not confirmed on a curtain. |
| Named `IOTBT...`, product 194 (IOTBT812, IOTBT925) | Curtain-light set: `71` power, `E2 0B` colour, `E0 02` effects 1-17 | Capture `pcap/surplife.pcapng` |
| Named `IOTBT...`, product 173 (IOTBT6BA) | Segment family: `E1 03` colour, `E1 01` scenes | Capture, issue #83 |

See [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md). Other curtain-launcher products named `IOTBT` fall back to the `flags2` heuristic, and the **IOTBT protocol** option is the fix when the heuristic is wrong.

An earlier version of this section said curtain lights use `38` effects with inverted speed and the Symphony Scene / Build effect names. Neither is what the integration sends.

### Supported Matrix Sizes

| Dimensions | LEDs | Dimensions | LEDs |
|------------|------|------------|------|
| 13 x 10 | 130 | 20 x 20 | 400 |
| 15 x 17 | 255 | 20 x 28 | 560 |
| 15 x 19 | 285 | 24 x 22 | 528 |
| 15 x 24 | 360 | 30 x 15 | 450 |
| 18 x 12 | 216 | 30 x 30 | 900 |
| 20 x 13 | 260 | | |

### Not supported

Text display, image gallery, DIY animations, multi-panel splicing, and the app's curtain music modes (`E2` family, 14 modes).

---

## Ring Lights / Fill Lights (Product ID 0x1D)

See [06_effect_commands.md](06_effect_commands.md) Format A.

**Key difference**: 4-byte effect command with NO checksum.

---

## Legacy RGB Controllers (0x33, 0x06, 0x04)

See [06_effect_commands.md](06_effect_commands.md) Format E.

**Key differences**:
- Use the `61` command for effects, or `38` / `E0 02` on newer firmware
- Speed is inverted 1-31 for `61` and `38`
- 20 simple effects (IDs 37-56)

---

## Music-Reactive Strips (0x56, 0x80)

See [06_effect_commands.md](06_effect_commands.md) Format D.

**Key difference**: Use 0x42 opcode instead of 0x38 for effects.

---

## CCT-Only Devices (0x52, 0x09, 0x1C)

No effect support. White is `3B B1` on all of them, which is what the app's CCT pages send (**[asm]** `buildCCTHEXCommand`). Products 9, 28 and 55 also have a `35 B1 <cct> <bright> 00 00 00 01 cks` template in the database, which the control pages do not use; see [05_basic_commands.md](05_basic_commands.md).

---

## Product ID Quick Reference

### Symphony Family (Addressable LEDs)
- 0xA1-0xA9 (161-169): Mini RGB Symphony controllers
- 0xAA-0xAB (170-171): Symphony strips
- 0xAC-0xAD (172-173): LED curtain lights

### Standard RGB
- 0x08 (8), 0x3C (60): Mini RGB with microphone (not a Symphony device)
- 0x33 (51): Mini RGB
- 0x06 (6): Mini RGBW
- 0x04 (4): RGBW UFO
- 0x44 (68): RGBW Bulb

### Addressable Strips
- 0x1D (29), 0x53 (83): Fill Light / Ring Light
- 0x56 (86), 0x80 (128): Music strips. Product 0x80 is a strip controller and has nothing to do with `IOTBT` devices.

### Other
- 0x54 (84): RGBW downlight. **[json]** `scene_data` (`61`) only, `71` power, `31 R G B 00 F0 0F` colour, no candle function. Integration note: the integration sends `38` effects and offers Candle Mode on 0x54, an entry copied from the v1 integration's `model_0x54.py`. v1 chose its model from manufacturer data byte 0, not from the product ID, and the device behind that model in issue #24 is product 0x08. No product 0x54 capture exists.
- 0x5B (91): **[db]** `hc3`, `symphonyE1`, `wifibleSymphony`, IC settings, no launcher and no panel in this app build: the same database row as 121 and 170. Integration note: the integration treats 0x5B as a SIMPLE strip with `38` effects and Candle Mode (copied from v1's `model_0x5b.py` in the same way as 0x54). 2.0.1-beta35 alone typed it as a Symphony controller; that was reverted because the database's commands for 91 are the `E1` set, not `42` / `41`, and the app's page for 91 cannot be read. No 0x5B capture exists.

### CCT / Dimmer
- 0x52 (82): CCT Bulb
- 0x41 (65): Dimmer
- 0x09, 0x1C: CCT controllers

### Switches
- 0x93-0x97: Various switch devices

---

**For detailed command formats, see [06_effect_commands.md](06_effect_commands.md)**

## IOTBT E0 01 string lights (products 0xC5, 0x64, 0xFD; issues #126, #130)

Command layouts and field names for this family are in [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md) and [20_scene_and_music_commands.md](20_scene_and_music_commands.md). This section keeps the device notes and test reports.

Minetom IR + Bluetooth Christmas String Lights (`IOTBT6E0`, Aurelux app). Advertises
service data `5B 07 <mac> 00 C5 42 08 01 2A` (first byte 0x5B, flags2 0x2A, so the
flags2 segment heuristic would wrongly pick the segment command set; the product ID
takes precedence). Product 197 is not in the vendor `ble_devices.json`.

A second product 197 device was tested on 2.0.1-beta26 (issue #126): string lights sold
with the Surplife app (`IOTBT26B`, `IOTBT499`), firmware 43, ble_version 7, flags2 0x07.
Power, `C1` colour and the `E1 21` scenes work there with no override, so routing on
the product ID alone holds across both firmwares.

Product 100 (0x64), Christmas string lights sold with the Surplife app, uses the same
commands. It advertises service data `5B 07 <mac> 00 64 26 05 01 05` (flags2 0x05, so
the heuristic would pick the curtain-light set, where only power works). Confirmed by writing the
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
| Solid colour | `E0 01 00 C1 <hs_hi> <hs_lo> <V> <cct> <cctV> 00 00 14 00 00` (packed hue and saturation; `00 00 14` is the fade field) |
| Multi-colour static | `EC 07 00 <bright 01-64> <count> <count x 5-byte colour>` (the five app presets, products 134 and 197 only, see doc 20; state then reports mode 0x24 with fx byte 0x01) |
| Scene | `E1 21 00 <bright> <type> <otherMode> <direction> <density> <speed> <rotate> <5-byte bg> <count> <count x 5-byte colour>` |
| White (products 88, 134) | `E0 01 00 C1 00 00 00 00 <cctV> 00 00 14 00 00` (the colour command with V 0 and the white level in cctV; from the app, not captured) |
| Music mode (device mic) | `EC 03 <micOpen> <bright> <mode 01-09> <afterglow> <sensitivity> <count> <count x 5-byte colour>` (from the app, not captured) |
| Music mode (device mic), products 87, 88, 100, 195, 253, 514 | `E1 24 <isOpen> <bright> <performMode> <otherMode> <direction> <sensitivity> 00 x16 <pointMode> <5-byte bg> <count> <count x 5-byte colour>` (from the app, not captured) |

**Scenes 43-82 and the vendor app's field names.** The Dazzle Bright app (a Surplife
white label) builds `E1 21` in `buildCustomModeHEXCommand` as
`E1 21 <preview> <bright> <type> <otherMode> <direction> <density> <speed> <rotate> <bg> <n> <colours>`,
so the bytes first noted from the capture as dir/opt1/opt2 are otherMode/direction/density. Its 73-scene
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
`E1 05` music command. In the app `EC 03` belongs to the voiceControlIIPage page only.
The voiceControlPage products (87, 88, 100, 195) and the voiceControlSymphonyPage
products (253, 514) send `E1 24` instead, each page with its own mode list, and are
offered those modes in place of the `EC 03` ones (since the release after 2.0.1-beta35; layout and lists
in [20_scene_and_music_commands.md](20_scene_and_music_commands.md)).

**Product 100's own scene list.** In the app, products 87, 88, 100 and 195 open
voiceControlPage, which shows `SymphonyControl.defaultList` and not the 73-scene list
above. Since the release after 2.0.1-beta35 those four products are offered that list (40 scenes on 100,
24 on 195, 43 on 87 and 88). Product 100 was confirmed on the captured templates before
the change; seven scenes of its own list are byte-identical to one of those templates
and keep their old names (Halloween 2, Forest Day, Birthday, Science, Rainbow Water,
Quality Stroke, Trend). The rest of the list has not been seen on a device.

Brightness is the V byte of the colour tuple. The 42 captured scene payloads are stored verbatim
(`protocol.IOTBT_E0_SCENES`) apart from byte 3, which the integration replaces with the
requested brightness (`0x01`-`0x64`; the captures all have `0x64`). The #126 capture
notes label byte 3 as overall brightness; the effect is not yet confirmed by eye. Since
2.0.1-beta29 byte 8 carries the speed slider value (`0x01`-`0x64`, higher is faster;
the captures all have `0x50`), so moving the slider resends the scene at the new speed.
Since the release after 2.0.1-beta35 selecting a scene sends the preset's own speed (the captured `0x50`
for most) and moves the slider there; before that every scene started at the slider
value, 50 by default.
The speed byte position is confirmed: a tester on product 197 (firmware 43)
sent `E1 21` frames with different speed values, the state reply echoed each one, and
`0xC8` (above the app's maximum of `0x64`) was accepted and visibly faster. The
otherMode, direction and density bytes are named from the app and have not been varied on a device.

State notifications arrive as JSON-wrapped `EA 81` frames. On products 197, 253 and
100 the integration reads power, solid colour and brightness, scene speed and whether a
scene or multi-colour preset is running, so IR remote and app changes show up in Home
Assistant. A frame within 2 s of our own command is the reply to that command and is
dropped (it carries the state from before the command). Other products of
the family read power and the product ID only. Details in doc 08. Observed layout
(full layout, including the point count and shape bitmask in the tail, in
[08_state_query_response_parsing.md](08_state_query_response_parsing.md)):

`EA 81 00 <product hi> <product lo> <version> <23 on | 24 off> <mode> <type> <speed> 00 <hs_hi> <hs_lo> <V> ...`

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

## IOTBT dual-colour string light (product 0x49)

Starway SW-LSL-80-800 outdoor string light (`IOTBTDEF`, Surplife app, radio remote). Warm-white LEDs plus fixed-colour LEDs; there is no colour to choose. Power and the `E0 02` effects (the app's IDs 1-16 and `A0`) work; every colour and white command tried is ignored, so the integration offers brightness and effects only, and sends effect 1 (warm white) for a brightness change. Test results and what each effect does are in [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md#dual-colour-lights-product-73); the `EA 81` mode `0x70` layout is in [08_state_query_response_parsing.md](08_state_query_response_parsing.md).
