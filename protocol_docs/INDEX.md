# LEDnetWF BLE Protocol Documentation

**Version**: 4.0
**Updated**: 2 December 2026 (integration 2.0.1-beta34)

These documents describe the Bluetooth protocol of Zengge-platform LED lights as used by the `lednetwf_ble` integration. The protocol was worked out from captures of the vendor apps, from the decompiled apps (the old Zengge Java app, and the Flutter apps Surplife and Dazzle Bright), and from tests on real lights.

## How to read these documents

- **Documents 02, 05, 08, 19 and 20 and this index were rewritten in December 2026** from the code and the latest decompile. They are the authority.
- Documents 03, 06, 07, 10, 17 and 18 date from December 2025 and carry a correction block from December 2026 at the top or in place. Where an older section disagrees with a corrected one, the corrected one is right.
- Documents 04, 09, 15 and 16 date from December 2025 and have had small corrections only.
- Claims carry an evidence label where the source matters: **[asm]** vendor app disassembly, **[json]** / **[db]** vendor app data, **[capture]** vendor app traffic or a device reply, **[device]** confirmed on hardware, **[inferred]** reasoned and not seen.
- The code is the final word on what the integration sends. `ai_instructions/DISCOVERIES.md` is the dated log of corrections.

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
| 19 | [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md) | **`IOTBT` devices**: product routing, the four command families, `E0 01`, LED count |
| 20 | [20_scene_and_music_commands.md](20_scene_and_music_commands.md) | **Scenes and music**: `E1 21`, `E1 01`, `E1 05`, `EC 03` |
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
| Product 0xA1 and 0xA2 are sent `3B` commands; the app uses `71` / `31` / `61` (0xA1) and `71` / `46` / `45` / `47` (0xA2) | [05](05_basic_commands.md) |
| CCT lamps 9, 28 and 55 are sent `3B B1`; the app uses `35 B1` | [05](05_basic_commands.md) |
| `71` power for products with no `switch_led_v2`; 8-byte `31` forms | [05](05_basic_commands.md) |
| Product 100's own scene list and the `E1 24` music command for 87, 88, 100, 195 | [19](19_iotbt_families_and_routing.md), [20](20_scene_and_music_commands.md) |
| `EC 03` music modes are not confirmed on a device | [20](20_scene_and_music_commands.md) |
| Full V2 state from adverts; state for the E0 01 family | [02](02_manufacturer_data.md), [08](08_state_query_response_parsing.md) |
| Microphone on 0xA4, 0xAA, 0xAB; `E0 10` on newer mini controllers | [18](18_sound_reactive_music_mode.md) |
| Colour temperature on v3 and E0 01 products | [19](19_iotbt_families_and_routing.md) |
| Candle command type and amplitude bytes (`39 01 ... 00` sent; the app sends `39 D1 ... <extent 1-3>`) | below |

### Where the code and the app disagree

Found while writing these documents. None has a bug report against it.

1. **Segment colour drops the odd-hue bit.** `build_iotbt_segment_color_command` writes `A1 <hue // 2> <sat> <V>`. The app packs `(hue << 7) OR sat`, so an odd hue needs `sat + 128` in the third byte. The scene palettes in the same file already use the packed form. Effect: one degree of hue.
2. **Candle mode.** `build_candle_command` sends `39 01 R G B <speed> <bright> 00`. The app's template is `39 <exeType> <value x3> <speed> <bright> <extent>` with exeType `D1` for colour and extent 1-3 (**[json]** range, **[asm]** for the `E0 03` form). An extent of 0 is outside the declared range.
3. **Two functions named `build_effect_command_0x38`** in `protocol.py`. The second replaces the first.
4. **Device version.** Function selection compares `deviceMinVer` with the BLE version. The app probably compares the LED version (**[inferred]**).
5. **`build_cct_command_0x3B` docstring** says 0 is cool and 100 is warm. The caller sends 0 for 2700 K and 100 for 6500 K.
6. **`parse_state_response` docstring** calls byte 1 of the `81` reply "mode". The byte is the product ID, and the same code path already uses the byte as a product ID.
7. **The setup flow never shows its LED options step.** `async_step_options` in `config_flow.py` has no caller, so the `config.step.options` strings are unused. LED settings are reached through **Configure** after setup.
8. **`E1 05` music is sent with cmdId `0x0A`** on the segment family, where every other write uses `0x0B`.

## Source references

| Source | What it is | Where (maintainer's machine) |
|---|---|---|
| Dazzle Bright app, blutter disassembly | Command builders, launchers, state parsers of the current Flutter app. Written reports with file and line references are in `analysis/`. | `/home/will/source/jadx/projects/dazzlebright/` |
| Surplife app, jadx output and JSON assets | `ble_devices.json`, `wifi_dp_cmd.json`, `ZGHBDevice.java` | `/home/will/source/jadx/projects/surplife/` |
| Old Zengge app, jadx output | `tc/b.java` (commands), `dd/i.java` (effects), `com/zengge/wifi/Device/` | `/home/will/source/jadx/projects/zengee/` |
| Captures | `pcap/surplife.pcapng`, `pcap/surplife_after_upgrade.pcapng` (product 194), and captures attached to GitHub issues | this repository, GitHub |

How to repeat the decompile: [SNIFFING_BLE_TRAFFIC.md](../SNIFFING_BLE_TRAFFIC.md#alternative-reading-the-vendor-app).

## Version history

| Date | Changes |
|------|---------|
| 2 Dec 2026 | v4.0 - Vendor app decompile findings. New docs 19 and 20. Docs 02, 05 and 08 rewritten. Effect counts brought in line with the code. "IOTBT = 0x80" and "IOTBT is Telink mesh" corrected throughout. Session notes moved to `archive/`. |
| 31 Aug 2026 | v3.9 - `E0` v3 wrapper, product ID in service data |
| 7 Dec 2025 | v3.8 - Merged firmware-version effects into doc 06, brightness v2 into doc 05 |
| 6 Dec 2025 | v3.1 to v3.7 - Query formats, colour order, LED count, sound reactive, advert parsing |
| 5 Dec 2025 | v3.0 - Consolidated 18 files into 11 |
| 3 Dec 2025 | v2.0 - Initial split documentation |
