# IOTBT Command Families and Product Routing

**Updated**: 31 December 2026 (the colour calibration frames `E0 15` / `E0 13` and their `EF 49` / `EF 4A` forms)

This document is the reference for devices whose Bluetooth name starts with `IOTBT`. It covers how the vendor app picks a command family for a product, the four families the integration implements, the product ID sets in `const.py`, and the command layouts shared by those families.

Scene and music payloads (`E1 21`, `E1 01`, `E1 05`, `EC 03`, `E1 24`) are in [20_scene_and_music_commands.md](20_scene_and_music_commands.md). State frames are in [08_state_query_response_parsing.md](08_state_query_response_parsing.md).

## Evidence labels

| Label | Meaning |
|---|---|
| **[asm]** | Read from the blutter disassembly of the Dazzle Bright app (a white label of Surplife). Paths are relative to `blutter-out/asm/`. |
| **[db]** | Read from the app's device database (`zg_device_db/data.mdb`, v43). |
| **[json]** | Read from the app's JSON assets (`ble_devices.json`, `wifi_dp_cmd.json`). |
| **[capture]** | Seen in a capture of the vendor app, or in a state reply from a real device. The issue number is given. |
| **[device]** | Confirmed by a user or the maintainer on hardware. |
| **[inferred]** | Reasoned from the above. Not seen directly. |

How to reproduce the decompile is described in [SNIFFING_BLE_TRAFFIC.md](../SNIFFING_BLE_TRAFFIC.md#alternative-reading-the-vendor-app).

## Two corrections to older notes

1. **`IOTBT` is not product `0x80` and `0x80` is not a status byte.** Older notes called the family "IOTBT (0x80)". `0x80` was the first byte of the 14-byte service data of two devices. That byte is the low byte of the manufacturer code, not a status and not a product ID ([02_manufacturer_data.md](02_manufacturer_data.md)). Product `0x80` (128) is an unrelated strip controller in `PRODUCT_CAPABILITIES`. An `IOTBT` device resolves its capabilities as product `0x00`, and the product ID the device advertises (service data bytes 8-9) picks the command family.
2. **IOTBT is not Telink mesh.** The family this integration calls "telink" is the vendor's curtain-light command set (see below). The `E0`, `E1` and `EA` leading bytes are ordinary Zengge commands, present in `wifi_dp_cmd.json`, and have nothing to do with the Telink mesh opcodes of the same value. Devices with Telink company ID `0x1102` in manufacturer data do exist, and the advert parser still handles that format.

## How the vendor app routes a product

**[asm]** `findLauncher` walks `_allLauncherList` (52 launchers) and opens the page of the first launcher whose match list holds the device's (transport, product ID) pair. With no match, `DefaultLauncher` opens `tabBarsPage`, which is driven by the database panel.

- `magichome2_control_page/framework/launcher/launcher_all.dart:104-162` (`findLauncher`), `:174-882` (list order), `:884-896` (default)
- Each match is a `LaunchDeviceMatch(entityType, productId)`. The transport string is `"BLE"` or `"TCP_WF"`.

The page decides the command family. The database alone under-counts: the launchers name 130 product IDs that have no database row.

| Integration family | Vendor page | Launcher file | Database protocol | State protocol |
|---|---|---|---|---|
| E0 01 string lights | `voiceControlPage`, `voiceControlIIPage`, `voiceControlSymphonyPage` | `launcher_voice_control.dart`, `launcher_voice_control_ii.dart`, `launcher_voice_control_symphony.dart` | `symphonyE4` + function `custom_68code` | `wifibleCarrierWaveSymphony` |
| segment | `symphonyTabBarsPage` | `launcher_light_strip.dart` | `symphonyE1`, panel `symphony_line` | `wifibleSymphony` |
| "telink" (curtain-light set) | curtain page | `launcher_curtain_light.dart` | `curtainLightE2` + `common2_0` | `wifibleSymphonyCurtainLight` |
| v3 | `tabBarsPage` (default) | none | `common2_0` from a minimum firmware | `wifibleLightStandardV2` |

Page membership is **[asm]**. The link from page to command builder is **[asm]** for `E1 21` (the voice-control components call `buildCustomModeHEXCommand`) and **[inferred]** for the segment page (calls go through fish_redux adapters with no static call edge).

Routing pitfalls **[asm]**:

- First match wins. `CurtainLightLauncher` comes before `LightStripLauncher`, so product 605, which both match, is a curtain product.
- The curtain launcher is not one family on the wire. Product 173 (segment, issue #83) and product 194 (curtain-light set, `pcap/surplife.pcapng`) are both in it. Curtain-launcher products are not added to a product ID set without a capture.
- Product 174 is matched by `LightStripLauncher` but declares `curtainLightE2`, so 174 is in neither set.
- Product IDs above 255 exist (514 to 609 in the launchers). Service data bytes 8-9 are read as a 16-bit value, so nothing special is needed.

## How the integration picks a family

Code: `device.py` (`is_iotbt_e0`, `is_iotbt_v3`, `is_iotbt_segment`), sets in `const.py`.

1. A manual **IOTBT protocol** option (`telink`, `segment`, `v3`) wins.
2. Advertised product ID in `IOTBT_E0_PRODUCT_IDS`: E0 01 family.
3. Advertised product ID in `IOTBT_V3_PRODUCT_IDS`: v3 family.
4. Advertised product ID in `IOTBT_SEGMENT_PRODUCT_IDS`: segment family.
5. Otherwise service data `flags2` (byte 13) bit `0x08` set: segment family. This is a heuristic from two devices and is known to be wrong for some products.
6. Otherwise the curtain-light set ("telink").

Steps 5 and 6 have no counterpart in either app. Both route by product ID only (Dazzle Bright `launcher_all.dart:104-162`, ZENGGE `control_router.dart:393-728`) **[asm]**. ZENGGE uses service data byte 0 as the chip ID and byte 13 (`flags2`) as the firmware flag, for choosing OTA files only (**[java]** `FlutterOTAPlugin.java:212`). An unmatched product ID falls back in the apps to `DefaultLauncher` and `tabBarsPage`, which sends `E0 01` when `isSupportNewCmd` (a module ID test) and `3B A1` / `31` otherwise.

The advertised product ID comes from service data bytes 8-9. When no advert has been seen, the product ID is taken from the first state reply (`EA 81` bytes 3-4, or `0x81` byte 1) and replaced by the advert value later (`_adopt_product_id_from_state`).

The sets only affect devices named `IOTBT*`. A device with another name and the same product number (for example a `LEDnetWF` Symphony_Line 170) is not affected.

### Product ID sets (`const.py`, 2.0.1-beta33 onwards)

| Set | Members | Status |
|---|---|---|
| `IOTBT_E0_PRODUCT_IDS` | 100, 197, 253 | **[device]** issues #126, #130, PR #129 |
| | 134 | On test, issue #137. Same launcher as 197 **[asm]** |
| | 87, 88, 195 (`voiceControlPage`); 132, 203, 224, 231, 232 (`voiceControlIIPage`, in the database) | **[asm]** + **[db]**, not confirmed on hardware |
| | 245, 252, 257, 519, 527, 528, 541, 552, 553, 554, 557, 576, 577, 579, 580, 586 (`voiceControlIIPage`); 514 (`voiceControlSymphonyPage`) | **[asm]** launcher only, not confirmed on hardware |
| `IOTBT_SEGMENT_PRODUCT_IDS` | 121, 170, 173 | **[device]** issues #141, #114, #83 |
| | 83, 86, 101, 103, 104, 105, 106, 107, 110, 119, 133, 171, 175, 181, 183, 184, 188, 193 | **[asm]** + **[db]**, not confirmed on hardware |
| | 182, 242, 243, 520, 530, 533, 539, 556, 558, 559, 560, 563, 578, 602, 604, 609 | **[asm]** launcher only, not confirmed on hardware |
| `IOTBT_V3_PRODUCT_IDS` | 62 | **[device]** PR #101 |
| `IOTBT_SEGMENT_WHITE_PRODUCT_IDS` | 170 | **[capture]** issue #114 |
| `IOTBT_E0_WARM_WHITE_PRODUCT_IDS` | 88, 134 (and 2456, which is not routed to the family) | **[db]** function `temp_warm`, **[asm]** mix type "RGBW". Not confirmed on hardware |
| `IOTBT_E0_MUSIC_V2_VOICE_CONTROL_PRODUCT_IDS` | 87, 88, 100, 195 | **[asm]** `voiceControlPage` sends `E1 24` |
| `IOTBT_E0_MUSIC_V2_SYMPHONY_PRODUCT_IDS` | 253, 514 | **[asm]** `voiceControlSymphonyPage` sends `E1 24` |
| `IOTBT_EFFECT_COUNT_BY_PRODUCT` | 194: 17 effects | **[capture]** `pcap/surplife.pcapng` |
| | 73: the app's own 17 effects (IDs 1-16 and `A0`), named | **[asm]** christmas_cc `getDefaultList`; **[device]** IOTBTDEF runs 1-16 (17 looks like 1, 18-20 do nothing) |
| `IOTBT_DUAL_COLOR_PRODUCT_IDS` | 73 | **[device]** IOTBTDEF. Curtain-light family, no colour command, brightness only |

Held back as **[inferred]** only: 223 and 2456 (database only, no launcher), 594 and 595 (`symphonyCarrierPage`), 624 and 636 (`voiceControlSymphonyIIPage`).

## Transport

All families use the standard 8-byte wrapper ([04_connection_transport.md](04_connection_transport.md)). Commands that start `E0`, `E1`, `E2`, `EA` or `EC` carry no checksum (`needChecksum: false` on every `e0` template **[json]**).

The `cmdId` byte (byte 7 of the wrapper, `cmd_family` in the code) is the template's `opcode` in the app, and **`0x0A` when the template has none** **[asm]** `command_generated.dart:2941-2990`. Only `bright_value_v2` (`0x0B`), `net_state` (7) and `reset` (8) set one **[json]** `ble_dp_cmd.json`. Raw `control_data` commands (colour, scenes, music) therefore go out with `0x0A` in the current app. Older captures show `0x0B`, so the value has changed between app versions.

| Family | cmdId for writes | Source |
|---|---|---|
| Curtain-light set | `0x0A` | **[capture]** IOTBT812, all 125 writes |
| Segment | App, 2026: `0x0A` for every write (**[capture]** issue #114, product 170, Surplife 1.6.4: `E0 01`, `E1 01`, `E1 03`, `71`, `10 14` all `0x0A`). App, earlier: `0x0B` for writes and `0x0A` for the `EA 81` query (**[capture]** issues #83, #97). | Integration note: the integration sends `E1 01`, `E1 03`, `E1 08`, `E0 14` and `3B` with `0x0B`, and `E1 05` with `0x0A`. `0x0B` is kept for the scene and colour commands because it is confirmed on three devices: IOTBT6BA (#83) and IOTBTC68 (#114) work with it, and on IOTBT4B0 (#97) an `E1 01` sent with `0x0A` did nothing. `E1 05` has no capture from a segment device, so it stays on the app's `0x0A`. |
| E0 01 | `0x0A` | **[capture]** issue #126 |
| v3 | `0x0A` | **[capture]** PR #101 |

**[asm]** The Dazzle Bright code path that was traced yields `0x0A` by default and `0x0B` only for `bright_value_v2`. **[java]** ZENGGE uses a different rule: `0x0B` for a write that expects no reply, `0x0A` for one that does, and `0x0A` forced for a payload that starts `81` (`FlutterBleControl.java:200-245`). The `0x0B` in the older segment captures fits the ZENGGE rule **[inferred]**. ZENGGE's Dart path for the E0 builders was not fully traced; the captures support `0x0A` there. Where a capture and the disassembly disagree, the capture wins. See [04](04_connection_transport.md).

## Family 1: curtain-light set ("telink")

Default for an `IOTBT` device with no other match. Product 194 (IOTBT812, IOTBT925: LED curtain light) is the confirmed member. Product 73 (IOTBTDEF) takes power and effects from this family but has no colour command; see "Dual-colour lights" below.

| Action | Payload | Evidence |
|---|---|---|
| Power | `71 23` (on) / `71 24` (off). Two bytes, no terminator, no checksum. | **[asm]** `buildPowerHEXCommand`, `magichome2_send_command/src/power/builder.dart:1173`. **[capture]** |
| Colour | `E2 0B <word_hi> <word_lo>`. The word is `(H7 << 9) OR (S4 << 5) OR V5`: 7-bit hue, 4-bit saturation, 5-bit value. See "The `E2 0B` colour word" below. | **[asm]** `buildHEXColorFulSingleColorCmd`, `magichome2_send_command/src/curtain_light/builder.dart:6952-7210`. **[capture]** IOTBT812: `e2 0b 51 ff`, `e2 0b a1 ff`, `e2 0b 01 e0` to `e2 0b 01 ff` |
| Effect | `E0 02 <preview> <id> <speed> <bright>`. id 1-12 (1-17 on product 194; product 73 uses the app's IDs 1-16 and `A0`), speed 1-100, brightness 1-100. | **[json]** `scene_data_v3`. **[asm]** `buildPresetHEXCommand`, `command_protocol_lib/wifi&ble/common2.0_E0.dart:219-319`. **[capture]** |
| Music | `E1 05`, modes 1, 2, 3, 4, 7, 8, 12, 13 offered | See doc 20 |
| State query | `EA 81 8A 8B` | **[json]** `state_upload_v2` |

Notes:

- The speed in `E0 02` is not inverted. The app passes the slider value straight through **[asm]**.
- When a classic preset is tapped the app sends `E0 02 00 <id> FF FF` **[asm]**. That `FF` means "keep the stored speed and brightness" is **[inferred]**. The curtain page sends real slider values, which matches the product 194 capture.
- The app has 36 named RGB modes (ids 1-36) and 8 CCT modes (37-44) for `E0 02` on ordinary bulbs **[asm]** (`magichome2_control_page/src/common/save_local_data.dart:7367`, `:5788`). The integration offers 12 unnamed effects. Whether a curtain-light device accepts ids above 17 is not known.
- **[asm]** The app also has a full-RGB private-mesh colour command, `E2 <preview> 01 R G B <LE16> <LE16> 00`. Whether a curtain-light device accepts that form is untested.
- The state reply has byte 7 = `0x67` while an effect runs and `0x66` for a static colour, with the effect id in byte 8 and the speed in byte 9 **[capture]**.
- Confirmed on a second product, 172 **[device]** (issue #181): adverts read `80 23 67 02 32 ...` with effect 2 at speed 50 running and `80 23 66 01 32 ...` on a plain colour, and `0x69` is music. The integration reads the effect and speed from this frame (`protocol.parse_iotbt_curtain_state2`), but not the colour: bytes 11-13 are zero on 172 whatever colour it shows **[device]**.

### Dual-colour lights (product 73)

Product 73 (`0x49`) is a "Dual color" string light: one channel of warm-white LEDs and one of fixed-colour LEDs, no cool white **[json]** (`ble_devices.json`: stateProtocol `wifibleChristmasCC`, "Dual colorState"; functions `scene_data_v3`, `bright_value_v3`, `temp_value_v3`, `music_data_v3` and others). The app opens `christmasCCPage` for 71, 73, 96 and 99 **[asm]** (`launcher_christmas_cc.dart:68`), the two-channel "C1/C2" page.

The confirmed device is IOTBTDEF, a Starway SW-LSL-80-800 outdoor string light sold with the Surplife app. Service data `21 07 08 65 F0 88 BD EF 00 49 09 09 01 00`: product `0x0049`, firmware 9, BLE version 7, flags2 `0x00`, so auto-detection picks this family. Tested on hardware **[device]**, partly through the integration (v3.0.0 debug log, with the **IOTBT protocol** option set to `auto`, `v3` and `segment`) and partly by writing payloads directly from a Mac with bleak:

| Payload | cmdId | Result | Sent by |
|---|---|---|---|
| `71 23` / `71 24` | `0x0A` | On / off | both |
| `E0 02 00 <id> <speed> <bright>`, id 1-17 | `0x0A` | Runs the effect. Speed and brightness both act (id 3 at 100, 30 and 5 %; id 1 at 100 and 20 %; id 6 at speed 10 and 100) | both |
| `E0 02 00 <id> ...`, id 18-20 | `0x0A` | Accepted, nothing changes | bleak |
| `E2 0B <word>` | `0x0A` | Ignored | integration (`auto`) |
| `E0 01 00 A1 ...` (v3 colour) | `0x0A` | Ignored | integration (`v3`) |
| `3B 23 ...`, `E1 03 ...` (segment colour) | `0x0B` | Ignored; `EA 81` got no reply in that run | integration (`segment`) |
| `E0 01 00 B1 <cct 0/50/100> <level 100/20> ...` | `0x0A`, `0x0B` | Ignored | bleak |
| `3B B1 <cct 0/50/100> <bright 100/20> ...` | `0x0A`, `0x0B` | Ignored | bleak |
| `31 <warm> <cool> ...` (four warm/cool pairs) | `0x0B` | Ignored | bleak |

Effects: Home Assistant uses the app's IDs and names, in the app's order **[asm]** (Dazzle Bright `flutter_component_library/src/christmas_cc/bean/dynamic_effect.dart:1206`, `getDefaultList`, used for 71 and 73). C1 is the warm-white channel and C2 the colour channel on IOTBTDEF. What each looked like on the light **[device]**:

| ID | App name | Seen on IOTBTDEF |
|---|---|---|
| `A0` | Auto | not tested |
| 1 | C1 Steady on | warm white steady (remote button C1) |
| 2 | C2 Steady on | colour steady, dimmer |
| 4 | C1 Breath | warm white fading out and in |
| 5 | C2 Breath | colour fading out and in |
| 13 | C1 Twinkle | warm white flashing |
| 14 | C2 Twinkle | colour flashing |
| 3 | Mix (C1&C2 Steady on) | colour steady |
| 8 | C1&C2 Breath | fade, warm white and colour taking turns |
| 9 | C1&C2 Gradation | both on, twinkle on some colour bulbs |
| 15 | C1&C2 Flash | as 13 |
| 10 | C1&C2 Shift flash | flashing, warm white and colour taking turns |
| 11 | C1&C2 Chase twinkle | warm white and colour taking turns, no fade |
| 16 | C1&C2 Gradation wave | cross-fade between warm white and colour |
| 6 | C1 Shift twinkle | warm white fast strobe |
| 7 | C2 Shift twinkle | colour fast strobe |
| 12 | C1&C2 Shift gradation wave | both on, some bulbs breathing |

ID 17 (seen as "as 1") and IDs 18-20 are not in the app's list and are not offered.

Music: the app gives this family its own 10 music modes (IDs 6-15, `christmas_cc_biz_component/bean/music_effect_mode.dart:543`) **[asm]**. The music page has three sources: phone music and phone mic stream `E0 0F` frames from the phone (`music_data_v3`, not usable from HA), and the light's own mic, which needs DP `microphone_V2` (73, 96 and 99 have it, 71 does not). The device-mic source sends, with no response:

```
E0 10 <01 on / 00 off> <mode 6-15> <sensitivity 0-200, default 100> 00 00 00 00 00 00 00
```

Sent on a mode tap (`christmas_cc_music_biz_component/effect.dart:1027`), on the mic switch (:4359) and the sensitivity slider (:4576); mic off on stop or source change (:1267, :4883). Builder: `buildMicCommand`, `command_protocol_lib/wifi&ble/common2.0_E0.dart:1770` **[asm]**. Home Assistant offers the 10 modes as effects named "Music C1 Twinkle" and so on, the Effect Speed slider sets the sensitivity, and choosing a normal effect after music sends mic off first. Not yet tested on hardware. The `E1 05` "Music N" effects of the other curtain products are not offered on 73: on IOTBTDEF "Music 1" made the string look switched off **[device]**. `E0 24` / `E0 25` (per-mode "peripheral vision" toggle and query, behind DP `music_peripheral_vision`) are not used.

Static levels: the app has `E3 01 00 <a> <b>` (5 bytes, no checksum, `command_protocol_lib/wifi&ble/christmas_cc_e3.dart:513`, `buildChristmasCCStaticHexCommand`) **[asm]**, probably the C1 and C2 levels. Not tested yet; if it works it is a better brightness-only command than switching to effect 1.

The `EA 81` reply has mode byte `0x70` with the effect, speed and brightness; layout in [08_state_query_response_parsing.md](08_state_query_response_parsing.md#mode-bytes-by-family-capture).

Integration (`IOTBT_DUAL_COLOR_PRODUCT_IDS`, `device.is_iotbt_dual_color`):

- No RGB colour mode; the entity offers brightness only.
- A brightness change with no effect running sends effect 1: `E0 02 00 01 <speed> <bright>`.
- The `EA 81` reply is read for power, effect, speed and brightness (`protocol.parse_iotbt_dual_color_state2`). Other curtain-light products are unchanged. The app's ChristmasCC parser reads bytes 10-11 as the C1 and C2 levels **[asm]** (`parserChristmasCCState`, see [08](08_state_query_response_parsing.md)); the integration reads byte 10 as the brightness, which matches every reply seen, where the two bytes were equal.
- Music: the app's 10 device-mic modes via `E0 10` (see above), not `E1 05`.
- The light's adverts carry no state, so changes made with the remote are only seen on the next state reply.

### The `E2 0B` colour word

**[asm]** The app takes `HSVColor.fromColor(colour)` and scales each part linearly with `UtilsTools.countValueFromRangeMin`, then truncates with `toInt()`:

| Field | Bits | From | Range on the wire |
|---|---|---|---|
| H7 | 15-9 | hue 0-360, times 120 / 360 | 0-120, one step is 3 degrees |
| S4 | 8-5 | saturation 0-100, times 15 / 100 | 0-15 |
| V5 | 4-0 | value 0-100, times 31 / 100 | 0-31, linear |

```
word = ((H7 AND 0x7F) << 9) OR ((S4 AND 0x0F) << 5) OR (V5 AND 0x1F)
payload = E2 0B <word >> 8> <word AND 0xFF>
```

| Colour | H7 | S4 | V5 | Payload |
|---|---|---|---|---|
| Red, full | 0 | 15 | 31 | `E2 0B 01 FF` **[capture]** |
| Green, full | 40 | 15 | 31 | `E2 0B 51 FF` **[capture]** |
| Blue, full | 80 | 15 | 31 | `E2 0B A1 FF` **[capture]** |
| Red, dimmest | 0 | 15 | 0 | `E2 0B 01 E0` **[capture]** |
| White, full | 0 | 0 | 31 | `E2 0B 00 1F` |
| Pale red (255, 200, 200) | 0 | 3 | 31 | `E2 0B 00 7F` |

White is saturation 0; there is no separate white command. That the truncation is `toInt()` was read from the dispatch slot the call uses, which is `toInt()` in the open-source `image` package compiled into the same binary (`PixelUint8.setRgba`).

> **Integration note.** `protocol.iotbt_pack_hsv` takes hue and saturation from the colour and the value from the brightness. A brightness above 0 never gives V5 = 0. Before this was fixed (after 2.0.1-beta35) the integration sent `E2 0B <hue 1-240> <E0 OR level>`: the `E0` is the three low saturation bits, so every colour went out fully saturated, white went out as hue 0 at saturation 7 of 15 (a pink), the hue had 24 steps, and the level followed a gamma 2.2 curve that sent 0 below about 15%.

## Family 2: segment

Lamps and addressable strips. Confirmed on products 121, 170 and 173.

| Action | Payload | Evidence |
|---|---|---|
| Power | `3B 23/24 00 00 00 00 00 <fade 24-bit> 00 00 <cks>` (the standard `3B` power command), or the two-byte `71 23` / `71 24` from the current app's device page | `3B`: **[capture]** issue #83; **[json]** `switch_led_v2` from version 0. `71`: **[asm]** `_onSendPowerCommand`; **[capture]** issue #114 (product 170). The integration sends `3B`, which works on #83 and #114 |
| Colour | `E1 03 <preview> 14 <flag> 00 <n> n x (A1 hs_hi hs_lo V)`, n up to 20 | **[capture]** issue #83. **[asm]** `buildColorfulHEXCommand`, `command_protocol_lib/wifi&ble/symphony2.0_E1.dart:918-963`. Byte 3 is a constant `0x14`, not the count; the count is byte 6. The integration sends `E1 03 00 14 00 00 14` + 20 entries, so the two bytes coincide. Dazzle Bright rounds hue, saturation and V; ZENGGE truncates V. Dazzle sends `E1 22` instead for the `rgb_w_mix` / `rgb_cw_mix` products (86, 101, 103-107, 110, 133, 183), see below. |
| White (product 170 only) | `E0 01 00 B1 00 00 00 00 <bright> 00 00 14 00 00` | **[capture]** issue #114. Same layout as the `E0 01` command below with mode `B1` |
| Paint single LEDs | `E1 0D <motion> <direction> <density> <speed> 00 <hs_hi> <hs_lo> <V> 64 <mask>` | See "Paint" below |
| Scene | `E1 01 ...` | See doc 20 |
| Music | `E1 05 ...`, modes 1-26 | See doc 20 |
| LED count, preview | `E1 08 FF <len_hi> <len_lo> 00 64 3C 64 78 64 00 00 <segments>` | See "LED count" below |
| LED count, save | `E0 14 01 00 <points_hi> <points_lo> <segments> 00` | See "LED count" below |
| State query | `EA 81 8A 8B` | **[json]** |

**Mix products** **[asm]**: Dazzle Bright sets `useCustomV2Command` when `mixType() > 0` (1 for the DP `rgb_w_mix`, 2 for `rgb_cw_mix`, `symphony_controller_config.dart:267-286`). For those products the scene page sends `E1 21` in place of `E1 01`, and multi-colour goes out as `E1 22` (`buildHEXMultiV2Cmd`) in place of `E1 03`. Products: 86, 101, 103, 104, 105, 106, 107, 110, 133, 183. ZENGGE has no mix-type concept. None of these products is confirmed on hardware; the integration sends `E1 01` / `E1 03`.

Notes:

- The integration sends `n` = 20 identical entries. The app allows up to 20 distinct entries **[asm]**, which would give per-section colour. Not implemented.
- Each entry is `A1` + packed hue and saturation + value. The app packs `(hue << 7) | sat` **[asm]**, and so does the integration since 2.0.1-beta35.
- A palette entry can also be white: `B1 <cct> 64 <bright>` **[asm]** (`toColorTypeProtocol`, `symphony2.0_E1.dart:1087-1210`). Not used by the integration.
- The white channel on product 170 is one fixed warm white. The database gives a `white` tab to 83, 86, 101, 103-107, 110, 118, 122, 133, 170, 171, 174, 175, 179, 181, 183, 184, 188, 220, 227 **[db]**. Only 170 is enabled, from its capture.

### Paint: `E1 0D`

The vendor app's paint page ("Smear", database function `smear_hc3`) lights single LEDs and can animate them. **[capture]** HCI logs of Magic Home Pro 1.6.5 on an IOTBTB6D lamp (product 170, 200 LEDs, one segment), December 2026, no issue. The decompiled builder was not looked up (Magic Home names it `buildSmearHEXV2Command`, with an `isRotate` argument); the layout is from the captures.

| Bytes | Value | Evidence |
|---|---|---|
| 0-1 | `E1 0D` | **[capture]** |
| 2 | motion | **[capture]** The app's "Efekt dynamiczny" sheet: `00` still (static), `01` flowing water, `03` twinkling stars, `08` accumulation, each the app's first choice. `03`, `04` and `05` are the three options of twinkling stars (strobe, flicker, breathe in the app); **[device]** compared with the app, `03` is flicker and `04` breathe, so `05` is strobe **[inferred]**. `06` and `07` are the two options of blinking stars; **[device]** `06` makes stars appear, `07` makes them go out. The app also sent `02` when its direction arrow changed on flowing water; what `02` does on its own was not tested. |
| 3 | direction | **[capture]** `01`, `02` after a direction change. **[device]** `02` reverses flowing water and accumulation. |
| 4 | density, 0-100 | **[capture]** `50` (80, the app's default), `1B` after the slider was set to 27 %. Shown by the app for the star motions. |
| 5 | speed, 0-100 | **[capture]** `64` (100), `4A` after the slider was set to about 75 %, `11` at 17 %. |
| 6 | `00` | **[capture]** The same in every frame. Meaning not known. |
| 7-8 | `hs_hi hs_lo`, `(hue << 7) \| sat` | **[capture]** `00 64` red, `1E 64` yellow, `3C 64` green. **[inferred]** The packing of `E1 01` and `E1 03`. The capture has only even hues at saturation 100. |
| 9 | V, 0-100 | **[capture]** `64`. **[device]** `00` turns the masked LEDs off. |
| 10 | `64` | **[capture]** Meaning not known. |
| 11- | LED mask, `ceil(led_count / 8)` bytes | **[capture]** LED 1 is bit 7 of byte 11, LED 8 bit 0. 25 bytes for 200 LEDs. |

- Transport `0x0A` **[capture]**. The integration sends the same.
- One frame paints one colour. LEDs outside the mask keep their colour: the app's later frames leave out the LEDs of other colours **[capture]**.
- The app sends one frame per colour on each edit, and the frame carries every LED of that colour on its canvas, including LEDs painted in an earlier session **[capture]**.
- Bytes 2-5 apply to the whole picture. When a motion setting changes, the app sends one frame again (the last colour's) with the new bytes, not one per colour **[capture]**. Every frame carries the current settings, so a frame with motion `00` stops the animation **[inferred]**.
- The lamp sends no state frame after `E1 0D`. A state query afterwards returns mode `66` (doc 08) **[capture]**.
- The wrapper takes at most 254 payload bytes, so a frame covers at most 1944 LEDs **[inferred]**.

The integration (`lednetwf_ble.paint_leds`, `lednetwf_ble.set_paint_motion`, the paint card) keeps the picture and its motion settings in Home Assistant, because the lamp cannot report them. Every frame carries the motion settings. A motion change on its own sends one frame, for the colour with the most LEDs. The first paint after start-up, after any other command, or after a state frame in another mode sends the whole picture: one frame with `V = 0` for the unlit LEDs, then one frame per colour. Later paints send only the colours that changed, each with all its LEDs, as the app does. Frames are 50 ms apart **[inferred]**. The grid size is the LED count per segment from the state frame **[inferred]**; lamps with more than one segment are not tested.

Open:

- Odd hues and saturation below 100 (pitfall 13): paint hue 121 at saturation 30 (`3C 9E`) and check for pale green.
- Whether `E1 0D` turns on a lamp that is off, and what it does over a running scene.
- Motion `02` on its own, and bytes 6 and 10.
- On the lamp, accumulation once started only after a few minutes and stopped short of the end **[device]**. Not understood.
- State frame byte 8 read `04` with motion `03`, byte 9 the speed **[capture]**. Not read by the integration.

## Family 3: E0 01 string lights

Christmas string lights and tree toppers with IR remotes. Confirmed on products 100, 134, 197 and 253 (134: issue #155, Ollny app captures on an IOTBT226). Device notes are in [10_device_specific.md](10_device_specific.md).

| Action | Payload | Evidence |
|---|---|---|
| Power | `E0 01 00 23` (on) / `E0 01 00 24` (off) + 10 zero bytes | **[capture]** issue #126. **[asm]** the voice-control pages' `sendPowerCommand` handlers (not in the blutter dump; libapp `0x30bd1c4` and `0x2eb7228`) call `buildStaticHEXCommon` with preview false and mode `23` or `24`, so byte 2 is `00`. The scene module's `buildPowerV3HEXCommand` (`power/builder.dart:1642`) builds the same 14 bytes with byte 2 = `01`. |
| Colour | `E0 01 00 C1 hs_hi hs_lo V <cct> <cctV> 00 00 14 00 00` | **[capture]** issue #126. **[asm]** the pages' `onSendMixColorCommand` (libapp `0x35af68c` for `voiceControlPage`, `0x306d850` for the other two pages) logs its arguments as `h`, `s`, `v`, `cct`, `cctV` and passes them by name to `buildStaticHEXCommon` (`command_protocol_lib/wifi&ble/common2.0_E0.dart:321`) with mode `C1` and preview false. |
| White (product 88) | `E0 01 00 C1 00 00 00 00 <cctV> 00 00 14 00 00` | The colour command with V = 0 and the white level in `cctV`. **[asm]**, and **[capture]** issue #155: the Ollny app sends exactly these bytes for warm white on product 134 (warm is `cct` 0, cool is `cct` 0x64). See "White on the E0 01 family" below. |
| White (product 134) | `EC 13 01 1A 00x8 4B 10` + 16 x `<zone> 00 00 00 00 <level> 00` | The static zone command (`EC 13`, fixed) with every zone on the warm-white LED. **[device]** issue #155: pure warm white, where the `C1` command above (and the vendor app) mixes in blue. Brightness changes flicker briefly, as every zone update does on that string; the `C1` command does not flicker. 2.0.1-beta37 sent `E1 23` here. See "Per-zone colours" below. |
| Per-zone colours | `EC 13 ...` (static with effect `0x1A`, and animated) | See "Per-zone colours" below |
| Scene | `E1 21 ...` | See doc 20 |
| Music (device microphone) | `EC 03 ...` on `voiceControlIIPage` products; `E1 24 ...` on `voiceControlPage` (87, 88, 100, 195) and `voiceControlSymphonyPage` (253, 514) products | **[asm]**, see doc 20 |
| State query | `EA 81 8A 8B` | **[capture]** |

`E0 02` effects are ignored by this family **[device]** (197, 253, 134). The pattern "power and `E0 01 00 A1` colour work under the `v3` override, `E0 02` effects do nothing, and the state reply has byte 7 = `0x24`/`0x25`" marks an E0 01 device.

### White on the E0 01 family

**[db]** The database gives the function `temp_warm` to products 88, 134 and 2456 and to no other product of the family. None has `temp_cct`. **[asm]** `getDeviceMixType` (`magichome2_control_page/src/config/voice_control/voice_control_config.dart:259`) turns `temp_cct` into mix type 1 ("RGBWW"), `temp_warm` into 2 ("RGBW") and anything else into 0 ("RGB"). For the "RGBW" type the colour picker has the tabs Color, White, Mixed light and Slider (`voice_control_ii_color_biz_component/pick_color_component/effect.dart`, `_initState`).

**[asm]** There is no separate white command. The colour and the white level travel together in the `C1` command:

- `cct` (byte 7) is `EffectColor.cct`, 0-100.
- `cctV` (byte 8) is the white level, 0-100.
- On `voiceControlPage` both levels come from one mix ratio `r` (0 to 1): `V = v x r` and `cctV = cctV x (1 - r)` (`voice_control_home_biz_component/effect.dart`, `_onSendRGBColor`). White alone is therefore V = 0 with the level in `cctV`.
- `voiceControlPage` passes a zero fade (bytes 9-11 `00 00 00`); the other two pages pass 200 ms (`00 00 14`).

Integration note: products 88 and 134 get a white colour mode with brightness only. On 88 the command is `E0 01 00 C1 00 00 00 00 <level> 00 00 14 00 00`, with `cct` 0, the warm end. **[capture]** issue #155 confirms these bytes are what the Ollny app sends on 134. On that string the result visibly mixes in blue, in the app too, and cool white (`cct` 0x64) comes out turquoise. The integration therefore whites product 134 with the static zone command (`EC 13`, fixed), every zone on the warm-white LED, which the tester saw as pure warm white (`const.IOTBT_E0_PAINT_WHITE_PRODUCT_IDS`). This is a deliberate difference from the vendor app, kept on device evidence for 134 only. Colour and white together ("Mixed light") are not offered. Product 2456 is in the set and is not routed to the family (database row, no launcher).

### Per-zone colours: `EC 13` and `E1 23`

Exposed as the `lednetwf_ble.set_zones` action (README, "Zone colours"), which sends `EC 13` for every effect, `static` included (effect `0x1A`). E0 01 family only. Both commands go out with cmdId `0x0A`. A colour entry is 7 bytes: `<zone> hs_hi hs_lo V cct cctV 00`, the same colour fields as the `E1 21` palettes (doc 20). `cctV` 100 with the colour at 0 lights a zone pure warm white; `cct` 100 with `cctV` 0 leaves it dark **[device]** (134).

**Version rule** **[asm]**: both apps send `EC 13` only when the device-state version is 6 or above. Below 6, or when the version is unknown, they send the committed `E1 23` form instead (Dazzle Bright mixin `0x2f9dd44`, `cmp x0,#6; b.lt` at `0x2f9ddfc`; ZENGGE `state.dart` `0x14738b8`). The version is `DeviceBaseInfoState.version` (field `0x83`, byte 5 of the device-info data, parser libapp `0x248898c`); that it equals the LED version the integration holds is **[inferred]**. The integration sends `EC 13` at every version. No E0 01 product below version 6 is known yet (134 reports firmware 0x31, 253 firmware 0x07).

**`E1 23`, the multi-frame editor's preview.** The zones hold their colours. Not sent by the integration since 2.0.1-beta38; 2.0.1-beta37 sent it for `static` and for white on 134.

```
E1 23 01 1A 00 00 64 00 <n> n x (00 hs_hi hs_lo V cct cctV 00)
```

**[asm]** `buildSmearHEXV2Command` (`command_protocol_lib/wifi&ble/symphony2.0_E1.dart:6`) and `buildHEXSymphonySmearV2Cmd` (`symphony_scene/builder.dart:13720`); header field names were not recovered. **[capture]** issue #155: the Ollny app's multi-frame page sends this as a live preview on every edit, always with 16 entries and the zone byte 0. **[device]** (134): replayed from the capture, the zones held still for minutes and through `E0 01` power off and on. Byte 2 `00` also worked. Byte 3 `0x1A` is "fixed" in the app's `CmdSmearSingleEffectType` enum. The state reply after `E1 23` is the same as after `EC 13` fixed apart from the speed byte, which reads `0x64`.

The committed form, which both apps send below version 6, is `E1 23 <isRandomCode << 1> <effect> 00 00 <speed> <n_hi> <n_lo>` + entries **[asm]**: byte 2 is the preview flag (bit 0) with isRandomCode in bit 1, byte 6 the speed, bytes 7-8 the entry count. The meaning of bytes 4-5 was not recovered.

**`EC 13`, per-zone colours** (the app's smudge page), still with effect `0x1A` or animated.

```
EC 13 01 <effect> 00 00 00 00 00 00 00 00 <speed> <n> n x (zone hs_hi hs_lo V cct cctV 00)
```

| Byte | Field | Notes |
|---|---|---|
| 2 | preview, isRandomCode | Bit 0 preview, bit 1 isRandomCode **[asm]**. `01` (preview) in every capture. The app's committed send uses `00`, or `02` with isRandomCode. The integration sends `01`, confirmed on 134. |
| 3 | effect | `CmdSmearSingleEffectType` **[asm]** (`app_common_command_lib/voice_control_ii/bean/cmd_smear_effect_type.dart`, values in blutter `objs.txt`): loopRight `0x13`, loopLeft `0x14`, marqueeLeft `0x15`, marqueeRight `0x16`, marqueeLeftRight `0x17`, blink `0x18`, breath `0x19`, fixed `0x1A`. **[capture]** issue #155: the Ollny page's seven animation buttons sent `0x13`-`0x19` in that order. **[asm]** the app's single-frame smear page (`_getSmearEffectTypeList`) offers all eight values including fixed, and its send path (`_onSendCommand` → `sendSmearSingleFrameCommand` → `buildSmearSingleFrameBgHexCommand`) builds `EC 13`. The multi-frame page offers only blink and breath, and `getE7SmearEffectTypeList` drops breath. **[capture]** issue #155: the Ollny page has an eighth button, off the right-hand edge of the row, which sent `EC 13 01 1A ... 4B 10`. **[device]** (134): `0x1A` held the zones completely still and through `E0 01` power off and on, with pure warm white from `cctV` and dimming by `cctV`. The integration sends `0x1A` for `static`, 16 entries, a shorter colour list repeated along the string, speed `0x4B`. |
| 4-8 | background | Background colour `hs_hi hs_lo V cct cctV` **[asm]** (`buildSmearSingleFrameBgHexCommand`). Zero in every capture. |
| 9 | page flag | **[asm]**. Meaning not recovered. Zero in every capture. |
| 10-11 | | zero |
| 12 | speed | 1-100, app default `0x4B` (75). **[device]** 1 and 100 visibly slower and faster. |
| 13 | n | Entry count. The app always sends 16 (unused zones all zero). Fewer were accepted; the controller spreads the listed colours along the string **[device]**. |
| 14+ | entries | zone 1-based |

State reply after `EC 13` **[device]** (134): `EA 81 ... 23 66 1A 4B ...`, mode `0x66`, the effect byte, then the speed. It carries no zone colours or level, so the pattern cannot be read back. Every zone update flickers briefly on that string, with either command, in the app too.

The builder for this command is `buildSmearSingleFrameBgHexCommand` in `app_common_command_lib/voice_control_ii/builder.dart`; the 2 December 2026 decode audited that file for `EC 03` only and missed it. Bytes 2, 4-8 and 9 above are from the 5 December 2026 command audit **[asm]**; the rest is from the capture.

`set_zones` is offered on every E0 01 product. Neither app has a smear page on `voiceControlPage` (87, 88, 100, 195); ZENGGE has one only on `voice_control_ii` **[asm]**. The 16-colour limit of `static` matches the app.

**Other writes seen on the Ollny multi-frame page** (issue #155, **[capture]**, not decoded, not implemented): "Finish" sends `E0 30 00 00 00 5E EC 12`, then `E0 31 5E 00 00 00 00 EC 12 ...`, then `E0 1E 00`, which seems to store the pattern as a custom effect and starts a lightning-type animation. `E4 12 00 64 64 00 00` set a red background colour. `E0 0E 01` is sent when leaving the edit page; the lights return to their previous state.

## Family 4: v3

Ordinary bulbs and mood lights whose firmware reaches the `common2_0` minimum version. Confirmed on product 62 (JM Zengge ZJ-BBLA-RGBWW, Briturn app).

| Action | Payload | Evidence |
|---|---|---|
| Power | `71 23/24` | **[device]** PR #101 |
| Colour | `E0 01 00 A1 hs_hi hs_lo V 00 00 00 00 14 00 00` | **[capture]** PR #101. **[asm]** `buildV3HEXCommand`, `magichome2_send_command/src/color/builder.dart:2124` |
| Effect | `E0 02 00 <id> <speed> <bright>` | **[json]** `scene_data_v3`. Not confirmed on product 62. |
| State query | `EA 81 8A 8B` | **[capture]** PR #101 |

This device ignores `E2 0B`, plain `3B A1` and `31` colour commands, although each write completes without error **[device]**.

Product 62 declares `temp_value_v2` and has warm and cool white LEDs. The integration gives product 62 no colour temperature, because an `IOTBT` device takes its capabilities from product `0x00`. Open item.

## The `E0 01` command (shared by families 2, 3 and 4)

`E0` is the app's third-generation command prefix. `E0 01` is the static colour and power command.

```
E0 01 <preview> <mode> <hs_hi> <hs_lo> <V> <cct> <cctV> <gradient x3> <delay x2>
```

14 bytes, no checksum. **[asm]** `buildStaticHEXCommon` (`command_protocol_lib/wifi&ble/common2.0_E0.dart:550-556`), `buildV3HEXCommand` and `buildNewColorHEXCommand` (`magichome2_send_command/src/color/builder.dart:2124`, `:1624-1712`).

| Byte | Field | Notes |
|---|---|---|
| 0-1 | `E0 01` | |
| 2 | preview | `00` in every capture. `01` previews without saving **[inferred]** from the name. |
| 3 | mode | See the mode table |
| 4-5 | hue and saturation | `(hue << 7) OR sat`, big-endian. Hue 0-360, saturation 0-100. |
| 6 | V | Colour value 0-100. This byte is the brightness. |
| 7 | cct | Colour temperature 0-100 **[asm]** (named argument of `buildStaticHEXCommon`) |
| 8 | cctV | White brightness 0-100 **[asm]** |
| 9-11 | gradient | 24-bit fade time. `00 00 14` in every capture. **[asm]** `buildStaticHEXCommon` writes the `gradient` duration in units of 10 ms (microseconds / 1000 / 10), so `0x14` is 200 ms. |
| 12-13 | delay | 16-bit. `00 00` in every capture. **[asm]** the `delay` duration in seconds. |

Mode bytes:

| Mode | Meaning | Evidence |
|---|---|---|
| `23` / `24` | Power on / off (all other bytes zero) | **[capture]** #126, **[asm]** |
| `25` | Sent by one of the voice-control power handlers when the state to set is null **[asm]**. Toggle **[inferred]**. Not implemented. | **[asm]** `sendPowerCommand`, libapp `0x30bd1c4` |
| `A1` | RGB colour (hue, saturation, V) | **[capture]** PR #101, **[asm]** |
| `B1` | White: `cct` and `cctV` (bytes 4-6 zero) | **[capture]** #114 (cct 0), **[asm]** `buildHEXDimCctBrightnessCmd`, `symphony_scene/builder.dart:9059` |
| `B9` | Warm white, level in the V byte | **[asm]** `buildHEXSetWarmWhiteCmd`, `:8490` |
| `C1` | RGB and white together | **[capture]** #126, **[asm]** `onSendMixColorCommand` (voice-control pages), `buildC1RGBCCTHEXCommand`, `color/builder.dart:323` |
| `C3` | RGB only | **[asm]** `buildC3RGBHEXCommand`, `:164` |
| `C4` | White only (`cct`, `cctV`) | **[asm]** `buildC4CCTHEXCommand`, `:6` |
| `29` / `2A` / `2C` | Set speed / speed up / speed down. Byte 4 is the value, the rest zero. Changes the speed of a running effect without restarting the effect. | **[asm]** `buildStaticSpeedHEXCommon`, `common2.0_E0.dart:109-217`. Meaning of `2A`/`2C` **[inferred]**. Not implemented. |

The integration sends `A1` (v3), `C1` (E0 01 family) and `B1` (segment white on product 170), always with `cct` = 0. `cctV` is 0 as well, except in the white mode of products 88 and 134. On a product 197 the `A1` form also sets a solid colour **[device]**.

A second `C1` builder exists in the app's scene module: `buildStaticColorHEXCommon` (`magichome2_send_command/src/voice_control/builder.dart:1862`) writes `E0 01 01 C1 hs_hi hs_lo V <cct> <cctV> 00 00 02 00 00`, with preview `01` and a 20 ms fade **[asm]**. The control pages do not use that builder for the live colour.

Two other forms exist in the app and are not used by the integration **[asm]** / **[json]**:

- `switch_led_v3` = `E0 01 <preview> 3B <open> 00 x5 <gradient x3> <delay x2>` (15 bytes, keeps the `3B`)
- `buildColorV3HEXCommand` = `E0 01 <preview> 3B A1 hs_hi hs_lo V 00 00 <t x3> <g x2>` (15 bytes)

## Other `E0` commands

| Command | Layout | Evidence |
|---|---|---|
| `E0 02` | `E0 02 <preview> <id> <speed> <bright>`: effect | **[json]**, **[asm]**, **[capture]** |
| `E0 03` | `E0 03 <preview> <D1 colour or B1 white> <v1> <v2> <v3> <speed> <bright> <extent 1-3>`: candle | **[asm]** `magichome2_send_command/src/candle/builder.dart:6-200`. Not implemented. |
| `E0 0B` / `E0 0C` | Power-on behaviour: set / query | **[asm]** `electrify_mode/builder.dart`. Not implemented. |
| `E0 0E 01` | Exit preview | **[asm]** `buildExitPreviewCommand`, `common2.0_E0.dart:805`. Dazzle Bright sends it when its LED points page closes (`onSendQuitPreviewCmd`). ZENGGE sends it only from its colour calibration page; its points page never sends it (not verified). An older note called this capture "effect speed". Not sent by the integration. |
| `E0 10` / `E0 11` / `E0 12` | Device microphone: style and sensitivity / colour list / query | **[asm]**, see [18_sound_reactive_music_mode.md](18_sound_reactive_music_mode.md). Not implemented. |
| `E0 14` | LED settings save, see below | **[asm]**, **[capture]** |
| `E0 16` | `E0 16 00 <wiringType>`: channel wiring on non-addressable controllers | **[asm]** `magichome2_send_command/src/common/builder.dart:6`. Not implemented. |
| `E0 43` | `E0 43 <mac x6>`: factory reset (`reset_v2`) | **[json]**. Recorded so that nobody sends the command by accident. |

## LED count: `E1 08` and `E0 14`

Used by the segment family. The LED count is **16-bit big-endian** in both commands **[asm]**. Older notes treated the high byte as a constant `00` and limited the count to 255. Fixed in 2.0.1-beta33; the bytes are identical for counts up to 255.

**`E1 08`, live preview** (sent by the app on every keystroke):

```
E1 08 FF <len_hi> <len_lo> <c1_hi c1_lo> <c2_hi c2_lo> <c3_hi c3_lo> <c4_hi c4_lo> <last>
```

- **[asm]** `buildEffectLengthHEXCommand`, `command_protocol_lib/wifi&ble/symphony2.0_E1.dart:7344`.
- The four colours are preview colours in packed `(hue << 7) OR sat` form. The integration sends `00 64 3C 64 78 64 00 00` (red, green, blue, none), as in the capture.
- The last byte carries the segment count in the issue #83 capture **[capture]**.

**`E0 14`, save:**

```
E0 14 <mode> <icType> <points_hi> <points_lo> <segments> <wiringType>
```

- **[asm]** `buildLEDSettingsCommand`, `command_protocol_lib/wifi&ble/common2.0_E0.dart:2241`.
- The LED-count page sends mode `01`, icType `00`, wiringType `00`. This is what the integration sends. **[capture]** issue #83: `E0 14 01 00 00 3C 01 00` for 60 LEDs and 1 segment.
- The IC-type page sends mode `00` with the IC index and a wiring type: `E0 14 00 <ic> <pH> <pL> <seg> <wiring>`. Both apps have this page **[asm]**. The IOTBT812 capture `E0 14 00 <1-4> 01 90 00 01`, once labelled "effect brightness", fits that layout (IC index 1-4, 400 LEDs, wiring 1 = `rgb`). That reading is **[inferred]** from the layout.
- **`E1 0A 01 <ic> <wiring>`** is the IC-type preview, sent on each IC selection before the `E0 14` save **[asm]** `buildHEXIcTypeCmd`, `symphony_scene/builder.dart:9697` (Dazzle Bright; ZENGGE has the same builder). That builder has two branches, like the calibration builders below: it takes an optional header list, and with a header it sends `EF 46 <header...> 01 <ic> <wiring>` instead **[asm]**. The last byte is the wiring type, the same `WiringType` value the `E0 14` save carries (settled, see the table below). Not sent by the integration. Which products show the page is **not** settled: no product in either shipped `ble_devices.json` declares the `ic_2811FIC` function that the app's `_IC2811FICConfig` generator looks for (0 hits in both apps **[json]**), and an earlier list of products here was drawn from that function and is withdrawn. What a given device offers comes from its `icList` profile attribute, see "IC type values" below.
- A preview without a save does not persist **[device]** (issue #83).
- The app's own upper limit for the count was not found. The options form accepts up to 1000.
- This family has no colour-order byte. The IC index selects the order, because each IC entry is a chip whose channel order is fixed in silicon. There is no separate order field to write. See "IC type values" below.

### Wiring type values

The `wiringType` byte of `E0 14` and `E1 0A` is the app's `WiringType` enum, which says how many channels
the controller drives. It is **not** an RGB/GRB channel ordering **[asm]** (`magichome2_control_page/share.dart:2130`
for the enum, `WiringTypeExt.value` at `share.dart:696`, instances in the Dazzle Bright constant pool at
`pp+0x1b5f0`, `List<WiringType>(9)`):

| Value | Name | Meaning |
|---|---|---|
| 0 | `none` | not set |
| 1 | `rgb` | three channels |
| 2 | `rgbw` | RGB plus a white channel |
| 3 | `rgbwBoth` | RGBW with colour and white lit together |
| 4 | `rgbcw` | RGB plus warm and cool white |
| 5 | `rgbcwBoth` | RGBCW with colour and white lit together |
| 6 | `dimw` | single dimmable warm channel |
| 7 | `dimc` | single dimmable cool channel |
| 8 | `cct` | colour temperature only |

The IC-type page's "W both" toggle is what picks 3 over 2, and 5 over 4 (`_onRgbBothChanged` and
`onUpdateRgbwBoth`, `symphony_settings_page/ic_type_page/effect.dart:665`). So a plain addressable RGB strip
sends 1, which is what the IOTBT812 capture shows.

Nothing in either app reorders colour channels on the phone. Every read of the IC and wiring fields across
the whole disassembly is inside the IC-type page, and the hue goes out of `E1 03` raw. A light whose red and
green are exchanged has the wrong IC index written to it, and only the device can put that right.

### IC type values

The IC index of `E0 14` and `E1 0A` names a driver chip, not a colour order. The index-to-name table is
bundled in both apps as `symphonyIC` in
`packages/zg_app_builtin_assest/assets/js_bundle/60_surplife.js`, reached through
`getSymphonyICList()` (the whole table) and `getSymphonyIC(icIndex)` (one lookup) **[json]**.

The two app builds disagree. Surplife ships 30 entries, Dazzle Bright 37. Every index they share agrees
except 22, which is `P9865E` in Surplife and `HSRGBWW` in Dazzle Bright, so an index must not be mapped to
a name without saying which build the name came from.

| Index | Surplife | Dazzle Bright | `wireType` |
|---|---|---|---|
| 1 | `{mc_universal}` | `{mc_universal}` | |
| 2 | SM16703P | SM16703P | |
| 3 | WS2812E | WS2812E | |
| 4 | UC1903B | UC1903B | |
| 5 | `{mc_universal}` RGBW | `{mc_universal}` RGBW | RGBW |
| 6 | ASL14040 | ASL14040 | |
| 7 | IC2811F | IC2811F | |
| 8 | RGBW_TM1814 | RGBW_TM1814 | RGBW |
| 9 | `{mc_universal}` RGBCW | `{mc_universal}` RGBCW | RGBCW |
| 10 | MC-RZ 1.0 | MC-RZ 1.0 | |
| 11 | PT2086 | PT2086 | |
| 12 | MC-RZ 3.0-4CH(RGBW) | MC-RZ 3.0-4CH(RGBW) | |
| 13 | P9866B | P9866B | |
| 14 | MC-RZ 3.0-3CH(RGB) | MC-RZ 3.0-3CH(RGB) | |
| 15 | AS1720(RGBW) | AS1720(RGBW) | RGBW |
| 16 | SM16705P(RGBW) | SM16705P(RGBW) | RGBW |
| 17 | P9873A(RGBW) | P9873A(RGBW) | RGBW |
| 18 | R16F096A | R16F096A | |
| 19 | P9865F | P9865F | |
| 20 | UCS7604(RGBW) | UCS7604(RGBW) | RGBW |
| 21 | WS2805(RGBCW) | WS2805(RGBCW) | RGBCW |
| 22 | **P9865E** | **HSRGBWW** | |
| 23 | WS2815B(RGBW) | WS2815B(RGBW) | RGBCW |
| 24 | RGB_3939 | RGB_3939 | |
| 25 | SM16714(RGBW) | SM16714(RGBW) | RGBCW |
| 26 | WYRGBW | WYRGBW | |
| 30 | GJRGBWC | GJRGBWC | |
| 31 | XXRGBWC | XXRGBWC | |
| 32 | SM16803PB | SM16803PB | |
| 33 | MLSP03 | MLSP03 | |
| 34-40 | - | 1369, 9866J, 9864T, HSRGBWC, WS2815F, SK6816, SM18105E | |

Indices 27, 28 and 29 are in neither build. The `wireType` column is a field on the entry itself,
`wireType: {name, invalidPid}`, naming the channel layout the chip implies and the products it may not be
offered to (`invalidPid: [182, 183, 86, 103]` on every entry that has one). It carries the same meaning as
the `WiringType` enum above and, again, no colour order.

**The table is only the name lookup.** Which indices a given device offers is a per-device profile
attribute, `icList`, value 4 of the 33-value `ZGExpandAttr` enum that also carries `cloudLib`,
`supportPointSetting`, `supportColorCalibration` and `supportDeviceMicrophone` **[asm]**
(`SymphonyControllerConfig.getAttrICList`,
`magichome2_control_page/src/config/symphony/symphony_controller_config.dart`, reading through `getBean()`
and failing with "Unsupport ic verison: "). Nothing in the bundled data says which entries product 173, or
any other product, is shown. Only the device's own profile does, so that question can be answered from a
phone and not from the decompile.

For completeness: the five non-trivial channel orders `RBG`, `GRB`, `GBR`, `BRG` and `BGR` appear as
strings in the Dazzle Bright constant pool exactly once each, consecutively at `pp+0x109ce0`, and only inside
`ble_flash_controller_page/ble_flash_controller_send_page` under the label "排序通道" (sort channel),
beside brightness algorithm, point count, overall speed and mic sensitivity **[asm]**. That is a factory
flashing page for writing a controller's defaults, not a setting offered for a paired light, which is
consistent with the paragraph above: a user cannot choose a channel order in either app.

The device reports the values in its `EA 81` state: byte 16 is the IC chip type id, bytes 17-18 are the LED count, byte 23 is the segment count (1 when the frame is 23 bytes or shorter), byte 26 is the wiring type **[asm]** (`SymphonyDeviceInfo.formData`, Dazzle Bright `magichome2_control_page/src/bean/symphony_device_info.dart:1673-1924`). Byte 16 was read as the segment count until issue #160: on the #83 capture the IC id happened to be 1, while product 170 lamps report 5 and 52.

### Colour calibration

A segment lamp whose red and green are exchanged is corrected in the lamp, not on the host. Both apps
carry a colour calibration page that writes the correction into the lamp, where the correction persists:
`magichome2_device/src/pages/color_calibration_page/` (`action`, `effect`, `reducer`, `state`, `view`,
`bean/tile_select_item`), reached from the device settings page through
`SettingLogic._gotoColorCalibrationPage` and the route name `colorCalibrationPage` **[asm]**. Whether a
product offers the page is a per-device profile attribute, `supportColorCalibration`, value 10 of the
`ZGExpandAttr` enum beside `icList` above, so the decompile does not say which products show it.

Three builders sit behind the page, in `magichome2_send_command/src/color_calibration/builder.dart`
**[asm]**:

| Builder | Use |
|---|---|
| `buildColorCalibrationPreview` | live preview while a tile is selected (`CommandColorCalibrationPreviewParams`) |
| `buildColorCalibrationHEXCommand` | the save (`CommandColorCalibrationParams`) |
| `buildSigMeshColorCalibration` | the same save for mesh devices |

The page walks the user through the channels one at a time: `_sendColor`, `_onNextStep`, `_onChecked`,
`_onPrevious` and `_onComplete` in `color_calibration_page/effect.dart`, with `_queryChannelSwitchStatus`
reading the lamp back through `HRSymphonyActionCreator.queryChannelStatus`.

**The frame.** Both builders have two branches, chosen on an optional header list passed as the builder's
last argument. With no header, or an empty one, the frame takes the older `E0` form; with a header, it
takes the `EF` form, which carries the header bytes between the opcode and the payload **[asm]**
`color_calibration/builder.dart:6` and `:676`:

| Step | Builder | No header | With a header |
|---|---|---|---|
| Preview | `buildColorCalibrationPreview` | `E0 15 00 00 <r> <g> <b> <w> <c>` | `EF 49 <header...> <r> <g> <b> <w> <c>` |
| Save | `buildColorCalibrationHEXCommand` | `E0 13 00 <i1> <i2> <i3> <i4> <i5>` | `EF 4A <header...> <i1> <i2> <i3> <i4> <i5>` |

`E0 13` and `E0 15` are the two opcodes [05](05_basic_commands.md) lists as colour calibration and not
implemented. Which devices take the `EF` branch is **not** settled: the header comes from the params
object, and nothing in the page says which products supply one.

**The preview payload** is one byte per channel in the enum's own order red, green, blue, warm white,
cold white, `FF` for the channel being shown and `00` for the rest **[asm]**. The page's `_sendColor`
maps the const list `[r, g, b, w, c, dim]` (`List<ChannelType>(6)` in the constant pool) through a closure
that returns 255 on a match and 0 otherwise, then passes the first five. The preview is therefore a raw
channel drive, which is how the page lights one channel at a time and asks what colour the user sees.

**The save payload** is the user's answers: the 1-based channel index of each tile the user ticked, in the
order ticked, built in `_onComplete` as `items.where(isChecked).map(ChannelTypeExt.value).toList()` and
printed by the app under the name `_indexList` **[asm]**. `ChannelTypeExt.value`
(`color_calibration_page/bean/tile_select_item.dart:6`) gives red 1, green 2, blue 3, warm white 4,
cold white 5, and maps the `dim` channel to 4 as well. The save is a channel permutation written into the
lamp, which is why it survives a power cycle and why the reported IC type does not change.

Mesh devices take `buildSigMeshColorCalibration` with the same five values, chosen on an entity type of
`SIG_M_D` **[asm]** `color_calibration/adapter/fish_redux.dart:120`.

The params classes keep no field names in the Dart snapshot, so the mapping above comes from tracing the
builders and the page rather than from the class. The integration does not implement calibration: a user
runs the page once in the vendor app and the lamp is right from then on, for Home Assistant as well.

Confirmed on hardware: a product 173 / firmware `0x22` lamp driving a GRB strip showed red as green while
reporting IC type 1, `{mc_universal}`. One run of the app's colour calibration made the lamp render plain
RGB correctly, with nothing changed on the host and with the reported IC type still 1 (PR #217). The
correction is therefore held separately from the IC type, and a host-side channel permutation would
double-swap a calibrated lamp.

## Open items

- `E1 24` music (87, 88, 100, 195, 253, 514), the `voiceControlPage` scene list (87, 88, 100, 195) and warm white (88, 134) are implemented from the app and not confirmed on a device.
- The scene list `voiceControlSymphonyPage` shows for 253 and 514 was not read. Those products keep the default table (253 with its engine limit from issue #130).
- Which command the curtain page sends for an IC-selectable curtain (97, 173, 174, 179). One capture from 97 or 179 would settle the split inside the curtain launcher.
- Whether `symphonyCarrierPage` (594, 595) and `voiceControlSymphonyIIPage` (624, 636) belong with the E0 01 family.
- Colour temperature for v3 products (product 62). No E0 01 product has `temp_cct` in the database, so the `cct` byte is always sent as zero.
- Colour and white together ("Mixed light") on products 88 and 134.
- Product 73: the vendor app's effect names, and whether the `E1 05` music modes the family is offered work on it (`music_data_v3` in the database suggests another command). Other products with stateProtocol `wifibleChristmasCC` may belong in `IOTBT_DUAL_COLOR_PRODUCT_IDS`; none is added without a device.
- State from adverts: for BLE version 6 and above the advert carries the whole V2 state. The integration reads power only for `IOTBT` devices.
- Which devices take the `EF` branch of the colour calibration builders rather than the `E0 13` / `E0 15`
  branch. The frames themselves are decoded above; what supplies the header list is not. One HCI capture of
  the calibration page would settle it, and would also confirm the index order the save carries.
- Whether `E0 14` mode `01` leaves the stored IC type and wiring type alone. The integration sends `E0 14 01 00 <pH> <pL> <seg> 00` on an LED-count save (`protocol.build_iotbt_segment_led_commit_command`), so if mode `01` does not mean "count only" it writes IC type 0 and wiring type `none` every time. Reading `EA 81` byte 16 before and after an LED-count change on one segment lamp would settle it.
