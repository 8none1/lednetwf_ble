# Effect Commands by Device Type

**Updated**: 9 December 2026 (`59` paint frames, Formats A and B)

Effect commands differ by device type. The first two sections below describe what the integration sends today and are the authority. The per-format sections further down date from December 2025: their byte layouts and Python examples are still useful, and where a statement there disagrees with the tables here, the tables here are right.

The `IOTBT` families (`E0 02`, `E1 01`, `E1 21`, `E1 05`, `EC 03`) are in [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md) and [20_scene_and_music_commands.md](20_scene_and_music_commands.md). Effect names are in [07_effect_names.md](07_effect_names.md).

**Rules:**
1. Pick the format from the product ID, never from the first advert byte.
2. A brightness of 0 in an effect command turns many devices off. Send at least 1.
3. The speed scale depends on the command, see "Speed scales".

---

## Quick Reference

The app picks an effect command from the product's function list in `ble_devices.json`: the newest of `scene_data` (`61`), `scene_data_v2` (`38`) and `scene_data_v3` (`E0 02`) whose `deviceMinVer` is not above the device's **LED version** (see [05_basic_commands.md](05_basic_commands.md#how-the-app-chooses-a-command) for the **[asm]** evidence), `symp_scene` (`61`, 16-bit effect number) on product 0xA1, `symp_scene_v2` (`42`) on 0xA2 and later, and the `E1` commands on `symphonyE1` products. The table is by the integration's effect type. Where the integration differs from the app, a note below the table says so.

| Effect type (`const.EffectType`) | Products | Command | Speed byte | Effects offered |
|---|---|---|---|---|
| `SIMPLE` | Non-addressable RGB / RGBW / RGBCW controllers and bulbs (0x04, 0x06, 0x07, 0x0E, 0x10, 0x1A, 0x1B, 0x1E, 0x20, 0x25, 0x26, 0x27 below BLE v5, 0x29, 0x35, 0x3B, 0x44, 0x48) | `61 <id> <speed> 0F cks`, or `38 <id> <speed> <bright> cks`, or `E0 02 00 <id> <speed> <bright>`, chosen from `ble_devices.json` by LED version | Inverted 1-31 for `61` and `38`. Percent for `E0 02`. | 20 (IDs 37-56) |
| `SIMPLE` with `uses_0x38_effects` | 0x08, 0x3C, 0x33, 0x54, 0x5B, and 0x27 on BLE v5+ | `38 <id> <speed> <bright> cks` | Inverted 1-31 | 20 (IDs 37-56), plus Sound Reactive and Candle Mode where the product has them |
| `SYMPHONY` with `has_ic_config`, product 0xA1 | 0xA1 | `61 <model_hi> <model_lo> <speed> 0F cks` (`symp_scene`), effect numbers 100-399. `41 ...` for the 10 settled effects. | Percent 1-100 | 10 settled + 300 numbered ("Effect 1" is effect number 100) |
| `SYMPHONY` with `has_ic_config` | 0xA2-0xA4, 0xA6, 0xA7, 0xA9, 0xAA-0xAD (when not named `IOTBT`) | `42 <id> <speed> <bright> cks` for effects 1-100. `41 ...` for the 10 settled effects with foreground and background colour ([doc 15](15_static_effects_with_bg_color.md)). | Percent 0-100 | 10 settled + 100 numbered |
| `SYMPHONY` with `has_bg_color` only | 0x56, 0x80 | `42 <id> <speed> <bright> cks`, `41 ...` for static effects 2-10 | Percent 0-100 | 9 static + 99 numbered + "Cycle Modes". The 15 "Sound Reactive N" entries are listed but have no command yet. |
| `SYMPHONY`, neither flag | 0xD1 | `38 <id> <speed> <bright> cks` | Inverted 1-31 (see the note below) | 100 numbered |
| `ADDRESSABLE_0x53` | 0x1D, 0x53 (ring light, fill light) | `38 <id> <speed> <bright>`, 4 bytes, **no checksum** | Percent 0-100 | 113 named + "Cycle Through All Modes" |
| `IOTBT` | `IOTBT` curtain-light set and v3 | `E0 02 00 <id> <speed> <bright>`; `E1 05` for music | Percent 1-100 | 12 (17 on product 194) + 8 music |
| `IOTBT_SEGMENT` | `IOTBT` segment family | `E1 01`; `E1 05` for music | Percent 1-100 | 77 scenes + 26 music |
| `IOTBT_E0` | `IOTBT` E0 01 string lights | `E1 21`; `EC 03` for music | Percent 1-100 | 82 scenes + 9 music (fewer on some products) |

Notes:

- **Product 0xA1.** **[json]** Product 161 has `symp_scene` = `61{model}{model}{speed}0f` with checksum, model 100-400 (16-bit, big-endian), speed 1-100, and no `symp_scene_v2`. The old Zengge app shows the same effects as numbers 100-399 (its "Build" effects 1-300, [doc 07](07_effect_names.md)). The integration sends this command since 2.0.1-beta35; before that 0xA1 was sent `42`.
- **Integration note, settled effects on 0xA1.** The database gives 0xA1 `symp_custom_data` (no template) and no `symp_fixed_data`. The integration still offers the 10 settled effects with `41` on 0xA1, as on 0xA2 and later. Not confirmed on a device.
- **Integration note, `symphonyE1` products under a `LEDnetWF` name** (0x53, 0x56, 0xAA-0xAD). The app drives these with `E1 01` scenes. The integration sends `E1` commands only to `IOTBT`-named devices; under another name these products get `42` / `41` (0x1D and 0x53 the 4-byte `38`). The 0x53 and 0x56 forms come from the v1 integration and are long-standing; for the others there is no capture.
- **Integration note, product 0x54.** The database gives product 0x54 only `scene_data` (`61`, no brightness) and no candle function. The integration sends `38` with brightness and offers Candle Mode. That entry was copied from the v1 integration's `model_0x54.py`, which v1 chose by manufacturer data byte 0 and not by product ID: the device behind it in issue #24 is product 0x08. No product 0x54 capture exists.
- **Integration note, product 0xD1.** Not in the app's database. The integration sends `38 <id> <speed> <bright> cks` with inverted speed. `protocol.py` once held a second function of the same name (direct 1-31 speed, IDs 1-44) that never ran; it was removed in 2.0.1-beta35 with no change to the bytes. Which scale 0xD1 wants is unknown.
- **Integration note, products 0x10 and 0x1A.** The database declares effect IDs 1-100 for `scene_data_v2`. The integration offers 37-56.
- **Integration note, `E0 02` on SIMPLE products (5 December 2026 audit).** When `scene_data_v3` is chosen (0x06 from LED version 4, 0x07 from 3, 0x0E / 0x1E / 0x29 / 0x35 from 10, 0x33 from 11, 0x48 from 4) the integration sends IDs 37-56 with the SIMPLE names, as the database declares. Dazzle Bright's preset list for `E0 02` uses IDs 1-36 (RGB) and 37-44 (CCT) **[asm]** (`_listRGB`, `save_local_data.dart:7367`; `_listCCT`, `:5788`; through `BlePresetPropertyConfig.getPresetList`). The JSON and the app UI disagree, and no capture exists.
- **Integration note, "Sound Reactive N" on 0x56 and 0x80.** The 15 entries send nothing. No app has a `73` variant with IDs 0x33-0x41. Product 86 is `symphonyE1` with `microphone_V2` **[json]**, and its device microphone is `E1 05` **[asm]**.
- **Integration note, product 0x5B.** **[db]** The database gives product 91 the row of 121 and 170: `hc3`, `symphonyE1`, `wifibleSymphony`, IC settings, with `custom_data_hc3` (`E1 01`), `static_colorful_hc3` (`E1 03`) and `set_wiring_v2` (`E0 14`). No launcher matches product 91 and it has no panel in this app build, so the page and the commands the app would use cannot be read. The integration treats 0x5B as a SIMPLE strip: `38` effects 37-56 with inverted speed, and Candle Mode. That entry came from the v1 integration's `model_0x5b.py` (chosen by manufacturer data byte 0, not by product ID), in the same way as 0x54. 2.0.1-beta35 alone typed 0x5B as a Symphony controller (`42` / `41`); neither command set is the database's, and with no capture the long-standing one was restored.

## Speed scales

Home Assistant's Effect Speed slider is always 0-100, where 100 is fastest.

| Scale | Wire value | Commands | Conversion |
|---|---|---|---|
| **Inverted 1-31** | 1 = fastest, 31 = slowest | `61`, `38` with checksum, candle `39` (`scene_data`, `scene_data_v2`: the JSON declares speed 1-31 on every product that has them) | `byte = 1 + (30 x (100 - pct)) // 100`. Integer arithmetic on purpose: the float form rounds the wrong way at some values (80% gave 5 instead of 6) and made the speed drift. |
| **Percent** | 0-100 (or 1-100), higher is faster | `42`, the 4-byte `38` of ring lights, `E0 02` (`scene_data_v3`), `E1 01`, `E1 21` | Sent as is. The app passes the slider value through unchanged for `E0 02`. |

Reading the speed back:

- A SIMPLE device echoes the speed byte it was sent in byte 5 of the `0x81` reply (issue #99). The decode therefore follows the command: inverted 1-31 unless the data-driven builder picked `scene_data_v3` (`LEDNetWFDevice.simple_effect_speed_inverted`).
- Before 2.0.1-beta33 the reply was decoded as a percentage for every SIMPLE product outside a short list, so the speed fell towards 24% with each state reply (80% was sent as 7, read as 7%, re-sent as 28, and so on).
- What firmware on `scene_data_v3` reports back has not been captured.
- The sensitivity of Sound Reactive mode is not a speed and is never inverted, see [18_sound_reactive_music_mode.md](18_sound_reactive_music_mode.md).

**Firmware selection.** For SIMPLE products the builder takes the best of `scene_data_v3`, `scene_data_v2`, `scene_data` whose `deviceMinVer` in `ble_devices.json` is at or below the device version. The integration uses the BLE version from the advert as the device version. In the app the value compared is probably the LED version (**[inferred]** from product 62, where the V2 state protocol starts at minimum version 10 and the device reports LED version `0x0A`). Open item.

---

## Device Type Detection

### Step 1: Extract Product ID from Advertisement

```python
def get_device_info(advertisement_data):
    """Extract device info from BLE manufacturer data."""
    mfr_data = advertisement_data.manufacturer_data
    
    # Find LEDnetWF company ID (0x5A** range: 23040-23295)
    for company_id, payload in mfr_data.items():
        if 23040 <= company_id <= 23295 and len(payload) == 27:
            # Format B (bleak) - company ID is dict key, not in payload
            product_id = (payload[8] << 8) | payload[9]  # Big-endian, bytes 8-9
            ble_version = payload[1]
            sta_byte = payload[0]  # Status byte, NOT device type!
            
            return {
                'product_id': product_id,
                'ble_version': ble_version,
                'sta_byte': sta_byte,
                'mac': ':'.join(f'{b:02X}' for b in payload[2:8]),
                'fw_version': payload[10],
                'led_version': payload[11],
            }
    return None
```

### Step 2: Map Product ID to Effect Command Type

```python
def get_effect_command_type(product_id: int) -> str:
    """
    Determine effect command format from product_id.

    Returns:
        'filllight_4byte': FillLight devices (no checksum, 0x38)
        'symphony_5byte': Symphony devices (0x42, effects 1-100)
        'standard_5byte': Standard addressable strips (0x38, effects 1-44)
        'music_5byte': Music strips (0x42, effects 1-99)
        'legacy_rgb': Non-addressable RGB controllers (0x61)
    """
    # FillLight - 4-byte format, NO checksum
    if product_id == 0x1D:  # 29 decimal
        return 'filllight_4byte'

    # Symphony devices - 0x42 command, 100 numbered effects
    # Source: FunctionModeFragment.java - effects are numbered 1-100
    if product_id in range(0xA1, 0xAE):  # 161-173 (0xA1-0xAD)
        return 'symphony_5byte'

    # Standard addressable - 5-byte format WITH checksum, DIRECT speed (0-100)
    if product_id in [0x54, 0x55, 0x62, 0x5B]:
        return 'standard_5byte'

    # Music-reactive strips - Uses 0x42 command
    if product_id in [0x56, 0x80]:
        return 'music_5byte'

    # Legacy RGB controllers - Uses 0x61 command
    if product_id in [0x33, 0x06, 0x04, 0x44]:
        return 'legacy_rgb'

    return 'unknown'
```

---

## Format A: FillLight / Ring Light (Product ID 0x1D)

### Device Characteristics

- **Product ID**: 0x1D (29 decimal)
- **Device Class**: FillLight0x1D (extends BaseDeviceInfo)
- **Common Names**: LED Ring Light, Fill Light
- **Effects**: 93 custom effects (IDs 1-93) + 0xFF for "cycle all modes"

### Effect Command Format (0x38) - 4 bytes, NO checksum

```
Raw command: [0x38, effect_id, speed, brightness]
```

| Byte | Field | Range | Notes |
|------|-------|-------|-------|
| 0 | Command opcode | 0x38 | Fixed value |
| 1 | Effect ID | 1-93, 0xFF | 0xFF = cycle through all effects |
| 2 | Speed | 0-100 | **DIRECT**: 0=slowest, 100=fastest |
| 3 | Brightness | 0-100 | **Percent scale**: 0=OFF (avoid!), use 1-100 |

**CRITICAL**: This is the ONLY device type that uses 4 bytes with NO checksum!

### Python Implementation

```python
def build_effect_filllight(effect_id: int, speed: int, brightness: int) -> bytes:
    """
    Build FillLight effect command (4 bytes, NO checksum).
    
    Args:
        effect_id: 1-93 or 0xFF for cycle all
        speed: 0-100 (0=slowest, 100=fastest - DIRECT encoding)
        brightness: 1-100 (NEVER use 0, it powers OFF!)
    
    Returns:
        4-byte command (no transport wrapper)
    """
    # Validate and clamp
    if effect_id != 0xFF:
        effect_id = max(1, min(93, effect_id))
    speed = max(0, min(100, speed))
    brightness = max(1, min(100, brightness))  # Min 1, not 0!
    
    # 4 bytes, NO checksum
    return bytes([
        0x38,
        effect_id & 0xFF,
        speed & 0xFF,
        brightness & 0xFF
    ])
```

### Example Commands

**Effect 1, speed 50, brightness 100%:**
```
Unwrapped: 38 01 32 64
Wrapped:   00 01 80 00 00 04 05 0b 38 01 32 64
```

**Effect 5, speed 80, brightness 50%:**
```
Unwrapped: 38 05 50 32
Wrapped:   00 02 80 00 00 04 05 0b 38 05 50 32
```

**Cycle all effects, speed 100, brightness 75%:**
```
Unwrapped: 38 ff 64 4b
Wrapped:   00 03 80 00 00 04 05 0b 38 ff 64 4b
```

### State Response Parsing

When device is in effect mode, state query (0x81) returns:

```
State response (14 bytes):
Byte 0:  0x81 (response header)
Byte 1:  mode
Byte 2:  0x23=ON, 0x24=OFF
Byte 3:  0x25 (effect mode indicator)
Byte 4:  effect_id (1-93 or 0xFF)
Byte 5:  unknown/reserved
Byte 6:  brightness (0-100) ← In R position!
Byte 7:  speed (0-100 direct) ← In G position!
Byte 8:  unknown
...
```

**Key difference from Symphony**: Brightness is in byte 6 (R position), speed in byte 7 (G position).

```python
def parse_filllight_effect_state(response: bytes) -> dict:
    """Parse effect state from FillLight device."""
    if len(response) < 14 or response[0] != 0x81:
        return None
    
    if response[3] != 0x25:  # Not in effect mode
        return None
    
    return {
        'power_on': response[2] == 0x23,
        'mode': 'effect',
        'effect_id': response[4],
        'brightness': response[6],  # R position
        'speed': response[7],        # G position
    }
```

### Android Source Evidence

From `com/zengge/wifi/Device/a.java` (device class mapping):
```java
case 29:  // 0x1D
    return new FillLight0x1D(deviceInfo);
```

From `com/zengge/wifi/Device/Type/FillLight0x1D.java`:
```java
public class FillLight0x1D extends BaseDeviceInfo {
    // Stub class - uses BaseDeviceInfo defaults
    // No special effect command overrides
    // Uses the 4-byte format
}
```

### Paint: `59` whole picture (FillLight 0x1D)

The ZENGGE Flutter app's "Smear" tab (`FillLightControlTabs`, `ble_control_module/module_config.dart:249-262`) paints the ring LED by LED. Every change sends the whole picture in one frame; there is no preview / commit split. **[asm]** `SmearFillLightCommand.getCommandData`, `flutter_control_pages/command/comman_for_fill_light.dart:2663-3312`:

```
59 {R G B} x N <mode> <speed> <brightness> <clockwise> <cks>
```

| Field | Value |
|---|---|
| `R G B` | Plain 8-bit colour per LED, LED 1 first (`Color.red/green/blue`, :2700-2950). No mask, no index. |
| `mode` | 1 Static, 2 Stream, 3 Strobe, 4 Jump **[asm]** (`pages/fill_light/smear/state.dart` initState, ValueModel `field_13`, which the mode widget passes to `onChangeModeValue`, `view/lighting_effects.dart:1747-1831`). The list has Stream twice, value 2 both times: one sets clockwise, the other anticlockwise (ValueModel `field_1b` goes to `onChangeClockwise`). |
| `speed` | `BaseTools.countValueFromRangeMin(0, 100, 1, 100, ui)` (:3018) = `1 + 99 * ui / 100`, clamped to 1-100 (`flutter_zengge_utils/src/base_tools.dart:224-340`). Not inverted. App default 50. |
| `brightness` | `graffitiBrightness`, app default 50 **[asm]**. The integration sends 100 and puts the brightness in the RGB values. |
| `clockwise` | 1 clockwise, 0 anticlockwise (`tst #0x10; cset ne`, :3149). |
| `cks` | Sum of all previous bytes & 0xFF (:3186-3240). |

Sent with cmdId `0x0B`. N is the ring's LED count from the `62` / `63` LED settings (app default 48). 1 + 3N + 5 bytes, 150 for 48 LEDs, so long rings need the segmented transport ([04](04_connection_transport.md)). The app rotates its canvas list by N/2 - 1 before sending (`pages/fill_light/smear/effect.dart:1700-1745`); the integration does not: its LED 1 is the light's LED 1.

**[device]** Maintainer's FillLight, 9 December 2026: `59` + 60 x RGB + `01 32 64 01` + cks, wrapped with cmdId `0x0B`, painted LEDs 1 to N in order. A frame with 40 colours for a 48-LED ring painted those 40 and left the other 8 unchanged.

Integration: `protocol.build_filllight_paint_command`, `paint.FILLLIGHT_59` (motions `still`, `stream`, `strobe`, `jump`; reverse is anticlockwise and applies to `stream` only), sent through `device._send_command_segmented`.

---

## Format B: Symphony Devices (Product IDs 0xA1-0xAD)

### Device Characteristics

- **Product IDs**: 0xA1-0xAD (161-173 decimal)
- **Device Classes**:
  - Ctrl_Mini_RGB_Symphony_0xa1 (0xA1/161)
  - Ctrl_Mini_RGB_Symphony_new_0xa2 through 0xAD (162-173)
- **Common Names**: Symphony LED Strip Controllers, LED Curtain Lights
- **Effects**: 100 numbered effects (Function Mode) - effects are NOT named in the app
- **Product 0xA1 is the exception**: **[json]** it has `symp_scene`, `61 <model_hi> <model_lo> <speed> 0F cks` with effect numbers 100-400, and no `42` command. See the Quick Reference notes above.

### Effect Command Format (0x42) - 5 bytes WITH checksum

**Source**: `FunctionModeFragment.java` and `Protocol/m.java`

The official Zengge app uses the **0x42 command** for Symphony "Function Mode" effects:

```
Raw command: [0x42, effect_id, speed, brightness, checksum]
```

| Byte | Field | Range | Notes |
|------|-------|-------|-------|
| 0 | Command opcode | 0x42 | Fixed value |
| 1 | Effect ID | 1-100 | Numbered effects (no names in app) |
| 2 | Speed | 0-100 | **Direct**: 0=slowest, 100=fastest |
| 3 | Brightness | 1-100 | **Percent scale**: NEVER use 0 (powers OFF!) |
| 4 | Checksum | calculated | Sum of bytes 0-3, masked with 0xFF |

**Note**: Different Symphony variants have different effect counts:
- 0xA3 and most devices: 100 effects (IDs 1-100)
- 0xA6 devices: 227 effects
- 0xA9 devices: 131 effects

### Speed Encoding (DIRECT)

Symphony Function Mode uses direct speed values (0-100):

```python
def map_speed_to_symphony(ui_speed: int) -> int:
    """
    Map UI speed (0-100) directly to protocol speed (0-100).

    Args:
        ui_speed: 0-100 (0=slowest, 100=fastest)

    Returns:
        0-100 (direct mapping)
    """
    return max(0, min(100, ui_speed))
```

### Brightness Rules

**NEVER set brightness to 0!** This is treated as a power-off command:

```python
def safe_brightness(brightness: int) -> int:
    """
    Ensure brightness is in safe range 1-100.
    Brightness=0 powers OFF Symphony devices!
    """
    brightness = max(1, min(100, brightness))  # Clamp to 1-100, not 0-100
    return brightness
```

### Python Implementation

```python
def build_effect_symphony(effect_id: int, speed: int, brightness: int) -> bytes:
    """
    Build Symphony Function Mode effect command (5 bytes WITH checksum).

    Source: FunctionModeFragment.java, Protocol/m.java

    Args:
        effect_id: 1-100 (numbered effects, no names)
        speed: 0-100 (direct mapping)
        brightness: 1-100 (NEVER 0!)

    Returns:
        5-byte command with checksum (no transport wrapper)
    """
    # Validate effect ID
    effect_id = max(1, min(100, effect_id))

    # Speed is direct (0-100)
    speed = max(0, min(100, speed))

    # Ensure brightness is never 0
    brightness = max(1, min(100, brightness))

    # Build command
    cmd = bytearray([
        0x42,
        effect_id & 0xFF,
        speed & 0xFF,
        brightness & 0xFF
    ])

    # Add checksum
    cmd.append(sum(cmd) & 0xFF)
    
    return bytes(cmd)
```

### Example Commands

**Effect 1 (Scene), UI speed 50 (medium), brightness 100%:**
```
UI values: effect=1, speed=50, bright=100
Protocol:  effect=1, speed=16 (inverted), bright=100
Unwrapped: 38 01 10 64 ad
Wrapped:   00 01 80 00 00 05 06 0b 38 01 10 64 ad
```

**Effect 10 (Scene), UI speed 100 (fast), brightness 50%:**
```
UI values: effect=10, speed=100, bright=50
Protocol:  effect=10, speed=1 (fastest), bright=50
Unwrapped: 38 0a 01 32 75
Wrapped:   00 02 80 00 00 05 06 0b 38 0a 01 32 75
```

**Effect 5, UI speed 0 (slow), brightness 75%:**
```
UI values: effect=5, speed=0, bright=75
Protocol:  effect=5, speed=31 (slowest), bright=75
Unwrapped: 38 05 1f 4b b1
Wrapped:   00 03 80 00 00 05 06 0b 38 05 1f 4b b1
```

### State Response Parsing

When Symphony device is in effect mode:

```
State response (14 bytes):
Byte 0:  0x81 (response header)
Byte 1:  mode
Byte 2:  0x23=ON, 0x24=OFF
Byte 3:  0x25 (effect mode indicator)
Byte 4:  effect_id
Byte 5:  brightness (1-100) ← Different position than FillLight!
Byte 6:  unknown/reserved (often 0)
Byte 7:  speed (1-31 inverted protocol value)
...
```

**Key difference**: Brightness is in byte 5 (NOT byte 6 like FillLight).

```python
def parse_symphony_effect_state(response: bytes) -> dict:
    """Parse effect state from Symphony device."""
    if len(response) < 14 or response[0] != 0x81:
        return None
    
    if response[3] != 0x25:  # Not in effect mode
        return None
    
    protocol_speed = response[7]  # 1-31 inverted
    # Convert back to UI speed (0-100)
    ui_speed = int((31 - protocol_speed) * 100 / 30)
    
    return {
        'power_on': response[2] == 0x23,
        'mode': 'effect',
        'effect_id': response[4],
        'brightness': response[5],  # Byte 5, not 6!
        'speed': ui_speed,           # Converted to UI scale
        'speed_raw': protocol_speed, # Raw protocol value
    }
```

### Android Source Evidence

From `tc/d.java` (Symphony command builder):
```java
// Method d() - lines 43-50
public static byte[] d(int i10, int i11, int i12) {
    byte[] bArr = new byte[5];
    bArr[0] = 56;           // 0x38
    bArr[1] = (byte) i10;   // effect_id
    bArr[2] = (byte) i11;   // speed (already inverted when passed in)
    bArr[3] = (byte) i12;   // brightness
    bArr[4] = b.b(bArr, 4); // checksum
    return bArr;
}
```

From `FragmentUniteControl.java` (speed inversion call):
```java
// Lines 1185-1189
int speed = Math.round(g2.d.f(100.0f, 0.0f, 31.0f, 1.0f, seekBarValue));
// g2.d.f() maps input range to output range with reversal
// Maps 0-100 → 31-1
```

### Symphony Effect Lists

**Scene Effects (IDs 1-44)**: See [07_effect_names.md](07_effect_names.md) for complete list
- Effect 1: "Change gradually"
- Effect 5: "Running, 1point from start to end"
- Effect 29: "7 colors run alternately, 1 point from start to end"
- ...44 total scene effects

**Build Effects (IDs 1-300)**: See [07_effect_names.md](07_effect_names.md)
- Displayed as IDs 100-399 in UI (internal ID + 99)
- Effect 1: "Circulate all modes"
- Effect 2: "7 colors change gradually"
- ...300 total build effects

### Paint: `59` static colourful (0xA3, 0xA4, 0xA7, 0xA9)

The ZENGGE / LEDnetWF Java app's "static colourful" tab (`n7`) paints the strip with one frame that carries every LED's colour. **[java]** `COMM/Protocol/e.java:15-55`:

```
59 <L_hi L_lo> {R G B} x N <N_hi N_lo> <mode> <speed> <direction> <cks>
```

| Field | Value |
|---|---|
| `L` | 3N + 9, the whole frame including `59` and the checksum, big-endian. |
| `R G B` | Plain 8-bit colour per LED, LED 1 first. No mask, no brightness byte. |
| `N` | LED count, big-endian. |
| `mode` | `StaticColorfulMode.commandType`: 1 Static, 2 Running, 3 Strobe, 4 Jump, 5 Breathe, 6 Twinkly (`Model/colorful/StaticColorfulMode.java`). The mode picker never offers Breathe and offers Twinkly only on 0xA9 (`ActivityStaticColorfulSetting.k1`). |
| `speed` | 1-100, default 100 (seek bar clamped to at least 1). |
| `direction` | 0 or 1, default 1. The app has no control for it, only presets (`StaticColorful.java:76-136`). The integration sends 0 for reverse **[inferred]**. |
| `cks` | Low byte of the sum of the 3N + 8 bytes before it. |

Sent with cmdId `0x0B`. N is the device's LED count, 0x81 state bytes 11-12, which the app writes as points x segments (`NewSymphonyActivity.java:361`); 0xA7 always gets N = 150 (`e.java:21`). A frame over one write needs the segmented transport ([04](04_connection_transport.md)): at the app's MTU, more than 78 LEDs.

Which products: the `n7` tab is on `Ctrl_Mini_RGB_Symphony_new_0xA3` (`Device/Type/Ctrl_Mini_RGB_Symphony_new_0xA3.java:56-67`) and its subclasses 0xA4, 0xA7 and 0xA9, all with the same builder. 0xA2 has no such tab. Dazzle Bright has no paint page for these products.

**[device]** Maintainer's 0xA3, 9 December 2026: N = 90, a 279-byte frame sent through `device._send_command_segmented`, painted correctly. 0xA4, 0xA7 and 0xA9 are not tested.

Integration: `protocol.build_symphony_static_colourful_command`, `paint.SYMPHONY_59` (motions `still`, `running`, `strobe`, `jump`, plus `twinkly` on 0xA9; reverse applies to `running` only), N = `device.paint_led_count`.

---

## Format C: Standard Addressable Strips (5-byte, Direct Speed)

### Device Characteristics

- **Product IDs**: 0x54, 0x55, 0x62, 0x5B
- **Common Names**: LED Strip Controllers (non-Symphony)
- **Speed Encoding**: Direct (0-100), NOT inverted

### Effect Command Format (0x38) - 5 bytes WITH checksum

```
Raw command: [0x38, effect_id, speed, brightness, checksum]
```

| Byte | Field | Range | Notes |
|------|-------|-------|-------|
| 0 | Command opcode | 0x38 | Fixed value |
| 1 | Effect ID | varies | Device-specific |
| 2 | Speed | 0-100 | **DIRECT**: 0=slowest, 100=fastest |
| 3 | Brightness | 1-100 | **Percent scale**: Avoid 0 |
| 4 | Checksum | calculated | Sum of bytes 0-3, masked with 0xFF |

### Python Implementation

```python
def build_effect_standard(effect_id: int, speed: int, brightness: int) -> bytes:
    """
    Build standard addressable strip effect command.
    
    Args:
        effect_id: Device-specific effect ID
        speed: 0-100 (0=slowest, 100=fastest - DIRECT, no inversion)
        brightness: 1-100
    
    Returns:
        5-byte command with checksum
    """
    # Validate
    effect_id = max(1, min(255, effect_id))
    speed = max(0, min(100, speed))
    brightness = max(1, min(100, brightness))
    
    # Build command
    cmd = bytearray([
        0x38,
        effect_id & 0xFF,
        speed & 0xFF,
        brightness & 0xFF
    ])
    
    # Add checksum
    cmd.append(sum(cmd) & 0xFF)
    
    return bytes(cmd)
```

### Candle mode (products 0x08, 0x3C; offered on 0x54 too)

**Candle Mode (0x39)**: `39 D1 R G B <speed> <bright> <extent> cks`. Byte 1 is the app's exeType (`D1` colour, `B1` white). Speed is inverted 1-31, brightness 1-100, extent is the flicker amplitude (1 low, 2 medium, 3 high). **[capture]** issue #24, the app to a product 0x08: `39 d1 ff 00 00 01 64 03 71` (high), `... 01 6f` (low). **[asm]** exeType `D1`, `magichome2_send_command/src/candle/builder.dart`. The newer `candle_data_v2` form is `E0 03 <preview> <D1 or B1> <v1> <v2> <v3> <speed> <bright> <extent>`; the integration sends the `39` form only. **[json]** `candle_data`.
```python
def build_candle_mode(r: int, g: int, b: int, speed: int, brightness: int, extent: int = 3) -> bytes:
    """Build candle flicker effect command."""
    cmd = bytearray([
        0x39,
        0xD1,  # exeType: colour
        r & 0xFF,
        g & 0xFF,
        b & 0xFF,
        speed & 0xFF,       # inverted 1-31
        brightness & 0xFF,  # 1-100
        extent & 0xFF,      # 1-3
    ])
    cmd.append(sum(cmd) & 0xFF)
    return bytes(cmd)
```

---

## Format D: Music-Reactive Strips (Product IDs 0x56, 0x80)

### Device Characteristics

- **Product IDs**: 0x56, 0x80
- **Special Feature**: Music-reactive modes
- **Main Command**: 0x42 (different opcode!)

### Effect Command Format (0x42) - 5 bytes WITH checksum

```
Raw command: [0x42, effect_id, speed, brightness, checksum]
```

| Byte | Field | Range | Notes |
|------|-------|-------|-------|
| 0 | Command opcode | 0x42 | **Different from 0x38!** |
| 1 | Effect ID | varies | Device-specific |
| 2 | Speed | 0-100 | DIRECT |
| 3 | Brightness | 1-100 | Percent scale |
| 4 | Checksum | calculated | Sum of bytes 0-3 |

### Python Implementation

```python
def build_effect_music(effect_id: int, speed: int, brightness: int) -> bytes:
    """Build music-reactive strip effect command."""
    effect_id = max(1, min(255, effect_id))
    speed = max(0, min(100, speed))
    brightness = max(1, min(100, brightness))
    
    cmd = bytearray([
        0x42,  # Different opcode!
        effect_id & 0xFF,
        speed & 0xFF,
        brightness & 0xFF
    ])
    cmd.append(sum(cmd) & 0xFF)
    return bytes(cmd)
```

### Additional Commands for 0x56 Devices

**Static Effect with FG/BG Colors (0x41)**:
```python
def build_static_fg_bg(effect_id: int, fg_rgb: tuple, bg_rgb: tuple, 
                       speed: int, direction: int) -> bytes:
    """
    Build static effect with foreground and background colors.
    
    Args:
        effect_id: Effect mode
        fg_rgb: (R, G, B) foreground color
        bg_rgb: (R, G, B) background color
        speed: 0-255
        direction: 0=forward, 1=reverse
    """
    cmd = bytearray([
        0x41,
        effect_id & 0xFF,
        fg_rgb[0] & 0xFF,  # Foreground R
        fg_rgb[1] & 0xFF,  # Foreground G
        fg_rgb[2] & 0xFF,  # Foreground B
        bg_rgb[0] & 0xFF,  # Background R
        bg_rgb[1] & 0xFF,  # Background G
        bg_rgb[2] & 0xFF,  # Background B
        speed & 0xFF,
        direction & 0xFF,
        0x00,  # Reserved
        0xF0,  # Persist flag
    ])
    cmd.append(sum(cmd) & 0xFF)
    return bytes(cmd)
```

**Music Mode (0x73)**:
```python
def build_music_mode(on: bool, effect_id: int, fg_rgb: tuple, bg_rgb: tuple,
                     speed: int, brightness: int) -> bytes:
    """Build music-reactive mode command."""
    cmd = bytearray([
        0x73,
        0x01 if on else 0x00,
        0x00,  # Unknown
        effect_id & 0xFF,
        fg_rgb[0] & 0xFF,
        fg_rgb[1] & 0xFF,
        fg_rgb[2] & 0xFF,
        bg_rgb[0] & 0xFF,
        bg_rgb[1] & 0xFF,
        bg_rgb[2] & 0xFF,
        speed & 0xFF,
        brightness & 0xFF,
    ])
    cmd.append(sum(cmd) & 0xFF)
    return bytes(cmd)
```

---

## Format E: Legacy RGB Controllers (Non-Addressable)

### Device Characteristics

- **Product IDs**: 0x33, 0x06, 0x04, 0x44, and other non-addressable RGB devices
- **Effects**: Simple effects (IDs 37-56)
- **No addressable LED support**

### Product ID 0x33 (Ctrl_Mini_RGB) Effect Support

**Product ID 0x33 DOES support effects!** The effects are the simple 0x61 effects (IDs 37-56),
NOT the addressable Symphony effects.

**Note**: The `s0()` method returns empty for 0x33 because it only returns *addressable/Symphony*
effects. The simple effects (37-56) are provided by `dd.g.k()` and are available via the
Dynamic Mode UI in the Android app.

**Effect Command Path (from Java source):**
1. `ActivityCMDBase.x0()` calls `Protocol.n` constructor
2. `Protocol.n` checks device type and calls `tc.b.c()` for non-Symphony devices
3. `tc.b.c()` builds the 5-byte 0x61 command with speed 1-31 (inverted)

### Effect Command Format (0x61) - 5 bytes WITH checksum

```
Raw command: [0x61, effect_id, speed, persist, checksum]
```

| Byte | Field | Range | Notes |
|------|-------|-------|-------|
| 0 | Command opcode | 0x61 | Fixed value |
| 1 | Effect ID | 37-56 | 20 simple effects |
| 2 | Speed | **1-31** | **INVERTED: 1=fastest, 31=slowest** |
| 3 | Persist | 0xF0/0x0F | 0xF0=save, 0x0F=temporary |
| 4 | Checksum | calculated | Sum of bytes 0-3 |

### Speed Encoding (CRITICAL - From Java Source!)

**From `COMM/Protocol/n.java` line 23:**
```java
tc.b.c(i10, ad.e.a(f10, 1, 31), false)
```

**From `ad/e.java` line 32-34:**
```java
public static byte a(float f10, int i10, int i11) {
    return (byte) (i10 + ((i11 - i10) * (1.0f - f10)));
}
```

This means:
- **Speed range is 1-31 (NOT 0-255!)**
- **Speed is INVERTED: lower values = faster**
- UI 100% (fastest) → protocol value 1
- UI 50% (medium) → protocol value 16
- UI 0% (slowest) → protocol value 31

```python
def map_ui_speed_to_legacy_protocol(ui_speed: int) -> int:
    """
    Convert UI speed (0-100, 0=slow, 100=fast) to protocol speed (1-31, inverted).

    From ad/e.java: result = min + ((max-min) * (1.0 - normalized_speed))
    With min=1, max=31: result = 1 + (30 * (1.0 - speed/100))
    """
    ui_speed = max(0, min(100, ui_speed))
    normalized = ui_speed / 100.0
    protocol_speed = 1 + int(30 * (1.0 - normalized))
    return max(1, min(31, protocol_speed))

# Examples:
# UI 100% (fast)  → 1 + (30 * 0.0)  = 1  (fastest)
# UI 50% (medium) → 1 + (30 * 0.5)  = 16 (medium)
# UI 0% (slow)    → 1 + (30 * 1.0)  = 31 (slowest)
```

### NO Brightness Byte!

**Important**: The 0x61 command does NOT have a brightness byte!
Brightness for legacy RGB controllers is controlled separately via the 0x31
static color command or is inherent to the effect.

### Python Implementation

```python
def build_effect_legacy(effect_id: int, ui_speed: int, persist: bool = False) -> bytes:
    """
    Build legacy RGB effect command.

    Args:
        effect_id: 37-56 (simple effects)
        ui_speed: 0-100 (0=slowest, 100=fastest - will be inverted internally)
        persist: Save to flash memory

    Note: NO brightness parameter - brightness controlled separately via 0x31
    """
    effect_id = max(37, min(56, effect_id))

    # Convert UI speed (0-100) to protocol speed (1-31, inverted)
    normalized = max(0, min(100, ui_speed)) / 100.0
    protocol_speed = 1 + int(30 * (1.0 - normalized))
    protocol_speed = max(1, min(31, protocol_speed))

    cmd = bytearray([
        0x61,
        effect_id & 0xFF,
        protocol_speed & 0xFF,
        0xF0 if persist else 0x0F
    ])
    cmd.append(sum(cmd) & 0xFF)
    return bytes(cmd)
```

### Common Mistake: Wrong Speed Range

**BAD (what user sent):**
```
61 29 BA 0F 53
      ^^
      Speed=186 (0xBA) - WRONG! Outside valid range 1-31!
```

This causes undefined behavior because the device expects 1-31, not 0-255.

**CORRECT (same effect at ~73% UI speed):**
```python
# Effect 41 (Yellow gradual change), 73% speed, temporary
# UI speed 73% → protocol speed: 1 + (30 * 0.27) = 9
cmd = [0x61, 0x29, 0x09, 0x0F]
checksum = (0x61 + 0x29 + 0x09 + 0x0F) & 0xFF  # = 0xA2
final = [0x61, 0x29, 0x09, 0x0F, 0xA2]
```

### Simple Effect List (IDs 37-56)

From `dd/g.java`:
- 37: Seven color cross fade
- 38: Red gradual change
- 39: Green gradual change
- 40: Blue gradual change
- 41: Yellow gradual change
- 42: Cyan gradual change
- 43: Purple gradual change
- 44: White gradual change
- 45: Red/green cross fade
- 46: Red/blue cross fade
- 47: Green/blue cross fade
- 48: Seven color strobe flash
- 49: Red strobe flash
- 50: Green strobe flash
- 51: Blue strobe flash
- 52: Yellow strobe flash
- 53: Cyan strobe flash
- 54: Purple strobe flash
- 55: White strobe flash
- 56: Seven color jumping change

---

## Troubleshooting Common Issues

### Issue 1: Device Turns Off When Setting Effect

**Symptom**: Sending effect command causes device to power off instead of showing effect.

**Causes**:
1. **Brightness set to 0** - This is treated as power-off command
2. **Wrong command format** - Using 5-byte format on 4-byte device (or vice versa)
3. **Missing checksum** - Sending 4 bytes to device that expects 5
4. **Wrong opcode** - Using 0x38 on 0x42 device

**Solutions**:
```python
# Always use minimum brightness of 1, never 0
brightness = max(1, min(100, brightness))

# Detect device type from product_id, not sta_byte
cmd_type = get_effect_command_type(product_id)

# Use correct builder for device type
if cmd_type == 'filllight_4byte':
    cmd = build_effect_filllight(effect, speed, brightness)
elif cmd_type == 'symphony_5byte':
    cmd = build_effect_symphony(effect, speed, brightness)
# etc.
```

### Issue 2: Effect Speed Behaves Backwards (Symphony Devices)

**Symptom**: Increasing speed makes effect slower, or vice versa.

**Cause**: Symphony devices use inverted speed encoding (1=fast, 31=slow).

**Solution**:
```python
# Map UI speed (0=slow, 100=fast) to protocol speed (31=slow, 1=fast)
protocol_speed = 31 - int(ui_speed * 30 / 100)
protocol_speed = max(1, min(31, protocol_speed))
```

### Issue 3: Brightness Not Updating

**Symptom**: Effect brightness doesn't change when sending new values.

**Causes**:
1. **Reading wrong byte in state response**
   - FillLight: brightness in byte 6
   - Symphony: brightness in byte 5
2. **Not waiting for device to update**
3. **Brightness value out of range**

**Solution**:
```python
# Check device type for correct byte position
if cmd_type == 'filllight_4byte':
    current_brightness = state_response[6]  # Byte 6
elif cmd_type == 'symphony_5byte':
    current_brightness = state_response[5]  # Byte 5

# Always clamp brightness
brightness = max(1, min(100, brightness))
```

### Issue 4: Effect ID Not Working

**Symptom**: Device doesn't recognize effect ID or shows wrong effect.

**Causes**:
1. **Effect ID out of range for device type**
   - FillLight: 1-93
   - Symphony Scene: 1-44
   - Symphony Build: 1-300
   - Legacy RGB: 37-56
2. **Using internal ID instead of UI ID** (Symphony Build effects)

**Solution**:
```python
# Symphony Build effects: UI displays 100-399, but protocol uses 1-300
if effect_id >= 100:
    internal_id = effect_id - 99  # Convert UI ID to internal
else:
    internal_id = effect_id

# Validate against device capabilities
if product_id == 0x1D:  # FillLight
    internal_id = max(1, min(93, internal_id))
elif product_id in [0xA1, 0xA2, 0xA3]:  # Symphony
    internal_id = max(1, min(300, internal_id))
```

### Issue 5: Checksum Errors

**Symptom**: Commands ignored, device doesn't respond, or behaves erratically.

**Cause**: Incorrect checksum calculation.

**Solution**:
```python
def calculate_checksum(data: bytes) -> int:
    """Calculate checksum for command bytes."""
    return sum(data) & 0xFF

# Example
cmd = bytearray([0x38, 0x01, 0x10, 0x64])
checksum = calculate_checksum(cmd)  # Sum all bytes, mask with 0xFF
cmd.append(checksum)
```

**Remember**: FillLight (0x1D) is the ONLY device with NO checksum!

---

## Implementation Checklist

When implementing effect commands:

- [ ] Extract product_id from manufacturer data (bytes 8-9, big-endian)
- [ ] Map product_id to effect command type (not sta_byte!)
- [ ] Use correct command format (4-byte vs 5-byte)
- [ ] Add checksum if required (all except FillLight)
- [ ] Handle speed encoding (direct vs inverted)
- [ ] Clamp brightness to 1-100 (never 0!)
- [ ] Validate effect_id range for device type
- [ ] Parse state response from correct byte positions
- [ ] Wrap command in transport layer before sending
- [ ] Test with actual device (essential!)

---

## Android Source Code References

Key files for effect command implementation:

| File | Purpose | Key Methods |
|------|---------|-------------|
| `tc/d.java` | Symphony command builder | `d()` - Effect command |
| `tc/b.java` | Legacy command builders | `c()` - RGB effect (0x61) |
| `Protocol/n.java` | Effect protocol handler | Wraps tc/d.java calls |
| `FragmentUniteControl.java` | UI controller | Speed inversion logic |
| `Device/a.java` | Device mapping | `k()` - Product ID → Class |
| `Device/Type/FillLight0x1D.java` | FillLight class | Device-specific behavior |
| `Device/Type/Ctrl_Mini_RGB_Symphony_*.java` | Symphony classes | Symphony-specific behavior |

---

## Summary Table

See "Quick Reference: what the integration sends" and "Speed scales" at the top of this document. An earlier summary table here contradicted both and has been removed.

---

## Firmware Version Effects: scene_data_v2 and v3

The ability to set brightness during effects is **firmware version dependent**. Different firmware versions use different command formats.

### scene_data (0x61) - Legacy, NO Brightness

As documented in Format E above. Speed range 1-31 (inverted), NO brightness parameter.

### scene_data_v2 (0x38) - Firmware v1-10, HAS Brightness

**Command**: `0x38`
**Function code**: `scene_data_v2`
**Source**: `wifi_dp_cmd.json`, `ble_dp_cmd.json`

```text
Format: 38 {model} {speed} {bright} [checksum]

Byte 0: 0x38 - Command opcode
Byte 1: model (37-56) - Effect ID
Byte 2: speed (1-31, INVERTED: 1=fast, 31=slow)
Byte 3: bright (1-100) - Brightness percentage (never 0!)
Byte 4: checksum
```

**Minimum firmware varies by product:**

| Product | Hex | v2 minVer | Description |
|---------|-----|-----------|-------------|
| 8 | 0x08 | 1 | Ctrl_Mini_RGB_Mic |
| 60 | 0x3C | 1 | Ctrl_Mini_RGB_Mic |
| 6 | 0x06 | 2 | Ctrl_Mini_RGBW |
| 7 | 0x07 | 2 | Ctrl_Mini_RGBCW |
| 72 | 0x48 | 2 | Ctrl_Mini_RGBW_Mic |
| 51 | 0x33 | 9 | Ctrl_Mini_RGB |
| 53 | 0x35 | 8 | Bulb_RGBCW |

### scene_data_v3 (0xE0 02) - Firmware v11+, HAS Brightness + Preview

**Command**: `0xE0 0x02`
**Function code**: `scene_data_v3`

```text
Format: E0 02 {preview} {model} {speed} {bright}

Byte 0: 0xE0 - Command opcode
Byte 1: 0x02 - Sub-command
Byte 2: preview (0-255) - Preview mode flag
Byte 3: model (37-56) - Effect ID
Byte 4: speed (0-100, DIRECT: 0=slow, 100=fast)  ← CHANGED!
Byte 5: bright (0-100) - Brightness percentage
NO CHECKSUM
```

**Important**: Speed encoding changed from INVERTED (1-31) to DIRECT (0-100) in v3!

```python
def build_effect_v3(effect_id: int, speed: int, brightness: int,
                    preview: int = 0) -> bytes:
    """Build effect command for firmware v11+ devices."""
    return bytes([
        0xE0, 0x02,
        preview & 0xFF,
        max(37, min(56, effect_id)) & 0xFF,
        max(0, min(100, speed)) & 0xFF,  # Direct 0-100
        max(0, min(100, brightness)) & 0xFF
    ])
```

### Firmware Version Detection

```python
def get_firmware_version(advertisement_data) -> int:
    """Extract firmware version from BLE advertisement."""
    mfr_data = advertisement_data.manufacturer_data
    for company_id, payload in mfr_data.items():
        if 23040 <= company_id <= 23295 and len(payload) >= 11:
            return payload[10]  # Byte 10 is firmware version
    return 0  # Default to legacy
```

### Implementation Strategy

```python
def build_effect_command(effect_id: int, speed_pct: int, brightness: int,
                        firmware_version: int) -> bytes:
    """Build effect command appropriate for device firmware."""
    if firmware_version >= 11:
        # v11+: Use scene_data_v3 (0xE0 02), direct speed
        return build_effect_v3(effect_id, speed_pct, brightness)
    elif firmware_version >= 9:
        # v9-10: Use scene_data_v2 (0x38), inverted speed
        protocol_speed = 1 + int(30 * (1.0 - speed_pct/100.0))
        return build_effect_v2(effect_id, protocol_speed, brightness)
    else:
        # v0-8: Use scene_data (0x61) - no brightness!
        protocol_speed = 1 + int(30 * (1.0 - speed_pct/100.0))
        return build_effect_legacy(effect_id, protocol_speed)
```

### Products with Legacy-Only scene_data (No Brightness in Effects)

| Product | Hex | Description |
|---------|-----|-------------|
| 68 | 0x44 | Bulb_RGBW |
| 84 | 0x54 | Downlight_RGBW |

These devices do NOT support brightness in effect commands.

---

## Related Documentation

- **FG/BG Color Effects (0x41 command)**: See [15_static_effects_with_bg_color.md](15_static_effects_with_bg_color.md)
- **LED Settings Queries (0x63, 0x44)**: See [16_query_formats_0x63_vs_0x44.md](16_query_formats_0x63_vs_0x44.md) and [17_device_configuration.md](17_device_configuration.md)
- **IC Types and Color Order**: See [17_device_configuration.md](17_device_configuration.md)

---

## Appendix: Value Ranges Summary

### Brightness

| Context | Range | Convert to HA |
|---------|-------|---------------|
| Effect commands | 1-100% | x 2.55 |
| `31` colour command | scaled into RGB 0-255 | HSV value of the RGB |
| State, white mode | 0-100% | x 2.55 |
| State, RGB mode | Derive from HSV | Calculate |
| State, SIMPLE effect running | Not reported | Keep the last commanded value |

### Speed

See "Speed scales" at the top of this document.
