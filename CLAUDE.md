# LEDnetWF BLE - AI Assistant Instructions

## Project Overview

This is a **Home Assistant custom integration** for controlling BLE LED lights (strips, bulbs, controllers) manufactured by Zengge/Surplife/MagicHome. It works without cloud services by communicating directly over Bluetooth Low Energy.

The project involves:
1. **Reverse engineering** the Surplife/MagicHome Android app (decompiled with JADX)
2. **Documenting** the discovered protocols in `protocol_docs/`
3. **Implementing** the Home Assistant integration in `custom_components/lednetwf_ble/`

## Essential Reading

Before starting work, read the detailed context files in `ai_instructions/`:
- `CONTEXT.md`: full project context, directory structure, decompiled app locations, common tasks, known pitfalls
- `QUICK_REFERENCE.md`: product ID lookup tables, command formats, state response parsing
- `DISCOVERIES.md`: corrections log (documentation errors found and fixed). The most current source for recent findings
- `instructions_doc_review.md`: guidelines for maintaining protocol documentation
- `iotbt_variant_findings.md`: historical investigation log for the IOTBT families
- `AUDIT_BACKLOG.md`: December 2026 command audit, what was not fixed and the decision for each item

Finished task briefs and old plans are in `ai_instructions/archive/`. Do not treat them as current.

## Key Directories

| Path | Purpose |
|------|---------|
| `custom_components/lednetwf_ble/` | Home Assistant integration code |
| `protocol_docs/` | Protocol documentation (start with `INDEX.md`) |
| `ai_instructions/` | Detailed AI context and task instructions |

## Integration Code Structure

| File | Purpose |
|------|---------|
| `const.py` | `PRODUCT_CAPABILITIES` dict: maps product_id to device capabilities |
| `protocol.py` | Command building and response parsing |
| `device.py` | `LEDNetWFDevice` class: BLE connection, state management, command methods |
| `light.py` | Home Assistant `LightEntity` integration |
| `config_flow.py` | Device discovery and setup flow |
| `capabilities.py` | Data-driven capability loading from JSON |
| `data/ble_devices.json` | Device database extracted from the Zengge app |
| `data/ble_dp_cmd.json` | Command templates extracted from the Zengge app |

## Working Practices

- **Verify against the app source.** Documentation can be wrong. Always cross-reference claims against `ble_devices.json`, `ble_dp_cmd.json`, and the decompiled Java source before confirming device behaviour. See `ai_instructions/DISCOVERIES.md` for past errors found.
- **Be direct and technical.** Show command formats in hex, provide file:line references.
- **Work in feature branches.** Do not commit directly to `main`.
- **Run the tests.** `python3 -m pytest tests -q`, and `node tools/check_paint_card.js` after touching the paint
  card, which pytest cannot reach because it is a custom element. CI runs both on push/PR and before a release
  build, see `.github/workflows/tests.yml`.
- **Keep changes minimal.** Only modify what's needed for the task. Don't refactor surrounding code.
- **Bug reports often include log files.** Download and analyse them. Key things to look for: the `Device identity for` line (product IDs, flags2, protocol override, raw service data), product_id detection, capability resolution, command sends ("Sending to"), state notifications, and the state parse conditions line.

## Decompiled App Location

The Dazzle Bright app (Flutter, a white label of Surplife) is at `/home/will/source/jadx/projects/dazzlebright/`. This is the best source for current commands:
- `blutter-out/asm/`: Dart disassembly with function names (command builders, launchers, state parsers)
- `analysis/`: written reports with asm file:line evidence (`A_products_routing.md`, `B_commands.md`, `C_state_parsing.md`, `D_effects_catalogue.md`)
- `tools/`: `fb.py` (device database decoder), `mixin_dis.py` (disassembler for method bodies blutter did not dump)

The Surplife app source (jadx) is at `/home/will/source/jadx/projects/surplife/`. Key paths:
- Java sources: `sources/sources/com/zengge/`
- JSON configs: `assets/flutter_assets/packages/magichome2_home_data_provide/assets/`
  - `ble_devices.json`: device capabilities per product ID
  - `wifi_dp_cmd.json`: command byte templates (e.g. `bright_value_v2`, `colour_data_v2`)
  - `wifi_device_panel.json`: UI tab configs (used for mic detection)
