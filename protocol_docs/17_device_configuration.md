# Device Configuration (Color Order & LED Count)

**Updated**: 2 December 2026
**Purpose**: LED settings (colour order, LED count, IC type) and the queries that read them. The IOTBT sections of this document are historical; the current IOTBT reference is [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md).

> **What the integration implements from this document:** the `63` query and `62` write for Symphony controllers, the 6-byte `62` write for ring lights, the `62` colour order write for SIMPLE controllers, and `E1 08` + `E0 14` for the IOTBT segment family (doc 19). The `66` LED count command and the `22` query are not implemented.
>
> **The vendor's Flutter apps have no `62` builder of any kind.** For product 0x53 the app sends `E1 08`, `E0 14` and `E1 0A`, and product 0x1D is not in the app's database. The `62` forms below rest on the old Java app and the v1 integration.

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
| 4 | Upper nibble = colour order, lower nibble = IC type |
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

**10-byte response** (same structure as Symphony):

| Byte | Field | Description |
|------|-------|-------------|
| 0 | 0x63 | Response identifier |
| 1 | 0x00 | Reserved/unused |
| 2 | **LED count** | Number of LEDs (single byte, NOT 16-bit!) |
| 3 | 0x00 | Reserved/unused |
| 4 | **Segments** | Number of segments (single byte) |
| 5 | **IC Type** | Chip type (see IC Type table below) |
| 6 | **Color Order** | RGB ordering (0-5: RGB, RBG, GRB, GBR, BRG, BGR) |
| 7 | Music LED count | LED count for music mode |
| 8 | Music segments | Segments for music mode |
| 9 | Checksum | Sum of bytes 0-8, & 0xFF |

**IC Type Values** (confirmed via device testing):

| Value | IC Type | Notes |
|-------|---------|-------|
| 0 | SM16703 | |
| 1 | WS2812B | Confirmed via 0xA3 device testing |
| 2 | SM16716 | |
| 3 | SK6812 | |
| 4 | INK1003 | |
| 5 | WS2811 | |
| 6 | WS2801 | |
| 7 | WS2815 | |
| 8 | SK6812_RGBW | RGBW variant |
| 9 | TM1914 | |
| 10 | UCS1903 | |
| 11 | UCS2904B | |

**Example response** (with status prefix):
```
0x00 0x63 0x00 0x1E 0x00 0x0A 0x01 0x00 0x1E 0x0A 0xB4
 │    │    │    │    │    │    │    │    │    │    └── Checksum
 │    │    │    │    │    │    │    │    │    └─────── Music segments (10)
 │    │    │    │    │    │    │    │    └──────────── Music LED count (30)
 │    │    │    │    │    │    │    └───────────────── Color order (0 = RGB)
 │    │    │    │    │    │    └────────────────────── IC Type (1 = WS2812B)
 │    │    │    │    │    └─────────────────────────── Segments (10)
 │    │    │    │    └──────────────────────────────── Reserved (0)
 │    │    │    └───────────────────────────────────── LED count (30)
 │    │    └────────────────────────────────────────── Reserved (0)
 │    └─────────────────────────────────────────────── 0x63 header
 └──────────────────────────────────────────────────── Status prefix (strip this!)
```

**CRITICAL**: The old `model_0x53.py` code used wrong offsets:
- It parsed IC type from [3] → got 0x00 (wrong, should be [5])
- It parsed color order from [4] → got 0x0A=10 (invalid! should be [6])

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
| Symphony (0xA1+) | N/A | Direction (0 or 1) - no 0x63 in response |

### Response Format - Symphony (0xA1-0xAD)

**Parsing from `SymphonySettingForA3.java:132-144`**

| Byte | Field | Description |
|------|-------|-------------|
| 0 | Direction | 0 or 1 (effect direction) |
| 1 | ? | Reserved |
| 2-3 | **LED count** | Little-endian uint16 |
| 4-5 | **Segments** | Little-endian uint16 |
| 6 | **IC type** | IC configuration type (0-9+) |
| 7 | **Color order** | RGB ordering (0-5) |
| 8 | Music point | Music mode LED point |
| 9 | Music part | Music mode part setting |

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
- The count is one byte (1-255). Byte 1 of the command is probably the high byte of a 16-bit count (**inferred** from the 13-byte Symphony form). Not tested.
- The settings are read with the `63` query during setup only.

## Open items

- Product 0xA1: the app's query is `63 12 23 36` with no checksum (**[json]** `get_symp_config`), and the integration sends that since 2.0.1-beta35. The reply layout for 0xA1 has not been captured; the reply is read with the same parser as the `63 12 21 F0` reply.
- `build_led_settings_query_a3` (`44 4A 4B F0 cks`) has no caller. The app's template is `44 4A 4B 0F cks`, and the query returns the settled-effect data, not LED settings.
- Symphony `62` (11-byte form): the JSON declares `ic` from 1 on product 162, while `const.LedType` starts at 0.
- Newer firmware of the simple controllers uses `E0 16 00 <wiringType>` in the app.
