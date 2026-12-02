# State Queries and State Frames

**Updated**: 2 December 2026

There are two state frame formats. The vendor app calls them V1 and V2.

| Format | Query | Reply starts | Used by |
|---|---|---|---|
| V1 | `81 8A 8B 96` | `81` | Older and simple devices, Symphony controllers |
| V2 | `EA 81 8A 8B` | `EA 81` | Every `IOTBT` family. In the app also newer firmware of many other products. |

Either reply can arrive wrapped in a JSON string, see [04_connection_transport.md](04_connection_transport.md). Never strip the `EA`: the first bytes identify the format.

Evidence labels: **[asm]** blutter disassembly of the Dazzle Bright app (`state_protocol_lib/parser/default_state_prootocol_parser.dart` and the mixin bodies in `libapp.so`), **[java]** jadx output of the older Android apps, **[capture]** a frame from a real device, **[inferred]** reasoned.

---

## V1: the `0x81` frame

### Query

```
81 8A 8B 96
```

`96` is the checksum (`(0x81 + 0x8A + 0x8B) AND 0xFF`). Older versions of these docs gave `40`, which is wrong. **[json]** template `state_upload` = `818A8B96`. Sent with cmdId `0x0A`.

### Reply (14 bytes)

| Byte | Field | Notes |
|---|---|---|
| 0 | `81` | |
| 1 | **Product ID** (8-bit) | **[asm]** `parserWifiBleV1LightStandardState`. **[capture]** 0xA3, 0x27, 0x33, 0x08. Older docs and the docstring of `parse_state_response` call this byte "mode". |
| 2 | Power | `23` on, anything else off |
| 3 | Mode type | See below |
| 4 | Sub-mode | Depends on the device type, see below |
| 5 | Value 1 | White brightness 0-100 in white mode. Effect speed on SIMPLE devices. |
| 6-8 | R, G, B | 0-255 |
| 9 | Warm white | 0-255 |
| 10 | Version | The app's `ledVersion`. **Not brightness.** |
| 11 | Cool white | 0-255 |
| 12 | Colour type | `F0` colour, `0F` white, `5A` colour and white together **[asm]**. Not reliable on every product, see below. |
| 13 | Checksum | Sum of bytes 0-12 AND 0xFF |

The advertisement of a BLE v5 or v6 device carries bytes 2-12 of this frame ([02_manufacturer_data.md](02_manufacturer_data.md)). **[asm]** `convertCompleteWifiBleV1StateData` rebuilds a frame from an advert as `81 <product> <11 state bytes> 00`.

The integration uses byte 1 to learn the product ID when no advert has been seen (`_adopt_product_id_from_state`). Byte 1 is 8 bits. An `IOTBT` device can have a 16-bit product ID (the app's launchers list 257 to 641), and then byte 1 is the low byte: 595 (`0x0253`) reads as 83. For an `IOTBT` name the integration does not take the values 83, 86, 87, 88, 100, 104, 105 and 107 from this byte, because each is the low byte of a launcher-listed 16-bit ID (595, 598, 599, 600, 612, 616, 617, 619) and would select a command family. Those wait for the advert or an `EA 81` reply.

**Effect mode on Symphony controllers.** Product 0xA1 runs effects by 16-bit number (100-399), which the one effect byte of this frame cannot name, so the integration keeps the effect that was set. For 0xA2 and later the integration reads byte 5 in effect mode as a 1-31 speed times 3, while the `42` command carries the speed as 0-100. The app has no state parser for products 162-166 and no effect-mode reply has been captured, so that scale is **[inferred]** and may be wrong; one `81` reply from an 0xA3 after `42 05 3C 64` would settle it.

### Mode type (byte 3)

| Value | Meaning |
|---|---|
| `61` | Static colour or white |
| `62`, `5D` | Sound reactive (built-in microphone) |
| `25` | Effect running, on Symphony and addressable devices. The effect ID is in byte 4. |
| `25`-`38` (37-56) | Effect running, on SIMPLE devices. Byte 3 **is** the effect ID. |

The last two rows overlap: effect 37 is `0x25`. The device type decides which reading applies. The parsers take a `simple_effects` flag from the caller (issue #99).

### SIMPLE devices (issue #99 capture, product 0x08)

| Byte | Solid colour | Effect running |
|---|---|---|
| 3 | `61` | Effect ID 37-56 |
| 4 | Echo of the power state (`23`/`24`) | Echo of the power state |
| 5 | Effect speed, kept from the last effect | **Effect speed** |
| 6-8 | The solid colour, scaled by brightness | The colour the effect shows at that instant |

Example frames, checksums verified:

```
81 08 23 61 23 10 6B FD 02 00 03 00 F0 9D   solid colour
81 08 23 25 23 10 57 FF 03 00 03 00 F0 50   effect 37 running
```

- Brightness is **not reported** while an effect runs. Keep the last commanded value.
- In solid colour mode, brightness is the HSV value of the reported RGB.
- Byte 5 echoes the speed byte that was sent. For `61` and `38` effects that byte is the inverted 1-31 scale. For `E0 02` effects (`scene_data_v3`) the byte is read as a percentage; what such firmware reports has not been captured. See "Speed scales" in [06_effect_commands.md](06_effect_commands.md).

### Symphony and other devices

Sub-mode (byte 4) when the mode type is `61`:

| Value | Meaning |
|---|---|
| `F0` | RGB |
| `0F` | White / CCT. Brightness = byte 5 (0-100). |
| `01` | RGB (variant) |
| `0B` | Music (treated as RGB) |

In effect mode (`25`) on these devices the integration reads the effect ID from byte 4, brightness from byte 6 (0-100) and speed from byte 7.

### Byte 12 by product

| Device | Observed | Meaning |
|---|---|---|
| Product 0x08, issue #99 | `F0` in solid colour and while an effect runs | Constant, not a mode flag |
| Product 0x53 ring light (v1 integration) | varies | LED count |
| Product 0x27, BLE v5, fw 14.01 (PR #104) | `F0` RGB, `0F` white, `5A` in between | Colour type. Byte 4 is `16` and byte 5 a constant `0F` on this firmware. |
| Product 0xA3 | frames end `5A` | |

The app treats `5A` as a steady state, "colour and white both on" **[asm]**. Older notes described `5A` as a transitional value seen while fading. The integration only decodes byte 12 on product 0x27.

### White state in the app **[asm]**

The app's V1 parser derives white state from the two white levels: `cct% = CW / (WW + CW) x 100` and `brightness% = (WW + CW) / 255 x 100`. The integration reads byte 5 as the white brightness and byte 9 as the temperature, which matches devices driven with `3B B1`. For SIMPLE RGBCW devices, which are driven with white levels in the `31` command, the app's formulas are the better fit. Not checked against a capture. Open item.

### Products with no V1 parser in the Flutter app

`wifibleRGBSymphony` (161), `wifibleNewRGBSymphony` (162, 163, 164, 166), `wifibleLightStandardV1_1` (9, 28) and `wifibleChristmasLight` (16, 26) have no parser in the Dazzle Bright build **[asm]**. Nothing in that app confirms or refutes the layouts used for those products. Products 0, 29, 39 and 253 have no database row.

---

## V2: the `EA 81` frame

### Query

```
EA 81 8A 8B
```

No checksum. **[json]** template `state_upload_v2`. Sent with cmdId `0x0A`. The integration sends this query to `IOTBT` devices only.

### Common layout **[asm]**

`parserWifiBleV2DeviceInfoStateData`, `parserWifiBleV1PowerState`, `parserWifiBleV2ModeState`, `parserWifiBleV2ColorCCTStateData`.

| Byte | Field | Notes |
|---|---|---|
| 0-1 | `EA 81` | |
| 2 | Not read by the app | `00` and `01` seen in captures |
| 3-4 | **Product ID**, big-endian | Not a mesh address. No mask: product IDs above `0x7FFF` exist. |
| 5 | **Version** | The app's `ledVersion`, the same value as service data byte 11. Not the mode. |
| 6 | Power | `23` on |
| 7 | Mode | Stored raw by the app. The meaning depends on the family, see below. |
| 8 | Mode value | Effect or scene engine ID |
| 9 | Speed | |
| 10 | Colour type | `F0` colour, `0F` white, `5A` colour and white. `00` on the E0 01 family. |
| 11-12 | Hue and saturation | `hue = (b11 << 1) OR (b12 >> 7)`, `sat = b12 AND 0x7F`. The same `(hue << 7) OR sat` packing as the colour commands. |
| 13 | Colour value | 0-100 |
| 14 | Colour temperature | 0-100 |
| 15 | White brightness | 0-100 |
| 16+ | Family tail | See below |

The app splits the frame into a head (`data[0:7]`) and a content array (`data[6:]`), so app content index `c` is frame byte `c + 6`. The 25-byte state array in the advert of a BLE v6+ device is that content array ([02_manufacturer_data.md](02_manufacturer_data.md)).

Checked against an IOTBTC68 capture (`tests/test_iotbt_segment_state2.py`):

```
ea 81 01 00 aa 0a | 23 25 6f 32 f0 70 e4 64 00 64 | 05 00 3c ff ff ff ff 01 00 00 00
```

Product `0x00AA` (170), version `0x0A`, on, mode `25`, mode value `6F`, speed 50, colour type `F0`, hue 225 saturation 100, value 100, cct 0, white brightness 100, then 5 segments and 60 LEDs.

History: these docs once labelled bytes 3-4 a "mesh address" with a `0x7FFF` mask, and byte 5 the mode. Both came from jadx substituting the constant `MeshAddress.ALL_NODES_ADDRESS` for a plain `0xFFFF` in `DeviceState2.java`. Corrected in the code in 2.0.1-beta33.

### Mode bytes by family **[capture]**

| Family / product | Byte 7 | Byte 8 |
|---|---|---|
| Curtain-light set, product 194 | `66` static colour, `67` effect | Effect ID 1-17 |
| Segment, products 170 and 173 | `24` static colour, `25` white or scene | `01` for static colour. With `25`: `6F` white mode, otherwise the scene's `performMode`. |
| E0 01, products 197 and 253 | `24` solid colour, `25` scene | With `24`: `14` solid, `01` multi-colour static. With `25`: the scene type. |
| E0 01, product 100 | `A3` solid colour, `71` scene | Scene type |

The app never interprets byte 7 for the E0 01 family **[asm]**, so the values are firmware behaviour and stay keyed by product.

### Tails by state protocol **[asm]**

| State protocol | Products (examples) | Byte | Field |
|---|---|---|---|
| `wifibleSymphony` | segment family: 83, 86, 121, 170, 171 | 16 | Read and dropped by the app. Segment count in the issue #83 capture **[capture]**. |
| | | 17-18 | **LED count**, big-endian |
| | | 19-22 | Scene default parameters (u32) |
| | | 23 | Light part |
| `wifibleSymphonyCurtainLight` | 97, 111, 172, 173, 194 | 16 | Read and dropped |
| | | 17-18 | **LED count** |
| | | 22 | Flash state |
| `wifibleCarrierWaveSymphony` | E0 01 family: 87, 88, 100, 132, 134, 197 | 16-18 | Read and dropped |
| | | 19-22 | Fixture shape bitmask (u32), `1 << SymphonyControlSceneType` (0 lightStrip, 1 lightPipe, 2 lightTree, 3 lightExplosiveStar, ...). Only when the content is 21 bytes or more. |
| | | 25-26 | **Point count** (LED count), big-endian |
| `wifibleLightStandardV2` | v3 family: 62 | 16 | Wiring |
| | | 17 | Countdown flag, bit 0 |
| `wifibleSymphonyCeilingLamp` | 61 | 16 | Bit 0 main power, bit 1 secondary power |
| | | 17-18 | LED count |

The CarrierWave tail has not been checked against a device. Product 253 has no database row, so its use of this layout is **[inferred]** from captures.

### What the integration reads

| Family | Read from `EA 81` |
|---|---|
| All `IOTBT` | Power (byte 6). Product ID (bytes 3-4), when no advert has given one. |
| Segment | Segment count (16), LEDs per segment (17-18), white mode and white brightness (15), scene speed (9) |
| E0 01, curtain-light, v3 | Nothing else. Changes made with a remote or the app are not followed, apart from power. |

Segment colour bytes (11-13) are not applied: the bytes lag by one command **[capture]** (issue #114), so applying them would make the colour picker jump back. The scene is not mapped back to a name, because several scenes share a `performMode`.

Dimming a running scene with the IR remote changes no byte of the E0 01 reply **[capture]** (issue #130).

---

## Timing

- A state reply lags its command by 100-200 ms (products 0xA3 and 0x1D). Replies that arrive within 0.5 s of the last command are held, and only the newest is applied once commands stop (`STATE_SETTLE_SECONDS`). Replies to an explicit query are never held.
- Colour commands are sent without response. Do not send a `3B 01` brightness command straight after a `31` colour command: the brightness command rescales the colour the device still holds. Put the brightness into the RGB of the `31` command instead.

## Open items

- White state read-back on SIMPLE RGBCW devices (see "White state in the app").
- Parsing the E0 01 family's `EA 81` frame: speed, colour, white, point count and the shape bitmask. Needs one full-length reply from a product 197 and a product 253 first.
- Applying the LED count from bytes 17-18 for curtain and ceiling-lamp products.
- Whether a ring light or fill light (products 0x53, 0x1D) answers `EA 81 8A 8B`.
- The curtain-light family's mode values `66`/`67` appear nowhere in the Flutter app's parser.
