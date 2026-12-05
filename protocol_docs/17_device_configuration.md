# Device Configuration (Color Order & LED Count)

**Updated**: 5 December 2026 (command audit: `63` reply layout, IC tables, ZENGGE FillLight builders)
**Purpose**: LED settings (colour order, LED count, IC type) and the queries that read them. The IOTBT sections of this document are historical; the current IOTBT reference is [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md).

> **What the integration implements from this document:** the `63` query and `62` write for Symphony controllers, the 6-byte `62` write for ring lights, the `62` colour order write for SIMPLE controllers, and `E1 08` + `E0 14` for the IOTBT segment family (doc 19). The `66` LED count command and the `22` query are not implemented.
>
> **Dazzle Bright has no `62` builder of any kind.** For product 0x53 it sends `E1 08`, `E0 14` and `E1 0A`, and product 0x1D is not in its database. **ZENGGE does have `62` builders for the FillLight** (0x1D) **[asm]** `set_light_data_usecase.dart:253-500`, `comman_for_fill_light.dart:3316-3464`, and the ring `62` form is sourced from those. The Symphony `62` forms rest on ZENGGE's Java activities and the v1 integration.

---

## Overview

Some devices allow configuring hardware settings like **color order** (RGB wiring sequence) and **LED count** (number of LEDs in the strip).

| Feature | Command | Storage |
|---------|---------|---------|
| **Color Order** | 0x62 | State byte 4 upper nibble |
| **LED Count** | 0x66 | State bytes 11-12 |

**Devices that support these settings**:
- **0x33** (Ctrl_Mini_RGB)
- **0x08** (Ctrl_Mini_RGB_Mic)
- **0x06** (Ctrl_Mini_RGBW)
- **0x48** (Ctrl_Mini_RGBW_Mic)
- **0x07** (Ctrl_Mini_RGBCW)

**Note**: Symphony devices (0xA1-0xAD) have their own IC configuration system with both settings via 0x63 query (see doc 16).

---

## App UI vs Protocol Capabilities

The Android app uses firmware version checks to decide which **UI** to display:

| Product ID | Device | App shows Color Order | App shows LED Count |
|------------|--------|----------------------|---------------------|
| 0x33 (51) | Ctrl_Mini_RGB | fw 8-10 | fw >= 11 |
| 0x08 (8) | Ctrl_Mini_RGB_Mic | All versions | Never |
| 0x06 (6) | Ctrl_Mini_RGBW | fw < 4 | fw >= 4 |
| 0x48 (72) | Ctrl_Mini_RGBW_Mic | fw < 4 | fw >= 4 |
| 0x07 (7) | Ctrl_Mini_RGBCW | fw < 3 | fw >= 3 |

**Important**: These firmware checks control which **UI the app shows**, not necessarily which commands the device accepts. Both commands (0x62 and 0x66) may work regardless of firmware version - this needs testing to confirm.

---

# Query Commands by Device Type

Different device types use different query commands to retrieve current settings. This section documents which query to send to each device type.

## Summary Table

| Device Type | Query Command | Response Contains |
|-------------|--------------|-------------------|
| Simple RGB (0x33, 0x08) | 0x81 State Query | color_order (byte 4), led_count (bytes 11-12) |
| Simple RGBW (0x06, 0x48) | 0x81 State Query | color_order (byte 4), led_count (bytes 11-12) |
| Simple RGBCW (0x07) | 0x81 State Query | color_order (byte 4), led_count (bytes 11-12) |
| Ring Light (0x53) | 0x63 IC Settings | led_count, chip_type, color_order |
| Strip Light (0x56) | 0x63 IC Settings | led_count, segments, chip_type, color_order |
| Strip Light (0x5B) | 0x22 Device Query | Varies by mode |
| Symphony (0xA1-0xAD) | 0x63 IC Settings | led_count, segments, ic_type, color_order, music settings |
| `IOTBT` families | `EA 81 8A 8B` | See [08_state_query_response_parsing.md](08_state_query_response_parsing.md) |

---

## Query Command: 0x81 (State Query)

**Used by**: Simple devices (0x33, 0x06, 0x07, 0x08, 0x48) and as a universal state query.

**Source**: `tc/b.java:l()`, `ok/a.java:b()` (surplife)

The query is `81 8A 8B 96` and the 14-byte reply is described in [08_state_query_response_parsing.md](08_state_query_response_parsing.md). An earlier table here gave a checksum of `40` and a reply layout with the product ID byte missing; both were wrong.

For the simple controllers listed above, the old Java app reads the wiring from the reply:

| Reply byte | Field |
|---|---|
| 4 | Upper nibble = colour order, lower nibble = wiring type **[java]** `Ctrl_Mini_RGBCW_0x07.java:269-272` |
| 11-12 | LED count, big-endian (firmware that supports the `66` command) |

On other products the same bytes mean something else (byte 4 is the sub-mode, byte 11 the cool white level). Not verified on hardware since the v2 rewrite.

---

## Query Command: 0x63 (IC Settings Query)

**Used by**: IC-enabled devices (0x53, 0x56, 0xA1-0xAD Symphony)

**Source**: `tc/b.java:f0(boolean)`

### Command Format (5 bytes)

```
[0x63] [0x12] [0x21] [terminator] [checksum]
```

| Byte | Value | Description |
|------|-------|-------------|
| 0 | 0x63 (99) | IC settings query opcode |
| 1 | 0x12 (18) | Fixed |
| 2 | 0x21 (33) | Fixed |
| 3 | 0xF0 or 0x0F | Terminator (0xF0 for BLE, 0x0F for WiFi) |
| 4 | checksum | Sum of bytes 0-3, & 0xFF |

### Wrapped for BLE Transport (0x63)

```
00 02 80 00 00 05 06 0a 63 12 21 f0 86
```

Or with 0x0F terminator:

```
00 05 80 00 00 05 06 0a 63 12 21 0f a5
```

### Response Format - Ring Light (0x53) and FillLight (0x1D)

```
63 <count_hi> <count_lo> <ic> <sort> ...
```

**[asm]** ZENGGE FillLight code reads the count as 16 bits, `(b1 << 8) OR b2`, then the IC type and the colour order (`sort`). This layout is from the ZENGGE gap sweep of the command audit and was not verified a second time. No ring reply has been captured. The integration reads the count from byte 2 only, which is the same for counts up to 255. Ring IC numbering is `const.RingLedType` (1 WS2812B, 2 SM16703, 3 WS2811, 4 UCS1903, 5 SK6812, 6 INK1003), which matches ZENGGE exactly.

An older version of this section gave a 10-byte ring reply with the count at byte 2 and the segments at byte 4. That table described the capture below, which is a Symphony (0xA2-0xA9) reply, not a ring reply.

### IC type tables (0xA1-0xA9)

The IC byte is an index into a per-product table. **[java]** ZENGGE `ue/i.java:162-225`, chosen by `r5.java:356-363`, `ucPopupSymphonySetting.java:138`, `NewSymphonyActivity.java:281` (`i.l(v0())`) and `SymphonySettingForA3.java:371` (`i.m(rgbw, v0())`). `v0()` is a device version; some entries appear only from a version. Dazzle Bright has no IC name strings for this family **[asm]**, and its JSON caps product 162 at `ic` 1-11 **[json]**.

| Value | 0xA1, `k()` | 0xA2, `l()` | 0xA3/A4/A6/A7/A9, `m(false)` | 0xA3 RGBW firmware, `m(true)` |
|---|---|---|---|---|
| 1 | UCS1903 | UCS1903 | WS2812B | WS2812B |
| 2 | SM16703 | SM16703 | SM16703 | WS2811 |
| 3 | WS2811 | WS2811 | SM16704 | UCS1903 |
| 4 | WS2812B | WS2812B | WS2811 | SK6812 |
| 5 | SK6812 | SK6812 | UCS1903 | SK6812RGBW |
| 6 | INK1003 | INK1003 | SK6812 | INK1003 |
| 7 | WS2801 (version > 1) | WS2801 | SK6812RGBW | UCS2904B |
| 8 | LB1914 (version > 1) | WS2815 | INK1003 | |
| 9 | | APA102 | UCS2904B | |
| 10 | | TM1914 | JY1903 (version >= 2) | |
| 11 | | UCS2904B (version > 1) | WS2812E (version >= 3) | |
| 38 | | | WS2815F (version >= 3) | |

There is no value 0 in any table. The RGBW table applies when byte 0 of the `00/01 63` reply is `01`. The 0xA1 table also carries IC timing (T1-T4 and a frequency, for example WS2812B 14, 12, 6, 18, 1000), which the 13-byte 0xA1 write sends.

> **Integration note.** `const.LedType` (0 SM16703, 1 WS2812B, ..., 11 UCS2904B) matches none of these tables. Only WS2812B = 1 (0xA3 and later) and UCS2904B = 11 (0xA2) agree; for example, WS2811 = 5 in `LedType` is UCS1903 on an 0xA3 and SK6812 on an 0xA1. The wire value is what the device uses, so only the names are wrong. Code fix pending.

**Example response** (0xA2-0xA9 Symphony reply, with status prefix):
```
0x00 0x63 0x00 0x1E 0x00 0x0A 0x01 0x00 0x1E 0x0A 0xB4
 │    │    │    │    │    │    │    │    │    │    └── Checksum
 │    │    │    │    │    │    │    │    │    └─────── Music segments (10)
 │    │    │    │    │    │    │    │    └──────────── Music LED count (30)
 │    │    │    │    │    │    │    └───────────────── Color order (0 = RGB)
 │    │    │    │    │    │    └────────────────────── IC type index (1; the name depends on the product table)
 │    │    │    │    └────┴─────────────────────────── Segments, big-endian (10)
 │    │    └────┴───────────────────────────────────── Points (LEDs per segment), big-endian (30)
 │    └─────────────────────────────────────────────── 0x63 header
 └──────────────────────────────────────────────────── Status / RGBW flag (00)
```

The old `model_0x53.py` read the ring's IC type from byte 3 and colour order from byte 4. Those positions fit ZENGGE's ring layout above. An older note here called them wrong, by applying them to the Symphony capture.

### Response Format - Strip Light (0x56)

**Parsing from `model_0x56.py:476-482`**

| Byte | Field | Description |
|------|-------|-------------|
| 0 | Status | 0x00 = success (see analysis below) |
| 1 | 0x63 | Response identifier |
| 2-3 | **LED per segment** | Big-endian uint16 |
| 4 | ? | Reserved |
| 5 | **Segments** | Number of segments |
| 6 | **Chip type** | IC chip type |
| 7 | **Color order** | RGB ordering (0-5) |

**Note**: Total LED count = (bytes 2-3) * segments

### Response Identifier Position Varies

**Important**: The 0x63 identifier position differs by device type:

| Device | 0x63 Position | Byte 0 Contains |
|--------|---------------|-----------------|
| 0x53 (Ring Light) | Byte 0 | 0x63 (response ID) |
| 0x56 (Strip Light) | Byte 1 | Status byte (0x00 = success) |
| Symphony (0xA2-0xA9) | Byte 1 | Status / RGBW flag (`00` or `01`) |
| Symphony 0xA1 | Byte 0 | 0x63 (12-byte reply, see doc 16) |

### Response Format - Symphony (0xA2-0xA9)

**[java]** ZENGGE `SymphonySettingForA3.java:126-140`, `NewSymphonyActivity.java:216-227`

| Byte | Field | Description |
|------|-------|-------------|
| 0 | Status / RGBW flag | `00`; `01` on 0xA3 RGBW firmware. Not a direction. |
| 1 | `63` | Reply opcode |
| 2-3 | **Points** | LEDs per segment, big-endian uint16 |
| 4-5 | **Segments** | Big-endian uint16 |
| 6 | **IC type** | Index into the product's IC table (above) |
| 7 | **Color order** | RGB ordering (0-5) |
| 8 | Music points | Music mode LED points |
| 9 | Music segments | Music mode segments |
| 10 | Checksum | Sum of bytes 0-9 |

0xA1 replies with a different 12-byte layout, see [16_query_formats_0x63_vs_0x44.md](16_query_formats_0x63_vs_0x44.md).

### Symphony `62` write

| Products | Form | Source |
|---|---|---|
| 0xA2-0xA9 | `62 pH pL sH sL ic order mP mS F0 cks` (11 bytes) | **[java]** ZENGGE `SymphonySettingForA3.java`, `NewSymphonyActivity.java` |
| 0xA1 | `62 cH cL ic T1 T2 T3 T4 FH FL order F0 cks` (13 bytes): IC timing T1-T4 and frequency F from the 0xA1 IC table | **[java]** ZENGGE `r5.java:460-480`, `b.java:430-447` (`B()`) |

Music points and segments (`mP`, `mS`): ZENGGE sets them to the points and segments when points <= 150, segments <= 64 and points x segments <= 960, and otherwise keeps the values read from reply bytes 8-9 (`SymphonySettingForA3.java:190-203`, `NewSymphonyActivity.java:255-266`) **[java]**. It falls back to 30 x 10 only when the device reports 0. The app caps points x segments at 2048, and the 0xA2 JSON caps points at 300 **[json]**.

> **Integration note.** The integration sends the 11-byte form to every product from 0xA1 to 0xAD, always with music `1E 0A` (30 x 10), so a save overwrites the device's music layout. 0xA1 gets the 11-byte form, not its 13-byte one. No 0xA1 capture exists. Code fixes pending.

---

## Query Command: 0x22 (Device Query)

**Used by**: Some strip lights (0x5B)

**Source**: Old integration `model_0x5b.py`

### Wrapped Command

```
00 05 80 00 00 02 03 07 22 22
```

**Note**: This appears to be a simpler device query. Response format varies.

---

## IOTBT devices

The IOTBT material that used to be here has moved:

| Topic | Now in |
|---|---|
| Command families, product routing, the `E0` commands, `E1 08` / `E0 14` LED count | [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md) |
| `E1 21`, `E1 01`, `E1 05`, `EC 03` | [20_scene_and_music_commands.md](20_scene_and_music_commands.md) |
| The `EA 81` state frame | [08_state_query_response_parsing.md](08_state_query_response_parsing.md) |
| Service data | [02_manufacturer_data.md](02_manufacturer_data.md) |

Statements from the old text that were wrong, for anyone following an old link or note:

- "IOTBT (0x80)": `0x80` is neither a product ID nor a status byte for these devices.
- "IOTBT uses Telink BLE Mesh opcodes": `E0`, `E1` and `EA` are ordinary Zengge commands (`scene_data_v3` = `e002{preview}{model}{speed}{bright}`, `state_upload_v2` = `ea818a8b` in `wifi_dp_cmd.json`). The default family is the vendor's curtain-light command set.
- "Firmware below 11 uses the `81` query, 11 and above uses `EA 81`": the integration sends `EA 81 8A 8B` to every IOTBT device.
- The `B0 B1 B2 B3` transport header from `zk/f.java` is not used over BLE GATT. IOTBT devices use the same 8-byte wrapper as every other device.
- `EA 81` bytes 3-4 are the product ID and byte 5 is the version, not a mesh address and a mode.
- `E0 0E 01` is "exit preview", not an effect speed command.
- The two `E0 14` captures are one command: `E0 14 <mode> <icType> <points_hi> <points_lo> <segments> <wiringType>`.

---

# Part 1: Color Order Settings

## Color Order Values by Device Type

### RGB Devices (0x33, 0x08)

| Value | Order | Description |
|-------|-------|-------------|
| 1 | RGB | Red, Green, Blue (standard) |
| 2 | GRB | Green, Red, Blue (common for WS2812B) |
| 3 | BRG | Blue, Red, Green |

### RGBW Devices (0x06, 0x48)

| Value | Order | Description |
|-------|-------|-------------|
| 1 | RGBW | Red, Green, Blue, White |
| 2 | GRBW | Green, Red, Blue, White |
| 3 | BRGW | Blue, Red, Green, White |

### RGBCW Devices (0x07)

| Value | Order | Value | Order |
|-------|-------|-------|-------|
| 1 | RGBCW | 9 | WBRGC |
| 2 | GRBCW | 10 | CRGBW |
| 3 | BRGCW | 11 | CGRBW |
| 4 | RGBWC | 12 | CBRGW |
| 5 | GRBWC | 13 | WCRGB |
| 6 | BRGWC | 14 | WCGRB |
| 7 | WRGBC | 15 | WCBRG |
| 8 | WGRBC | | |

---

## Set Color Order

### Command: 0x62 (Wiring Setting)

**Source**: `n.java:243-248`

```
[0x62] [ic_type] [color_order] [0x0F] [checksum]
```

| Byte | Value | Description |
|------|-------|-------------|
| 0 | 0x62 | Wiring setting opcode |
| 1 | wiring | Channel wiring type per the app's `set_wiring` fields (`wiring`, `sort`). The integration always sends 0, which is right for RGB-only controllers. The JSON declares wiring 4-6 for products 6 and 72 and 5-7 for product 7. |
| 2 | color_order | 1=RGB, 2=GRB, 3=BRG (or 1-15 for RGBCW) |
| 3 | 0x0F | Terminator |
| 4 | checksum | Sum of bytes 0-3, masked with 0xFF |

---

# Part 2: LED Count Settings

## Set LED Count

### Command: 0x66 (LED/Bead Count)

**Source**: `tc/b.java:Y(int i10)`

```
[0x66] [count_high] [count_low]
```

| Byte | Value | Description |
|------|-------|-------------|
| 0 | 0x66 | LED count opcode |
| 1 | count_high | High byte of count (big-endian) |
| 2 | count_low | Low byte of count |

**Note**: This command has NO checksum (only 3 bytes).

### Query LED Count

LED count is returned in the 0x81 state response at bytes 11-12 (big-endian).

---

## Source Files Reference

| File | Purpose |
|------|---------|
| `tc/b.java:l()` | State query command builder (0x81) |
| `tc/b.java:Y(int)` | LED count command builder (0x66) |
| `tc/b.java:c()` | State response parser |
| `n.java:243-248` | Color order command builder (0x62) |
| `Ctrl_Mini_RGB_0x33.java` | Device-specific feature checks |

---

## Related Documentation

- **BLE Advertisement Parsing**: See [02_manufacturer_data.md](02_manufacturer_data.md) for all advertisement formats (ZengGe, Telink, Service Data)
- **Sound Reactive / Built-in Mic**: See [18_sound_reactive_music_mode.md](18_sound_reactive_music_mode.md) for device mic detection and commands
- **Query Formats (Symphony)**: See [16_query_formats_0x63_vs_0x44.md](16_query_formats_0x63_vs_0x44.md) for 0x63/0x44 Symphony queries

---

## Ring lights and fill lights (0x53, 0x1D): what the integration does

- Write: `62 00 <count> <chip> <order> <cks>`, sent with cmdId `0x0A`. Chip numbering is `const.RingLedType` (1 WS2812B, 2 SM16703, 3 WS2811, 4 UCS1903, 5 SK6812, 6 INK1003), which differs from the strip numbering above. Colour order 0-5 as for strips.
- The write happens only when an LED field is changed in the options form. Before 2.0.1-beta33 any options save wrote the form defaults (60 LEDs, WS2812B, GRB) to the light.
- Known limit: a ring whose own configuration is not 60 LEDs / WS2812B / GRB cannot be given those values by saving the untouched form, because the form defaults are the baseline the save is compared with and the ring is not asked for its settings. Change one value, save, change it back and save: the second save writes the defaults. Writing on the first save instead would bring back the pre-beta33 behaviour.
- The count is one byte (1-255). ZENGGE reads the reply count as 16 bits (bytes 1-2), so byte 1 of the write is the count's high byte **[asm]** (ZENGGE FillLight builders, see the note at the top). Counts above 255 are not supported by the integration.
- The integration's query is `63 12 21 F0 86`. ZENGGE sends `63 12 21 96` to the FillLight (0x1D) **[asm]**. Nothing shows a ring answering either form.
- The settings are read with the `63` query during setup only.

## Open items

- Product 0xA1: Dazzle Bright's query is `63 12 23 36` with no checksum (**[json]** `get_symp_config`), and the integration sends that since 2.0.1-beta35. ZENGGE sends `63 12 21 36` (**[java]** `r5.java:363`). ZENGGE gives a 12-byte reply (doc 16); no 0xA1 reply has been captured, and the integration reads it with the `63 12 21 F0` reply parser, which does not fit.
- `build_led_settings_query_a3` (`44 4A 4B F0 cks`) has no caller. The app's template is `44 4A 4B 0F cks`, and the query returns the settled-effect data, not LED settings.
- Symphony `62` (11-byte form): the JSON declares `ic` from 1 on product 162, and none of the ZENGGE IC tables has a value 0, while `const.LedType` starts at 0 (see "IC type tables").
- Newer firmware of the simple controllers uses `E0 16 00 <wiringType>` in the app. Dazzle Bright has only `E0 16`; ZENGGE switches 0x33 from `62` to `E0 16 00 <type>` at module version 11 and above (**[java]** `r5.java:264-275`, `c.java:27-29`). The integration's `62 00 <order> 0F cks` for 0x33 matches ZENGGE's `SetSortTypeCmdUseCase` bytes (**[asm]** `set_sort_type_usecase.dart:79-400`).
- The IOTBT `E1 0A` IC preview and the `E0 14` mode `00` IC save are in [19](19_iotbt_families_and_routing.md).
