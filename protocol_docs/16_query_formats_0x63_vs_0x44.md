# Query Formats: 0x63 vs 0x44

**Last Updated**: 5 December 2026 (`63` reply layout corrected from the command audit; see DISCOVERIES.md)
**Status**: Research complete
**Purpose**: Document the two query command formats for Symphony devices

---

## Overview

Symphony devices (0xA1-0xAD) use two different query commands:

| Query | Format | Purpose | Used By |
|-------|--------|---------|---------|
| **0x63** | IC Settings Query | LED count, segments, IC type, color order | Symphony Settings UI |
| **0x44** | Settled Mode Query | Current effect, FG/BG colors, speed, direction | Settled Mode Fragment |

**Important**: 0x56, 0x80 and other non-IC devices do not use these queries. The ring and fill lights (0x53, 0x1D) have their own `63` reply, see [17_device_configuration.md](17_device_configuration.md).

---

## Query Command Formats

### 0x63 Query (IC Settings)

**Source**: `tc/b.java:f0()`

```
[0x63] [0x12] [0x21] [terminator] [checksum]
```

| Byte | Value | Description |
|------|-------|-------------|
| 0 | 0x63 (99) | Command opcode |
| 1 | 0x12 (18) | Fixed |
| 2 | 0x21 (33) | Fixed |
| 3 | 0xF0 or 0x0F | Terminator (0xF0 for BLE, 0x0F for WiFi) |
| 4 | checksum | Sum of bytes 0-3, masked with 0xFF |

**Used in**:
- `SymphonySettingForA3.java:215` - For 0xA3+ devices
- `NewSymphonyActivity.java:217` - For 0xA2 devices

Other forms of the same query:

| Products | Query | Source |
|---|---|---|
| 0xA1 | `63 12 23 36` (no `F0`, checksum `36`) | **[json]** Dazzle Bright `get_symp_config`. ZENGGE sends `63 12 21 36` (**[java]** `r5.java:363`). The integration sends the Dazzle form. |
| FillLight 0x1D | `63 12 21 96` (4 bytes, no terminator) | **[asm]** ZENGGE `comman_for_fill_light.dart:3471-3560`, `device_data_repository.dart:232-383`. The integration sends `63 12 21 F0 86`. |

### 0x44 Query (Settled Mode State)

**Source**: `tc/b.java:d0()`

```
[0x44] [0x4A] [0x4B] [terminator] [checksum]
```

| Byte | Value | Description |
|------|-------|-------------|
| 0 | 0x44 (68) | Command opcode |
| 1 | 0x4A (74) | Fixed |
| 2 | 0x4B (75) | Fixed |
| 3 | 0xF0 or 0x0F | Terminator (0xF0 for BLE, 0x0F for WiFi) |
| 4 | checksum | Sum of bytes 0-3, masked with 0xFF |

**Used in**:
- `SettledModeFragment.java:334` - For querying current settled mode state
- `tc/e.java:1268` - Generic query method for local connections

---

## Response Formats

### 0x63 Response (IC Settings), 0xA2-0xA9

**Source**: **[java]** ZENGGE `SymphonySettingForA3.java:126-140`, `NewSymphonyActivity.java:216-227`, decoded with `m2/c.java:15-17`.

**Response structure** (11 bytes):

| Byte | Field | Description |
|------|-------|-------------|
| 0 | Status / RGBW flag | `00`, or `01` on 0xA3 RGBW firmware. The app reads `byte0 == 1` as "RGBW" and then uses a separate IC list ([17](17_device_configuration.md)). Older docs called this byte "direction". |
| 1 | `63` | Reply opcode |
| 2-3 | Points (LEDs per segment) | **Big-endian** uint16 |
| 4-5 | Segments | **Big-endian** uint16 |
| 6 | IC type | Index into the product's IC table |
| 7 | Colour order | 0-5 for RGB |
| 8 | Music points | Music mode LED points |
| 9 | Music segments | Music mode segments |
| 10 | Checksum | Sum of bytes 0-9 |

**[capture]** `00 63 00 1E 00 0A 01 00 1E 0A B4`: 30 points, 10 segments, IC 1, order 0, music 30 x 10. The checksum is right.

Older versions of this document gave bytes 2-3 and 4-5 as little-endian and byte 0 as a direction. Both were wrong. The integration's `parse_led_settings_response_a3` has the right layout; the parser it calls for `00 63` replies (`parse_led_settings_response`) reads the count from the wrong bytes, so 300 LEDs x 2 segments reads back as 44 (code fix pending).

**Python parsing**:
```python
def parse_ic_settings_response(data: bytes) -> dict:
    """Parse a 00/01 63 IC settings reply (0xA2-0xA9)."""
    assert data[1] == 0x63
    return {
        "rgbw_firmware": data[0] == 1,
        "points": data[2] << 8 | data[3],    # big-endian
        "segments": data[4] << 8 | data[5],  # big-endian
        "ic_type": data[6],
        "color_order": data[7],
        "music_points": data[8],
        "music_segments": data[9],
    }
```

**0xA1 reply** (12 bytes) **[java]** ZENGGE `b.java:158-171 g()`, `r5.java:251-255`: `63 cH cL ic T1 T2 T3 T4 FH FL order cks`. Count big-endian at 1-2, IC at 3, four IC timing bytes, a 16-bit frequency, the colour order at 10. Not captured, and the integration sends the Dazzle query, so the shape is from ZENGGE only.

### 0x44 Response (Settled Mode State)

**Source**: `SettledModeFragment.java:500-530`

**Response structure** (12+ bytes):

| Byte | Field | Description |
|------|-------|-------------|
| 2 | Effect ID | 1-10 (Settled Mode effect) |
| 3 | FG Red | Foreground color red (0-255) |
| 4 | FG Green | Foreground color green (0-255) |
| 5 | FG Blue | Foreground color blue (0-255) |
| 6 | BG Red | Background color red (0-255) |
| 7 | BG Green | Background color green (0-255) |
| 8 | BG Blue | Background color blue (0-255) |
| 9 | Speed | Effect speed (0-100) |
| 10 | Direction | 0 = forward, 1 = reverse |
| 11 | Bulb | Bulb/brightness setting |

**Note**: Bytes 0-1 are likely transport layer or reserved.

**Python parsing**:
```python
def parse_settled_mode_response(data: bytes) -> dict:
    """Parse 0x44 settled mode response."""
    return {
        "effect_id": data[2],  # 1-10
        "fg_rgb": (data[3], data[4], data[5]),
        "bg_rgb": (data[6], data[7], data[8]),
        "speed": data[9],
        "direction": data[10] == 0,  # True = forward
        "bulb": data[11],
    }
```

---

## Which Devices Use Which Query

### 0x63 Query Users (IC Settings)

**All Symphony devices (0xA1-0xAD)** when opening Symphony settings UI:

| Product ID | Class | Query Used |
|------------|-------|------------|
| 0xA1 (161) | Ctrl_Mini_RGB_Symphony_0xa1 | 0x63 |
| 0xA2 (162) | Ctrl_Mini_RGB_Symphony_new_0xa2 | 0x63 |
| 0xA3 (163) | Ctrl_Mini_RGB_Symphony_new_0xA3 | 0x63 |
| 0xA4 (164) | Ctrl_Mini_RGB_Symphony_new_0xA4 | 0x63 |
| 0xA6 (166) | Ctrl_Mini_RGB_Symphony_new_0xA6 | 0x63 |
| 0xA7 (167) | Ctrl_Mini_RGB_Symphony_new_0xA7 | 0x63 |
| 0xA9 (169) | Ctrl_Mini_RGB_Symphony_new_0xA9 | 0x63 |
| 0xAA-0xAD | Symphony_Line, Symphony_Curtain | 0x63 |

### 0x44 Query Users (Settled Mode)

Same Symphony devices when viewing Settled Mode UI:
- Query is sent when `SettledModeFragment` becomes visible
- Both 0xA2 and 0xA3+ devices use this query for settled mode state

### Non-IC Devices (NO queries needed)

These devices do NOT use 0x63 or 0x44 queries:

| Product ID | Device Type | Notes |
|------------|-------------|-------|
| 0x1D (29) | FillLight/Ring Light | Uses 0x38 effects, no IC config |
| 0x53 (83) | Ring Light | Uses 0x38 effects, no IC config |
| 0x56 (86) | Strip Lights | Has static effects but no IC settings |
| 0x80 (128) | Strip Lights | Has static effects but no IC settings |

---

## Timing and Sequence

### When Queries Are Sent

The queries are **NOT** sent automatically on BLE connection. They are triggered by UI events:

1. **0x63 Query** - Sent when Symphony Settings activity opens:
   - `NewSymphonyActivity.java:217` (for 0xA2)
   - `SymphonySettingForA3.java:215` (for 0xA3+)
   - Happens in activity initialization, not on connection

2. **0x44 Query** - Sent when Settled Mode fragment becomes visible:
   - `SettledModeFragment.d2()` method
   - Triggered by `C1(boolean visible)` callback
   - Only queries if fragment is visible AND ready

### Connection vs Query Timing

```
BLE Connection Established
        ↓
User opens device control UI
        ↓
[If Symphony Settings] → Send 0x63 query → Parse IC settings
        ↓
[If Settled Mode tab] → Send 0x44 query → Parse settled mode state
```

### For Home Assistant Integration

Since HA doesn't have the same UI-driven flow, you have options:

1. **Query on connection** - Send queries after BLE connect + authentication
2. **Query on demand** - Send queries when specific data is needed
3. **Skip queries** - Use stored/default values if queries aren't critical

**Recommendation**: Query IC settings (0x63) once on connection for Symphony devices to get LED count and IC type. The settled mode query (0x44) can be sent on-demand when the user requests effect state.

---

## Python Implementation

### Building Query Commands

```python
def build_ic_settings_query(is_ble: bool = True) -> bytearray:
    """Build 0x63 IC settings query command."""
    raw_cmd = bytearray([
        0x63,                        # Command opcode
        0x12,                        # Fixed
        0x21,                        # Fixed
        0xF0 if is_ble else 0x0F,    # Terminator
    ])
    checksum = sum(raw_cmd) & 0xFF
    raw_cmd.append(checksum)
    return raw_cmd


def build_settled_mode_query(is_ble: bool = True) -> bytearray:
    """Build 0x44 settled mode state query command."""
    raw_cmd = bytearray([
        0x44,                        # Command opcode
        0x4A,                        # Fixed
        0x4B,                        # Fixed
        0xF0 if is_ble else 0x0F,    # Terminator
    ])
    checksum = sum(raw_cmd) & 0xFF
    raw_cmd.append(checksum)
    return raw_cmd
```

### Full Query with Transport Layer

```python
def wrap_query(raw_cmd: bytearray, cmd_family: int = 0x09) -> bytearray:
    """Wrap query command in transport layer."""
    length = len(raw_cmd)
    packet = bytearray([
        0x00,                    # Byte 0: Always 0
        0x00,                    # Byte 1: Sequence (can be 0)
        0x80,                    # Byte 2: Always 0x80
        0x00,                    # Byte 3: Always 0
        0x00,                    # Byte 4: Always 0
        length & 0xFF,           # Byte 5: Payload length (low)
        (length + 1) & 0xFF,     # Byte 6: Payload length + 1
        cmd_family & 0xFF,       # Byte 7: Command family (0x09 for queries)
    ])
    packet.extend(raw_cmd)
    return packet
```

---

## Response Detection

### Identifying Response Type

When receiving notifications, check the response opcode:

```python
def identify_response(data: bytes) -> str:
    """Identify response type from notification data."""
    # Skip transport header if present
    payload = data[8:] if len(data) > 8 else data

    if len(payload) >= 11 and payload[0] in (0x00, 0x01) and payload[1] == 0x63:
        # 0xA2-0xA9 IC settings reply
        return "ic_settings"
    if payload and payload[0] == 0x63:
        # 0xA1 or ring / fill light reply
        return "ic_settings"

    if len(payload) >= 12:
        # Could be settled mode response
        # Check if byte 2 is in valid effect range (1-10)
        if 1 <= payload[2] <= 10:
            return "settled_mode"

    return "unknown"
```

**Note**: The actual response identification may need refinement based on real device testing, as the response format details may vary.

---

## Summary

| Aspect | 0x63 Query | 0x44 Query |
|--------|-----------|-----------|
| Purpose | IC settings | Settled mode state |
| Command | `[0x63, 0x12, 0x21, term, chk]` | `[0x44, 0x4A, 0x4B, term, chk]` |
| Response size | 11 bytes (0xA2-0xA9), 12 bytes (0xA1) | 12+ bytes |
| Used by | All Symphony (0xA1-0xAD) | Symphony w/ SettledMode |
| Timing | On settings UI open | On settled mode tab |
| Non-IC devices | Not used | Not used |

---

## Source Files Reference

| File | Purpose |
|------|---------|
| `tc/b.java` | Query command builders (d0, f0) |
| `tc/e.java` | Query execution for local connections |
| `SymphonySettingForA3.java` | A3+ IC settings handler |
| `NewSymphonyActivity.java` | 0xA2 Symphony settings handler |
| `SettledModeFragment.java` | Settled mode UI and state query |
