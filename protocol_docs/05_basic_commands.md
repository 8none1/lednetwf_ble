# Basic Control Commands

**Updated**: 2 December 2026

Power, colour, white and brightness commands for devices that are not in an `IOTBT` family. The `IOTBT` families are in [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md).

Unless stated, a command ends with a checksum byte: `checksum = sum(bytes) AND 0xFF`. Every command is wrapped in the transport header ([04_connection_transport.md](04_connection_transport.md)).

Evidence labels: **[asm]** blutter disassembly of the Dazzle Bright app (paths relative to `blutter-out/asm/`), **[json]** the app's `ble_devices.json` / `wifi_dp_cmd.json` templates, **[device]** confirmed on hardware, **[inferred]** reasoned.

## Which commands the integration sends

| Device type | Power | Colour | White | Brightness only |
|---|---|---|---|---|
| SIMPLE (`31` family) | `3B 23/24` | `31`, brightness scaled into RGB | `31` with white levels | `3B 01` on products flagged `has_brightness_cmd`, otherwise the colour is re-sent |
| Product 0x27 on BLE v5+ (`uses_color_v2`) | `3B 23/24` with fade | `3B A1` with fade | `3B B1` | `3B 01` with fade |
| Symphony, ring lights, strips | `3B 23/24` | `3B A1` | `3B B1` | colour re-sent |
| `IOTBT` families | see doc 19 | | | |

---

## The `3B` command family

All `3B` commands are 13 bytes and share one layout. The vendor app calls this the "v2" command set.

```
3B <mode> <hs_hi> <hs_lo> <V> <cct> <cctV> <fade x3> <delay x2> <cks>
```

| Byte | Field | Notes |
|---|---|---|
| 0 | `3B` | |
| 1 | Mode | `23` on, `24` off, `25` toggle, `A1` colour, `B1` white, `01` brightness |
| 2-3 | Hue and saturation | `(hue << 7) OR sat`, big-endian. Hue 0-360, saturation 0-100. |
| 4 | Value | 0-100 |
| 5 | Colour temperature | 0-100, mode `B1` |
| 6 | White brightness | 0-100, mode `B1` |
| 7-9 | **Fade time**, 24-bit big-endian, in **10 ms units** | **[device]** product 0x27: a value of 300 fades over 3 s, 2000 over about 20 s, with the reported colour stepping linearly |
| 10-11 | 16-bit second time field | Keep zero. A non-zero value in an `A1` command made product 0x27 ignore the command **[device]**. |
| 12 | Checksum | |

The app's JSON templates name bytes 7-9 and 10-11 inconsistently (`delay` then `gradient` in `bright_value_v2`, `gradient` then `delay` in `switch_led_v2`). The measured behaviour is what the table gives.

### Power: `3B 23` / `3B 24`

```
3B 23 00 00 00 00 00 00 00 32 00 00 90    on, 0.5 s fade
3B 24 00 00 00 00 00 00 00 32 00 00 91    off
```

**[asm]** `buildPowerV2HEXCommand`, `magichome2_send_command/src/power/builder.dart:551`, byte for byte. **[json]** `switch_led_v2`. The `00 00 32` is a 0.5 s soft on/off (older notes said "50 ms").

### Colour: `3B A1`

```
3B A1 <hs_hi> <hs_lo> <V> 00 00 <fade x3> 00 00 <cks>
```

**[asm]** `buildColorV2HEXCommand`, `magichome2_send_command/src/color/builder.dart:1053`. The app's default fade is `00 00 14` (200 ms).

**Bytes 7-9 are the fade time, not RGB.** Earlier versions of the integration, and of this document, put a redundant copy of R, G, B in bytes 7-9 for Symphony products. The app has no such form **[asm]**. Firmware that honours the field read the RGB as a fade time of `(R << 16 OR G << 8 OR B) x 10 ms`: on product 0x27 blue arrived after a couple of seconds, green took minutes, and any colour with red took hours **[device]**.

The integration no longer sends RGB there. `build_color_command_0x3B` now sends `3B A1 <hs_hi> <hs_lo> <V> 00 00 00 00 00 00 00 <cks>`, byte for byte the app's command with no fade. Checked on product 0xA3 on 2 December 2026: red, green, blue and orange each reached the light within 200-300 ms, as before, per the light's own `0x81` replies. (The fix is on branch `fix/3b-colour-fade-bytes` and ships in the same beta as this document.)

Native fades are offered only where `uses_color_v2` is set (product 0x27 on BLE v5+). Symphony products accept the same field in the app, but `supports_transition` is not enabled for them yet.

Product 0x27 stores the colour pre-scaled by the brightness byte: (255, 43, 0) at 30% is reported as (77, 13, 0).

### White: `3B B1`

```
3B B1 00 00 00 <cct> <bright> <fade x3> 00 00 <cks>
```

**[asm]** `buildCCTHEXCommand`, `magichome2_send_command/src/cct/builder.dart:6`, byte for byte. **[json]** `temp_value_v2` = `3bb1000000{cct}{bright}00001e0000`: the app's default fade is `0x1E` (300 ms).

The integration sends colour temperature as 0 for 2700 K and 100 for 6500 K. The direction on the app side was not found, so the direction is unverified against the app. On product 0x27, which has one white channel, a `cct` of 0 lights that channel.

### Brightness: `3B 01`

```
3B 01 00 00 <bright> 00 <bright> <fade x3> 00 00 <cks>
```

**[json]** `bright_value_v2` = `3b010000{value}00{value}...`. Brightness is 0-100. This is the only command the app sends with cmdId `0x0B` by template **[json]**.

Changes brightness without re-sending the colour and without restarting a running effect. **Do not send this straight after a `31` colour command**: commands are written without response, the two land about 1 ms apart, and `3B 01` rescales the colour the device still holds, which cancels the colour change (issue #99).

### Hue and saturation packing

```python
packed = (hue << 7) | saturation   # hue 0-360, saturation 0-100
hs_hi = (packed >> 8) & 0xFF        # equals hue // 2 for any saturation <= 100
hs_lo = packed & 0xFF               # saturation, plus 128 when the hue is odd
```

A capture of fully saturated colours looks exactly like "hue in half-degree units, then a saturation byte". The two readings differ only on odd hues. When decoding a new device, test a desaturated colour on an odd hue first. This packing is used by `3B A1`, `E0 01`, `E1 03`, and every scene palette entry.

---

## The `31` colour command

Used by SIMPLE devices (non-addressable RGB, RGBW and RGBCW controllers and bulbs).

What the integration sends, for every SIMPLE product (9 bytes):

```
31 <R> <G> <B> <WW> <CW> <mode> 0F <cks>
```

Mode: `F0` RGB, `0F` white, `5A` both. Brightness is scaled into the RGB values. The device stores the scaled RGB, so brightness read back from the state is the HSV value of the reported colour.

What the app sends differs by product **[asm]** `buildColorHEXCommand`, `magichome2_send_command/src/color/builder.dart:2653`, and **[json]** `colour_data`:

| Products | App form |
|---|---|
| RGBCW: 0x07, 0x0E, 0x1E, 0x25, 0x35 | 9 bytes: `31 R G B 00 00 F0 0F cks` |
| RGB only: 0x04, 0x08, 0x33, 0x3C, 0xA1 | 8 bytes: `31 R G B 00 00 0F cks` |
| RGBW and everything else: 0x06, 0x44, 0x48, 0x54 | 8 bytes: `31 R G B 00 F0 0F cks` |
| RGBCW white | `31 00 00 00 WW CW 0F 0F cks` (matches) |
| RGBW white | 8 bytes: `31 00 00 00 W 0F 0F cks` |

Devices in the field accept the 9-byte form, so the difference has not caused a known fault. Open item.

On product 0x27 with BLE v5 firmware, `31` commands are accepted over BLE and do nothing **[device]**. That firmware needs the `3B` forms above.

---

## Legacy commands

| Command | Layout | Notes |
|---|---|---|
| Power | `71 23/24 0F cks` | **[json]** `switch_led`. The app's form for products with no `switch_led_v2` (0x44, 0x54, 0xA1, 0xA2, 0xE1, 0xE2) and for firmware below the per-product minimum. The integration never sends this form (`build_power_command_0x71` has no caller) and always sends `3B 23/24`. Product 0x54 is known to work. |
| CCT | `35 B1 <cct> <bright> 00 00 00 01 cks` | **[json]** the app's `temp_value_v2` for products 9, 28 and 55. See open items. |
| Very old power | `11 1A 1B <F0 on, 0F off> cks` | From the old Java app |

---

## Open items

These are places where the integration sends something the app does not send to that product. None has a bug report against it.

| Product | Integration sends | App sends | Evidence |
|---|---|---|---|
| **0xA1** (161, old Symphony) | `3B` power, `3B A1` colour, `42` effects, `63 12 21 F0` query | `71 23/24 0F`, `31 R G B 00 00 0F`, `61 <model_hi> <model_lo> <speed> 0F` with effect numbers 100-400, query `63 12 23 36` with no checksum | **[json]** |
| **0xA2** (162) | `3B` power, `3B A1` colour | `71 23/24 0F`, `46 R G B 00 00 cks`, brightness `45 03 <bright> cks`, warm white `47 <warm> cks` | **[json]** |
| **CCT lamps 9, 28, 55** | `3B B1` | `35 B1 <cct> <bright> 00 00 00 01 cks`. `build_cct_command_0x35` exists, has no caller, and ends `00 00 <duration>` instead of the template's `00 00 00 01`. | **[json]** |
| 0x44, 0x54, 0xE1, 0xE2 | `3B 23/24` power | `71 23/24 0F` | **[json]** |
| RGB-only and RGBW SIMPLE products | 9-byte `31` | 8-byte `31` forms above | **[asm]**, **[json]** |
| SIMPLE products on new firmware | `31` colour | `3B A1` when the product has `colour_data_v2` at that firmware (0x08/0x3C from 1, 0x06/0x07/0x48 from 2, 0x33 from 9, RGBCW bulbs from 8) | **[asm]**, **[json]** |

Not implemented: power-on behaviour (`E0 0B`), countdown, timers and clock sync (`10 14 ...`), twinkle (`3A`), colour calibration (`E0 13` / `E0 15`).

---

**For effect commands, see [06_effect_commands.md](06_effect_commands.md).**
