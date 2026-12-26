# State Queries and State Frames

**Updated**: 5 December 2026 (command audit against Dazzle Bright and ZENGGE)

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
| 4 | Sub-mode | Depends on the device type, see below. On SIMPLE controllers and bulbs: colour order (high nibble) and wiring type (low nibble), not a mode. |
| 5 | Value 1 | White brightness 0-100 in white mode. Effect speed on SIMPLE devices. |
| 6-8 | R, G, B | 0-255 |
| 9 | Warm white | 0-255 |
| 10 | Version | The app's `ledVersion`. **Not brightness.** |
| 11 | Cool white | 0-255 |
| 12 | Colour type | `F0` colour, `0F` white, `5A` colour and white together **[asm]**. Not reliable on every product, see below. |
| 13 | Checksum | Sum of bytes 0-12 AND 0xFF |

The advertisement of a BLE v5 or v6 device carries bytes 2-12 of this frame ([02_manufacturer_data.md](02_manufacturer_data.md)). **[asm]** `convertCompleteWifiBleV1StateData` rebuilds a frame from an advert as `81 <product> <11 state bytes> 00`.

The integration uses byte 1 to learn the product ID when no advert has been seen (`_adopt_product_id_from_state`). Byte 1 is 8 bits. An `IOTBT` device can have a 16-bit product ID (the app's launchers list 257 to 641), and then byte 1 is the low byte: 595 (`0x0253`) reads as 83. For an `IOTBT` name the integration does not take the values 83, 86, 87, 88, 100, 104, 105 and 107 from this byte, because each is the low byte of a launcher-listed 16-bit ID (595, 598, 599, 600, 612, 616, 617, 619) and would select a command family. Those wait for the advert or an `EA 81` reply.

**Effect mode on Symphony controllers.** Product 0xA1 runs effects by 16-bit number (100-399). **[java]** ZENGGE reads the 0xA1 mode as 16 bits from bytes 3-4 (`RGBSymphonyDeviceInfo.java:109-115`, `(b3 << 8) OR b4`), and a static colour is `0x0061`, so a static frame is `81 A1 23 00 61 ...`. What a running effect shows there is not captured, and the app does not decode it. The integration keeps the effect that was set. For the `42` products (0xA2 and later), byte 5 in effect mode echoes the 0-100 speed exactly as sent and byte 6 the brightness **[device: 0xA3, 2 Dec 2026, `42 05 5A 4E` drew `81 A3 23 25 05 5A 4E ...`]**. 0xA1's scale is not captured.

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
| 4 | Colour order and wiring (`23` here) | Colour order and wiring |
| 5 | Effect speed, kept from the last effect | **Effect speed** |
| 6-8 | The solid colour, scaled by brightness | The colour the effect shows at that instant |

Example frames, checksums verified:

```
81 08 23 61 23 10 6B FD 02 00 03 00 F0 9D   solid colour
81 08 23 25 23 10 57 FF 03 00 03 00 F0 50   effect 37 running
```

- Byte 4 is the colour order in the high nibble and the wiring type in the low nibble **[java]** ZENGGE `Ctrl_Mini_RGBCW_0x07.java:269-272`, and the same nibble split on 0x06, 0x08 and 0x33. Dazzle Bright's V1 parser does not read byte 4 **[asm]**. Older notes (and comments in `device.py`) called the `23` an echo of the power state; that it equals the power byte in this capture is a coincidence **[inferred]**.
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

On the Symphony controllers 0xA1-0xA9, bytes 11-12 are the LED count, big-endian, not the cool white level and the colour type **[java]** (ZENGGE `RGBSymphonyDeviceInfo.java`). That is why byte 12 of an 0xA3 frame does not follow the colour mode.

### Byte 12 by product

| Device | Observed | Meaning |
|---|---|---|
| Product 0x08, issue #99 | `F0` in solid colour and while an effect runs | Constant, not a mode flag |
| Product 0x53 ring light (v1 integration) | varies | LED count |
| Product 0x27, BLE v5, fw 14.01 (PR #104) | `F0` RGB, `0F` white, `5A` in between | Colour type. Byte 4 is `16` and byte 5 a constant `0F` on this firmware. |
| Product 0xA3 | frames end `5A` | |

The app treats `5A` as a steady state, "colour and white both on" **[asm]**. Older notes described `5A` as a transitional value seen while fading. The integration only decodes byte 12 on product 0x27.

### White state in the app

The app's V1 parser derives white state from the two white levels: `cct% = CW / (WW + CW) x 100` and `brightness% = (WW + CW) / 255 x 100` **[asm]**. The integration reads byte 5 as the white brightness and byte 9 as the temperature, which matches devices driven with `3B B1`. Both apps read white per product family:

| Products | White read-back in the apps | Evidence |
|---|---|---|
| Other SIMPLE RGBW / RGBCW products (4, 14, 30, 32, 37, 38, 41, 53, 59, 68, 84) | In static modes 61/62/63, WW (byte 9) > 0 or CW (byte 11) > 0 means white. Brightness and cct from WW and CW with the formulas above. | **[java]** ZENGGE `RGBCWBulbDeviceInfo.java:192-193`, `RGBWBulbDeviceInfo.java:80-81`; **[asm]** Dazzle WW b9, CW b11 |
| Controllers 0x06 and 0x07 (0x48 probably as 0x06 **[inferred]**) | The WW/CW rule applies only when the wiring nibble of byte 4 is the exclusive "RGB / W (CCT)" type (2 on 0x06, 4 on 0x07). With "RGB & W/CCT" wiring the app keeps the RGB brightness and adds the white state. | **[java]** `Ctrl_Mini_RGBW_0x06.java:202-211`, `Ctrl_Mini_RGBCW_0x07.java:222-235` |
| CCT-only, state protocol `wifibleCCT` (22, 54, 55, 70, 82; 98 below LED version 4) | WW = byte 6, CW = byte 7, brightness = (WW + CW) / 255. No byte 4 test. | **[asm]** Dazzle `parserWifiBleLightCCTState`; **[java]** ZENGGE `CCTDeviceInfo.java:19-47, 157-166` |
| CCT lamps 9 and 28 (`wifibleLightStandardV1_1`) | Brightness = byte 11, cool share = byte 9, in modes 61/62/63, no byte 4 test. | **[java]** ZENGGE `StandardCCTDeviceInfo.java:16-62`; **[asm]** Dazzle `base_device.dart:2333, 2837` |
| Dimmers (23, 33, 65; move to V2 at LED version 4) | Brightness = byte 6, no mode test, read as 0-255 (`min(100, byte6 / 255 x 100)`). | **[asm]** `parserWifiBleLightDIMState` (`default_state_prootocol_parser.dart:7548`), **[java]** |

**RGBCW bulbs 0x35, 0x0E, 0x1E, 0x29, 0x3B (issue #106).** The integration decodes these the ZENGGE way, in the `81` reply and the advert state block (WW at manufacturer byte 21, CW at 23). White when byte 3 is `61`/`62`/`63`/`A1`/`A2` and WW or CW is above zero, whatever byte 4 holds (`17` on a Bulb_RGBCW_R120 at LED version 9). HA brightness = min(255, WW + CW), kelvin = 2700 + 3800 x CW / (WW + CW). Otherwise RGB from bytes 6-8. Byte 12 is not read: Dazzle reads it as the mode (`F0`/`0F`/`5A`, `parserWifiBleV1LightStandardState`), but it is `F0` on 0x08 at all times and `0F` on an RGB-only 0x33 showing colour. Sources: **[java]** ZENGGE `RGBCWBulbDeviceInfo.java:66, 192`, `BaseDeviceInfo.java:586-587`, `COMM/Protocol/b.java:45-68`; **[asm]** Dazzle `default_state_prootocol_parser.dart:7910-8130`; **[capture]** issue #106 `81 35 23 61 17 01 00 00 00 FF 09 00 0F 69` (warm white, full brightness).

For the other products the integration does not follow these rules yet: it takes white only when byte 4 is `0F`, reads CCT-only products as HSV of bytes 6-8, and reads 9 and 28 from byte 5. After a `31 00 00 00 WW CW` white command the reply carries RGB `00 00 00`, so a SIMPLE RGBCW device reads back at brightness 0 **[inferred]**. No capture of SIMPLE RGBW/RGBCW white, CCT-only or 9/28 replies exists.

**Dimmer brightness is 0-127 below LED version 4 (issue #214).** The app's 0-255 reading above holds for neither capture of a dimmer reply. On the `wifibleBrightness` protocol, which products 23, 33 and 65 declare below LED version 4, byte 6 is the percentage times 1.27: a product 0x41 at LED version 3 answered a 30% command with `0x26` (38) and a 40% command with `0x33` (51) **[capture]** issue #214. From version 4 the same products declare `wifibleLightStandardV2` and echo the percentage unchanged (`0x4D`, `0x39` and `0x64` for 77%, 57% and 100%) **[capture]** issue #119, though in an `EA 81` reply rather than this one. The integration scales by the declared state protocol; the app does not, so its own slider halves on the older firmware. See `ai_instructions/DISCOVERIES.md`.

**Checksum.** ZENGGE's legacy Java checks the byte 13 checksum of `81` replies and the last byte of `63` replies (`b.java:44-51, 157-159`) **[java]**. The integration accepts them unchecked; every capture in the repository passes the check.

### Products with no V1 parser in the Flutter app

`wifibleRGBSymphony` (161), `wifibleNewRGBSymphony` (162, 163, 164, 166), `wifibleLightStandardV1_1` (9, 28) and `wifibleChristmasLight` (16, 26) have no parser in the Dazzle Bright build **[asm]**. For those products the ZENGGE Java parsers above are the only app source. Products 0, 29, 39 and 253 have no database row.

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
| Curtain-light set, product 73 (dual colour) **[device]** | `70` in every reply seen | Effect ID (byte 8); byte 9 speed, byte 10 brightness 1-100, byte 11 `64`. The app reads bytes 10-11 as the C1/C2 levels **[asm]** |
| Segment, products 170 and 173 | `24` static colour, `25` white or scene, `66` paint (`E1 0D`, product 170) | `01` for static colour and paint. With `25`: `6F` white mode, otherwise the scene's `performMode`. |
| E0 01, products 197 and 253 | `24` solid colour, `25` scene | With `24`: `14` solid, `01` multi-colour static. With `25`: the scene type. |
| E0 01, product 100 | `A3` solid colour, `71` scene | Scene type |

Product 73 (IOTBTDEF), after `E0 02 00 01 32 64`: `EA 81 01 00 49 09 23 70 01 32 64 64`. Bytes 8-10 always matched the `E0 02` just sent; byte 11 was `64` in every reply and is not read. Device notes in [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md#dual-colour-lights-product-73).

The app never interprets byte 7 for the E0 01 family **[asm]**, so the values are firmware behaviour and stay keyed by product.

### Tails by state protocol **[asm]**

| State protocol | Products (examples) | Byte | Field |
|---|---|---|---|
| `wifibleSymphony` | segment family: 83, 86, 121, 170, 171 | 16 | **IC type id** (`icType`). The home-data parser drops this byte; `SymphonyDeviceInfo.formData` reads it. |
| | | 17-18 | **LED count** per segment (`icNumber`), big-endian |
| | | 19-22 | Scene default parameters, u32 bitmask (pairs with `E1 09`) |
| | | 23 | **Segment count** (`steps`). 1 when the frame is 23 bytes or shorter. |
| | | 24 | Order / flash version |
| | | 25 | Connect option |
| | | 26 | Wiring type |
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

The `wifibleSymphony` rows 16 and 23-26 are from `SymphonyDeviceInfo.formData` (Dazzle Bright `magichome2_control_page/src/bean/symphony_device_info.dart:1673-1924`), the parser behind the app's LED settings page **[asm]**. ZENGGE reads bytes 16, 17-18 and 23 the same way. Byte 16 was read as the segment count until issue #160.

The CarrierWave tail has not been checked against a device. Product 253 has no database row, so its use of this layout is **[inferred]** from captures.

### What the integration reads

| Family | Read from `EA 81` |
|---|---|
| All `IOTBT` | Power (byte 6). Product ID (bytes 3-4), when no advert has given one. |
| Segment | Segment count (23), LEDs per segment (17-18), IC type id (16, as the `ic_type_id` attribute), white mode and white brightness (15), scene speed (9) |
| E0 01, products 197, 253, 100 | Static colour (H/S from 11-12, V from 13 as brightness) when byte 8 is `0x14`; multi-colour preset running when byte 8 is `0x01`; scene speed (9). See "E0 01 read-back" below |
| Curtain-light, product 73 | Effect (8), speed (9), brightness (10), when byte 7 is `70` |
| Other curtain-light products, E0 01 products not listed above, v3 | Nothing else. Changes made with a remote or the app are not followed, apart from power. |

Segment colour bytes (11-13) are not applied: the bytes lag by one command **[capture]** (issue #114), so applying them would make the colour picker jump back. The scene is not mapped back to a name, because several scenes share a `performMode`.

Dimming a running scene with the IR remote changes no byte of the E0 01 reply **[capture]** (issue #130).

### E0 01 read-back

Fields **[asm]** (both apps, Dazzle Bright `analysis/C_state_parsing.md` 3.1-3.3): 6 power (`0x23` on), 7 mode, 8 mode value (fx), 9 speed, 10 colour type, 11-12 packed hue/sat (hue = `b11 << 1 | b12 >> 7`, sat = `b12 & 0x7F`, 0-100), 13 V 0-100, 14 cct, 15 cctV.

| Product | Static | Scene | Source |
|---|---|---|---|
| 197, 253 | `0x24` | `0x25` | **[capture]** issues #126, #130 |
| 100 | `0xA3` | `0x71` | **[capture]** direct writes, doc 10 |
| 134 | `0x66` after `EC 13` zones | | **[device]** issue #155; read as neither, state left alone |
| 87, 88, 195, 514 | | | Unknown: power only |

In static mode byte 8 is `0x14` for one solid colour and `0x01` after an `EC 07` multi-colour preset; bytes 11-13 then hold only the last palette colour, so no colour is applied and only a preset's effect name is kept. The scene speed byte can exceed 100 (`0xC8` was accepted on 197) and is clamped to 1-100. Scene brightness is not readable. Several scenes share an fx byte, so the scene name is never guessed: the current effect is kept if its template has the reported fx byte, else the effect is cleared. Implementation: `LEDNetWFDevice._apply_iotbt_e0_state`, `protocol.parse_iotbt_e0_state2`, `const.IOTBT_E0_READBACK_MODES`.

**Stale-reply rule.** The notification straight after a colour command carries the colour from before that command; a state query later returns the right colour **[capture]** (issue #114, segment family). Both vendor apps query only on connect (ZENGGE also when a page opens), buffer incoming state for 2 s, and never re-query after commands **[asm]**. The integration, on products 197, 253 and 100 only, is optimistic about its own commands:
1. A state frame arriving within `OWN_COMMAND_REPLY_IGNORE_SECONDS` (2 s) of our last command is the reply to that command and is dropped whole, power included. HA keeps what it sent. Each command restarts the window.
2. A frame with no command of ours in the last 2 s (IR remote, vendor app) applies in full, as does the reply to an explicit state query (on connect).
3. No state query is sent after commands, as in both apps.

Whether the E0 01 family has the same one-command lag as the segment family is **[inferred]**: no E0 01 capture shows it either way. Dropping the reply costs nothing if it does not, because HA already shows what it sent. A remote press within 2 s of an HA command is missed until the next frame or reconnect.

**Adverts use the same parser (3.0.2).** A BLE v6+ advert with service data carries the content array of this frame. The integration rebuilds `EA 81 00 <pid> <ledVersion>` + state, as the apps do, and calls `_parse_device_state2_response(frame, from_advert=True)` directly, so every family reads from an advert what it reads from a notification (table above). The own-command drop and the settle hold do not apply to advert frames, an advert frame never answers a state query, and its product ID and version are not stored again. Advert state is applied only with no live connection, 60 s or more after a disconnect and 5 s or more after our last command, and when the advert differs from the last one applied. Rules and field map: [02_manufacturer_data.md](02_manufacturer_data.md#when-advert-state-is-applied-freshness-rules-302).

---

## Timing

- A state reply lags its command by 100-200 ms (products 0xA3 and 0x1D). Replies that arrive within 0.5 s of the last command are held, and only the newest is applied once commands stop (`STATE_SETTLE_SECONDS`). Replies to an explicit query are never held.
- Colour commands are sent without response. Do not send a `3B 01` brightness command straight after a `31` colour command: the brightness command rescales the colour the device still holds. Put the brightness into the RGB of the `31` command instead.

## Open items

- White state read-back on SIMPLE RGBW/RGBCW, CCT-only, 9/28 and dimmer products (see "White state in the app"). One capture of each is worth having before the code changes.
- What the 0xA1 frame shows in bytes 3-4 while an effect runs.
- E0 01 `EA 81`: white (cct/cctV) on the warm-white products, point count and the shape bitmask, and the mode byte values of 134 (outside zones), 87, 88, 195 and 514.
- Applying the LED count from bytes 17-18 for curtain and ceiling-lamp products.
- Whether a ring light or fill light (products 0x53, 0x1D) answers `EA 81 8A 8B`.
- The curtain-light family's mode values `66`/`67` appear nowhere in the Flutter app's parser.
