# Scene and Music Commands: E1 21, E1 01, E1 05, EC 03, E1 24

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

**[asm]** `buildCustomModeHEXCommand`, `app_common_command_lib/voice_control_ii/builder.dart:858-998`; scene data in `SymphonyControl.tabList`, `biz_control_page/src/bean/symphony_control.dart:17751`. **[capture]** issue #126 (42 scenes, Aurelux app, product 197). `voiceControlPage` builds the same bytes with `createSymphonyCustomV2Command` (`app_common_command_lib/voice_control/builder.dart:6`) from `SymphonyControl.defaultList` (`symphony_control.dart:9613`).

| Byte | Field | Notes |
|---|---|---|
| 0-1 | `E1 21` | |
| 2 | preview | `00` for a preset. `01` when the app previews. |
| 3 | bright | Overall brightness, 1-100. `0x64` in every preset. The integration writes the requested brightness here. The effect has not been confirmed by eye. |
| 4 | type ("fx") | Animation engine, `SymphonyControlType` 1-61. See the table below. |
| 5 | otherMode | Variant of the engine. 0 for most presets, 1 or 2 on some meteor scenes. |
| 6 | dir | Direction. 1 when the engine has no direction. |
| 7 | density | 0-100. 100 when the engine has no density. |
| 8 | speed | 1-100, higher is faster. Every preset carries its own value: `0x50` (80) in nearly every `tabList` preset, 75 on products 231 and 232, 80 or 60 in `defaultList`. **[device]**: a product 197 tester sent different values, the state reply echoed each one, and `0xC8` was accepted and visibly faster. |
| 9 | rotate | `00` in presets |
| 10-14 | bg | Background colour, 5-byte entry. All zero when the scene has none. |
| 15 | n | Number of colours, at most 8 |
| 16+ | colours | n x 5-byte entry |

The integration stores each scene as a complete payload (`protocol.IOTBT_E0_SCENES` and the per-product tables) and replaces byte 3, and byte 8 when a speed is given. Selecting a scene sends the preset's own speed and moves the Effect Speed slider to that value; moving the slider resends the scene at the slider's speed. Up to 2.0.1-beta35 every scene was started at the slider value, 50 by default.

The colour list is a palette, not a bulb map **[device]**: the controller spreads the palette along the string.

### Scene tables

| IDs | Source | Status |
|---|---|---|
| 1-42 | Captured from the Aurelux app on product 197 | **[capture]**. Products 100, 197 and 253 confirmed on these bytes **[device]**. |
| 16-24 | Aurelux-only festival scenes | **[capture]**. Not in the Dazzle Bright list. |
| 43-82 | The other 40 scenes of Dazzle Bright's 73-scene `tabList`, built from the app's scene data | **[asm]**. 43-60 also **[capture]**: byte-identical in an Ollny app capture on product 134 (issue #155). 61-82 not captured. |
| 83-118 | The scenes of `SymphonyControl.defaultList` (the `voiceControlPage` list) that are not byte-identical to one of 1-82 | **[asm]**, not captured. Offered to 87, 88, 100 and 195 only. |
| 119-127 | The Ollny app's nine white-LED scenes: Gentle Candlelight, Sunset Breeze, Moonlight Trail, Velvet Dream Time, Velvet Dream Time 2, Quiet Night Thoughts, Gentle Moonlight, Quiet Time, Warm Afterglow | **[capture]** issue #155 (product 134). The palettes use `cctV` only, so they are offered only to products with a warm-white LED, `const.IOTBT_E0_WARM_WHITE_PRODUCT_IDS` (88, 134, 2456). The Ollny list has "Velvet Dream Time" twice; the second (fx `01`) carries a suffix. |

Of the 33 scenes both apps have, 31 regenerate byte for byte from the asm. Astral Summit (33) and Meteoric Crest (35) differ in `otherMode` only: the capture has `00`, the app data has `02`. The captured value is kept (`protocol.IOTBT_E0_APP_SCENE_DIFFS`).

Per-product lists:

| Product | List | Source |
|---|---|---|
| 253 (tree star) | Scenes with type above `0x16` are hidden: 27 of the 82. 55 remain. | **[device]** issue #130: the 15 scenes of the first 42 that did nothing are exactly the ones with type `0x19` or above. `const.IOTBT_E0_MAX_FX_BY_PRODUCT` |
| 224 | Scenes with type 1, 3, 7 or 16 are hidden: Birthday, Thunder and lightning, Cloakroom. 79 remain. | **[asm]** `_noSupportE0TypeList`, `symphony_control.dart:8071`. `const.IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT`. Not confirmed on hardware. |
| 231, 232 | A separate table: the same 73 names with other engines, speed 75 and palettes of eight plain colours. The 9 Aurelux-only scenes are hidden. 73 remain. | **[asm]** `VoiceControlIIUtils.isJunXin`. `protocol.IOTBT_E0_SCENES_JUNXIN`. Not confirmed on hardware. |
| 100 | The `voiceControlPage` list, 40 scenes (36 below LED version 2). | **[asm]** `SymphonyControl.defaultList`. `protocol.IOTBT_E0_SCENES_VOICE_CONTROL`. See the next section. |
| 195 | The same list less the 18 engines the app removes for `p3_no_order` products: 24 scenes (22 below LED version 2). | **[asm]** `removeTypeModel`, **[db]** `p3_no_order`. `const.IOTBT_E0_UNSUPPORTED_FX_BY_PRODUCT`. Not confirmed on hardware. |
| 87, 88 | The `voiceControlPage` list at its other speeds, with Fireworks, Falling snow and Sublimation: 43 scenes (39 below LED version 2). | **[asm]**. `protocol.IOTBT_E0_SCENES_VOICE_CONTROL_87_88`. Not confirmed on hardware. |
| all others | The 82 scenes of the default table | |

A device accepts an unsupported type and echoes the type in its state reply, so a state reply cannot show that a scene failed **[device]** (253).

### The `voiceControlPage` list (87, 88, 100, 195)

**[asm]** `voiceControlPage` does not show `tabList`. The scene component asks `VoiceControlDataImpl.getDefaultList` (`magichome2_control_page/framework/data/voice_control/voice_control_data_impl.dart:11`) for its list, which returns, in this order of preference:

1. a list the user has edited, stored under the key `keyDefault_<productId>`;
2. a list downloaded from the remote resource config `PresetSceneConfig` for the product;
3. `SymphonyControl.defaultList(productId, n)`, the list built into the app.

The integration uses the built-in list. What the remote config holds is not known.

`defaultList` has two variants, chosen by `SymphonyControl._noSupport(productId)` (`symphony_control.dart:7827`). That function tests the product ID against the list 100, 132, 134, 195, 197, 203, 245, 552, 553, 554, 557, 576, 577, 579, 580, 594, 595.

| | In the list (100, 195) | Not in the list (87, 88) |
|---|---|---|
| Default speed (`_defaultSpeed`) | 80 | 60 |
| Other speeds | Colorful 100 | Colorful strobe, Warning, Christmas tree, Streamer 90; Stars, Sparkling 10; Rainbow 30; Cover, Building Blocks, Collision 20; Four seasons, Future, Dream realm 100; Warmth, Weird 40; Colorful 100 |
| Fireworks (fx 12), Falling snow (23), Sublimation (24) | left out | included |
| Scenes | 36, or 40 with the last four | 39, or 43 with the last four |

The last four scenes (Streamer fx 31, Shine 32, Flow 33, Spark 34) are appended only when the second argument `n` is 2 or more. The caller passes a value read from the device's state object, and 1 when that value is missing (`voice_control_scene_biz_component/effect.dart:6224`). Which state field that is was not resolved by name. The integration takes that field to be the LED version **[inferred]** and offers the four scenes when the LED version is known and at least 2. A product 100 in the field reports LED version 5.

After the list is built the scene component removes scenes for `p3_no_order` products **[asm]** (`voice_control_scene_biz_component/effect.dart:6273`: `isP3NoOrder()`, then `removeTypeModel()`, `symphony_control.dart:9410`). `removeTypeList` (`:9489`) holds the 18 engines 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 28, 29, 30, 31, 33, 35, 36, 37. **[db]** The database gives `p3_no_order` to 195 and 223.

Payloads **[asm]**: all 43 scenes of both variants were produced by replaying the disassembly of `defaultList` (`analysis/E_tools/deflist.py` in the decompile tree, output in `analysis/E_defaultList_payloads.json`). The Christmas scene was also read by hand: type asyncBreathe (2), no direction, the default speed, density 80, colours white, red, green, which gives `E1 21 00 64 02 00 01 50 50 00 00 00 00 00 00 03 00 00 64 00 00 00 64 64 00 00 3C 64 64 00 00` on product 100. Every scene has brightness 100, rotate 0 and no background colour. None was captured from a device.

IDs and names in the integration: seven scenes of the product 100 list are byte-identical to a template the default table already had. Those keep the existing ID and name, so that an automation naming one keeps sending the same bytes:

| ID | Name in Home Assistant | Name in the app's `voiceControlPage` list |
|---|---|---|
| 5 | Halloween 2 | Weird |
| 11 | Forest Day | Four seasons |
| 15 | Birthday | Colorful breath |
| 37 | Science | Streamer |
| 41 | Rainbow Water | Rainbow |
| 42 | Quality Stroke | Marquee |
| 57 | Trend | Cover |

The other 36 scenes are IDs 83-118 with the app's names (list in [07_effect_names.md](07_effect_names.md)). Three carry a suffix to stay unique: the app's list has "Warmth" twice (the second is "Warmth (Cozy)", after its icon), and its "Halloween 2" and "Halloween 3" are not scenes 5 and 6 ("Halloween 2 (Filling Breathe)", "Halloween 3 (Interval)", after their engines).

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
| 3 | allBrightness | Brightness 1-100, the light's current brightness. The app sends its music slider's value, 100 by default. |
| 4 | cmdMusicModeType | 1-9 |
| 5 | remnantLightOpen (afterglow) | `00`. False in every default mode of the app. |
| 6 | sensitivity | The Effect Speed slider, 0-100. Default 50. |
| 7 | n | `06`, at most 8 in the app |
| 8+ | colours | red, yellow, green, cyan, blue, magenta |

Modes **[asm]**: 1 syncBreath, 2 asyncBreath, 3 gradient, 4 jump, 5 strobe, 6 bgColorFlicker, 7 columnarRhythm, 8 water, 9 spectrum.

**Status:** **[capture]** issue #155: the Ollny app on product 134 sent modes 1-4 with this layout and six default colours, each preceded by `EC 04`. That capture used the app's own audio source, so micOpen was `00` and the lights did nothing. **[device]** (134, 2.0.1-beta37): micOpen `01` listens on the built-in microphone. Modes 1-8 react to sound, 7 and 8 included although the Ollny app offers only 1-6. Mode 9 (spectrum) is accepted (state reply `23 62 09 64`) but lights nothing, so it is hidden on 134 (`const.IOTBT_E0_HIDDEN_MUSIC_BY_PRODUCT`). The colour list is an assumption. The contents of the app's own default colour list could not be read (the initialiser is not in the disassembly).

**[asm]** `EC 03` is sent by the `voiceControlIIPage` music component only (`voice_control_ii_music_biz_component/effect.dart`). The `voiceControlPage` products (87, 88, 100, 195) and the `voiceControlSymphonyPage` products (253, 514) send `E1 24` instead and are not offered these modes (`const.IOTBT_E0_NO_EC03_MUSIC_PRODUCT_IDS`). An older version of this document said `EC 03` belonged to `voiceControlSymphonyPage` too; that was wrong. The E0 01 family is never sent `E1 05`.

## `E1 24`: music modes of `voiceControlPage` and `voiceControlSymphonyPage` (device microphone)

```
E1 24 <isOpen> <allBrightness> <performMode> <otherMode> <direction> <sensitivity> 00 x16 <pointMode>
      <bg: hs_hi hs_lo V cct cctV> <n> n x (hs_hi hs_lo V cct cctV)
```

61 bytes with six colours. **[asm]** `createSymphonyMusicModeV2Command`, `app_common_command_lib/voice_control/builder.dart:841`. The field names are the keys of the argument map that the caller, `sendVoiceControlMusicModeV2Command`, logs. blutter did not dump that method; it was disassembled from `libapp.so` at `0x358f2b0` (the `voiceControlPage` handler) and `0x2e65510` (the `voiceControlSymphonyPage` handler) and its arguments were matched to the builder's registers.

| Byte | Field | Notes | Integration sends |
|---|---|---|---|
| 2 | isOpen | Both pages send false for the app-music and phone-mic sources and the device-mic switch state for the device-mic source. | `01`. That 1 means "listen on the built-in microphone" is read from the name. |
| 3 | allBrightness | 0-100. The brightness the page holds for the device microphone, 100 when it holds none. | Brightness 1-100 |
| 4 | performMode | The mode. Two numberings, see below. | Per mode |
| 5 | otherMode | `voiceControlPage` always passes 0. `voiceControlSymphonyPage` passes the mode's own value. | Per mode |
| 6 | direction | The value of the mode's direction enum. | `01` |
| 7 | sensitivity | 0-100. The sensitivity the page holds for the device microphone, 100 when it holds none. | The Effect Speed slider |
| 8-23 | | `00` | |
| 24 | pointMode | `voiceControlPage` always passes 0. `voiceControlSymphonyPage` passes the mode's drop-point type, 0 ("noDropPoint") in every default mode. | `00` |
| 25-29 | background | 5-byte colour entry. Black in both pages' defaults. | `00 00 00 00 00` |
| 30 | n | Number of colours | `06` |
| 31+ | colours | n x 5-byte entry | Per list |

The command leaves through the same `sendNoResponse` call as the `E1 21` scenes, so the integration sends it with cmdId `0x0A`, as the scenes are in the issue #126 capture.

The two pages have different mode lists **[asm]**.

**`voiceControlPage` (87, 88, 100, 195)**: `SymphonyControl.musicDefaultList` (`biz_control_page/src/bean/symphony_control.dart:99136`), read by `voice_control_music_biz_component/effect.dart:6184`. performMode is a `SymphonyControlType` value, the numbering of byte 4 of `E1 21`. Every entry has direction "up" (value 1; "down" is 2, "upAndDown" 5) and the colours red, magenta, blue, cyan, green, yellow.

| ID in the integration | Name | performMode |
|---|---|---|
| `0x2401` | Music: Breathe | 1 syncBreathe |
| `0x2402` | Music: Cheerful | 2 asyncBreathe |
| `0x2403` | Music: Flow | 5 syncGradient |
| `0x2404` | Music: Energy | 6 asyncGradient |
| `0x2405` | Music: Twinkle | 8 asyncStrobe |
| `0x2406` | Music: Relax | 28 segmentationAsyncBreathe |
| `0x2407` | Music: Brisk | 30 segmentationAsyncStrobe |
| `0x2408` | Music: Passion | 21 colorfulFlicker |

**`voiceControlSymphonyPage` (253, 514)**: `_defaultWireLightList` (`biz_control_page/src/symphony/voice_control_symphony_biz_component/component/music_biz_component/bean/local_music_data.dart:296`). The page offers the same ten modes under each of its light-shape previews. performMode is that page's `MusicType` value, the numbering of the `E1 05` strip modes, not `SymphonyControlType`. Every entry has direction "right" (value 1) and the colours red, yellow, green, cyan, blue, magenta. The app shows an animated preview for each mode and no name, so the integration's names are the enum identifiers.

| ID in the integration | Name | performMode | otherMode |
|---|---|---|---|
| `0x2411` | Music: Star Burst | 5 starBurstMusic2 | 0 |
| `0x2412` | Music: Stroboscopic | 6 stroboScopic | 0 |
| `0x2413` | Music: Start Flash | 7 startFlash | 0 |
| `0x2414` | Music: Specific Flash | 8 specificFlash | 0 |
| `0x2415` | Music: Colorful Amplification | 9 colorfulAmplification | 2 |
| `0x2416` | Music: Drums | 10 drums | 0 |
| `0x2417` | Music: Flicker | 11 flicker2 | 0 |
| `0x2418` | Music: Music Water | 12 musicWater2 | 0 |
| `0x2419` | Music: Segmented Flash | 13 segmentedFlash | 0 |
| `0x241A` | Music: Change Color | 14 changeColor | 0 |

**Status: not captured and not tested on a device.** The layout, the mode numbers and each mode's defaults are from the app. The isOpen value is an assumption. An earlier report gave both pages the eight `musicDefaultList` modes; the Symphony page has its own list.

## Multi-colour presets (`EC 07`, E0 01 family)

`EC 07 00 <brightness 01-64> <count> count x [hs_hi hs_lo V cct cctV]`, no checksum, cmdId `0x0A`. hs = ((hue & 0x1FF) << 7) | (sat & 0x7F), hue 0-359, sat and V 0-100, cct and cctV 0. Builder: `buildP3StaticColorfulRandomCmd` in both apps (Dazzle Bright :279, ZENGGE `command_protocol_lib/wifi&ble/P3_1314_EC.dart:265`) **[asm]**. Confirmed on product 197 (issue #126): `EC 07 00 64 02 05 64 64 00 00 87 64 64 00 00` lit the string orange and purple (hue 10 and 270) **[capture]**. The colour list is a palette the controller spreads along the string, not a bulb map.

Implemented as effects (`protocol.build_iotbt_e0_multicolour_command`, `const.IOTBT_E0_MULTICOLOUR_PRESETS`) on products 134 and 197 only: ZENGGE hard-codes `[134, 197]` for this page. The Dazzle Bright database also gives function `p3_random_colorful` to 203, 231, 232 and 2456; those are not offered until a capture confirms them. The five presets are the apps' `getDefaultMultiColorList` (identical in both apps, `voice_control_ii_biz_component/data/static_color_internal_data.dart:6`), each colour at V 100:

| Effect ID | Name | Colours |
|---|---|---|
| `0xE701` | Multi-colour: Red / Green | FF0000, 00FF00 |
| `0xE702` | Multi-colour: Red / White / Blue | FF0000, FFFFFF (sat 0), 0000FF |
| `0xE703` | Multi-colour: Yellow / Red | FFFF00, FF0000 |
| `0xE704` | Multi-colour: Purple / Orange-Red | 8500FF (hue 271), FF2300 (hue 8) |
| `0xE705` | Multi-colour: Rainbow | FF0000, 00FF00, 0000FF, 00FFFF, 8500FF, FFFF00, FF2300 |

Byte 3 is HA's brightness (0-255 scaled to 1-100). A brightness change while a preset runs resends `EC 07` at the new level. The preset has no speed. Afterwards the state reply shows the static mode with byte 8 `0x01`, and bytes 11-13 hold only the last palette colour, so no colour is read back (see doc 08). Only the 197 capture above has been seen on hardware; the five preset payloads and product 134 are from the app.

## Related commands that are not implemented

| Command | Layout | Evidence |
|---|---|---|
| `EC 01` | Static multi-colour, the app's "colourful" tab: `EC 01 00 <arg> + 5 bytes per colour`, same colour unit | **[asm]** `buildP3StaticColorfulCmd` :6. Not implemented: no capture (253 and 514 would be the products to test) |
| `E1 30` | Multi-colour static with white: `E1 30 <preview> <allBrightness> <n> n x 5-byte colour`, n up to 8 | **[asm]** `symphony2.0_E1.dart:1219` |
| `E1 06` / `E1 25` | Music state query, V1 / V2 | **[asm]** `magichome2_send_command/src/mic/builder.dart:6-121` |
| `E1 27` / `E1 28` / `E1 2A` | Music carousel: switch, switch query, brightness and sensitivity | **[asm]** `music/builder.dart:6-227` |
| `E1 09`, `E1 2F`, `E1 2D` | Scene carousel selection and query | **[asm]** |
| `E1 0A` | `E1 0A 01 <icType> <wiringType>`: IC type preview | **[asm]** `symphony_scene/builder.dart:9697` |
| `EF 8B` | Batch of `E1 21` scenes | **[asm]** `create_command_util.dart:10` |
| `E0 30` / `E0 31` / `E0 1E` | Store a per-zone pattern as a custom effect and run it (Ollny multi-frame page, "Finish") | **[capture]** issue #155, not decoded. See doc 19, "Per-zone colours". |

## Open items

- `E1 05` bytes 5, 6 and 24: the app sends per-preset values and a direction of 1-4. No capture shows the app's values.
- `E1 05` goes out with cmdId `0x0A` on every family, which is the app's default for a raw command (**[asm]**, and **[capture]** issue #114 for the segment family's other `E1` writes). The integration's other segment commands use `0x0B`, see [19](19_iotbt_families_and_routing.md). No capture of `E1 05` from a segment device exists.
- `E1 21` byte 3 (brightness) on the E0 01 family needs a test by eye.
- `E1 24` music, the `voiceControlPage` scene list and its two variants need a test on a device (87, 88, 100 or 195 for the list, 253 for the Symphony music modes).
- Which state field `defaultList`'s second argument is (the four scenes added from 2).
- `defaultListII` (40 scenes): names and types are known, payloads were not extracted, and which page shows that list was not traced.
- The scene list `voiceControlSymphonyPage` shows for 253 and 514.
- The app may replace the `E1 21` preset tabs from a remote config (`PresetSceneConfig`, `PresetScene1314Tabs`): keys **[asm]**, effect **[inferred]**.
