# AI Context: LEDnetWF BLE

**Updated**: 8 December 2026 (integration 3.0.2-beta4)

Context for AI assistants working on this project.

## Project overview

1. **Reverse engineering** the vendor apps (Zengge, Surplife, Dazzle Bright) to understand the BLE protocol of Zengge-platform LED lights
2. **Documenting** the protocol in `protocol_docs/`
3. **Implementing** the Home Assistant integration in `custom_components/lednetwf_ble/`

The goal is local control of BLE LED lights (strips, bulbs, controllers, string lights) from Home Assistant with no cloud service.

## Repository layout

```
protocol_docs/              Protocol documentation. Start at INDEX.md
  19_iotbt_families_and_routing.md   IOTBT devices: routing and command families
  20_scene_and_music_commands.md     E1 21, E1 01, E1 05, EC 03
  archive/                  Superseded notes. Do not rely on them
custom_components/lednetwf_ble/
  __init__.py               Setup, advert callback, options update
  config_flow.py            Discovery, setup flow, options flow
  const.py                  PRODUCT_CAPABILITIES, IOTBT product ID sets, effect names
  protocol.py               Transport wrapper, command builders, advert and state parsers, scene tables
  device.py                 LEDNetWFDevice: connection, state, command dispatch, family detection
  light.py, number.py       Entities (light, background colour light, Effect Speed)
  paint.py                  Paint picture model for E1 0D (no Home Assistant imports)
  paint_api.py              Paint websocket commands, picture storage, card registration
  frontend/                 lednetwf-paint-card.js, the dashboard paint card
  capabilities.py, commands.py   Data-driven lookups against data/*.json
  data/                     ble_devices.json, ble_dp_cmd.json, wifi_dp_cmd.json from the vendor app
tests/                      pytest suite. Run: python3 -m pytest tests -q
ai_instructions/            This directory
  DISCOVERIES.md            Dated log of corrections. The most current source for recent findings
  QUICK_REFERENCE.md        Product and command lookup
  iotbt_variant_findings.md Investigation log for the IOTBT families (historical, with corrections)
  instructions_doc_review.md  How to review the protocol docs
  archive/                  Finished task briefs and old plans
README.md, TROUBLESHOOTING.md, SNIFFING_BLE_TRAFFIC.md   User documentation
```

There are no per-model files. Version 1 had `models/model_0x53.py` and so on; version 2 replaced them with capability tables. Notes that mention model files are out of date.

## Decompiled apps (maintainer's machine)

| App | Path | Use |
|---|---|---|
| **Dazzle Bright** (Flutter, white label of Surplife) | `/home/will/source/jadx/projects/dazzlebright/` | The best source. `blutter-out/asm/` is the Dart disassembly with function names; `blutter-out/pp.txt` and `objs.txt` are the string pool and constant objects; `jadx-out/` is the Java shell; `extracted/` is the unpacked APK. |
| | `.../dazzlebright/analysis/` | Written reports with asm file and line references: `A_products_routing.md`, `B_commands.md`, `C_state_parsing.md`, `D_effects_catalogue.md` and `D_*.json` |
| | `.../dazzlebright/tools/` | `fb.py` (decoder for the device database `data.mdb`), `mixin_dis.py` (disassembles method bodies blutter did not dump), `scenes.py`, `db_dazzle/`, `db_surplife/` |
| **Surplife** (jadx) | `/home/will/source/jadx/projects/surplife/` | Java sources under `sources/sources/com/zengge/`; JSON under `assets/flutter_assets/packages/magichome2_home_data_provide/assets/` |
| **Old Zengge app** (jadx) | `/home/will/source/jadx/projects/zengee/` | Legacy commands (`31`, `61`, `62`, `73`) and the Symphony effect names |

Key data files in the Flutter apps:

| File | Purpose |
|---|---|
| `ble_devices.json` | Functions and command templates per product, with minimum versions |
| `wifi_dp_cmd.json`, `ble_dp_cmd.json` | Shared command templates (`switch_led_v2`, `scene_data_v3`, `state_upload_v2`, ...) |
| `wifi_device_panel.json` | UI tabs per product (`music` versus `musicMic`) |
| `briturn_core/assets/zg_device_db/data.mdb` | The device database (LMDB / ObjectBox). Lists more products than the JSON. Decode with `tools/fb.py`. |

How to repeat the decompile: `SNIFFING_BLE_TRAFFIC.md`, section "Alternative: Reading the Vendor App".

## Common tasks

### Researching a product ID

```python
import json
path = '/home/will/source/jadx/projects/surplife/assets/flutter_assets/packages/magichome2_home_data_provide/assets/ble_devices.json'
for item in json.load(open(path)):
    if item.get('productId') == 8:  # change this
        print(json.dumps(item, indent=2))
```

Check `protocols`, `hexCmdForms`, `functions` (with `deviceMinVer`) and the state protocol. Then check the launcher tables: the JSON and the database miss many products that the launchers name (`analysis/A_products_routing.md`, section 3.1).

### Verifying documentation

Always verify a claim against the app data, the disassembly or a capture before repeating the claim. `DISCOVERIES.md` lists the errors found so far. Mark what is confirmed and what is inferred.

### Reading a bug report log

Look for, in order:

1. `Device identity for <name>`: product IDs, flags2, versions, protocol override, effect type, raw service data. Written before the first command of a debug session.
2. `Sending to <name>`: every command, as hex.
3. `Advert via <source> ... raw=`: adverts with the raw packet. Often absent, because a connected device stops advertising.
4. State notifications and the state parse lines.

## Device families

| Family | Colour | Effects | Examples |
|---|---|---|---|
| SIMPLE | `31` (or `3B A1` on product 0x27, BLE v5+) | `61` / `38` / `E0 02`, IDs 37-56 | 0x08, 0x33, 0x06, 0x07, 0x35, 0x54 |
| Symphony controllers | `3B A1` | `42` numbered, `41` static with two colours | 0xA1-0xAD, 0x56, 0x80 |
| Ring / fill light | `3B A1` | 4-byte `38`, no checksum | 0x1D, 0x53 |
| `IOTBT` curtain-light set ("telink") | `E2 0B <word_hi> <word_lo>` (7-bit hue, 4-bit saturation, 5-bit value); none on product 73 (dual colour, brightness only) | `E0 02` | products 194, 73 |
| `IOTBT` segment | `E1 03`; single LEDs `E1 0D` | `E1 01` scenes, `E1 05` music | products 121, 170, 173 |
| `IOTBT` E0 01 string lights | `E0 01 00 C1 ...` | `E1 21` scenes, `EC 03` music | products 100, 197, 253 |
| `IOTBT` v3 | `E0 01 00 A1 ...` | `E0 02` | product 62 |

`IOTBT` is a name prefix. Such a device resolves capabilities as product `0x00`, and the advertised product ID picks the family. See `protocol_docs/19_iotbt_families_and_routing.md`.

## Known pitfalls

1. **"Telink" is a misnomer.** The `telink` option value and `IOTBT_PROTOCOL_TELINK` mean the vendor's curtain-light command set. `E0`, `E1`, `EA` are Zengge commands, not Telink mesh opcodes. `0x80` is not an IOTBT product ID or status byte.
2. **The first advert byte is not a device type.** Use the product ID.
3. **With service data present, manufacturer data is state only.** Reading that data as "Format B" gives a nonsense product ID.
4. **Adverts can be replayed.** A proxy that hears a name-only packet makes Home Assistant re-dispatch that proxy's last stored state. The advert callback skips adverts whose raw packet carries no state (`protocol.raw_advert_has_state`).
5. **State replies lag commands** by 100-200 ms. Replies arriving within 0.5 s of a command are held (`STATE_SETTLE_SECONDS`).
6. **`3B` bytes 7-9 are a fade time in 10 ms units, never RGB.** Bytes 10-11 stay zero.
7. **Do not follow a `31` colour command with a `3B 01` brightness command.** The second cancels the first.
8. **Speed scales differ by command.** `61` and `38` use the inverted 1-31 byte; `42`, `E0 02`, `E1 01`, `E1 21` use a percentage. Decode what the device echoes with the scale of the command that was sent.
9. **Sound Reactive sensitivity is not a speed** and is never inverted.
10. **`0x25` means two things** in the `81` reply: effect 37 on a SIMPLE device, or the effect-mode marker on a Symphony device.
11. **The cmdId byte (`0x0A` / `0x0B`) depends on the family.** Take the byte from a capture.
12. **`deviceMinVer` is compared with the LED version, not the BLE version.** `LEDNetWFDevice.device_version` returns the LED version (advert identity byte 11, `81` reply byte 10, `EA 81` reply byte 5) and falls back to the BLE version until one has been seen. The app does the same (`ble_bind_help.dart`, `getDps`). Anything chosen by version (power `71` or `3B`, SIMPLE effect command) can therefore differ between the first command after a cold start and later ones.
13. **Packed hue and saturation looks like "hue / 2, then saturation"** for saturated colours. Test an odd hue with low saturation before writing down a new encoding.
14. **"Does not exist" in an old comment often means "was not in the list that was copied".** Check the app.
15. **Never give a Home Assistant menu path from memory** in a reply to a user.
16. **Existing effect names and IDs must not change.** Automations use them.

## Adding device support

1. Get the product ID from a `Device identity for` log line or a capture.
2. Look the product up in `ble_devices.json`, the device database and the launcher tables.
3. For an `IOTBT` device: add the product ID to the matching set in `const.py` (`IOTBT_E0_PRODUCT_IDS`, `IOTBT_SEGMENT_PRODUCT_IDS`, `IOTBT_V3_PRODUCT_IDS`), with the evidence in the comment. For other devices: add a `PRODUCT_CAPABILITIES` entry.
4. Add a command builder to `protocol.py` only if a new command is needed. Take the cmdId byte from the capture.
5. Add a test that pins the bytes.
6. Update `protocol_docs/` and add an entry to `DISCOVERIES.md` if an earlier claim was wrong.

## Working style

- Be direct and technical. Give hex bytes and file:line references.
- Work in feature branches. Do not commit to `main`.
- Keep changes minimal.
- In text for users (release notes, PR text, issue replies): short factual sentences, British English. When a behaviour depends on a condition, state the condition.
