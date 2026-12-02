---
applyTo: '**'
---

# LEDnetWF BLE Integration - AI Coding Guidelines

The project instructions are in `CLAUDE.md` at the repository root, with detail in `ai_instructions/CONTEXT.md`. Read those first.

Short version:

- Home Assistant custom integration for Zengge-platform Bluetooth LED lights (`custom_components/lednetwf_ble/`).
- Version 2 has no per-model files. Capabilities are in `const.py` (`PRODUCT_CAPABILITIES` and the IOTBT product ID sets), command builders and parsers in `protocol.py`, connection and dispatch in `device.py`.
- The protocol is documented in `protocol_docs/` (start at `INDEX.md`). Verify a claim against the vendor app data or a capture before relying on the claim.
- Work in feature branches. Keep changes minimal. Run `python3 -m pytest tests -q`.
- Do not rename or renumber existing effects: automations refer to them by name.
- Log raw bytes as hex at debug level. Never crash on unknown modes or effects.
