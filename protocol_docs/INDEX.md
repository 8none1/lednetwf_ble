# LEDnetWF BLE Protocol Documentation

**Version**: 4.9
**Updated**: 31 December 2026 (the colour calibration frames decoded: `E0 15` preview, `E0 13` save, and their `EF` forms)

These documents describe the Bluetooth protocol of Zengge-platform LED lights as used by the `lednetwf_ble` integration. The protocol was worked out from captures of the vendor apps, from the decompiled apps (the old Zengge Java app, and the Flutter apps Surplife and Dazzle Bright), and from tests on real lights.

## How to read these documents

- **Documents 02, 05, 08, 19 and 20 and this index were rewritten in December 2026** from the code and the latest decompile. They are the authority.
- Documents 03, 06, 07, 10, 17 and 18 date from December 2025 and carry a correction block from December 2026 at the top or in place. Where an older section disagrees with a corrected one, the corrected one is right.
- Documents 04, 09, 15 and 16 date from December 2025 and have had small corrections only. The `63` reply layout in 16 and 17 and the IC tables in 17 were corrected on 5 December 2026.
- Claims carry an evidence label where the source matters: **[asm]** vendor app disassembly, **[json]** / **[db]** vendor app data, **[capture]** vendor app traffic or a device reply, **[device]** confirmed on hardware, **[inferred]** reasoned and not seen.
- The code is the final word on what the integration sends. `ai_instructions/DISCOVERIES.md` is the dated log of corrections.
- The 5 December 2026 command audit compared every command and parser with two vendor apps: Dazzle Bright and ZENGGE (`com.zengge.blev2`, the app that pairs `LEDnetWF`-named devices). Where the two apps disagree, the documents say so. The full report is `/home/will/source/jadx/projects/lednetwf/analysis/COMMAND_AUDIT.md` on the maintainer's machine.

## Document index

| # | File | Description |
|---|------|-------------|
| 01 | [01_quick_reference.md](01_quick_reference.md) | UUIDs, discovery, the most common commands |
| 02 | [02_manufacturer_data.md](02_manufacturer_data.md) | **Advertisements**: manufacturer data, service data, state in adverts, name-only packets |
| 03 | [03_device_identification.md](03_device_identification.md) | Product IDs and capabilities in the old Java app |
| 04 | [04_connection_transport.md](04_connection_transport.md) | Connection, the 8-byte transport header, the cmdId byte, JSON-wrapped replies |
| 05 | [05_basic_commands.md](05_basic_commands.md) | **Power, colour, white, brightness**: the `3B` and `31` commands |
| 06 | [06_effect_commands.md](06_effect_commands.md) | **Effect commands** by device type, speed scales |
| 07 | [07_effect_names.md](07_effect_names.md) | Effect names and counts for every device type |
| 08 | [08_state_query_response_parsing.md](08_state_query_response_parsing.md) | **State frames**: `81` (V1) and `EA 81` (V2) |
| 09 | [09_python_guide.md](09_python_guide.md) | Minimal Python example |
| 10 | [10_device_specific.md](10_device_specific.md) | Device notes: curtain lights, string lights, test reports |
| 15 | [15_static_effects_with_bg_color.md](15_static_effects_with_bg_color.md) | Static effects with foreground and background colour (`41`) |
| 16 | [16_query_formats_0x63_vs_0x44.md](16_query_formats_0x63_vs_0x44.md) | Symphony queries `63` and `44` |
| 17 | [17_device_configuration.md](17_device_configuration.md) | LED settings: colour order, LED count, IC type (`62`, `63`, `66`) |
| 18 | [18_sound_reactive_music_mode.md](18_sound_reactive_music_mode.md) | Sound reactive mode on lights with a microphone (`73`) |
| 19 | [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md) | **`IOTBT` devices**: product routing, the four command families, `E0 01`, per-zone colours (`E1 23`, `EC 13`), LED count |
| 20 | [20_scene_and_music_commands.md](20_scene_and_music_commands.md) | **Scenes and music**: `E1 21`, `E1 01`, `E1 05`, `EC 03`, `E1 24` |
| - | [archive/](archive/) | Superseded notes, kept for history. Do not rely on them. |

Numbers 11 to 14 were merged into other documents in December 2025.

## Common tasks

| Task | Document |
|------|----------|
| Parse an advertisement | [02](02_manufacturer_data.md) |
| Work out which commands a device needs | [19](19_iotbt_families_and_routing.md) for `IOTBT` names, otherwise [05](05_basic_commands.md) and [06](06_effect_commands.md) |
| Set colour, white or brightness | [05](05_basic_commands.md) |
| Set an effect | [06](06_effect_commands.md), [20](20_scene_and_music_commands.md) |
| Find an effect name or count | [07](07_effect_names.md) |
| Parse a state reply | [08](08_state_query_response_parsing.md) |
| Set LED count or colour order | [17](17_device_configuration.md), [19](19_iotbt_families_and_routing.md) for the segment family |
| Sound reactive and music modes | [18](18_sound_reactive_music_mode.md), [20](20_scene_and_music_commands.md) |

## Key concepts

### Identify a device by product ID

- Advert without service data: manufacturer data bytes 8-9.
- Advert with service data: service data bytes 8-9. The manufacturer data then holds state only.
- From a state reply: byte 1 of an `81` reply, bytes 3-4 of an `EA 81` reply.
- The first byte of manufacturer or service data is part of the manufacturer code. That byte is not a status and not a device type.

### `IOTBT` is a name, not a product

A device whose name starts with `IOTBT` takes its capabilities from product `0x00`, and the product ID the device advertises selects one of four command families: the curtain-light set (called "telink" in the options, for historical reasons), segment, E0 01 string lights, and v3. `IOTBT` is not product `0x80`, and the protocol is not Telink mesh. See [19](19_iotbt_families_and_routing.md).

### Command generations

| Generation | Looks like | Checksum |
|---|---|---|
| Legacy | `31` colour, `71` power, `61` effects | yes |
| v2 | `3B <mode> ...` (13 bytes), `38` effects | yes |
| v3 | `E0 <sub> <preview> ...` | no |
| Symphony 2.0 | `E1 <sub> ...` | no |

A product can move from one generation to the next with a firmware update.

### Effect commands at a glance

| Device | Command | Checksum |
|--------|---------|----------|
| SIMPLE controllers | `61`, or `38` + brightness, or `E0 02` | yes / yes / no |
| Symphony controllers (0xA1-0xAD) | `42` (numbered), `41` (static with two colours) | yes |
| Ring light (0x1D, 0x53) | `38`, 4 bytes | **no** |
| `IOTBT` | `E0 02`, `E1 01` or `E1 21` | no |

## Known gaps and open items

Each item is described in the document named.

| Item | Document |
|---|---|
| `E1 24` music (87, 88, 100, 195, 253, 514), the `voiceControlPage` scene list (87, 88, 100, 195) and warm white (88, 134) are implemented from the app and not confirmed on a device | [19](19_iotbt_families_and_routing.md), [20](20_scene_and_music_commands.md) |
| `EC 03` music modes are not confirmed on a device | [20](20_scene_and_music_commands.md) |
| Full V2 state from adverts; state for the E0 01 family | [02](02_manufacturer_data.md), [08](08_state_query_response_parsing.md) |
| Microphone on 0xA4, 0xAA, 0xAB; `E0 10` on newer mini controllers | [18](18_sound_reactive_music_mode.md) |
| Colour temperature on v3 products; colour and white together on E0 01 products 88 and 134 | [19](19_iotbt_families_and_routing.md) |
| Ring and fill lights (0x53, 0x1D) are not asked for their LED settings, so form defaults left untouched are not written | [17](17_device_configuration.md) |
| Places where the integration does not send what the app sends | below |

### Where the code and the app disagree

The protocol documents describe the protocol as the vendor app implements it. This list is the one place that names every known case where the integration sends something else. Each entry says why. "Kept" means a capture or a user report confirms what the integration sends, on a firmware for which the app's form has not been seen on the wire.

**Kept on field evidence**

1. **Power on products 0x33, 0x35 and 0x41 is `3B 23/24` at every LED version.** Below the version the database gives for `switch_led_v2` (9, 8 and 8) the product's only power function is `switch_led`, template `71 23/24 0F cks` (**[json]**); the app's device page sends the two-byte `71 23/24` at every version (**[asm]** `_onSendPowerCommand`). Kept: issue #86 (two 0x33 strips working on 2.0.1-beta8), issue #71 (0x35 bulbs), issue #119 (0x41 at LED version 4, power and brightness confirmed). `const.POWER_3B_FIELD_CONFIRMED_PRODUCT_IDS`. [05](05_basic_commands.md)
2. **Colour on product 0x33 is the 9-byte `31 R G B 00 00 F0 0F cks`.** The app's form is `31 R G B 00 00 0F cks` (**[json]**, **[asm]**). Kept: issue #86. `const.COLOUR_0x31_9BYTE_FIELD_CONFIRMED_PRODUCT_IDS`. [05](05_basic_commands.md)
3. **SIMPLE products stay on `31` colour at every version.** The app moves to `3B A1` once the product has `colour_data_v2` (0x08 / 0x3C from 1, 0x06 / 0x07 / 0x48 from 2, 0x33 from 9, RGBCW bulbs from 8). Kept: `31` is confirmed on product 0x08 at LED version 3 (issue #99) and is what the app sent a product 0x08 at LED version 5 in the issue #24 capture; on 0x35, issue #106 asks to stay on `31` until the state decode is settled. The same holds for white on 0x06, 0x07, 0x48 and the RGBCW bulbs: the integration sends `31` white, the template and ZENGGE Java form, while Dazzle Bright's `rgb_cct` page sends `3B B1` at every version (**[asm]**). [05](05_basic_commands.md)
4. **Segment family `E1 01`, `E1 03`, `E1 08`, `E0 14` and `3B` go out with cmdId `0x0B`.** The current app sends `0x0A` (**[asm]**; **[capture]** issue #114). Kept: `0x0B` works on IOTBT6BA (#83) and IOTBTC68 (#114), and on IOTBT4B0 (#97) an `E1 01` with `0x0A` did nothing. `E1 05` music is sent with `0x0A`, as the app does. [19](19_iotbt_families_and_routing.md)
5. **E0 01 family.** `E0 01 00 23/24` power is no longer a difference: the app's voice-control pages send byte 2 = `00` themselves (**[asm]** `sendPowerCommand` calls `buildStaticHEXCommon` with preview false); only the scene module's builder has `01`. What does differ:
   - **Colour fade.** `E0 01 00 C1` goes out with the fade `00 00 14` (200 ms) on every product. `voiceControlPage` (87, 88, 100, 195) passes a zero fade; the other two pages pass 200 ms. Kept: the issue #126 capture, and product 100 is confirmed on the command as sent.
   - **Scene names on 87, 88, 100 and 195.** Seven scenes of the app's `voiceControlPage` list keep the name of the byte-identical scene those products already had (for example "Birthday" for the app's "Colorful breath"), so that automations keep working. The bytes are the app's.
   - **Scene list source.** The app prefers a list from its remote config (`PresetSceneConfig`) over the built-in `defaultList`. The integration uses the built-in list.
   - **`E1 24` and `EC 03` music** are sent with isOpen / micOpen = 1 and each mode's default colours; the app sends the state of its microphone switch and the colours the user has chosen.

   [19](19_iotbt_families_and_routing.md), [20](20_scene_and_music_commands.md)
6. **`E1 05` bytes 5, 6 and 24 are zero**; the app sends per-preset values and a direction of 1-4. Kept: the template came from a capture that works on the curtain-light family; no capture shows the app's values. [20](20_scene_and_music_commands.md)
7. **Ring light and fill light (0x53, 0x1D) use the 4-byte `38` effect command and the `62` / `63` LED settings.** Dazzle Bright drives product 83 with `E1` / `E0 14` and has no entry for 29. ZENGGE has FillLight builders for the `38` effect, the `62` write and the `63 12 21 96` query (**[asm]** `comman_for_fill_light.dart:3316-3560`, `set_light_data_usecase.dart:253-500`); the integration sends the query as `63 12 21 F0 86`. Kept: long-standing v1 behaviour on real ring lights. [06](06_effect_commands.md), [17](17_device_configuration.md)
8. **Segment family power is `3B 23/24`.** The current app's device page sends the two-byte `71 23` / `71 24` to these products (**[asm]** `_onSendPowerCommand` calls `buildPowerHEXCommand`; **[capture]** issue #114, product 170). Kept: `3B` is what the earlier app sent in the issue #83 capture, and it works on IOTBT6BA (#83) and IOTBTC68 (#114). [19](19_iotbt_families_and_routing.md)
9. **The dimmer brightness read-back is scaled by the declared state protocol.** Products 0x17, 0x21 and 0x41 report brightness in byte 6 of the 14-byte `81` reply, and the app reads it as 0-255 whatever the product and version (**[asm]** `parserWifiBleLightDIMState`). Below LED version 4, where these products declare `wifibleBrightness`, the field is a 0-127 one: **[capture]** issue #214, a 0x41 at LED version 3 answered 30% with 38 and 40% with 51, so the app's own slider halves there too. From version 4 they declare `wifibleLightStandardV2` and echo the percentage unchanged (**[capture]** issue #119, `0x4D` / `0x39` / `0x64` for 77% / 57% / 100%, in an `EA 81` reply). A 14-byte reply from a product on the newer protocol has never been seen and keeps the 0-255 reading. [08](08_state_query_response_parsing.md)

**Not changed, no evidence either way**

10. **`symphonyE1` products under a `LEDnetWF` name** (0x56, 0xAA-0xAD) get `3B A1` colour (the app's `colour_data_v2`, so that part matches) and `42` / `41` effects with `62` / `63` LED settings, where the app uses `E1 01` scenes and `E1 08` / `E0 14`. The `E1` set is only sent to `IOTBT`-named devices. Both apps agree: Dazzle Bright's database gives 83, 86, 170 and 171 `symphonyE1` and 172 and 173 `curtainLightE2`, with no `get_symp_config_v2` / `symp_config_v2` (**[json]**). ZENGGE, the app that pairs `LEDnetWF` names, routes 170, 173 and 584 to its Symphony page (`E1 03`, `E1 01`, `E1 05`, `E1 08`, `E0 14`, `E0 01 B1`, `3B` power) and 172 to its curtain page, with no test of the device name (**[asm]** `ble_control_module/control_router.dart:469-531`). No capture from a `LEDnetWF`-named unit exists, so the bytes are unchanged. Of these IDs only 86, 170, 171 and 173 are in `IOTBT_SEGMENT_PRODUCT_IDS`. [06](06_effect_commands.md)
11. **Product 0x54** is sent `38` effects with brightness and offered Candle Mode. The database gives it `scene_data` (`61`) only and no candle function. The entry was copied from the v1 integration's `model_0x54.py`, which v1 chose from manufacturer data byte 0; the device behind it in issue #24 is product 0x08. No product 0x54 capture exists. [10](10_device_specific.md)
12. **Product 0x5B (91)** is a SIMPLE strip: 9-byte `31` colour, `38` effects with inverted speed, Candle Mode. The database gives 91 the `hc3` row of 121 and 170 (`E1 01` scenes, `E1 03` colour, `E0 14` LED settings), and no launcher and no panel opens product 91 in this app build, so what the app sends cannot be read. 2.0.1-beta35 re-typed 91 as a Symphony controller (`3B A1`, `42` / `41`, `62` / `63`); those are not the database's commands for 91 either, and the change was reverted. The typing came from the v1 integration's `model_0x5b.py` in the same way as 0x54. No product 0x5B capture exists. [06](06_effect_commands.md), [10](10_device_specific.md)
13. **Product 0xA1 settled effects** are offered with `41`; the database gives 0xA1 no `symp_fixed_data`. **Product 0xA2**: `45 03` brightness and `47` warm white are not sent. [05](05_basic_commands.md), [06](06_effect_commands.md)
14. **Product 0xD1** (not in the database) gets `38` effects with inverted speed. [06](06_effect_commands.md)
15. **CCT-only and dimmer products below their `temp_value_v2` / `bright_value_v2` version** are sent `3B B1` / `3B 01`; the app's legacy forms are `31 <warm> <cool> 00 03 01 0F` and `31 <level> 00 00 03 00 0F`. Their power below the `switch_led_v2` version is `71`; whether the app prefers `72` (`switch_led_v1`) there was not found. [05](05_basic_commands.md)
16. **Products 0x10 and 0x1A** are offered effects 37-56; the database declares 1-100. [06](06_effect_commands.md)
17. **Fades.** Dazzle Bright's builders default to a 200 ms fade (`00 00 14`) on `3B A1` and `3B B1`; the JSON templates and ZENGGE's Java builders use 300 ms (`1E`), and ZENGGE's Dart colour path sends no fade. The integration sends 0 unless a transition is asked for, and only offers transitions on product 0x27. [05](05_basic_commands.md)
18. **Power before an LED version has been seen.** The app always has the version (stored when the device is bound). The integration sends `3B` to a product whose `switch_led_v2` starts above version 0 until an advert or a state reply has given the LED version, then follows the database. `3B` is what every release up to 2.0.1-beta34 sent these products. [05](05_basic_commands.md)
19. **Curtain-light `E2 0B` never carries value 0 for a brightness above 0.** The app sends value 0 at the bottom of its slider (**[capture]** `e2 0b 01 e0`), which leaves the light dark. [19](19_iotbt_families_and_routing.md)
20. **Symphony effect speed read-back** (0xA2-0xAD, 0x56): fixed. Byte 5 of the `81` effect-mode reply echoes the 0-100 speed as sent (0xA3 replies, 2 Dec 2026). Only 0xA1 keeps the old 1-31 decode, unconfirmed. [08](08_state_query_response_parsing.md)
21. **Product 0x3C (60)** is driven as a SIMPLE controller (`31` / `3B` colour, `38` effects, `39` candle, `73` microphone), and the `38` form is field-proven. Both apps open product 60 on `rgbControllerPage` (Dazzle Bright `launcher_rgb_controller.dart:15-50`, ZENGGE `control_router.dart:547-552`), which sends `E0 01` colour, `E4 01` / `E4 02` presets and `E0 10` / `E0 11` microphone (**[asm]**, not verified; whether the page checks firmware was not traced). If a 0x3C at LED version 3 or above reports effects or the microphone not working, try `E4 01` and `E0 10` first. [06](06_effect_commands.md), [18](18_sound_reactive_music_mode.md)

**Fixed in 2.0.1-beta35** (found in the December 2026 audit against the app)

| Was | Now | Evidence |
|---|---|---|
| Segment colour wrote `A1 <hue // 2> <sat> <V>` | `(hue << 7) OR sat`, the packed form | **[asm]** `toColorTypeProtocol`; **[capture]** issue #114 `a1 4b e4 64` |
| Candle sent `39 01 ... 00` | `39 D1 R G B <speed> <bright> <extent 1-3>` | **[capture]** issue #24; **[json]**; **[asm]** |
| Two functions named `build_effect_command_0x38` | One. Bytes unchanged | code |
| `deviceMinVer` compared with the BLE version | Compared with the LED version | **[asm]** `ble_bind_help.dart`, `getDps` |
| `async_step_options` and its strings had no caller | Removed | git history (`dd790b8`) |
| Advert SIMPLE effect: speed from byte 16, brightness from byte 17 | Speed from byte 17, no brightness | **[capture]** issue #99 |
| Advert sensitivities 1-31 multiplied by 100/31 | Read as they are | **[asm]** raw read; **[json]** range 0-100; no capture for the rule |
| A 27-byte service data value returned nothing | Parsed with the 14-byte offsets | **[asm]**, **[java]** |
| `build_cct_command_0x3B` and `parse_state_response` docstrings | Corrected | code |
| 0xA1 sent `3B` power, `3B A1` colour, `42` effects, `63 12 21 F0` query | `71`, `31 R G B 00 00 0F`, `61 <hi> <lo> <speed> 0F`, `63 12 23 36` | **[json]** |
| 0xA2 sent `3B` power and `3B A1` colour | `71`, `46 R G B 00 00` | **[json]** |
| `3B` power to products with no `switch_led_v2` at their version | `71 23/24 0F` (except items 1 and 18 above) | **[json]** |
| 9-byte `31` to RGB-only and RGBW products | The product's 8-byte form (except item 2 above) | **[json]**; **[capture]** issue #24 for 0x08 |

**Fixed after 2.0.1-beta35** (final audit against the app, December 2026)

| Was | Now | Evidence |
|---|---|---|
| beta35 sent CCT lamps 9 and 28 `35 B1 <cct> <bright> 00 00 00 01` | `3B B1` again | **[asm]** the CCT pages send white through `_onSendCCTCommand` and `buildCCTHEXCommand`; no builder emits `35`. `35 B1` is a **[json]** template the pages do not use |
| beta35 typed product 0x5B as a Symphony controller | SIMPLE strip again (item 12) | **[db]** functions are `hc3`; no launcher, no panel, no capture |
| beta35 sent `71` power when no LED version had been seen | `3B` until an LED version is seen (item 18) | every release up to beta34 |
| Bundled data: 0xA3 `switch_led_v2`, `colour_data_v2`, `bright_value_v2` from version 1 | From 0. At LED version 0 an 0xA3 gets `3B` power, not `71` | **[db]** Dazzle Bright v43 |
| Curtain-light colour `E2 0B <hue 1-240> <E0 OR level>`: white sent as hue 0 at saturation 7/15, hue in 24 steps, gamma 2.2 level | 16-bit word: 7-bit hue, 4-bit saturation, 5-bit value, linear | **[asm]** `buildHEXColorFulSingleColorCmd`; **[capture]** `e2 0b 51 ff`, `e2 0b a1 ff`, `e2 0b 01 e0..ff` |
| An advert packet with service data only re-applied the scanner's stored manufacturer data | Manufacturer data is used only when the raw packet carries it | code; packet sizes |
| 0xA1 effect-mode reply renamed the effect through the 1-100 table | The effect that was set is kept | code |
| An `IOTBT` device took its product ID from `81` byte 1 (8 bits): 595 became 83 | Not for the eight low bytes that match a listed product | code; **[asm]** launcher lists |
| This list gave `E0 01 00 23/24` power as differing from the app | Not a difference (item 5) | **[asm]** libapp `0x2eb7228`, `0x30bd1c4` |

## Source references

| Source | What it is | Where (maintainer's machine) |
|---|---|---|
| Dazzle Bright app, blutter disassembly | Command builders, launchers, state parsers of the current Flutter app. Written reports with file and line references are in `analysis/`. | `/home/will/source/jadx/projects/dazzlebright/` |
| Surplife app, jadx output and JSON assets | `ble_devices.json`, `wifi_dp_cmd.json`, `ZGHBDevice.java` | `/home/will/source/jadx/projects/surplife/` |
| ZENGGE app (`com.zengge.blev2`), blutter disassembly and jadx output | The app that pairs `LEDnetWF`-named devices. Used for the December 2026 command audit (`analysis/COMMAND_AUDIT.md`). | `/home/will/source/jadx/projects/lednetwf/` |
| Old Zengge app, jadx output | `tc/b.java` (commands), `dd/i.java` (effects), `com/zengge/wifi/Device/` | `/home/will/source/jadx/projects/zengee/` |
| Captures | `pcap/surplife.pcapng`, `pcap/surplife_after_upgrade.pcapng` (product 194), and captures attached to GitHub issues | this repository, GitHub |

How to repeat the decompile: [SNIFFING_BLE_TRAFFIC.md](../SNIFFING_BLE_TRAFFIC.md#alternative-reading-the-vendor-app).

## Version history

| Date | Changes |
|------|---------|
| 31 Dec 2026 | v4.9 - The colour calibration frames decoded from the builders: preview `E0 15 00 00 <r> <g> <b> <w> <c>` driving one channel at a time, save `E0 13 00 <i1>..<i5>` carrying the channel permutation the user ticked, and the `EF 49` / `EF 4A` forms the same builders send when a header list is supplied. Command builders in this app can hold two opcodes, one per branch. Docs 19 and 05. |
| 29 Dec 2026 | v4.8 - The vendor app's colour calibration page and its three builders, the device-side fix for a segment lamp with swapped red and green; confirmed on a product 173 / fw `0x22` lamp. The frame is not decoded. Doc 19. |
| 29 Dec 2026 | v4.7 - The `symphonyIC` index-to-name table, bundled in both apps and differing at index 22; `icList` as a per-device `ZGExpandAttr`, so the offered IC entries are not in the decompile; the `ic_2811FIC` product list withdrawn. Doc 19. |
| 14 Dec 2026 | v4.6 - The `wiringType` byte of `E0 14` and `E1 0A` decoded as the app's `WiringType` enum (channel layout, not a colour order). Doc 19. |
| 9 Dec 2026 | v4.5 - Whole-picture paint `59` on the FillLight 0x1D and on 0xA3 / 0xA4 / 0xA7 / 0xA9, from the ZENGGE app, tested on a 0x1D and a 0xA3. Doc 06. |
| 8 Dec 2026 | v4.4 - Segment paint `E1 0D` (single LEDs) from a capture on product 170; state mode `66`. Docs 19 and 08. |
| 5 Dec 2026 | v4.3 - Command audit against Dazzle Bright and ZENGGE. cmdId rules of both apps; MTU and CCCD order; `63` reply layout (points and segments big-endian after `00/01 63`); per-product IC tables for 0xA1-0xA9; `81` byte 4 is colour order plus wiring on SIMPLE products; `EA 81` SymphonyDeviceInfo tail; `EC 13` header fields and the version 6 rule; `E1 03` header; disagreement items 3, 7, 9, 16 and 20. |
| 2 Dec 2026 | v4.2 - Final audit against the app. `E2 0B` described as the packed word; `35 B1` labelled a template; page and template forms of `71` power told apart; product 0x5B back to a SIMPLE strip; segment power and the `C1` colour bytes added to the kept list. |
| 2 Dec 2026 | v4.1 - Documents 05 and 06 state the app's per-product, per-version command choice, with integration notes where the code differs. The disagreement list is split into kept, not changed and fixed. |
| 2 Dec 2026 | v4.0 - Vendor app decompile findings. New docs 19 and 20. Docs 02, 05 and 08 rewritten. Effect counts brought in line with the code. "IOTBT = 0x80" and "IOTBT is Telink mesh" corrected throughout. Session notes moved to `archive/`. |
| 31 Aug 2026 | v3.9 - `E0` v3 wrapper, product ID in service data |
| 7 Dec 2025 | v3.8 - Merged firmware-version effects into doc 06, brightness v2 into doc 05 |
| 6 Dec 2025 | v3.1 to v3.7 - Query formats, colour order, LED count, sound reactive, advert parsing |
| 5 Dec 2025 | v3.0 - Consolidated 18 files into 11 |
| 3 Dec 2025 | v2.0 - Initial split documentation |
