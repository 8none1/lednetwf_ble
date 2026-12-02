# Scene and Music Commands: E1 21, E1 01, E1 05, EC 03

**Updated**: 2 December 2026

Byte layouts of the scene and music commands used by the IOTBT families, with the vendor app's field names. Which product gets which family is in [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md). Effect name lists are in [07_effect_names.md](07_effect_names.md).

Evidence labels are the same as in doc 19: **[asm]** blutter disassembly of the Dazzle Bright app (paths relative to `blutter-out/asm/`), **[capture]** vendor app traffic or device replies, **[device]** confirmed on hardware, **[inferred]** reasoned.

None of these commands has a checksum.

## Colour entries

Two entry formats are used.

| Format | Bytes | Used by |
|---|---|---|
| 4-byte | `A1 hs_hi hs_lo V` (colour) or `B1 <cct> 64 <bright>` (white) | `E1 01`, `E1 03`, `E1 05` |
| 5-byte | `hs_hi hs_lo V <cct> <cctV>` | `E1 21`, `EC 03`, `E1 24`, `E1 30` |

`hs_hi hs_lo` is `(hue << 7) OR sat`, big-endian, hue 0-360, saturation 0-100. `V` is 0-100. For any saturation up to 100 the high byte equals `hue // 2`, and the low byte is the saturation, plus 128 on an odd hue. The app truncates fractions when converting colours **[asm]**.

## `E1 21`: scenes of the E0 01 string-light family

```
E1 21 <preview> <bright> <type> <otherMode> <dir> <density> <speed> <rotate>
      <bg: hs_hi hs_lo V cct cctV> <n> n x (hs_hi hs_lo V cct cctV)
```

**[asm]** `buildCustomModeHEXCommand`, `app_common_command_lib/voice_control_ii/builder.dart:858-998`; scene data in `SymphonyControl.tabList`, `biz_control_page/src/bean/symphony_control.dart:17751`. **[capture]** issue #126 (42 scenes, Aurelux app, product 197).

| Byte | Field | Notes |
|---|---|---|
| 0-1 | `E1 21` | |
| 2 | preview | `00` for a preset. `01` when the app previews. |
| 3 | bright | Overall brightness, 1-100. `0x64` in every preset. The integration writes the requested brightness here. The effect has not been confirmed by eye. |
| 4 | type ("fx") | Animation engine, `SymphonyControlType` 1-61. See the table below. |
| 5 | otherMode | Variant of the engine. 0 for most presets, 1 or 2 on some meteor scenes. |
| 6 | dir | Direction. 1 when the engine has no direction. |
| 7 | density | 0-100. 100 when the engine has no density. |
| 8 | speed | 1-100, higher is faster. `0x50` in nearly every preset. **[device]**: a product 197 tester sent different values, the state reply echoed each one, and `0xC8` was accepted and visibly faster. |
| 9 | rotate | `00` in presets |
| 10-14 | bg | Background colour, 5-byte entry. All zero when the scene has none. |
| 15 | n | Number of colours, at most 8 |
| 16+ | colours | n x 5-byte entry |

The integration stores each scene as a complete payload (`protocol.IOTBT_E0_SCENES`) and replaces bytes 3 and 8 only.

The colour list is a palette, not a bulb map **[device]**: the controller spreads the palette along the string.

### Scene tables

| IDs | Source | Status |
|---|---|---|
| 1-42 | Captured from the Aurelux app on product 197 | **[capture]**. Products 100, 197 and 253 confirmed on these bytes **[device]**. |
| 16-24 | Aurelux-only festival scenes | **[capture]**. Not in the Dazzle Bright list. |
| 43-82 | The other 40 scenes of Dazzle Bright's 73-scene `tabList`, built from the app's scene data | **[asm]**, not captured |

Of the 33 scenes both apps have, 31 regenerate byte for byte from the asm. Astral Summit (33) and Meteoric Crest (35) differ in `otherMode` only: the capture has `00`, the app data has `02`. The captured value is kept (`protocol.IOTBT_E0_APP_SCENE_DIFFS`).

Per-product lists:

| Product | List | Source |
|---|---|---|
| 253 (tree star) | Scenes with type above `0x16` are hidden: 27 of the 82. 55 remain. | **[device]** issue #130: the 15 scenes of the first 42 that did nothing are exactly the ones with type `0x19` or above. `const.IOTBT_E0_MAX_FX_BY_PRODUCT` |
| 224 | Scenes with type 1, 3, 7 or 16 are hidden: Birthday, Thunder and lightning, Cloakroom. 79 remain. | **[asm]** `_noSupportE0TypeList`, `symphony_control.dart:8071`. `const.IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT`. Not confirmed on hardware. |
| 231, 232 | A separate table: the same 73 names with other engines, speed 75 and palettes of eight plain colours. The 9 Aurelux-only scenes are hidden. 73 remain. | **[asm]** `VoiceControlIIUtils.isJunXin`. `protocol.IOTBT_E0_SCENES_JUNXIN`. Not confirmed on hardware. |
| all others | All 82 | |

A device accepts an unsupported type and echoes the type in its state reply, so a state reply cannot show that a scene failed **[device]** (253).

### `SymphonyControlType` (byte 4) **[asm]**

1 syncBreathe, 2 asyncBreathe, 3 syncJump, 4 asyncJump, 5 syncGradient, 6 asyncGradient, 7 syncStrobe, 8 asyncStrobe, 9 starFlicker, 10 blossom, 11 marquee, 12 fireworks, 13 meteor, 14 runningWater, 15 cover, 16 buildingBlocks, 17 fillingGradient, 18 fillingJump, 19 fillingBreathe, 20 colorfulAlwaysOn, 21 colorfulFlicker, 22 colorfulBreathe, 23 fallingSnow, 24 sublimation, 25 collision, 26 interval, 27 gorgeous, 28 segmentationAsyncBreathe, 29 segmentationAsyncJump, 30 segmentationAsyncStrobe, 31 colorfulMarquee, 32 flickerTransform, 33 squirm, 34 colorAsyncFlicker, 35 accumulation, 36 shuttle, 37 shuttle2, 38-45 static red, orange, yellow, green, cyan, blue, purple, white, 46 streamer, 47 chase, 48 marquee2, 49 cycle, 50 blink, 51 volcano, 52 collision2, 53 fireworks2, 54 fallingSnow2, 55 fireworks3, 56 upDown, 57-61 lora variants.

## `E1 01`: scenes of the segment family

```
E1 01 <isPreview> <brightness> <performMode> <otherMode> <direction> <density> <speed> <rotate>
      A1 <bg hs_hi hs_lo V> <n> n x (A1 hs_hi hs_lo V)
```

**[asm]** `buildHEXSceneCustomCmd`, `magichome2_send_command/src/symphony_scene/builder.dart:1731`; twin `buildSymphonyCustomHEXCommand`, `command_protocol_lib/wifi&ble/symphony2.0_E1.dart:6564-6895`; scene data in `SymphonySceneFunctionDao.getMap`, `magichome2_control_page/src/datebase/symphony_scene_dao.dart:1190-17433`. **[capture]** issues #83 and #139 (46 scenes).

| Byte | Field | Notes |
|---|---|---|
| 0-1 | `E1 01` | |
| 2 | isPreview | `00` |
| 3 | brightness | Scene brightness 1-100. `0x64` in every capture. **[device]** issue #139: 20 is clearly dimmer and 100 restores full brightness. |
| 4 | performMode | Animation type (`SymphonyType` mode value): 1 wave, 2 meteor, 3 streamer, 4 stack, 5 water, 6 chase, 7 horse, 8 cycle, 9 breathe, 10 jump, ... Not unique per scene. |
| 5 | otherMode | Variant of the type. Called `m1` in older notes. |
| 6 | direction | 1 right, 2 left, 3 open, 4 close, 5 fRightLeft, 6 fOpenClose. Called `m2` in older notes. |
| 7 | density | 0-100. `0x64` in every capture. Once described as a fixed byte. |
| 8 | speed | 1-100, sent directly (not inverted) |
| 9 | rotate | `00` |
| 10-13 | background | `A1 00 00 00` (black) in every preset |
| 14 | n | Palette length |
| 15+ | palette | n x 4-byte entry |

The integration keeps one template per scene (`protocol.IOTBT_SEGMENT_EFFECT_SCENES`: performMode, otherMode, direction, optional density, palette) and fills in brightness and speed.

### Scene tables

| IDs | Source | Status |
|---|---|---|
| 1-46 | Captured (issue #83, names corrected by the scene-by-scene capture in issue #139) | **[capture]**, pinned in `tests/test_iotbt_segment_scenes.py` |
| 47-77 | Further presets from the app's table, generated with the same conversion | **[asm]**, not captured |

The app's table regenerates 44 of the 46 captured payloads byte for byte (`tests/test_iotbt_segment_app_scenes.py`). Game (1) and Volcanic Eruption (20) differ from the app table and keep the captured bytes.

Left out on purpose: the firecracker types (an extra `firecrackerValue` field whose wire position is not traced), the `life` presets that use CCT whites, and the lists the app shows only for specific products or firmware.

The same format with an `EF 40` prefix is used for multi-channel devices **[asm]**. Not implemented.

## `E1 05`: music modes (segment and curtain-light families)

```
E1 05 <on> <brightness> <musicType> <p> <direction> <sensitivity> 00 x16 <q>
      A1 <bg hs_hi hs_lo V> <n> n x (A1 hs_hi hs_lo V)
```

54 bytes with the integration's six colours. **[asm]** `buildSymphonyMusicHEXCommand`, `magichome2_send_command/src/music/builder.dart:1596-2999`; twin `buildMusicHEXCommand`, `symphony2.0_E1.dart:6897-7281`.

| Byte | Field | Notes |
|---|---|---|
| 2 | on | `01` |
| 3 | brightness | 0-100 |
| 4 | musicType | 1-26. This is `MusicTypeExt.value`, not the position in the preset list **[asm]**. |
| 5 | p | A per-preset value in the app. Meaning unknown. The integration sends `00`. |
| 6 | direction | 1-4 in the app. The integration sends `00`, as in the capture the template came from. |
| 7 | sensitivity | 0-100, sent as is (not inverted) |
| 8-23 | | `00` |
| 24 | q | A per-preset value in the app. Meaning unknown. The integration sends `00`. |
| 25-28 | background | `A1 00 00 00` |
| 29 | n | `06` |
| 30+ | palette | red, magenta, blue, cyan, green, yellow |

An older note gave the payload as 46 bytes. The payload is 54.

### Music types **[asm]**

`MusicTypeExt.value`, `magichome2_control_page/src/pages/view/music_preview/music_bean_dao.dart:6-260`. Names are the app's enum identifiers.

| Value | Name | Value | Name |
|---|---|---|---|
| 1 | spectrum | 14 | changeColor |
| 2 | lampStarBurstMusic | 15 | meteorFireworks |
| 3 | spectrumRebound | 16 | gradientMeteorFireworks |
| 4 | spectrumLaunch | 17 | bridgeFireworks |
| 5 | starBurstMusic (also energy) | 18 | monkeyFireworks |
| 6 | stroboScopic (also billiant) | 19 | colorfulFlashes |
| 7 | startFlash | 20 | staticColorfulStrobe |
| 8 | specificFlash (also jump) | 21 | colorfulTwinklingStars |
| 9 | brightnessChange | 22 | flowingColorStrobe |
| 10 | drums | 23 | flowingBetween |
| 11 | flicker (also joy) | 24 | singleColorFlashes |
| 12 | musicWater (also firefly) | 25 | flowingColorStrobeFixed |
| 13 | segmentedFlash (also scroll) | 26 | colorfulTwinklingStarsFixed |

In the app, 1-4 are lamp modes, 5-14 strip modes, 15-18 fireworks-lamp modes and 19-26 newer strip modes.

What the integration offers:

| Family | Modes | Names in Home Assistant |
|---|---|---|
| Segment | all 26 (`const.IOTBT_SEGMENT_MUSIC_EFFECTS`) | `Music 1`, `Music 2`, `Music 3`, `Music 4`, `Music 7`, `Music 8`, `Music 12`, `Music 13` keep their old names. The other 18 are `Music N (Name)`. |
| Curtain-light set and v3 | 1, 2, 3, 4, 7, 8, 12, 13 (`const.IOTBT_MUSIC_EFFECTS`) | `Music N` |

Only the eight old modes have been seen on a device. An older comment said that modes 5, 6, 9, 10 and 11 "don't exist". That was wrong: those modes were only missing from the list the comment was copied from. Which modes a given firmware accepts is not known.

The Effect Speed slider is sent as the sensitivity while a music mode runs.

## `EC 03`: music modes of the E0 01 family (device microphone)

```
EC 03 <micOpen> <allBrightness> <cmdMusicModeType> <remnantLightOpen> <sensitivity> <n> n x (hs_hi hs_lo V cct cctV)
```

**[asm]** `buildMusicModeHEXCommand`, `app_common_command_lib/voice_control_ii/builder.dart:2140-2563`. The field names come from its caller, `VoiceControlIICommandHandlerMixin.sendMusicModeCommand`, which logs its argument map. blutter did not dump that method. The method was disassembled from `libapp.so` at `0x2febb70`.

| Byte | Field | Integration sends |
|---|---|---|
| 2 | micOpen | `01`. The app sends 0 for its app-music and phone-mic sources and the switch state for the device-mic source. That 1 means "listen on the built-in microphone" is read from the name, not seen on the wire. |
| 3 | allBrightness | Brightness 1-100 |
| 4 | cmdMusicModeType | 1-9 |
| 5 | remnantLightOpen (afterglow) | `00`. False in every default mode of the app. |
| 6 | sensitivity | The Effect Speed slider, 0-100. Default 50. |
| 7 | n | `06`, at most 8 in the app |
| 8+ | colours | red, yellow, green, cyan, blue, magenta |

Modes **[asm]**: 1 syncBreath, 2 asyncBreath, 3 gradient, 4 jump, 5 strobe, 6 bgColorFlicker, 7 columnarRhythm, 8 water, 9 spectrum.

**Status: not captured and not tested on a device.** The layout is from the app. The micOpen value and the colour list are assumptions. The contents of the app's own default colour list could not be read (the initialiser is not in the disassembly).

`EC 03` belongs to `voiceControlIIPage` and `voiceControlSymphonyPage`. The `voiceControlPage` products (87, 88, 100, 195) use `E1 24` instead and are not offered these modes (`const.IOTBT_E0_NO_EC03_MUSIC_PRODUCT_IDS`). The E0 01 family is never sent `E1 05`.

## Related commands that are not implemented

| Command | Layout | Evidence |
|---|---|---|
| `E1 24` | Music V2 for `voiceControlPage` products: `E1 24 <on> <brightness> <type> <p> <direction> <sensitivity> 00 x16 <q> <bg 5 bytes> <n> n x 5-byte colour`. The app's list has 8 entries (types 1, 2, 5, 6, 8, 21, 28, 30). | **[asm]** opcode and header, `app_common_command_lib/voice_control/builder.dart:841`. Byte roles **[inferred]**. |
| `EC 07` | Multi-colour static on the E0 01 family: `EC 07 00 <bright> <count> count x 5-byte colour` | **[capture]** issue #126 |
| `E1 30` | Multi-colour static with white: `E1 30 <preview> <allBrightness> <n> n x 5-byte colour`, n up to 8 | **[asm]** `symphony2.0_E1.dart:1219` |
| `E1 06` / `E1 25` | Music state query, V1 / V2 | **[asm]** `magichome2_send_command/src/mic/builder.dart:6-121` |
| `E1 27` / `E1 28` / `E1 2A` | Music carousel: switch, switch query, brightness and sensitivity | **[asm]** `music/builder.dart:6-227` |
| `E1 09`, `E1 2F`, `E1 2D` | Scene carousel selection and query | **[asm]** |
| `E1 0A` | `E1 0A 01 <icType> <wiringType>`: IC type preview | **[asm]** `symphony_scene/builder.dart:9697` |
| `EF 8B` | Batch of `E1 21` scenes | **[asm]** `create_command_util.dart:10` |

## Open items

- `E1 05` bytes 5, 6 and 24: the app sends per-preset values and a direction of 1-4. No capture shows the app's values.
- `E1 05` goes out with cmdId `0x0A` on every family, which is the app's default for a raw command (**[asm]**, and **[capture]** issue #114 for the segment family's other `E1` writes). The integration's other segment commands use `0x0B`, see [19](19_iotbt_families_and_routing.md). No capture of `E1 05` from a segment device exists.
- `E1 21` byte 3 (brightness) on the E0 01 family needs a test by eye.
- Product 100's own scene list (`SymphonyControl.defaultList`, 43 scenes) and `defaultListII` (40 scenes): names and types are known, payloads were not extracted.
- The app may replace the `E1 21` preset tabs from a remote config (`PresetSceneConfig`, `PresetScene1314Tabs`): keys **[asm]**, effect **[inferred]**.
