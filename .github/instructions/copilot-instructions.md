# LEDnetWF BLE v2 Integration - Development Guidelines

## Project Mission

Build a **new** Home Assistant integration (`lednetwf_ble`) for LEDnetWF Bluetooth Low Energy devices from scratch, based on reverse-engineered protocol documentation rather than copying from the old integration.

### Goals
- Clean, maintainable codebase with minimal files
- Protocol-driven implementation based on `protocol_docs/`
- Dynamic capability detection for unknown devices
- Proper BLE advertisement parsing and state monitoring
- Support for all LEDnetWF/IOTWF/IOTB device variants

## Architecture

### Key Principles
1. **Protocol docs are the source of truth** - Always check `protocol_docs/` before implementing
2. **No per-model files** - Use capability probing instead of hardcoded model classes
3. **Accept unknown devices** - Probe capabilities at runtime rather than rejecting
4. **Separate transport layer** - 8-byte header wrapping/unwrapping in `protocol.py`

### File Structure
```
custom_components/lednetwf_ble/
├── __init__.py      # Integration setup, Bluetooth callbacks
├── config_flow.py   # Device discovery and configuration UI
├── const.py         # Constants, enums, capability mappings
├── device.py        # BLE connection management, state, commands
├── light.py         # Home Assistant Light entity
├── number.py        # Effect speed Number entity
├── protocol.py      # Transport layer, command builders, response parsers
├── manifest.json    # Integration metadata
├── strings.json     # UI strings
└── translations/    # Localization files
```

## Protocol Reference

The protocol is documented in `protocol_docs/` (start at `INDEX.md`). Summary:

### Device Discovery
- **Name filter**: accept `LEDnetWF*`, `IOTWF*`, `IOTB*`
- **Product ID**: manufacturer data bytes 8-9 when the advert has no service data; service data bytes 8-9 when service data is present (manufacturer data is then state only)
- Devices named `IOTBT*` resolve capabilities as product `0x00`; the advertised product ID selects one of four command families (`protocol_docs/19_iotbt_families_and_routing.md`)

### Command Formats
- **0x3B**: power, colour (`A1`), white (`B1`), brightness (`01`). Bytes 7-9 are a fade time, never RGB
- **0x31**: colour and white for SIMPLE devices
- **0x61 / 0x38**: SIMPLE effects (IDs 37-56), inverted 1-31 speed
- **0x42 / 0x41**: Symphony numbered effects and static two-colour effects
- **0xE0, 0xE1, 0xEC**: IOTBT families (no checksum)
- **0x62 / 0x63**: LED settings write / query
- **0x81, 0xEA 0x81**: state query and reply

### Transport Layer
All commands are wrapped with an 8-byte header:
```
[0x00, seq, 0x80, 0x00, len_hi, len_lo, len + 1, cmdId] + payload
```

## Capability Detection

### Known Devices
Product IDs in `PRODUCT_CAPABILITIES` table have documented capabilities.

### Unknown Devices
For unknown product IDs:
1. Accept the device (don't reject)
2. Mark as `needs_probing: True`
3. During setup, probe by:
   - Send state query, wait for response
   - Test RGB: set R=0x32, check if reflected in state
   - Test WW: set WW=0x32, check state
   - Test CW: set CW=0x32, check state
   - Restore original state
4. Cache probed capabilities in config entry

## Code Standards

### Python Style
- Type hints on all function signatures
- Async/await for all I/O operations
- Use `protocol_docs/` references in docstrings

### Home Assistant Conventions
- Proper entity lifecycle (async_added_to_hass, async_will_remove_from_hass)
- Use Home Assistant's bluetooth component APIs
- Implement options flow for runtime configuration
- Support Bluetooth advertisement state updates

### Error Handling
- Never crash on unknown device features
- Log warnings with hex dumps for debugging
- Provide safe defaults for unknown modes
- Graceful degradation for unsupported capabilities

## Key Protocol Documentation

| Document | Content |
|----------|---------|
| `protocol_docs/INDEX.md` | Index, key concepts, open items |
| `02_manufacturer_data.md` | Advertisement formats |
| `04_connection_transport.md` | 8-byte header, cmdId |
| `05_basic_commands.md` | Power, colour, white, brightness |
| `06_effect_commands.md` | Effect commands and speed scales |
| `08_state_query_response_parsing.md` | `81` and `EA 81` state frames |
| `19_iotbt_families_and_routing.md` | IOTBT families and product routing |
| `20_scene_and_music_commands.md` | Scene and music payloads |

## Testing

- Run `python3 -m pytest tests -q`
- Test with actual hardware when possible
- Request debug logs from users for new device variants
- Verify capability probing works for unknown product IDs
- Check state updates from BLE advertisements
- Validate disconnect delay behavior

## Adding Support for New Features

1. Check protocol documentation first
2. Add to `protocol.py` with source reference in docstring
3. Update `const.py` if new capabilities needed
4. Update `device.py` to expose new functionality
5. Update entity files (light.py, number.py) if UI needed
