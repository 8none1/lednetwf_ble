# Basic Control Commands

**Updated**: 2 December 2026

Power, colour, white and brightness commands for devices that are not in an `IOTBT` family. The `IOTBT` families are in [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md).

This document describes the protocol as the vendor app (Dazzle Bright, a white-label Surplife) implements it. Where the integration sends something else, an **Integration note** says what and why. The full list of remaining differences is in [INDEX.md](INDEX.md#where-the-code-and-the-app-disagree).

Unless stated, a command ends with a checksum byte: `checksum = sum(bytes) AND 0xFF`. Every command is wrapped in the transport header ([04_connection_transport.md](04_connection_transport.md)).

Evidence labels: **[asm]** blutter disassembly of the app (paths relative to `blutter-out/asm/`), **[json]** the app's `ble_devices.json` / `wifi_dp_cmd.json` templates, **[capture]** vendor app traffic, **[device]** confirmed on hardware, **[inferred]** reasoned.

## How the app chooses a command

Every product in `ble_devices.json` has a list of functions, each with a `deviceMinVer`, and may have command templates of its own (`hexCmdForms`). Shared templates are in `wifi_dp_cmd.json` and `ble_dp_cmd.json`.

1. **The version compared with `deviceMinVer` is the LED version**, not the BLE version. **[asm]** Binding stores `BleSearchDevice.ledVersion` as the device's `version` property (`magichome2_device/src/pages/device_bind/bind/ble_bind_help.dart`), and the function list drops every function whose `deviceMinVer` is above `DeviceRespBean.version()` (the `removeWhere` closure in `getDps`, `magichome2_home_data_provide/src/home/devices/business.dart`). The LED version is byte 11 of the advert identity block, byte 10 of an `81` reply and byte 5 of an `EA 81` reply.
2. A named function is sent from its template: the product's own template first, then the shared one **[asm]** `CommandBuilder.buildBleCommand`, `magichome2_home_data_provide/src/device/send_command/command_generated.dart:2615`.
3. Control pages may build a command in code and send it as raw `control_data` with no template **[asm]** `SendCommandHelp.sendCommand`.

| Function | From which version | Command |
|---|---|---|
| `switch_led` | 0, every product | `71 23/24 0F cks` |
| `switch_led_v2` | per product, see below | `3B 23/24 ...` |
| `colour_data` | 0, products with a template of their own | `31 ...` or `46 ...`, per product |
| `colour_data_v2` | per product | `3B A1 ...` |
| `temp_value_v2` | per product | `3B B1 ...`. Products 9, 28 and 55 carry a `35 B1 ...` template of their own, which the control pages do not use (see below) |
| `warm_value` | 0, RGBW products | `31 00 00 00 <level> 0F 0F cks` |
| `bright_value_v2` | per product | `3B 01 ...` |

`switch_led_v2` minimum versions **[json]**: 0 for 0x53, 0x56, 0xA3, 0xAA-0xAD (0xA3 from the Dazzle Bright database v43; the older Surplife JSON had 1); 1 for 0x08, 0x3C, 0x10, 0x1A, 0x1C, 0xA4, 0xA6; 2 for 0x06, 0x48, 0x09; 3 for the CCT family (0x16, 0x37, 0x52, 0x62); 8 for 0x07, 0x0E, 0x1E, 0x29, 0x35 and the dimmers (0x17, 0x21, 0x41); 9 for 0x33. Products 0x44, 0x54, 0xA1, 0xA2, 0xE1 and 0xE2 have no `switch_led_v2` at any version.

---

## The `3B` command family

All `3B` commands are 13 bytes and share one layout. The vendor app calls this the "v2" command set.

```
3B <mode> <hs_hi> <hs_lo> <V> <cct> <cctV> <fade x3> <delay x2> <cks>
```

| Byte | Field | Notes |
|---|---|---|
| 0 | `3B` | |
| 1 | Mode | `23` on, `24` off, `A1` colour, `B1` white, `01` brightness. `25` is unresolved: ZENGGE's common-controller power code and Dazzle Bright's `buildSendDelayGradientHEXCommand` both use it, for different purposes **[asm]**. Not sent by the integration. |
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

**[asm]** `buildPowerV2HEXCommand`, `magichome2_send_command/src/power/builder.dart:551`, byte for byte. **[json]** `switch_led_v2`. **[capture]** issue #24, product 0x08 at LED version 5. The `00 00 32` is a 0.5 s soft on/off.

### Colour: `3B A1`

```
3B A1 <hs_hi> <hs_lo> <V> 00 00 <fade x3> 00 00 <cks>
```

**[asm]** `buildColorV2HEXCommand`, `magichome2_send_command/src/color/builder.dart:1053`. The app's default fade is `00 00 14` (200 ms). The app uses this command when the product has `colour_data_v2` at the device's version, and `colour_data` otherwise **[asm]** `_onSetColorAuto`, `magichome2_send_command/src/color/adapter/fish_redux.dart:2295`.

Bytes 7-9 are the fade time, not RGB. Firmware that honours the field reads RGB there as a fade of `(R << 16 OR G << 8 OR B) x 10 ms` **[device]** product 0x27.

Product 0x27 stores the colour pre-scaled by the brightness byte: (255, 43, 0) at 30% is reported as (77, 13, 0).

> **Integration note.** The integration sends `3B A1` with a fade of 0 unless a transition is asked for, and offers native fades only where `uses_color_v2` is set (product 0x27 on BLE v5+). On SIMPLE products the integration keeps the `31` command at every version, where the app moves to `3B A1` once the product has `colour_data_v2` (0x08 / 0x3C from 1, 0x06 / 0x07 / 0x48 from 2, 0x33 from 9, RGBCW bulbs from 8). `31` is confirmed on product 0x08 at LED version 3 (issue #99) and was what the app itself sent a product 0x08 at LED version 5 in 2024 (**[capture]** issue #24).

### White: `3B B1`

```
3B B1 00 00 00 <cct> <bright> <fade x3> 00 00 <cks>
```

**[asm]** `buildCCTHEXCommand`, `magichome2_send_command/src/cct/builder.dart:6`, byte for byte. **[json]** `temp_value_v2` = `3bb1000000{cct}{bright}00001e0000`: the template's fade is `0x1E` (300 ms), as in ZENGGE's Java builders. Dazzle Bright's `buildCCTHEXCommand` defaults to `0x14` (200 ms) **[asm]**.

`cct` is 0 for the warm end and 100 for the cool end. **[asm]** The state parser computes the same percentage as `CW / (WW + CW)`. On product 0x27, which has one white channel, a `cct` of 0 lights that channel **[device]**.

### The `35 B1` template of products 9, 28 and 55

```
35 B1 <cct> <bright> 00 00 00 01 <cks>
```

**[json]** These three products (Ctrl_Ceiling_CCT, TableLamp_CCT, and 55) have a `temp_value_v2` template of their own, `35b1{cct}{bright}00000001`, in place of the shared `3B B1` one. From version 0 on 9 and 28, from 3 on 55.

**[asm]** The control pages do not use that template. Both CCT pages (`magichome2_control_page/src/pages/device_control_page/bulb/color/device_cct/effect.dart` and `.../device_cct_lamp/effect.dart`) send white through `_sendOldCCT`, which dispatches `CCTCommandActionCreator.onSendCCTCmd`. Its handler, `_onSendCCTCommand` (`magichome2_send_command/src/cct/adapter/fish_redux.dart:72-246`), calls `buildCCTHEXCommand` (`3B B1`) for every device that is not private mesh, SIG mesh or Matter, with no product or version test. `_sendNewCCT` leads to the `E0 01` family. No Dart builder emits opcode `35`, and the string `temp_value_v2` is read only by the timer, device-test and SIG-mesh music code. So the live white control of these lamps is `3B B1`, and `35 B1` goes out only where the named function is published, such as a timer.

> **Integration note.** The integration sends `3B B1` to products 9 and 28 (55 is not a supported product). 2.0.1-beta35 alone sent `35 B1`.

### Brightness: `3B 01`

```
3B 01 00 00 <bright> 00 <bright> <fade x3> 00 00 <cks>
```

**[json]** `bright_value_v2` = `3b010000{value}00{value}...`. Brightness is 0-100. This is the only command the app sends with cmdId `0x0B` by template **[json]**.

Changes brightness without re-sending the colour and without restarting a running effect. Do not send this straight after a `31` colour command: commands are written without response, the two land about 1 ms apart, and `3B 01` rescales the colour the device still holds, which cancels the colour change (issue #99).

### Hue and saturation packing

```python
packed = (hue << 7) | saturation   # hue 0-360, saturation 0-100
hs_hi = (packed >> 8) & 0xFF        # equals hue // 2 for any saturation <= 100
hs_lo = packed & 0xFF               # saturation, plus 128 when the hue is odd
```

A capture of fully saturated colours looks exactly like "hue in half-degree units, then a saturation byte". The two readings differ only on odd hues. When decoding a new device, test a desaturated colour on an odd hue first. This packing is used by `3B A1`, `E0 01`, `E1 03`, and every scene palette entry. **[asm]** `toColorTypeProtocol`, `command_protocol_lib/wifi&ble/symphony2.0_E1.dart`. **[capture]** issue #114: `a1 4b e4 64` is hue 151, saturation 100.

---

## Power: `71`

```
71 23 0F A3    on
71 24 0F A4    off
```

There are two forms, from two code paths.

**[json]** The template: `switch_led` = `71{open}0f` with checksum, four bytes on the wire. Every product has the function from version 0, and below its `switch_led_v2` version (table above) `switch_led` is the product's only power function. The template is what goes out when the named function is published.

**[asm]** The device page: `_onSendPowerCommand` (`magichome2_send_command/src/power/adapter/fish_redux.dart:276-458`) calls `buildPowerHEXCommand` for every device that is not private mesh, SIG mesh or Matter, with no product or version test, and sends the result as raw `control_data`: `71 23` / `71 24`, two bytes, no terminator, no checksum. **[capture]** issue #114, product 170. `buildPowerV2HEXCommand` (`3B`) is called from the scene, quick-control and group code only.

Which of the two a `LEDnetWF` device gets from the current app has not been seen on the wire. The 2024 app sent `3B 23/24` to a product 0x08 at LED version 5 (**[capture]** issue #24), which is the `switch_led_v2` choice the database gives for that version.

CCT and dimmer products also list `switch_led_v1` = `72{open}{delay}{delay}0f{gradient}` **[json]**. When the app prefers it over `71` was not found.

> **Integration note.** The integration follows the table once an LED version has been seen: `71 23/24 0F cks` where the product has no `switch_led_v2` at that version, `3B` otherwise. Until an advert or a state reply has given the LED version, a product whose `switch_led_v2` starts above 0 is sent `3B` (what every release up to 2.0.1-beta34 sent); a product with no `switch_led_v2` at any version is sent `71`. Three products keep `3B` at every version because a user confirmed `3B` on them and the app's `71` has not been seen on the wire for their firmware: 0x33 (issue #86), 0x35 (issue #71) and 0x41 (issue #119, LED version 4, where the database gives `switch_led_v2` from 8). Products not in the database keep `3B`. The two-byte `71` form and `72` are not sent.

---

## The `31` colour command

`colour_data`, for non-addressable RGB, RGBW and RGBCW controllers and bulbs, and for product 0xA1. There is no brightness field; a dimmer colour is a smaller RGB value, and the device reports the scaled RGB back.

| Products | Form |
|---|---|
| RGBCW: 0x07, 0x0E, 0x1E, 0x29, 0x35 | 9 bytes: `31 R G B 00 00 F0 0F cks` |
| RGB only: 0x08, 0x33, 0x3C, 0xA1 | 8 bytes: `31 R G B 00 00 0F cks` |
| RGBW: 0x06, 0x44, 0x48, 0x54 | 8 bytes: `31 R G B 00 F0 0F cks` |

**[json]** the product's own `colour_data` template. **[capture]** issue #24, the app to a product 0x08: `31 ff 00 00 00 00 0f 3f`.

**[asm]** `buildColorHEXCommand` (`magichome2_send_command/src/color/builder.dart:2653`) hard-codes a slightly different split: 9 bytes for 0x35, 0x07, 0x1E, 0x0E and 0x25; `31 R G B 00 00 0F` for 0x33, 0x08, 0x04 and 0xA1; `31 R G B 00 F0 0F` for every other product. Where the two disagree (0x29 and 0x3C, and also 0x3E, 0x4D, 0x4F and 0x55, whose templates give the 9-byte form where the asm gives `31 R G B 00 F0 0F`) the product's template is taken as right, because the template matches the product's channels. **[java]** ZENGGE's per-product builder (`v.java:24-49`) sides with the JSON on 0x29 (9 bytes) and with the asm on 0x3C (`31 R G B 00 F0 0F`).

White:

| Products | Form |
|---|---|
| RGBCW (`temp_value`) | `31 00 00 00 <warm> <cool> 0F 0F cks` |
| RGBW (`warm_value`): 0x06, 0x44, 0x48, 0x54 | 8 bytes: `31 00 00 00 <level> 0F 0F cks` |
| CCT only, below the `temp_value_v2` version (`temp_value`) | `31 <warm> <cool> 00 03 01 0F cks` |
| Dimmer, below the `bright_value_v2` version (`bright_value`) | `31 <level> 00 00 03 00 0F cks` |

**[json]** for all four. The `31` white forms are the templates and the ZENGGE Java forms (`b.f()`, `x()`). **[asm]** Dazzle Bright's live white control on the RGBCW (`rgb_cct`) page sends `3B B1` (default fade `0x14`) at every version, so on that page there is no version split between `31` and `3B B1`.

On product 0x27 with BLE v5 firmware, `31` commands are accepted over BLE and do nothing **[device]**. That firmware needs the `3B` forms.

> **Integration note.** The integration builds colour and RGBW white from the product's own template. Product 0x33 keeps the 9-byte `31 R G B 00 00 F0 0F cks`: a user confirmed the integration on two 0x33 strips (issue #86) and the app's 8-byte form has not been seen on the wire for 0x33. SIMPLE products that are not in the database (0x1B, 0x20, 0x25, 0x26, 0x27 below BLE v5, 0x3B) keep the 9-byte form. The CCT-only and dimmer `31` forms are not sent; those products are sent `3B B1` and `3B 01` at every version.

---

## Product 0xA1 (old Symphony)

**[json]** product 161: protocols `common` and `symphony_wifi`.

| Function | Command |
|---|---|
| Power (`switch_led`) | `71 23/24 0F cks` |
| Colour (`colour_data`) | `31 R G B 00 00 0F cks` |
| Built-in effects (`symp_scene`) | `61 <model_hi> <model_lo> <speed> 0F cks`, model 100-400, speed 1-100 |
| LED settings query (`get_symp_config`) | `63 12 23 36`, no added checksum |

The effect command is in [06_effect_commands.md](06_effect_commands.md).

## Product 0xA2

**[json]** product 162: protocols `common` and `symphony_wifi_new`.

| Function | Command |
|---|---|
| Power (`switch_led`) | `71 23/24 0F cks` |
| Colour (`colour_data`) | `46 R G B 00 00 cks` |
| Brightness (`bright_value`) | `45 03 <bright> cks` |
| Warm white (`warm_value`) | `47 <level> cks` |
| Effects (`symp_scene_v2`) | `42 <model> <speed> <bright> cks` |

Products 0xA4 and 0xA6 have `switch_led_v2`, `colour_data_v2`, `temp_value_v2` and `bright_value_v2` from version 1 and so use the `3B` family. Product 0xA3 has `switch_led_v2`, `colour_data_v2` and `bright_value_v2` from version 0 and `temp_value_v2` from 1 (**[db]** Dazzle Bright v43; the older Surplife JSON had 1 for all four).

> **Integration note.** For 0xA2 the integration sends `71` and `46`, with the brightness scaled into R, G and B. `45 03` and `47` are not sent (the integration treats 0xA2 as RGB only).

---

## Other legacy commands

| Command | Layout | Notes |
|---|---|---|
| Very old power | `11 1A 1B <F0 on, 0F off> cks` | From the old Java app |

Not implemented in the integration: power-on behaviour (`E0 0B`), countdown, timers and clock sync (`10 14 ...`), twinkle (`3A`), colour calibration (`E0 13` save / `E0 15` preview, decoded in [19](19_iotbt_families_and_routing.md#colour-calibration)).

---

**For effect commands, see [06_effect_commands.md](06_effect_commands.md).**
