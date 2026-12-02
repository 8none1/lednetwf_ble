# Quick Reference

## BLE Service and Characteristic UUIDs

| UUID | Purpose |
|------|---------|
| `0000ffff-0000-1000-8000-00805f9b34fb` | Service |
| `0000ff01-0000-1000-8000-00805f9b34fb` | Write Characteristic |
| `0000ff02-0000-1000-8000-00805f9b34fb` | Notify Characteristic |

## Device Discovery

| Setting | Value |
|---------|-------|
| Device name filter | Starts with `LEDnetWF`, `IOTWF` or `IOTB` |
| Company ID range | 0x5A00-0x5AFF (23040-23295) |
| Scan mode | BLE_SCAN_MODE_LOW_LATENCY (mode=2) |
| Report delay | 0ms (immediate) |

## Essential Commands

| Purpose | Command Bytes | Notes |
|---------|---------------|-------|
| Query State | `81 8A 8B 96` (`EA 81 8A 8B` for `IOTBT` devices) | Returns 14 bytes (`81 ...`) or a longer `EA 81 ...` frame |
| Set colour (SIMPLE devices) | `31 R G B WW CW <mode> 0F chk` | mode: `F0` RGB, `0F` white, `5A` both |
| Set colour (Symphony, newer firmware) | `3B A1 <hs_hi> <hs_lo> <V> 00 00 00 00 00 00 00 chk` | Bytes 7-9 are a fade time, not RGB |
| Power ON | `3B 23 00 00 00 00 00 00 00 32 00 00 90` | The integration always sends this form to non-IOTBT devices |
| Power OFF | `3B 24 00 00 00 00 00 00 00 32 00 00 91` | |
| Brightness | `3B 01 00 00 <b> 00 <b> 00 00 00 00 00 chk` | 0-100 percent. Only on products with `bright_value_v2`. |
| Effect | `61`, `38`, `42`, `E0 02`, `E1 01` or `E1 21` | Depends on the device, see [06_effect_commands.md](06_effect_commands.md) |

**Note**: All commands must be wrapped in transport layer. See [04_connection_transport.md](04_connection_transport.md).

## Advertisement Data (TLV Format)

| AD Type | Value | Purpose |
|---------|-------|---------|
| 0x01 | Flags | Device capabilities |
| 0x09 | Complete Local Name | Device name |
| 0x16 | Service Data (16-bit) | Identity (product ID, versions) on BLE v6/v7+ firmware |
| 0xFF | Manufacturer Data | Identity and state on older firmware. State only when service data is present. See [02_manufacturer_data.md](02_manufacturer_data.md). |

TLV structure: `[length, type, value...]` where `actual_length = length - 1`
