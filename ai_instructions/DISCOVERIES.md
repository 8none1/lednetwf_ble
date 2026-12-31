# Discoveries and Corrections Log

This document tracks significant findings and corrections made during the reverse engineering process.

## Documentation Errors Found and Fixed

### A command builder can hold two opcodes, so its first list literal is not the frame

**Date**: 31 December 2026 (branch `docs/colour-calibration-frames`)

While decoding the colour calibration frames I mapped every `build*` function in the Dazzle Bright
decompile by extracting the first list literal of each, read the bytes off as tagged Smis (byte = value
>> 1) and concluded that `buildHEXIcTypeCmd` emits `EF 46`, so doc 19's `E1 0A` citation had to be wrong.
It is not wrong. The method was.

Many builders in `magichome2_send_command` branch on an optional header list passed as the last argument,
and each branch has its own list literal:

- header null or empty: the older `E0` / `E1` frame
- header supplied: an `EF` frame carrying the header between the opcode and the payload

`buildHEXIcTypeCmd` holds both `E1 0A 01 <ic> <wiring>` and `EF 46 <header...> 01 <ic> <wiring>`
(`symphony_scene/builder.dart:9697`). The calibration builders hold `E0 15` / `EF 49` and `E0 13` / `EF 4A`
(`color_calibration/builder.dart:6` and `:676`). Taking the first literal finds only one of the two, and
which one it finds depends on how the compiler laid out the branches.

Two consequences for anyone reading these builders:

- **Read to the end of the function, not to the first literal.** Look for a second `AllocateArray` after a
  `b` past the first `AllocateGrowableArray`, and for the merge point where both branches continue into the
  shared tail (in `buildHEXIcTypeCmd` the shared tail is what appends the wiring byte, so neither branch's
  literal contains it).
- **The `0xEF` family is a second generation, not a replacement.** The same builder emits the old frame or
  the new one for the same user action, so an `EF` opcode found in the asm does not mean the old opcode is
  dead.

The doc was right; it was incomplete. Doc 19 now records the second branch of `buildHEXIcTypeCmd` and the
full calibration layouts.

### The IOTBT IC list is bundled, names only, and `ic_2811FIC` is in no product (PR #217 review)

**Date**: 29 December 2026 (branch `docs/iotbt-ic-type-findings`)

PR #217 proposed a host-side colour order for the segment family, on the premise that the IC type cannot be
written. The command can be written: `protocol_docs/19` has carried `E0 14 <mode> <icType> <points16>
<segments> <wiringType>` and the `E1 0A` preview since PR #208. Three things were wrong or missing in the
documentation, and one claim of the PR's is confirmed.

- **`ic_2811FIC` is declared by no product.** Doc 19 listed 20 products (83, 86, ..., 173-175, ...) as
  having the IC page "**[json]**" on the strength of that function code. The code appears zero times in
  either shipped `ble_devices.json`. The app's `_IC2811FICConfig` generator does look for it, so the code is
  real, but nothing in the shipped data declares it. The list is withdrawn.
- **The IC table is bundled, and it is names only.** `symphonyIC` in
  `packages/zg_app_builtin_assest/assets/js_bundle/60_surplife.js` maps index to chip name: 30 entries in
  Surplife, 37 in Dazzle Bright, agreeing everywhere they overlap except index 22 (`P9865E` against
  `HSRGBWW`). No entry carries a colour order. Some carry `wireType: {name, invalidPid}`, which is the
  channel layout of the `WiringType` enum, not an order.
- **Which indices a device offers is not in the decompile.** `icList` is value 4 of the per-device
  `ZGExpandAttr` enum that `SymphonyControllerConfig.getAttrICList` reads through `getBean()`. The bundle is
  only the name lookup. So whether product 173's app offers an entry that suits a GRB strip can be answered
  from a phone and not from the app's data.
- **Confirmed: neither app reorders channels on the host.** The six order strings exist only in
  `ble_flash_controller_send_page`, a factory flashing page. This is the positive evidence behind the
  sentence PR #208 already put in doc 19, that a light with red and green exchanged has the wrong IC index
  written to it.

A fourth item is now an open question rather than a finding: the integration's LED-count save sends
`E0 14 01 00 <pH> <pL> <seg> 00`, with IC type 0 and wiring type `none` in the fields. Doc 19 records that
the app's LED-count page sends the same, so this matches the app, but whether mode `01` leaves the stored
values alone has not been checked on a device.

### The dimmer brightness field is 0-127 below LED version 4 (issue #214)

**Date**: 26 December 2026 (branch `fix/214-dimmer-brightness-scale`)

The dimmer-only products 23 (`Magnetic_Dim`), 33 (`Bulb_Dim`) and 65 (`Ctrl_Dim`) report their brightness
in the R slot of the 14-byte `81` reply, the `{brightness}` field of their `responseHexDescribes` form
**[json]** (`81{devType}{open}{mode}00{speed}{brightness}000000{ver}0000{cs}`). The integration read it as
0-255 from the day dimmer support landed (`a5e46d1`, February 2026), with no capture behind the reading.

It is not one scale. All three products declare two state protocols **[json]** (`ble_devices.json`
`stateProtocol`): `wifibleBrightness` from version 0 and `wifibleLightStandardV2` from 4, and the brightness
is on a different scale in each.

- **`wifibleBrightness`, below LED version 4: 0-127.** **[capture]** issue #214, a product 0x41 at LED
  version 3. A 30% command came back as `0x26` (38) and a 40% command as `0x33` (51), both the percentage
  times 1.27. Read as 0-255 the slider dropped to half a second after every change.
- **`wifibleLightStandardV2`, LED version 4 and up: the percentage, unchanged.** **[capture]** issue #119,
  the same product at LED version 4. Commands of 77%, 57% and 100% came back as `0x4D`, `0x39` and `0x64`.
  That device answers in an `EA 81` reply, and the advert carries the same percentage at `data[10]`, so a
  14-byte reply from a device on the newer protocol has still never been seen; such a reply keeps the 0-255
  reading.

The 100% echo of `0x64` on version 4 also settles what the value in a `3B 01` brightness command means to
this family: the firmware stores the percentage as sent. That rules out the other reading of issue #214, in
which the older firmware mis-scales our `3B 01` command (which the vendor database offers these products
only from version 8) and the light is really at half power with an honest echo. On that reading the vendor
app could not reach full brightness either, because its legacy `bright_value` form,
`31{value}000003000f` **[json]**, carries a percentage in the same `{value}` placeholder.

**The app does not do this.** `parserWifiBleLightDIMState` **[asm]** (Dazzle Bright
`state_protocol_lib/parser/default_state_prootocol_parser.dart:7548`) computes `min(100, byte6 / 255 * 100)`
with no product or version test: `ldrb w1, [x0, #6]`, `fdiv` by the constant `255.0` at `pp+0x2c28`, `fmul`
by `100.0` at `pp+0x8948`. The byte index is confirmed twice over, because
`convertCompleteWifiBleV1StateData` (`state_protocol_lib/utiles.dart:302`) returns an advert untouched and
otherwise prepends `81 00` to a reply whose own `81 <devType>` has been stripped, so index 6 of what the
parser reads is byte 6 of the frame on the wire. On the broadcast path both the DIM and CCT parsers then
read advert bytes 1 and 10 raw, without the `/255` formula, which is the same percentage the integration
reads at `protocol.py:4149`. So the app shares the split between the two scales and handles only one of
them; a user on the older firmware would see the same halving in the app's own slider.

This is a deliberate deviation from the app, kept because two captures on the same product disagree with it.
The integration keys the scale on the declared state protocol
(`DeviceCapabilities.get_state_protocol`), not on a product and version list.

### The `wiringType` byte is a channel layout, not a colour order (issue #207)

**Date**: 14 December 2026 (branch `docs/207-wiring-type-enum`)

`19_iotbt_families_and_routing.md` said the last byte of the IC-type preview `E1 0A 01 <ic> <wiring>` was
"the wiring type (1/2/3) or a `00`/`02` flag, not settled", and described the matching `E0 14` byte as a
wiring type of "1, or 2 or 3 with the W both toggle". The 1/2/3 reading invited the obvious guess that it was
an RGB/GRB/BRG ordering, in the way the legacy `62` family's `sort` byte is.

It is not. The app's `WiringType` enum **[asm]** (`magichome2_control_page/share.dart:2130`, `WiringTypeExt.value`
at `share.dart:696`, instances at `pp+0x1b5f0` in the Dazzle Bright constant pool) is:

    0 none, 1 rgb, 2 rgbw, 3 rgbwBoth, 4 rgbcw, 5 rgbcwBoth, 6 dimw, 7 dimc, 8 cct

That is how many channels the controller drives, and whether colour and white light together. The IC-type
page's "W both" toggle is what picks 3 over 2 and 5 over 4 (`_onRgbBothChanged`,
`symphony_settings_page/ic_type_page/effect.dart:665`). A plain addressable RGB strip sends 1, which is what
the IOTBT812 `E0 14 00 <1-4> 01 90 00 01` capture shows.

So the segment family really does carry no colour order anywhere. The IC index alone selects it, and that
index comes from a list the app fetches from Zengge's cloud, so the bundle cannot tell us which index means
which order.

Also settled while reading: nothing in either app reorders colour channels on the phone. Every read of the IC
and wiring fields in the whole disassembly sits inside the IC-type page, and `E1 03` carries the hue raw.
Our `E1 03` for a solid colour is byte-identical to the app's (`buildHEXMultiCmd`,
`magichome2_send_command/src/symphony_scene/builder.dart:4169`, twin `buildColorfulHEXCommand` at
`symphony2.0_E1.dart:918`), so a light whose red and green are exchanged has the wrong IC index written to
it, and the app would show the same swap. Issue #207 is a garland doing exactly that.

### Animated EC 13 effects fill every zone too (issue #191)

**Date**: 12 December 2026 (branch `fix/191-animation-zone-fill`)

4.0.0-beta8 made the **static** zone path fill the controller's reported point count, and left the seven
animations sending the raw palette. The app makes no such distinction. The chain, re-read in the asm:

1. The app has exactly **one** `EC 13` builder, `buildSmearBgDataHEXCommand`
   (`magichome2_send_command/src/voice_control/builder.dart:1069`, libapp 0x3a8aa20). It takes the effect as an
   argument, so the fixed effect (0x1A) and the seven animations (0x13-0x19) are the same code path. The other
   smear builder in that file, `buildSmearDataHEXV2Command` at :789 (libapp 0x3a8a6e8), writes `E1 23` and is
   the paint command, not a second `EC 13`.
2. That builder writes `len(colorList)` into the entry-count byte (libapp 0x3a8ae3c) and uses the same
   `get:length` selector as the loop bound (0x3a8aef4), so it walks the whole list.
3. The list comes from `_generateList`
   (`voice_control_ii_smear_biz_component/page/edit_smear_page/effect.dart:3631`, libapp 0x2f79d2c), whose
   signature is `(repeat, colors, total)`. The loop bound is `total` (0x2f79d98) and entry `i` is
   `src[(i % (len * repeat)) // repeat]`, so at the page's default repeat of 1 the palette tiles across the
   whole length. It cannot return a short list, and it truncates a palette longer than `total`.
4. The animated path calls it: `_onSetPresetEffect` at libapp 0x2f792b4.
5. `total` is the controller's own point count. Hardware confirms this better than the asm does: the issue #191
   reporter's two strings report 50 and 25, and the app's capture sent 50 entries to the one that reports 50.

Also settled while reading: the 8 zero bytes between the effect byte and the speed byte are the app's
**background colour** (`mergeHS` of a `SymphonySmearColorTypeMixWithModel`, 2 bytes, then its three level
fields, then 3 reserved). The app allocates an all-zero model when none is set, so the integration's 8 zeros
are the app's default, not a gap.

The 5 December command audit missed all of this because it compared builder to builder. The entry count is
decided by the caller, not the builder, which is also why the audit sized these frames at "134-232 bytes": it
was measuring the integration's frames, not the app's. A 50-entry frame is 364 bytes.

Fix: `protocol.fill_zone_colours(colors, zones)` holds the `_generateList` rule in one place, and
`device.set_zones` applies it before the static/animated branch.

### EC 13 fills the reported LED count, not 16 (issue #191)

**Date**: 12 December 2026 (branch `fix/e0-smear-point-count`)

`build_iotbt_e0_smear_command` said "the app always sends 16 entries (unused zones all zero)". Wrong, and the
cause of issue #191. The app builds its colour list with exactly `pointCount` entries, the palette repeated
across all of them (`_generateList`, `voice_control_ii_smear_biz_component/page/edit_smear_page/effect.dart:3631`,
libapp 0x2f79d2c), and writes `len(list)` into the entry-count byte (`buildSmearBgDataHEXCommand`,
`magichome2_send_command/src/voice_control/builder.dart:1069`, the store at libapp 0x3a8aea8). There is no clamp
and no pad in either builder.

`pointCount` is the device's own: `parseWifiBleV2CarrierWaveSymphonyFrameSupportStatePointCount` (libapp
0x248ae00) reads it big-endian from EA 81 bytes 25-26, which `parse_iotbt_e0_tail` already parses into
`_led_count`. The 16 in the Ollny capture was that IOTBT226's LED count, not a constant. Neither 197 nor 134
carries any LED, segment or point count in the vendor database, so the state reply is the only source.

The symptom follows: a 50-LED string sent 16 entries keeps whatever the other 34 LEDs were showing, which is
why even an all-black pattern left bulbs lit white **[device]**.

Two things fall out of the entry count being the LED count:

- `IOTBT_E0_SMEAR_MAX_ZONES` was 30, the most that fits one write. The format's own limit is 255, the entry
  count being one byte.
- A 50-entry frame is 14 + 350 = 364 bytes, which no v0 packet can carry, and `wrap_command` would write its
  length byte as `365 & 0xFF` = 109. `set_zones` now goes through `_send_command_segmented`, which is the
  app's `createGattSendPackages` (`zg_ble_protocol/src/transport_protocol.dart:6`, libapp 0x2472b80) and is
  byte for byte `wrap_command` for a frame that fits one write.

**Not changed: write-with-response.** The reporter also saw the iOS app asking for acknowledgements.
`buildBleCommand` is the only `BleCommand` allocation in the binary and hard-codes `waitGattResponse = false`
(libapp 0x250fb64), which `HBConnectionImpl.java:207-212` turns into `WRITE_TYPE_NO_RESPONSE`. An iOS BLE
plugin choosing a write request on its own is the likelier reading. `_send_command_segmented` already takes
`with_response`, so it stays a one-line A/B if the entry count turns out not to be the whole story.
### Ceiling lamp byte 8: the ring's mode, and why a scene hides its brightness (issue #184)

**Date**: 12 December 2026 (branch `fix/ceiling-lamp-scene-brightness`)

The owner's beta7 report **[device]**: with both halves lit and a scene running on the ring, a brightness-only
`turn_on` changed the lamp but left Home Assistant's `brightness` attribute at 3. A scene writes nothing of its
own into the colour fields, so bytes 11-13 all read `00` while one runs, and the "ring value 0, panel lit" rule
handed the entity the panel's brightness (`15 = 0x01`, 1%, so 3 of 255) instead of the brightness the scene was
running at.

Byte 8 tells the two cases apart. `C_state_parsing.md:76` has it as `modeValue` in the shared V2 prefix, which
every V2 parser stores raw without decoding, so the app says nothing about its values. The log does **[device]**:

| byte 8 | after |
|---|---|
| `0x61` | `3B A1`, a static colour on the ring |
| `0x71` | `E1 01`, a scene on the ring |

It survives the panel's own commands untouched: `3B B1` and `E0 1A` never change it, which is what makes it the
ring's mode rather than the lamp's. Twenty-odd frames in the log, no counterexample, one lamp.

So the integration now skips the frame's brightness whenever the ring is lit and byte 8 says `0x71`, and keeps
whatever the effect command carried. Everything else is unchanged, the transitional frame after a `3B B1`
included: that one reads `0x61`, so the panel's brightness still wins there.

The same report explains the one-off where a brightness-only call switched the ring off. `light.py` resends the
running effect for a brightness change, but only when it knows one; straight after a reconnect it does not, and
the next branch down resends the colour temperature, which is a `3B B1` and turns the ring off. The frame carries
no scene index (byte 8 is `0x71` for every scene), so nothing in it can name the effect.

### Ceiling lamp state frame: both halves, colour and colour temperature (issue #184)

**Date**: 11 December 2026 (branch `feat/ceiling-lamp-state-readback`)

A log from the owner's two lamps on 4.0.0-beta6 **[device]** settles the `wifibleSymphonyCeilingLamp` frame, which no
parser read. The frames are JSON-wrapped (`{"code":0,"payload":"EA81..."}`), 23 bytes of payload:

| byte | meaning |
|---|---|
| 6 | power, `0x23` on / `0x24` off |
| 10 | colour type: `0x0F` centre panel, `0xF0` ring, `0x5A` both |
| 11-12 | the ring's packed hue + saturation, `(hue << 7) | sat`, as the `3B A1` command |
| 13 | the ring's colour value 0-100, held while the ring is off |
| 14 | the centre panel's colour temperature 0-100, as the `3B B1` command |
| 15 | the centre panel's brightness 0-100 |
| 16 | channel bits: bit 0 centre panel, bit 1 ring; `0x00` when the lamp is off |

Byte 16 is what `C_state_parsing.md:110` records, and the log confirms it: `E0 1A 00 02 23 23` gives `16 = 0x03`
and `E0 1A 00 02 24 23` gives `0x02` **[device]**. That also confirms the whole `E0 1A` decode, the main /
secondary order included. Byte 10 tracks the same thing and is the only one of the two that still says anything
while the lamp is off, where byte 16 is `0x00`.

Two things came out of reading it. The channel bits now drive `main_light_on` and `secondary_light_on` on the
entity. And a brightness-only `turn_on` right after connecting was dropped with "no colour, colour temperature or
effect to apply it to", because nothing had ever set a colour: the lamp was off, so the first frame carries
`16 = 0x00`, and byte 10 plus bytes 14-15 are what give the entity a colour temperature to scale.

Colour mode: HA has one, the lamp has two halves. The ring wins while it is lit, except when its value is 0 and the
panel is lit too, which is the transitional frame the lamp sends right after a `3B B1`: without that exception the
UI jumped off the colour temperature the user had just picked.

### Ceiling lamp two-channel power: E0 1A (issue #184)

**Date**: 11 December 2026 (branch `feat/ceiling-lamp-channel-power`)

The product 61 ceiling lamp has two halves with their own power bits, which `C_state_parsing.md:110` already records
for `wifibleSymphonyCeilingLamp`: byte 16, bit 0 main, bit 1 secondary. The command that drives them is
`createCeilingLampPowerCommand`, `app_common_command_lib/power/builder.dart:6` **[asm]**:

```
E0 1A <isPreview 00> 02 <main> <secondary>
```

The builder writes a six-element list: constants 448/2 = `0xE0` and 52/2 = `0x1A` at 0 and 1, a bool at 2, the
constant 4/2 = `0x02` at 3, and its two int arguments at 4 and 5. The call site
(`magichome2_control_page/src/common/build_hex_command.dart:19036-19055`) derives each int from the scene's
`CeilingSceneType`: for the channel that type names, `csetm` / `and ~1` / `add #0x48` / `asr 1` on a bool yields 35 or
36, which is the usual `0x23` on / `0x24` off pair; the other channel gets 0, meaning leave it alone **[asm]**.

Offered as the `lednetwf_ble.set_channel_power` action, not as the lamp's ordinary power. `3B 23` / `3B 24` is
confirmed working on the owner's lamps **[device]** and nothing is gained by replacing a command known to work with
one decoded from asm alone. Not confirmed on hardware.

Not addressed: the two power bits are not read back. The integration has no parser for
`wifibleSymphonyCeilingLamp`, so the light entity still reflects the lamp as a whole, and turning one half off while
the other stays on leaves the entity on.

### Product 61 ceiling lamp: segment E1 01 scenes, not the 0x38 fallback (issue #184)

**Date**: 11 December 2026 (branch `feat/product-61-ceiling-lamp-segment-effects`)

Product 61 (`0x3D`, Briturn ceiling lamp, BLE names `IOTWF3C4` / `IOTWF4CE`, BLE v7, LED v1, firmware 23) was absent
from `PRODUCT_CAPABILITIES`, so it took the unknown-product fallback: `EffectType.SYMPHONY` with neither
`has_ic_config` nor `has_bg_color`, whose last branch is `build_effect_command_0x38`. Power, RGB and colour
temperature worked, because those take the shared `3B` path, and only effects did nothing **[device]** (issue #184).

The database row for 61 is categoryCode `hc3`, protocol `symphonyE1`, state protocol `wifibleSymphonyCeilingLamp`
(the only product using it), with `custom_data_hc3`, `static_colorful_hc3`, `music_data_hc3` and `smear_hc3`: the same
function set as 57, 69 and 186. The Dazzle Bright app routes 61 to `ceilingLampHomePage`
(`A_products_routing.md:66`), and that page's scenes component calls `createSymphonyCustomCommandCommand`, whose asm
opens `E1 01 <isPreview> ...` (`app_common_command_lib/symphony_custom/builder.dart:6`, constants 450/2 = `0xE1` then
`0x01`) with no `EF 40` channel prefix **[asm]**. That is the wire format of the IOTBT segment family, so the existing
`IOTBT_SEGMENT_EFFECT_SCENES` table drives the lamp unchanged.

Only `effect_type` is set, to `EffectType.IOTBT_SEGMENT`. The lamp is not an IOTBT device: the 0x5A00 families force
product `0x00` and reach segment commands through `is_iotbt_segment`, which also moves colour to `E1 03` and would
lose the lamp's white centre panel. Typing the effects alone leaves colour on `3B A1`, colour temperature on `3B B1`
and power on `3B 23`, all confirmed working on hardware.

Not addressed: scene read-back. `parse_iotbt_segment_state2` is called only when `is_iotbt_segment`, so a scene
started on the lamp is not reflected in Home Assistant. The preset list is also the strip list rather than the lamp's
own `default_list.dart`, so some scenes will look odd on a ring. The app's own two-channel power command for this page
is `createCeilingLampPowerCommand`, `E0 1A <on> 02 <main> <secondary>` **[asm]**, unused here because `3B 23` works.

### E0 01 family: point count and fixture shape in the state frame (issue #126)

**Date**: 10 December 2026 (branch `feat/e0-point-count`)

`C_state_parsing.md:188` listed bytes 19-22 (fixture shape bitmask) and 25-26 (point count) of the
`wifibleCarrierWaveSymphony` tail as unverified for want of a full `EA 81` reply from a product 197. A debug log from
issue #126 supplies one **[device]**: `EA 81 00 00 C5 08 23 25 14 32 00 18 01 64 00 00 00 00 19 00 00 00 01 3B 01 00 19`,
shape mask 1 (`1 << 0`, light strip) and 25 points, on a 25-bulb Christmas string. `protocol.parse_iotbt_e0_tail` now
reads both and the point count fills the LED count, which was empty on these lights. The shape mask is logged only.

Also from that log: these lights do notify on an IR remote change, every few seconds, always with mode `0x25` (scene)
and the animation engine in byte 8. The scene itself is not recoverable, and the vendor app does not try: its parser
stores `mode` and `modeValue` raw and no page reads either byte (`C_state_parsing.md:188`). Colour and brightness are
not in a scene frame at all, so a colour set from the remote cannot be read back. Power off produced no notification
and the user's adverts carried identity only, so nothing tells HA the string went off.

Known deviation, deliberate: the app applies colour from a state frame only when byte 10 is `0xF0` or `0x5A`, and that
byte is `0x00` on this family, so following the app would mean never reading colour back. The integration applies it
on the mode and fx bytes instead, confirmed working on product 197 by a user **[device]** (issue #126).

### Curtain-light state read-back (issue #181)

**Date**: 10 December 2026 (branch `feat/curtain-state-readback`)

Product 172 (`0xAC`, 20x20 IOTBT curtain, BLE v7, LED v3, firmware 19) advertises its mode, running effect and
speed, and the integration read only the power byte, so an effect started from the vendor app or a remote never
reached Home Assistant **[device]** (issue #181). The curtain family's mode byte was already documented from a
product 194 capture (doc 19): `0x66` plain colour, `0x67` effect running, `0x69` music, with the `E0 02` effect id
in byte 8 and the speed in byte 9. `protocol.parse_iotbt_curtain_state2` now reads those and the device applies the
effect name and speed. The colour and brightness bytes are zero on this product whatever colour it shows, so no
colour is read **[device]**. The reply to our own command is dropped for 2 s, as on the E0 01 family, because
whether this family replies with pre-command state has not been captured.

Routing: flags2 is `0x02` on this curtain, so the segment bit is clear and the device was already in the right
family. The earlier worry that the segment parser's paint mode (`0x66`) would claim these frames does not apply:
that parser only runs for segment devices. An explicit curtain product set is still worth having one day, because
the app's curtain launcher lists both 172 (curtain) and 173 (segment on hardware), so that list cannot route on its
own (`A_products_routing.md:467, 779`).

Advert delivery on this device: manufacturer data arrives only through an active-scanning ESPHome proxy, never from
a local BlueZ adapter, so the state is in the scan response. Adverts follow the real state by 20 to 60 s **[device]**.

### Segment paint: `E1 0D`

**Date**: 8 December 2026 (branch `feat/segment-paint`)

The paint page of Magic Home Pro 1.6.5 sends `E1 0D 00 01 50 64 00 <hs_hi> <hs_lo> <V> 64 <mask>` on an IOTBTB6D
lamp (product 170, 200 LEDs): one colour per frame, one mask bit per LED (LED 1 = MSB of the first byte),
transport `0x0A` **[capture]**. `V = 0` turns the masked LEDs off **[device]**. The state frame then reads mode `66`.
The integration adds `lednetwf_ble.paint_leds` and a dashboard card, and keeps the picture in Home Assistant
storage. Hue packing for odd hues and low saturation is **[inferred]** from `E1 03`. Doc 19, doc 08.

Header bytes 2-5 are the app's motion settings for the whole picture **[capture]**, from three HCI logs taken while
the app's "Efekt dynamiczny" sheet was changed: byte 2 motion (`00` still, `01` flowing water, `03`-`05` twinkling
stars flicker/breathe/strobe, `06`/`07` blinking stars, `08` accumulation), byte 3 direction (`02` reverses flowing
water and accumulation **[device]**), byte 4 density, byte 5 speed. Added as `lednetwf_ble.set_paint_motion` and
the card's Motion controls.

### Firmware number from manufacturer data, and the v6 high bits

**Date**: 7 December 2026 (PR #170)

Lights that send no service data (0x1D, 0xA3) carry identity in the 27-byte manufacturer data only. The integration
read byte 10 into a debug string but never set the firmware number, so the device page showed `1D.0000.05,V2`.
Surplife `ZGHBDevice.setDeviceInfo` reads the firmware as byte 10, plus `(byte 12 >> 2) << 8` from BLE v6, and the
feature flags as byte 13 & 0x1F (offsets +2 there for the company ID). The integration now does the same, and adds
the v6 high bits to the 14-byte service data form too, where it read the low byte only. Display only: routing uses
the LED version. Checked on a live 0x1D (firmware 15) and 0xA3 (firmware 45). Doc 02.
### Advert state: freshness rules and the V2 decode (issue #166)

**Date**: 6 December 2026 (branch `feat/166-advert-state`)

- Company IDs: both apps' native scanner accepts manufacturer data with a high byte of `0x5A`, `0x5B` or `0x5C`
  (`ZGHBDevice.java:380-385`). The integration accepted `0x5Axx` only; it now takes `0x5A00`-`0x5CFF` everywhere the
  range is tested (`protocol.is_zengge_company_id`). Service data UUIDs stay at `0x5A`-`0x5E`.
- v7 state-only manufacturer data: the app copies 25 bytes from Bleak `data[1]` and needs 26 bytes or more; the 27th
  is the icon flag. The integration needed exactly 27. Format B still needs exactly 27.
- V2 advert state: on BLE v6+ the app prepends `EA 81 00 <pid> <ledVer>` and runs the notification parser
  (`business.dart:8539, 8757-8840`). The integration now does the same through `_parse_device_state2_response`, so the
  E0 01 family reads colour, mode, scene and speed from adverts with the music guard, and the segment family reads its
  LED configuration and scene speed. "IOTBT adverts carry power only" was a choice, not a limit.
- Freshness: the apps ignore adverts while connected and skip an advert equal to the last state pushed (last value
  only). The integration adds a 60 s window after a disconnect and 5 s after a command (maintainer choice), and
  writes one `Advert via ... -> <decision>` debug line per advert.
- Sound Reactive from a Format B advert is applied on mic products only (audit `music-07`).
- Firmware flag: Dart reads `fwTag = svc[12] & 0x1F` (the same byte as the check key and firmware high bits). Java's
  service-data branch stores raw byte 13 unmasked as `firmwareFlag` and its manufacturer-only branch byte 13 & 0x1F;
  the integration follows Dart. Cosmetic.
- Still **[inferred]**: whether advert state is live or one command behind. Issue #166 asks for a log. Doc 02, doc 08.

### RGBCW bulb white read-back (issue #106)

**Date**: 6 December 2026 (branch `fix/106-rgbcw-white-decode`)

A Bulb_RGBCW_R120 (product 0x35, LED version 9) in white reports `81 35 23 61 17 01 00 00 00 FF 09 00 0F 69`.
Byte 4 (`17`) is not a colour-mode flag, so the integration read the frame as black at brightness 0 and the
brightness slider re-sent black. ZENGGE `RGBCWBulbDeviceInfo` decides white from WW (byte 9) and CW (byte 11) in
modes 61/62/63/A1/A2; Dazzle reads the same bytes. Products 0x35, 0x0E, 0x1E, 0x29 and 0x3B now decode that way in
the `81` reply and the advert. The slider then sends legacy `31 00 00 00 WW CW 0F 0F`. Byte 12 is not used. Doc 08.

### E0 01 read-back and EC 07 multi-colour presets (issue #126)

**Date**: 6 December 2026 (branch `feat/126-e0-readback-multicolour`)

- `EA 81` on the E0 01 family: byte 7 mode, 8 fx, 9 speed, 11-12 packed hue/sat, 13 V (both apps). Mode values are
  per product: 197 and 253 `0x24`/`0x25`, 100 `0xA3`/`0x71`, 134 `0x66` after zones. Byte 8 `0x14` solid, `0x01`
  after `EC 07` (bytes 11-13 then hold only the last palette colour). Read back on 197, 253 and 100 only.
- Stale replies: the frame straight after a colour command carries the previous colour (issue #114, segment).
  Both apps query only on connect and never after commands. The integration is optimistic: a frame within 2 s of its
  own command is dropped whole; frames with no recent command (IR remote, app) apply. No query after commands. Doc 08.
- `EC 07` presets: ZENGGE sends them on [134, 197] only; Dazzle's database adds 203, 231, 232, 2456 (not offered).
  The five presets are `getDefaultMultiColorList`. Hardware-confirmed only by the #126 orange/purple write. Doc 20.

### Command audit against Dazzle Bright and ZENGGE (docs only)

**Date**: 5 December 2026 (branch `docs/command-audit-2026-12`)

Every command builder and parser of the integration (3.0.0 + #161) was compared with two apps: Dazzle Bright and
ZENGGE (`com.zengge.blev2`, the app that pairs `LEDnetWF`-named devices), with a verification pass per cluster.
Report: `/home/will/source/jadx/projects/lednetwf/analysis/COMMAND_AUDIT.md` (section 3 confirmed mistakes,
section 4 refuted claims, section 7 doc corrections). Nothing was sent to hardware. This entry covers the doc fixes;
the code fixes are separate.

Headline corrections to the protocol docs:
- **cmdId rules differ between the apps.** Dazzle: template opcode, default `0x0A`. ZENGGE: `0x0B` no reply,
  `0x0A` reply, `0x0A` forced for `81..` (`FlutterBleControl.java:200-245`). Device pushes use cmdId `0x0C` (JSON)
  and `0x16` (binary). Doc 04, doc 19.
- **MTU**: requested in `onServicesDiscovered` (186, or 512 at BLE version 8+), CCCD written in `onMtuChanged`.
  255/512 are packet-size caps. Doc 04.
- **`63` reply on 0xA2-0xA9** is `[0] status/RGBW flag, [1] 63, [2..3] points BE, [4..5] segments BE, [6] IC,
  [7] order, [8] music points, [9] music segments, [10] cks` (ZENGGE `SymphonySettingForA3.java:126-140`). Docs 16
  and 17 had little-endian counts and a "direction" byte 0. The doc 17 "ring" capture was a Symphony reply. 0xA1
  has its own 12-byte reply and 13-byte write with IC timing (`b.java:158-171`, `:430-447`).
- **IC tables are per product** (ZENGGE `ue/i.java:162-225`: A1 `k()`, A2 `l()`, A3+ `m()`, A3 RGBW
  `m(true)`). The old "confirmed" 0-11 table in doc 17 matched none of them. Doc 17 now carries the tables.
- **SIMPLE `81` byte 4 is colour order (high nibble) plus wiring (low nibble)**, not a power echo
  (`Ctrl_Mini_RGBCW_0x07.java:269-272`). White read-back rules per family (SIMPLE WW/CW, CCT-only bytes 6/7, 9/28
  bytes 9/11) added to doc 08. On 0xA1-0xA9, `81` bytes 11-12 are the LED count; 0xA1 bytes 3-4 are a 16-bit mode.
- **`EA 81` SymphonyDeviceInfo tail** (16 IC, 17-18 count, 19-22 bitmask, 23 segments, 26 wiring) carried into
  doc 08 from the #160 fix.
- **`EC 13`**: byte 2 = preview | isRandomCode << 1, bytes 4-8 background, byte 9 page flag. Both apps send `EC 13`
  only at device-state version 6+, else the committed `E1 23`. Doc 19 table repaired.
- **`E1 03`**: byte 3 is a constant `0x14`, the count is byte 6 (max 20). `E1 0A 01 ic wiring` and `E0 14` mode
  `00` documented; `E0 0E 01` is sent by Dazzle's points page and only by ZENGGE's calibration page.
- **ZENGGE routes 170/173/584 to its Symphony (E1/E0) page and 172 to its curtain page with no name test**
  (`control_router.dart:469-531`). INDEX item 10. Product 0x3C opens `rgbControllerPage` in both apps (INDEX item 21,
  unverified).
- **Neither app routes on service-data byte 0 (chip ID) or byte 13 (`flags2`, ZENGGE `firmwareFlag`)**; both are
  OTA inputs only (`FlutterOTAPlugin.java:212`). Docs 02 and 19.
- **Product 0x54's candle and `38` flags came from the misnamed 0x08** (#24, see the v1 "models" entry). The
  database disagrees with our `41` / `42` use on 0xA1, 0x56 and 0xAA-0xAD (`classic_effects-09`): 0xA1 has no
  `symp_fixed_data`, and 86/170/171 are `symphonyE1`, 172/173 `curtainLightE2`. Of those IDs only 86, 170, 171 and 173
  are in `IOTBT_SEGMENT_PRODUCT_IDS`.

Line fixes in this file: the ring `62` source note (ZENGGE FillLight builders), the v3 envelope (the 14-byte
`buildNewColorHEXCommand` form, not `switch_led_v3`), the `0x31` disagreement list, the issue #99 byte 4 rows, and a
"superseded" marker on the October 2026 "delay in ms" entry.

Refuted by the audit, do not re-raise: `3B` bytes 7-9 are not milliseconds (the 10 ms entry stands); the 16-colour
`static` limit matches the app; the warm_value comment is fair (Dazzle has a generic template engine).

### Segment count is `EA 81` byte 23, not byte 16 (byte 16 is the IC type)

**Date**: 5 December 2026 (branch `fix/iotbt-segment-count-byte23`, issue #160)

Source: Dazzle Bright `SymphonyDeviceInfo.formData` (`magichome2_control_page/src/bean/symphony_device_info.dart:1673-1924`),
the parser behind the app's "Number of lights setting" page, which re-queries `EA 81` each time it opens.

- Layout [asm]: 16 `icType`, 17-18 `icNumber` (LEDs per segment, BE), 19-22 u32 bitmask, 23 `steps` (segment count,
  default 1 when the frame is 23 bytes or shorter), 24 order/flash version, 25 connect option, 26 `wiringType`.
- HA read byte 16 as the segment count from the #83 capture (product 173), where the IC id happened to be 1. Product 170
  reports 5 (#114, shown in HA as `segments: 5` and not questioned) and 52 (#160). Byte 23 is 1 in all three captures.
- `C_state_parsing.md` 3.2 looked at a different parser (home_data_provide) that discards byte 16; it did flag HA's
  reading as resting on one capture.
- Side effect before the fix: changing only the LED count in HA committed `E0 14` with the bad segment value.

### `static` zones and white on 134 move to `EC 13` fixed; Spectrum hidden on 134; turn-on race

**Date**: 3 December 2026 (branch `feat/beta38-ec13-fixed`, for 2.0.1-beta38)

Source: issue #155 tests on product 134 (Ollny IOTBT226) of beta37 and of hand-written `EC 13` packets.

- **`EC 13` with fixed `0x1A` is the app's hold-still command [capture, device].** The Ollny smudge page has an
  eighth button off the right-hand edge of the row; it sent `EC 13 01 1A ... 4B 10`. Direct writes held still,
  survived power off/on and gave pure warm white from `cctV`. `set_zones` `static` and white on 134 now send it;
  `E1 23` was the multi-frame editor's preview. The packets the integration builds are byte-identical to the
  reporter's tested packets A and B (tests pin them).
- **Not a decompile error.** The app was right; the 2 December decode read `voice_control_ii/builder.dart` for
  `EC 03` only and the first captures showed only `E1 23`.
- **Spectrum (EC 03 mode 9) lights nothing on 134 [device]**, so it is hidden there. Modes 7 and 8 work although
  the Ollny app offers only 1-6. micOpen `01` (device microphone) confirmed.
- **Turn-on race (integration bug).** The UI sent `white` then `brightness` back to back; the second ran while
  the first was still connecting, before white mode was recorded, and was dropped. `device.command_lock` now
  serialises turn_on, turn_off and set_zones.
- **Controller behaviour, not changed:** every zone update flickers (either command), brightness on a running
  scene restarts the scene (`E1 21` resent, app the same), power-on flashes cold white (app the same).

### Product 134 confirmed on E0 01; per-zone colours (`E1 23`, `EC 13`); a decode gap

**Date**: 2 December 2026 (branch `feat/issue-155-zones`, for 2.0.1-beta37)

Source: issue #155, two Ollny app (`com.solunix.lite`, a Magic Hue white label) HCI captures
and direct nRF Connect writes on an IOTBT226 (product 134, fw 0x31, 16 zones), checked
against the Dazzle Bright decompile.

- **Product 134 is E0 01 [capture].** Power `E0 01 00 23/24`, colour `E0 01 00 C1`, scenes
  `E1 21`. Writes are accepted only after an MTU exchange (the app asks for 517). 50 of the
  app's 59 scenes are byte-identical to `IOTBT_E0_SCENES`, so 43-60 move from "app data" to
  "captured".
- **White on 134 departs from the app on device evidence.** The Ollny app's warm white is
  exactly `build_iotbt_e0_white_command`, and on this string it mixes in blue (in the app too).
  The integration now whites 134 with `E1 23` and every zone on `cctV`, which the tester saw as
  pure warm white. 88 keeps the app's command.
- **`EC 13` effect bytes are the app's `CmdSmearSingleEffectType`.** The reporter named them
  from the icons ("lightning", "star"); the enum says blink `0x18`, breath `0x19`, and has an
  eighth value, fixed `0x1A`, which is byte 3 of the `E1 23` header too.
  Trace (2 Dec 2026): the single-frame smear page offers all eight and sends them through
  `sendSmearSingleFrameCommand` → `buildSmearSingleFrameBgHexCommand` (`EC 13`), so `EC 13`
  `0x1A` is the app's "hold still" path and `E1 23` is most likely the multi-frame editor's
  live preview. The integration still sends `E1 23` for `static`; fixed `0x1A` packets are
  with the #155 reporter, and a pass moves `static` and 134 white to `EC 13` `0x1A`.
- **Why the decode missed `EC 13`.** The builder lives in
  `app_common_command_lib/voice_control_ii/builder.dart`, which was read for `EC 03` only. The
  2 December audit compared commands the integration sends against the app; it did not list
  app builders the integration lacks. `E1 23` was found (`B_commands.md` item 7) and parked as
  niche because its header names were lost.
- **Not a decode issue: first setup of an IOTBT light.** The light entity fixes its colour
  modes and effect support when created, and the advert callback had not run yet, so a
  re-added 134 came up with on/off and brightness only. `__init__.py` now applies HA's last
  stored advert (service data only, identity not state) before the platforms.
- **`EC 03` micOpen.** The capture's `00` came from the app's own audio source; the
  integration's `01` (device microphone) is still untested.

### E0 01 string lights: what the vendor pages send (music, scene lists, white)

**Date**: 2 December 2026 (branch `feat/e0-christmas`, for the release after 2.0.1-beta35)

Source: the Dazzle Bright decompile. Each item was re-read in the asm before the code was
changed. Handler mixins that blutter did not dump were disassembled from `libapp.so` with
`tools/mixin_dis.py`. Nothing here has been captured or tested on a device.

- **The family has three vendor pages and each has its own music command and list.**
  `voiceControlIIPage` sends `EC 03` (9 modes). `voiceControlPage` (87, 88, 100, 195) sends
  `E1 24` with the 8 entries of `SymphonyControl.musicDefaultList`. `voiceControlSymphonyPage`
  (253, 514) sends `E1 24` too, with a different list: the 10 entries of `_defaultWireLightList`,
  whose performMode is a `MusicType` value (5-14, the `E1 05` strip numbering), not a
  `SymphonyControlType`. Two earlier statements were wrong: that `EC 03` belongs to the
  Symphony page (it never sends `EC 03`), and that the Symphony page uses the 8
  `musicDefaultList` modes (`musicDefaultList` has one caller, the `voiceControlPage` music
  component).
- **`E1 24` byte roles are read, not inferred.** `createSymphonyMusicModeV2Command`
  (`app_common_command_lib/voice_control/builder.dart:841`) puts isOpen, allBrightness,
  performMode, otherMode, direction, sensitivity in bytes 2-7, 16 zero bytes, pointMode in
  byte 24, then the background colour, the count and the colours. The names come from the
  argument map the two callers log (libapp `0x358f2b0`, `0x2e65510`).
- **`voiceControlPage` has its own scene list.** `SymphonyControl.defaultList(productId, n)`:
  36 scenes at speed 80 for products in `_noSupport` (100, 195), 39 at speed 60 (some at other
  speeds) for 87 and 88, plus four more (Streamer, Shine, Flow, Spark) when `n` is 2 or more.
  `n` comes from the device state and defaults to 1; it is taken to be the LED version, which
  is not proven. The app asks for a user-edited list and a remote `PresetSceneConfig` list
  first, so what a real phone shows may differ from the built-in list.
- **Pitfall: the built-in list reuses names.** Its "Halloween 2" and "Halloween 3" are not the
  Aurelux scenes 5 and 6, its "Weird" is byte-identical to scene 5 ("Halloween 2"), and it has
  "Warmth" twice. Seven scenes that are byte-identical to existing templates keep the old ID
  and name; the rest are IDs 83-118.
- **Product 195 loses 18 engines** (`p3_no_order`, `removeTypeList`): fx 11-16, 23-26, 28-31,
  33, 35-37.
- **Scenes were always started at speed 50.** `set_effect()` filled in the slider value when no
  speed was given, so byte 8 of the template was overwritten on every scene. A selected scene
  now goes out at its preset's own speed.
- **White on this family is part of the `C1` colour command**, not a command of its own:
  byte 7 is `cct`, byte 8 is `cctV` (named arguments of `buildStaticHEXCommon`, reached from the
  pages' `onSendMixColorCommand`). Products with `temp_warm` (88, 134, 2456) are the app's
  "RGBW" mix type. White alone is V = 0 with the level in `cctV`. The `cct` value for a
  one-channel white was not traced; 0 is sent.
- **`E0 01 00 23/24` power is what the pages send.** `sendPowerCommand` calls
  `buildStaticHEXCommon` with preview false. The `E0 01 01 ...` form is the scene module's
  builder. The same holds for `C1`: the builder with preview `01` and fade `02`
  (`voice_control/builder.dart:1862`) is not the one the colour pages call.
- **`buildStaticHEXCommon` units**: gradient is the duration in 10 ms units, delay in seconds.

### Final audit after beta35: two beta35 changes reverted, `E2 0B` packing, stale adverts

**Date**: 2 December 2026 (branch `fix/final-audit`)

**Rule added to the one below.** When the app's executed Dart builder and a JSON template
disagree, the executed builder wins. A template only goes out when the named function is
published (timers, scenes); the control pages build their commands in code.

**beta35 changes that were wrong and are reverted**

- **CCT lamps 9 and 28 are back on `3B B1`.** beta35 sent their `temp_value_v2` template,
  `35 B1 <cct> <bright> 00 00 00 01`. The CCT pages (`device_cct`, `device_cct_lamp`) send white
  through `_sendOldCCT` -> `_onSendCCTCommand` -> `buildCCTHEXCommand` with no product or
  version test, no Dart builder emits opcode `35`, and `temp_value_v2` is read only by the
  timer, device-test and SIG-mesh music code.
- **Product 0x5B (91) is a SIMPLE strip again.** beta35 typed it as a Symphony controller from
  its database row. The row's functions are `custom_data_hc3` (`E1 01`),
  `static_colorful_hc3` (`E1 03`) and `set_wiring_v2` (`E0 14`), so `42` / `41` / `62` / `63`
  were not the app's commands either. No launcher matches product 91 and it has no panel, so
  the app's page cannot be read. With no capture, the bytes every release up to beta34 sent
  were restored (the candle command keeps the captured `39 D1` form).
- **Power is `3B` until an LED version has been seen.** beta35 fell back to the BLE version, or
  to 0, and so sent `71` to products whose `switch_led_v2` starts above 0. Products with no
  `switch_led_v2` at any version still get `71`.

**New findings**

- **`E2 0B` is one packed word**: `(H7 << 9) | (S4 << 5) | V5`, hue 0-360 to 0-120, saturation
  0-100 to 0-15, value 0-100 to 0-31, linear, truncated (`buildHEXColorFulSingleColorCmd`,
  `curtain_light/builder.dart:6952-7210`). The old `<hue 1-240> <E0 | level>` reading only
  worked for fully saturated colours: `E0` is the low three saturation bits. Every `E2 0B` in
  `pcap/surplife.pcapng` decodes cleanly (`51 ff`, `a1 ff`, `01 e0..ff`).
- **How to tell `toInt()` from `round()` in blutter output.** A `num` method on a value of
  unknown class is a dispatch-table call (`GDT[cid_x0 + -0x1000]`). Dispatch rows are packed,
  so the same offset is a different method on other classes, but on `num` receivers it can be
  matched against open-source code in the same binary: `PixelUint8.setRgba` in the `image`
  package calls `r.toInt()` four times through the same offset.
- **A service-data-only advert packet re-applied the stored manufacturer data.** BLE v7
  identity (18 bytes with flags: 21) and state (29 to 31 bytes) cannot share a 31-byte packet.
  The stored service data is still passed with a state packet, because the parser needs it to
  pick the v7 state layout.
- **`81` byte 1 is only 8 bits of the product ID.** Eight launcher-listed 16-bit IDs have a low
  byte that is a listed 8-bit product: 595 / 83, 598 / 86, 616 / 104, 617 / 105, 619 / 107
  (segment) and 599 / 87, 600 / 88, 612 / 100 (E0 01).
- **`E0 01 00 23/24` power on the E0 01 family is what the app's pages send**
  (`buildStaticHEXCommon` with preview false, libapp `0x2eb7228` and `0x30bd1c4`). The `C1`
  colour builder is `buildStaticColorHEXCommon` (`voice_control/builder.dart:1862`):
  `E0 01 01 C1 ... 00 00 02 00 00`. The integration keeps byte 2 = `00` and byte 11 = `14`
  from the issue #126 capture.

**Bundled `ble_devices.json` against the Dazzle Bright database (v43)**, supported products
only. The database holds a function code and a minimum version, nothing else, so a function
was added only where another bundled row already defines it.

- 163 (0xA3): `switch_led_v2`, `colour_data_v2`, `bright_value_v2` from 0 (was 1);
  `function_setting` from 9 (was 0); added `switch_led_v3`, `colour_data_v3`,
  `state_upload_v2`, `timer_data`, `timer_data_v2`, `get_timer_list_v2`, `wake_up`,
  `wake_up_inquire`, `fall_asleep`, `fall_asleep_inquire`, `countdown`, `music_data_hc3`,
  `custom_data_hc3`, `linkage_hc3`, `static_colorful_hc3`, `smear_hc3`, `set_wiring_preview`
  (0) and `multiple_screen_data` (2). The one byte change: an 0xA3 at LED version 0 gets `3B`
  power.
- 83 (0x53) and 170 (0xAA): `smear_hc3_v2` from 3 (was 6); added `game`.
- 86 (0x56): added `horizontal_screen_mode`. 98 (0x62): added `set_wiring_preview` and
  `set_wiring_v2` from 4.
- In the database, with no definition to copy, not added: `short_time_list`,
  `symphony_scene_hc3`, `ic_2811FIC`, `ic_ASLI4040`, `ic_RGBW_TM1814`, `light_up_music_pop`,
  `symphony_music_mode_v2`, `symphony_scene_alexa`, `symphony_scene_custom_music`,
  `external_flash`, `low_optimize`, `dazhong_game`, `switch_energize`.
- Products 91 and 147 are in the database and have no bundled row. A row for 91 would change
  its commands (see above), so none was added.

**Left as they are**

- **Symphony effect speed read-back: settled and fixed (2 Dec 2026).** On 0xA3, `42 05 32 4E`,
  `42 05 5A 4E` and `42 05 0A 4E` drew `81 A3 23 25 05 <32|5A|0A> 4E ...`: byte 5 echoes the
  0-100 speed as sent, and byte 6 the brightness. The old "1-31 times 3" decode showed 90 as
  96 and 10 as 6. The 0x42 products now read byte 5 as 0-100; 0xA1 (`61` effects) keeps the
  old decode until a reply is captured.
- **Ring / FillLight form defaults.** The options form cannot tell untouched defaults from
  wanted defaults, and writing on the first save would bring back the pre-beta33 bug. The
  workaround (change a value, save, change it back, save) is pinned by a test.

### The app audit fixes: what changed, what was kept, and why

**Date**: 2 December 2026 (branch `fix/app-disagreements`, for 2.0.1-beta35)

**Rule used.** The decompiled vendor app is the reference: a device has to accept what its own
app sends. The code was changed to the app's form, and to the app's own choice of form per
product and version, unless a capture or a user report confirms what the integration already
sent on a firmware for which the app's form has not been seen on the wire. The protocol documents
now describe the app's protocol; the list of remaining differences is in
`protocol_docs/INDEX.md` ("Where the code and the app disagree").

**Findings that were new**

- **`deviceMinVer` is compared with the LED version.** Read from the asm, no longer inferred:
  `ble_bind_help.dart` stores `BleSearchDevice.ledVersion` (field 0x33) as the bound device's
  `version`, and the `removeWhere` closure in `getDps` (`home/devices/business.dart`) drops each
  `DataPoint` whose `deviceMinVer` is above `DeviceRespBean.version()`. `device_version` now
  returns the LED version (service data byte 11, identity manufacturer data byte 11, `81` reply
  byte 10, `EA 81` reply byte 5) and the BLE version only until one is seen. The issue #99
  device (product 0x08, BLE 5, LED version 3) gets the same commands as before.
- **The v1 "models" were not product IDs.** v1 chose `model_0x53.py`, `model_0x54.py`,
  `model_0x56.py`, `model_0x5b.py` by manufacturer data byte 0 (`fw_major = manu_data[0]`), which
  is the low byte of the manufacturer code. Proof: v1's "0x55" lamp is product 0x27 (issue #75),
  and v1's "0x54" strip in issue #24 answers `81 08 ...` with `lver 62_0008_25_05`, so it is
  product 0x08. `PRODUCT_CAPABILITIES` entries 84 (0x54) and 91 (0x5B), and
  `INVERTED_SPEED_PRODUCT_IDS` 0x54 / 0x55 / 0x62 / 0x5B, were copied from those models as if
  the numbers were product IDs. Consequence: the candle, `38` and inverted-speed behaviour
  credited to "0x54 / 0x5B" is product 0x08 behaviour. Product 91 was re-typed from the app
  database. Product 84 still carries the copied flags (no capture; listed in INDEX).
- **The issue #24 capture is of the app driving a product 0x08 at LED version 5**: `3B 23/24`
  power with fade `00 00 32`, `31 R G B 00 00 0F cks` colour (8 bytes), `38` effects, and
  `39 D1 R G B <speed> <bright> <01 low / 02 medium / 03 high>` candle. It is the capture behind
  the candle fix and the 8-byte colour form.
- **The cmdId byte changed between app versions.** The issue #114 capture (product 170,
  Surplife 1.6.4, November 2026) has `0x0A` on every write, `E1 01` and `E1 03` included, which
  is what the asm says the current app does. The #83 and #97 captures have `0x0B`. The
  integration keeps `0x0B` for the segment scene and colour commands because IOTBT4B0 (#97)
  ignored `E1 01` with `0x0A`, and `E1 05` stays on `0x0A`.
- **The app's device page sends a bare `71 23` / `71 24`** (two bytes, no `0F`, no checksum) as
  raw `control_data` (`_onSendPowerCommand`, and the #114 capture). The template form
  `71 23/24 0F cks` (`switch_led`) is what the integration sends.
- **`buildColorHEXCommand` and the JSON disagree on two products.** The asm hard-codes 9 bytes
  for 0x35, 0x07, 0x1E, 0x0E, 0x25, `31 R G B 00 00 0F` for 0x33, 0x08, 0x04, 0xA1 and
  `31 R G B 00 F0 0F` for everything else; the JSON gives 0x29 the 9-byte form and 0x3C the
  RGB-only form. The integration takes the product's JSON template. (5 December 2026: the
  disagreement also covers 0x3E, 0x4D, 0x4F and 0x55, whose templates are 9-byte. ZENGGE
  `v.java:24-49` sides with the JSON on 0x29 and with the asm on 0x3C.)

**Changed to the app's form**: segment colour packing; candle bytes; `deviceMinVer` against the
LED version; `71` power where the product has no `switch_led_v2` at its version; 8-byte `31`
colour for 0x08, 0x3C (RGB) and 0x06, 0x44, 0x48, 0x54 (RGBW); 8-byte `31` white for those RGBW
products; `35 B1` for CCT lamps 9 and 28 (reverted, see the entry above); 0xA1 (`71`, `31`, `61 <hi> <lo> <speed> 0F`,
`63 12 23 36`); 0xA2 (`71`, `46`); product 0x5B typed as Symphony (reverted, see the entry
above); advert sensitivity read raw;
27-byte service data parsed.

**Kept, with the evidence**: `3B` power on 0x33 (#86), 0x35 (#71), 0x41 (#119); 9-byte colour on
0x33 (#86); cmdId `0x0B` on segment scene and colour commands (#83, #97, #114); `31` colour on
SIMPLE products that have `colour_data_v2` (#99, #24, #106).

**Plain code bugs**: the shadowed `build_effect_command_0x38`; the unused `async_step_options`
and its strings (unreachable since `dd790b8`, December 2025); the advert branch that read a
SIMPLE effect's speed from byte 16 and brightness from byte 17 when the caller did not pass
`simple_effects` (issue #99 layout); two docstrings.

**Bytes now sent to products with no capture of that product**: 0xA1, 0xA2, 9, 28, 0x44, 0x54,
0x3C, 0x06, 0x48, 0x5B, and `71` power on any database product below its `switch_led_v2`
version. All are from the product's own JSON template or function list.

### Symphony `3B A1` colour no longer carries RGB in bytes 7-9

**Date**: 2 December 2026

**Products**: everything sent `build_color_command_0x3B`: Symphony 0xA2-0xAD, 0x53, 0x1D, 0x56, 0x80, 0xD1.

**Wrong**: the builder put a copy of R, G, B in bytes 7-9. The app has no such form: those bytes are
the 24-bit fade time in 10 ms units (`buildColorV2HEXCommand`, blutter asm), as already found on
product 0x27.

**Fix** (branch `fix/3b-colour-fade-bytes`): the builder sends
`3B A1 <hs_hi> <hs_lo> <V> 00 00 00 00 00 00 00 <cks>`, the app's command with no fade. Checked on a
product 0xA3: red, green, blue and orange each reached the light within 200-300 ms per the light's
own `0x81` replies, the same as before. Native fades for Symphony products are not exposed yet
(`supports_transition` is still true only for `uses_color_v2` products).

### "IOTBT = 0x80" and "IOTBT is Telink mesh" removed from the docs

**Date**: 2 December 2026

Older docs called the family "IOTBT (0x80)" and described the protocol as Telink BLE mesh. `0x80` was
the first byte of two devices' service data, which is the low byte of the manufacturer code. Product
`0x80` (128) is an unrelated strip controller. The commands are ordinary Zengge commands. The protocol
docs were rewritten around the four command families (`protocol_docs/19_iotbt_families_and_routing.md`).
The state query checksum was also wrong in several docs (`81 8A 8B 40`; the right bytes are
`81 8A 8B 96`, which is what the code has always sent).

### BLE v7 manufacturer data is state only: power is the first state byte

**Date**: 10 November 2026 (issue #119)

**Device**: IOTWF1BB (product 0x41, Ctrl_Dim), BLE v7, fw 224. Capture and
byte breakdown from the issue reporter, who read the app source.

**Wrong**: `02_manufacturer_data.md` said v7 power is `state_data[11]`
(`mfr_data[14]`). On this capture `mfr_data[14]` is 0 and power is the first
state byte (`data[1]`, `0x24`). `protocol.parse_v7_with_service_data` was
written to the same wrong layout; nothing called it, so it was removed.

**Right**: with service data present on a v7 device, manufacturer data has no
MAC or product_id and holds the 25-byte state array (`ZGHBDevice.java`:
`bArr7[3:28]`, which is `data[1:26]` after Bleak strips the company ID). The
product ID comes from service data. Read as Format B, a dimmer at 100% gave
product ID 100 and the light got on/off only.

**Fix**: `parse_manufacturer_data(..., has_service_data=True)` returns
`format: "v7_state"`; `config_flow` reads the product ID from service data.

**Still unverified**: whether dimmer brightness is `data[9]` or `data[10]`, and
the RGB and effect state layouts.

### Unified 0x3B bytes 7-9 are a fade time in 10 ms units, not a delay in ms

**Date**: 30 October 2026

**Device**: product 0x27 (Ctrl_Mini_RGBW "sunset lamp"), BLE v5, fw 14.01.

**Findings** (standalone bleak client, polling `0x81` every ~0.3 s):

- `3b a1 78 64 64 00 00 00 01 2c 00 00` (blue, bytes 7-9 = 300) from red:
  the reported output stepped linearly `CC0032`, `B4004A`, ... `0400FA`,
  `0000FF` and finished ~3.1 s after the write. It is a **fade**, not a
  wait-then-jump, and the unit is **10 ms** (300 -> 3 s; 2000 gave ~20 s).
  The earlier "delay in ms" reading below came from RGB landing in this field.
- The same holds for `0x3B 0x01` brightness and `0x3B 0x23/0x24` power (the
  default `00 00 32` is the app's 0.5 s soft on/off).
- A non-zero `{gradient}` in bytes 10-11 of `0xA1` (`... 00 00 00 01 2c`)
  made the device ignore the command entirely. Keep bytes 10-11 zero.

**Fix**: `transition_to_v2_delay()` and a `delay` argument on the unified
builders; the light entity advertises `LightEntityFeature.TRANSITION` on
`uses_color_v2` devices and maps `transition` (or the new
`default_transition` option) onto it.

### 0x3B colour: bytes 7-9 are a delay, and BLE v5 Ctrl_Mini_RGBW ignores 0x31

**Date**: 1 October 2026

**Device**: product 0x27 (Ctrl_Mini_RGBW, sold as a "sunset lamp"), BLE v5,
firmware 14.01, advertising `LEDnetWF02002728xxxx`.

**Findings** (standalone bleak client, integration disabled, every change
confirmed by eye and by the 0x81 state notifications):

- `0x31` colour and white commands are delivered (write-with-response is
  confirmed) but do nothing. `0x3B 0x23/0x24` power works, so the device is on
  the unified ("common 2.0") command set, matching the app's switch for the
  sibling product 6 at newer firmware.
- (Superseded: bytes 7-9 are a fade in 10 ms units, see the 30 October 2026 entry above.)
  In `0x3B 0xA1`, bytes 7-9 are a **24-bit big-endian delay in ms**, the same
  layout as `bright_value_v2`, not redundant RGB. With RGB there:
  `00 00 FF` (blue) applied after 255 ms, `00 FF 00` (green) crept in over about
  65 s, and any colour with red (`FF xx xx`) waited hours, which looked
  like "ignored". With zeros every colour lands within ~0.3 s.
- The brightness byte (0-100) is honoured. The device stores the colour
  pre-scaled: (255,43,0) at 30% reports (77,13,0).
- `0x3B 0xB1` with 0% temperature lights the single white channel (a cool
  white LED on this lamp).
- State layout: byte 4 of the 0x81 response (byte 16 of the advertisement) is
  `0x16` and byte 5 is a constant `0x0F`. The mode flag is byte 12 (byte 24):
  `0xF0` = RGB, `0x0F` = white, white level in byte 9 (byte 21). A transitional
  `0x5A` appears while it fades between modes.
- Effects: `0x61` is ignored; `0x38` (effect id, speed, brightness) runs them. Effect 37 reports `mode_type = 0x25` with the RGB fading.
- The transport sequence byte matters: a repeated sequence number can be
  dropped, so build captures with fresh sequence numbers.

**Fix**: `build_color_command_v2` (zero delay and gradient), a `uses_color_v2`
capability (product 39, BLE v5+), white via `0x3B 0xB1`, and parsing of the
unified flag byte.

### Effect ID 37 collides with the 0x25 "effect mode" marker

**Date**: 1 August 2026 (issue #99)

**Problem**: SIMPLE devices report the running effect ID directly in the
mode_type byte (37-56). The first effect in the list is ID 37, which is 0x25,
the same value Symphony/Addressable devices use as the "effect mode" marker
with the real ID in sub_mode.

Both parsers assumed the Symphony meaning unconditionally:

- `parse_state_response()` set `is_effect_mode = mode_type == 0x25` and then
  took the effect ID from sub_mode. Effect 37 decoded as "effect id = whatever
  is in sub_mode", and effects 38-56 were not recognised as effect mode at all.
- `parse_manufacturer_data()` had an `elif mode_type == 0x25` branch that
  shadowed the correct `elif 37 <= mode_type <= 56` branch below it, then
  applied a +20 offset guess to sub_mode.

Observed effect: a device running effect 37 was reported as effect 55 with the
speed read out of an RGB byte.

**Fix**: both parsers now take a `simple_effects` flag from the caller and
check the 37-56 range first for those devices.

---

### Never pair 0x3B brightness with a colour command (write-without-response)

**Date**: 2 August 2026 (issue #99)

Commands are sent write-without-response (`_send_command` defaults to
`with_response=False`), so two writes issued back to back land about 1ms
apart. If a `0x3B 0x01` brightness command follows a `0x31` colour command
that closely, the device has not yet committed the colour, and `0x3B`
rescales the colour it *still holds* - cancelling the change.

Observed on a green light asked repeatedly for pure blue: the blue channel
crept 0 -> 16 -> 28 over three attempts and never arrived, because each `0x31`
only had ~1ms to act before the `0x3B` reasserted green.

`bright_value_v2` itself is fine and does exactly what it says. Verified in
the same log: 1% on a green light gives `(0,3,0)`, 100% restores `(0,255,0)`.

**Rules:**

- Brightness-only change: use `0x3B 0x01`. One command, no colour re-send, and
  it does not re-trigger a running effect.
- Colour change: put the brightness in the scaled RGB of the `0x31` and send
  nothing else. The device stores the scaled RGB anyway, which is why
  deriving brightness back out of the reported RGB via HSV is correct.

---

### SIMPLE state layout confirmed by capture (product 0x08)

**Date**: 2 August 2026 (issue #99)

An nRF Connect capture of the 0x81 notifications, cross-checked against the
commands the integration sent, pins the layout down. Every checksum verified.

Effect running (`mode_type` = effect ID, 37-56):

| Byte | Meaning |
|------|---------|
| 3 | Effect ID (37-56). NOT a 0x25 mode marker |
| 4 | Colour order (high nibble) and wiring (low nibble); `23` here. Read as a power echo until the 5 December 2026 audit |
| 5 | **Effect speed, inverted 1-31** |
| 6-8 | The colour the effect is showing *right now*, changes constantly |

Solid colour:

| Byte | Meaning |
|------|---------|
| 3 | 0x61 |
| 4 | Colour order and wiring (see above), NOT a colour-mode marker and not a power echo |
| 5 | Effect speed, retained from the last effect |
| 6-8 | The solid RGB colour |

**Evidence for byte 5 being the speed.** The outbound command is
`38{model}{speed}{bright}`, so a pair only tells us anything when speed and
bright differ:

| Sent | speed | bright | Response `value1` | Discriminates? |
|------|-------|--------|-------------------|----------------|
| `38 25 10 1E` | 16 | 30 | 16 | Yes - matches speed |
| `38 25 01 01` | 1 | 1 | 1 | No - both fields are 1 |
| `38 25 1F 01` | 31 | 1 | 31 | Yes - matches speed |

Two discriminating observations, and they are complementary: the speed is the
larger of the two fields in one and the smaller in the other, so the match is
not an artefact of always picking the bigger byte.

The advertisement byte is separately confirmed, and this is the one that was
corrupting the brightness. At a point where the device's brightness was 100
(set via `3b 01 ... 64`) and its speed was 31 (set via `38 25 1F 01`), advert
byte 17 read 31. Directly discriminating, not just positional alignment.

**Brightness is confirmed absent from the effect-mode state.** A later
controlled test settled this: with an effect running and everything else left
alone, brightness was changed to 15%, and the advertisement state block was
byte-for-byte identical before and after.

```
before 15%   23 38 23 10 FF 00 00 00 03 00 F0
after  15%   23 38 23 10 FF 00 00 00 03 00 F0   <- identical
later        23 38 23 10 FF 00 FF 00 03 00 F0   <- only the live RGB moved
```

Consequence: **brightness changed by any other controller (IR remote, the
app) cannot be detected while an effect is running.** The device does not
report it. This is a protocol limitation, not something to fix.

Note also that the RGB reported in effect mode is the effect's nominal colour
at full intensity, NOT scaled by brightness - the (255,0,0) above was
captured while the light was at 15%. This is the opposite of solid-colour
mode, where the reported RGB *is* brightness-scaled. Never derive brightness
from the RGB in effect mode.

**Brightness is not reported at all while an effect is running.** The old docs
claimed byte 6 was the brightness in effect mode, which is wrong for this
family - byte 6 is the red channel of the live effect colour.

The advertisement state block mirrors this from byte 14 onwards, so advert
byte 17 is the speed, not the brightness as previously assumed:

```
advert[14] = power     <-> response[2]
advert[15] = mode_type <-> response[3]
advert[16] = sub_mode  <-> response[4]
advert[17] = speed     <-> response[5]
advert[18:21] = rgb    <-> response[6:9]
```

---

### Speed encode/decode were not inverses (drift on every round-trip)

**Date**: 1 August 2026 (issue #99)

**Problem**: two independent bugs made the effect speed drift every time state
was read back and reused by the next effect command:

1. Products 0x08 and 0x3C send effects with the inverted 1-31 speed encoding
   (`scene_data_v2` declares speed min=1 max=31) but were missing from
   `INVERTED_SPEED_PRODUCT_IDS`, so the reported value was read as a 0-100
   percentage.
2. The encoder `1 + int(30 * (1.0 - pct / 100))` truncates the wrong way for
   some values because of float representation. At 80%, `30 * 0.19999999999999996`
   is 5.999... which truncates to 5 instead of 6, so it disagreed with the
   decoder even once the scale was right.

**Fix**: added `convert_speed_to_inverted_31()` using integer arithmetic, used
by every inverted-speed encoder, and rewrote the decoder to be its exact
inverse. `decode(encode(pct))` is now a fixed point for all values 1-100.

---

### Product 0x3C (60) was missing from PRODUCT_CAPABILITIES

**Date**: 1 August 2026 (issue #99)

**Problem**: 0x3C is the same Ctrl_Mini_RGB_Mic as 0x08 (identical function
list in `ble_devices.json`) but had no entry, so it fell through to the
unknown-product fallback which assumes `EffectType.SYMPHONY` - an entirely
different command family.

---

### Product 0x08 (8) - Ctrl_Mini_RGB_Mic

**Date**: 7 December 2025

**Error**: Documentation listed 0x08 as "RGBSymphony" type using Symphony commands.

**Reality**:
- Uses `rgb_mini_mic` protocol
- Uses standard 0x31 colour command: `31{r}{g}{b}00000f`
- State response uses `wifibleLightStandardV1` (mode byte 0x61)
- IS NOT a Symphony device

**Files fixed**:
- `protocol_docs/03_device_identification.md`
- `protocol_docs/18_sound_reactive_music_mode.md`

---

### Product 0xA1 (161) - Symphony WITHOUT Mic

**Date**: 7 December 2025

**Error**: Assumed all Symphony devices have built-in microphone.

**Reality**:
- 0xA1 uses older `symphony_wifi` protocol
- Has NO mic functions in app database (empty `mic_funcs=[]`)
- Is the ONLY Symphony device without mic support

**Files fixed**:
- `protocol_docs/03_device_identification.md`
- `protocol_docs/18_sound_reactive_music_mode.md`

---

### Product 0xA4 (164) - HAS Mic (was listed as no mic)

**Date**: 7 December 2025

**Error**: Documentation listed 0xA4 as using `MusicModeFragmentWithoutMic`.

**Reality**:
- App database shows 0xA4 HAS `symp_get_mic_info` and `symp_mic_info` functions
- Should be grouped with mic-enabled Symphony devices

**Files fixed**:
- `protocol_docs/18_sound_reactive_music_mode.md`

---

### Symphony New Devices Use 0x46 Command (not 0x31)

**Date**: 7 December 2025

**Discovery**: New Symphony devices (0xA2-0xAD) use different colour command.

**Details**:
- Old Symphony (0xA1): Uses `31{r}{g}{b}00000f`
- New Symphony (0xA2+): Uses `46{r}{g}{b}0000`

**Files updated**:
- `protocol_docs/03_device_identification.md` - Added Colour Cmd column

---

### Effect Brightness is Firmware AND Product Dependent

**Date**: 7 December 2025

**Discovery**: SIMPLE effects (IDs 37-56) have different command formats. The minimum firmware version for brightness support varies by product.

**Command Formats**:

| Command | Format | Brightness |
|---------|--------|------------|
| `scene_data` (0x61) | `61 {model} {speed} {persist} [chk]` | **NO** |
| `scene_data_v2` (0x38) | `38 {model} {speed} {bright} [chk]` | **YES** (1-100) |
| `scene_data_v3` (0xE0 02) | `e0 02 {preview} {model} {speed} {bright}` | **YES** (0-100) |

**Products with EARLY 0x38 support (minVer 0-2)**:

- 0x08, 0x3C (Ctrl_Mini_RGB_Mic): minVer=1
- 0x06, 0x07, 0x48: minVer=2
- 0x10, 0x1A: minVer=0

**Products with LATER 0x38 support (minVer 8-9)**:

- 0x33, 0x35, 0x55, etc.: minVer=8-9

**Products with ONLY legacy (no brightness)**:

- 0x44 (Bulb_RGBW), 0x54 (Downlight_RGBW)

**Additional notes**:

- `bright_value_v2` (0x3B command) provides standalone brightness control
- Speed encoding changed from INVERTED (1-31) in v0-10 to DIRECT (0-100) in v11+
- Source: `wifi_dp_cmd.json`, `ble_devices.json`

**Files updated**:

- `protocol_docs/BRIGHTNESS_SPEED_VALUE_RANGES.md`

**Implications**:

- Integration should check BOTH product ID and firmware version
- Product 0x08 supports brightness from firmware v1+
- Must use different command builders based on product AND firmware

---

## Database Verification Process

When verifying product information, use this process:

```python
import json

# Load BLE device database
with open('/home/will/source/jadx/projects/surplife/assets/flutter_assets/packages/magichome2_home_data_provide/assets/ble_devices.json') as f:
    ble_data = json.load(f)

# Load UI panel config
with open('/home/will/source/jadx/projects/surplife/assets/flutter_assets/packages/magichome2_home_data_provide/assets/wifi_device_panel.json') as f:
    panel_data = json.load(f)

# Find device by product ID
for device in ble_data:
    if device.get('productId') == TARGET_ID:
        # Check protocols
        protocols = [p['name'] for p in device.get('protocols', [])]

        # Check command format
        hex_forms = device.get('hexCmdForms', {})
        colour_cmd = hex_forms.get('colour_data', {}).get('cmdForm', 'N/A')

        # Check for mic functions
        funcs = [f['code'] for f in device.get('functions', [])]
        mic_funcs = [f for f in funcs if 'mic' in f.lower()]

        print(f"Protocols: {protocols}")
        print(f"Colour cmd: {colour_cmd}")
        print(f"Mic functions: {mic_funcs}")
```

---

### IOTBT Segment Commands - Wrong Transport cmd_family (0x0A vs 0x0B)

**Date**: 18 July 2026

**Error**: `build_iotbt_segment_effect_command` (0xE1 0x01) and
`build_iotbt_segment_color_command` (0xE1 0x03) wrapped their payloads with
`cmd_family=0x0A` ("expects response"). The 0x0A was carried over from earlier
IOTBT builders, not taken from a capture.

**Reality**: In both app captures (issue #83 IOTBT6BA, issue #97 IOTBT4B0) the
app sends ALL state-changing commands with cmd_family **0x0B** (power 0x3B,
time sync 0x10, effects 0xE1 0x01) and reserves **0x0A for queries** (the
0xEA 0x81 state read). Tolerance of the wrong family byte varies by firmware
and opcode: the IOTBT6BA (#83) accepted 0x0A for both colour AND effects
(confirmed working), while the IOTBT4B0 (#97) accepted 0x0A for colour but
ignored 0x0A effects entirely. The issue #97 capture confirmed our 0xE1 0x01
payloads were already byte-identical to the app's (scenes 2-10 verified); the
family byte was the only difference on the wire. Switching to 0x0B is safe for
devices that worked on 0x0A, because 0x0B is what the official app sends to
these exact devices (proven by both captures).

**Rule of thumb**: when adding a command builder, take the cmd_family byte
from the capture too, not just the payload. 0x0A = query, 0x0B = command.

**Amendment, 31 August 2026**: that rule holds for the *segment* family, but is
not universal. The IOTBT812 (Telink family) capture shows the app using `0x0A`
for all 125 writes, including `E0 02` effect selects and `E2 0B` colour. So the
family byte is itself family-dependent: take it from a capture of the device in
front of you, and do not "correct" a Telink-family builder to `0x0B` on the
strength of the segment captures alone.

**Files fixed**:
- `custom_components/lednetwf_ble/protocol.py` (both segment builders now 0x0B)

---

### 0xE0 and 0xEA are ZengGe commands, not Telink opcodes

**Date**: 31 August 2026 (PR #101)

**Error**: `protocol_docs/17_device_configuration.md` listed our IOTBT effect
command (`0xE0 0x02`) and state query (`0xEA 0x81`) directly under a "Telink BLE
Mesh Opcode Reference" taken from `com/telink/bluetooth/light/Opcode.java`,
where `0xE0` is "set device address" and `0xEA` is "user all". That framing made
these look like mesh opcodes that only Telink-family hardware would understand.

**Reality**: both are ordinary ZengGe app commands, present verbatim in
`assets/flutter_assets/packages/magichome2_home_data_provide/assets/wifi_dp_cmd.json`:

| Our builder | App template | Template form |
|-------------|--------------|---------------|
| `build_iotbt_effect_command` (`E0 02 00 <id> <speed> <bright>`) | `scene_data_v3` | `e002{preview}{model}{speed}{bright}` |
| `build_iotbt_state_query` (`EA 81 8A 8B`) | `state_upload_v2` | `ea818a8b` |

The `0x00` we send as a constant third byte in the effect command is the
template's `{preview}` flag, not part of the effect payload.

`0xE0` is a general "v3 command wrapper" in the app: `E0 <sub> <preview>`
followed by the v2 payload, with the checksum dropped (`needChecksum: false` on
every `e0` template). `switch_led_v3` = `e001{preview}` + the entire
`switch_led_v2` form proves the pattern.

**Why it matters**: it explains why the `0xE0 0x02` effect command works on
devices that share no other command family, and it means an `0xE0` prefix in a
capture tells you nothing about whether the device is Telink. Only `0xE2`
(colour) and `0x71` (power) in our IOTBT builders are genuinely Telink.

**Files fixed**:
- `protocol_docs/17_device_configuration.md` (new "0xE0 v3 Command Wrapper"
  section, caution added to the Telink opcode table)

---

### `led_version` in the 14-byte IOTBT service data is really the firmware version

**Date**: 31 August 2026

**Error**: `parse_service_data`'s 14-byte branch names byte 10 `led_version` and byte 11
`mode`. Months of IOTBT variant investigation then tried to use `led_version` to tell the
Telink and segment command families apart, and kept finding it unstable.

**Reality**: byte 10 is a firmware version. The IOTBT812 was captured before and after a
real firmware update and byte 10 went `0x0E` -> `0x1D`, i.e. 14 -> 29. That is what a
firmware version byte does; an LED *hardware* version would not move. This one relabelling
explains the whole "the discriminator keeps shifting" saga.

The 14-byte format is the standard 16-byte ZengGe service data with the 2-byte manufacturer
prefix omitted, which realigns every field by -2 and makes bytes 8-9 (currently
`mesh_address`) the **product ID**. Confirmed the same day: PR #101's reporter supplied both
their service data and their `0xEA 0x81` state frame, the same value `0x003E` (62) appears in
both in fields we call "mesh address", and product 62 in `ble_devices.json` declares exactly
the capabilities the device demonstrably has (`colour_data_v3`, `state_upload_v2`,
`temp_value_v2`, protocol `common2_0`). The device speaks the v3 command family *because of
its product ID*. Full evidence: `ai_instructions/iotbt_variant_findings.md`.

The same mislabelling is in the `0xEA 0x81` (DeviceState2) response table in
`protocol_docs/17_device_configuration.md`, which calls bytes 3-4 the mesh address.

**Why it matters**: we force `product_id = 0x00` for these devices in two independent places
(`parse_service_data` hardcodes it, and `parse_manufacturer_data` forces it for any
"IOTBT"-prefixed name at protocol.py:1869 via an early return that also discards ble_version
and all state). If the real product ID is sitting in bytes 8-9, we are discarding it and then
guessing the command family from a heuristic on a mislabelled neighbouring byte. Resolve this
before adding more detection heuristics.

**Partly fixed** in PR #103 (2.0.1-beta14): the fields are now parsed and named correctly,
the product ID is logged, and it drives v3 command-family detection in place of the `flags2`
heuristic. What is deliberately NOT done is using it for capability lookup, because that would
re-resolve capabilities and the command family for every IOTBT device at once - product 173
would become `Symphony_Curtain` and lose the segment command set that IOTBT6BA needs and
currently works on. Remaining work: add product 62 to `PRODUCT_CAPABILITIES` (it declares
`temp_value_v2` and its model name ends in RGBWW, but forced to `product_id = 0x00` it has no
colour temperature support at all), and decide on a fallback for product IDs in neither
database, such as IOTBT812's 194.

---

### `hue // 2` and the packed hue+sat high byte are the same byte

**Date**: 31 August 2026 (PR #101)

**The trap**: our standard `0x3B` colour command packs hue and saturation as
`(hue << 7) | sat` across two bytes. Because `sat` only goes up to 100, it can
never carry into the high byte, so:

```
byte_hi == hue // 2                             for any sat <= 100
byte_lo == sat + (128 if hue is odd else 0)
```

A capture of fully saturated colours is therefore **indistinguishable** from
"hue in half-degree units, followed by a saturation byte". Red, yellow and blue
all give identical bytes under both readings (`00 64`, `1e 64`, `78 64`). The two
only diverge on odd hues, and then only by a half-degree of hue.

**How it bit us**: PR #101 captured a working colour command on a
`product_id=0x00` device and documented it as a new "hue = degrees / 2"
encoding. It is actually the existing packed hue+sat encoding, wrapped in the
`0xE0 0x01` v3 wrapper. The proposed patch worked, but under a description that
would have sent the next person looking for a protocol that does not exist.

**The same misreading is in our segment code.** The `IOTBT_SEGMENT_EFFECT_SCENES`
palette entries in `protocol.py` are documented as
"`b2`/`b3` carry saturation/value plus an anchor flag in the high bit". There is
no anchor flag: `b1`/`b2` are the packed hue+sat pair and `b3` is brightness, so
each palette entry is `A1 <hs_hi> <hs_lo> <bright>`, byte-for-byte the same
four bytes as the `0x3B` colour command's mode + hue/sat + brightness.

Checked against all 166 palette entries from the issue #83 capture:

- Under the packed reading, every entry gives a valid hue (0-340) and
  saturation (0-100). Zero exceptions.
- 76 of the 166 have `b2 > 100`, which is impossible if `b2` were a plain
  saturation byte. Those are exactly the odd-hue entries, where the low byte
  carries `sat + 128`.
- Spot checks decode to obviously-intended colours: `0x96 0x64` = hue 300
  (magenta), `0x00 0x00` = white, `0x63 0xAC` = hue 199 at 44% saturation in
  the "Iceland Blue" scene.

`build_iotbt_segment_color_command` computes `hue_180 = int(h / 2)` and a
separate `sat` byte, which happens to produce the correct packed bytes for even
hues and is a half-degree out on odd ones. Fixed on 2 December 2026: the builder
calls `pack_hue_saturation`. The issue #114 capture has the app sending
`a1 4b e4 64` (hue 151, saturation 100) and `a1 28 d5 64` (hue 81, saturation 85).

**Rule**: when decoding a colour command from a capture, test a **desaturated**
colour on an **odd** hue before writing down the encoding. Saturated primaries
cannot distinguish these two formats.

---

## Products Not in Current Database

These product IDs appear in documentation but NOT in the current app database:

| Product ID | Notes |
|------------|-------|
| 0x04 (4) | Ctrl_RGBW_UFO - may be legacy |
| 0x1D (29) | FillLight - "stub" device, probe dynamically |
| 0x25 (37) | Ctrl_RGBCW_Both - may be legacy |
| 0x3B (59) | Bulb_RGBCW - may be legacy |
| 0xA7 (167) | Symphony_new - may be legacy |
| 0xA9 (169) | Symphony_new - may be legacy |
| 0x27 (39) | Ctrl_Mini_RGBW, sold as a "sunset lamp" (issue #75, PR #104). On BLE v5 firmware 0x31 is ignored and the device uses the unified 0x3B command set; see the 0x3B entry at the top of this file |
| 0x20 (32), 0x26 (38) | Ctrl_Mini_RGBW siblings present in `PRODUCT_CAPABILITIES` only. Probably need the same treatment as 0x27 on newer firmware, unverified |

These are marked with (†) in the documentation.

---

## Mic Detection Method

**Key Finding**: The app uses database lookups, NOT dynamic detection.

The app determines mic support by:
1. Looking up `productId` in device database
2. Checking for `musicMic` in `tab_ui` config
3. Checking for `symp_mic_info` or `get_mic_info` in `functions`

There is NO "query device for mic capability" command.

**Implications for integration**:
- Hardcoding mic capability per product ID is the correct approach
- This matches what the official app does

---

## IOTBT notes

`IOTBT` devices are not one protocol and are not Telink mesh. See
`protocol_docs/19_iotbt_families_and_routing.md`.

- Capabilities resolve as product `0x00`. The advertised product ID picks the command family.
- Some older devices advertise under Telink's company ID `0x1102`, with state at a different
  offset (`protocol_docs/02_manufacturer_data.md`). The company ID does not tell you the command set.
- Music command: `E1 05`, 54-byte payload, modes 1-26.

---

## Service Data vs Manufacturer Data

Newer firmware (BLE v7 in the Java scanner, v6 in the Dart layer) splits the advert:

- **Service data** (14 bytes under a `0x5Axx` UUID): identity. Product ID in bytes 8-9.
- **Manufacturer data**: state only. Bleak `data[1:26]` is the 25-byte V2 state array, power first.

Parse identity from service data and state from manufacturer data. The 16-byte and 29-byte layouts
in older notes are raw AD structures including the 2-byte UUID.

---

## Verification Checklist

Before confirming any device capability claim:

- [ ] Check `ble_devices.json` for the product ID
- [ ] Verify `hexCmdForms` for actual command format
- [ ] Check `functions` array for feature support
- [ ] Check `wifi_device_panel.json` for UI tabs
- [ ] Note if product is marked (†) not in database

---

## IOTBT "v3" variant (0xE0 0x01 colour command)

**Date**: 31 August 2026 (PR #101)

**Device**: Briturn app / JM Zengge "ZJ-BBLA-RGBWW" battery mood light.
Reported by the integration as `product_id=0x00`, `effect_type=IOTBT`,
`ble_version=7`, `firmware_version=68` (byte 10 of the service data below -
this field is commonly labelled `led_version` in this codebase, but it is
the firmware version: confirmed by a before/after firmware-update capture
on another device where this exact byte moved. An LED hardware version
would not change on a firmware update).
`flags2=0x01` (14-byte 0x5A00 service data, MAC-derived bytes redacted:
`5b 07 08 [XX XX XX XX XX] 00 3e 44 0a 01 01`).

**The real product ID was being discarded.** Bytes 8-9 of that service
data (`00 3e` above) are the device's actual product ID: **62**, not
`0x00`. `parse_service_data` hardcodes `product_id: 0` for every 14-byte
device, and `parse_manufacturer_data` separately forces `0x00` for any
device whose name starts with `IOTBT`, so the real ID sitting right there
in the advertisement is thrown away. Product 62 in the vendor app's
`ble_devices.json` declares `colour_data_v3` (the `0xE0 0x01` command
found below), `switch_led_v3`, `state_upload_v2` (matches the `0xEA 0x81`
query captured below), `temp_value_v2`, and protocol family `common2_0`
(the v3 family) - so this device speaks v3 *because of its product ID*,
by the vendor's own classification, not as an edge case. It also means
this device should have colour-temperature (CCT) support - the model name
is literally "...RGBWW" and `temp_value_v2` is declared - but forced to
`product_id=0x00` it inherits `has_ww: False, has_cw: False` and gets no
CCT entity. Wiring up the real product ID is a separate, larger change
(tracked as a follow-up issue) since several products declare functions
that don't fully determine their actual command family on their own.

**Problem**: A third 0x5A00-family variant exists alongside Telink (0xE2
colour) and segment (0xE1 0x03 colour). It does not respond to 0xE2
(quantized or unquantized hue), the standard 0x3B HSV command, or the
legacy 0x31 RGB command - all three are silently accepted over BLE (no
error, write completes) but produce no change on the device. Only power
(0x71) worked, which is what made this look like a Telink device at first.

**Finding**: Captured real traffic from the vendor app via Android's
Bluetooth HCI snoop log while setting the device to known colours (red,
yellow). The app sends:

```
red    (hue=0 deg):  e0 01 00 a1 00 64 64 00 00 00 00 14 00 00
yellow (hue=60 deg): e0 01 00 a1 1e 64 64 00 00 00 00 14 00 00
```

Initially read as a standalone "hue/2 in one byte, then plain saturation"
encoding, since both bytes happened to match that reading for these two
(fully-saturated, even-degree) test colours. Turned out to be the same
packed `(hue << 7) | saturation` encoding already used by
`build_color_command_0x3B`, just wrapped in the vendor app's "v3" envelope
(`e0 01 00 a1 ...`, the 14-byte `buildNewColorHEXCommand` / `buildV3HEXCommand` form; not
`switch_led_v3`, which keeps a `3B` byte and is 15 bytes) rather
than the plain `3b a1 ...` form. Confirmed by testing the plain 0x3B
command directly (byte-for-byte what the existing builder produces) - it
does **not** work on this device, so the v3 envelope itself is load-bearing,
not just a detection question.

`cmd_family` confirmed as `0x0a` directly from the captured packet header
(byte 7), not assumed from the app's `needChecksum` field.

See `build_iotbt_v3_color_command()` / `pack_hue_saturation()` in
`protocol.py`, `is_iotbt_v3` in `device.py`, and `IOTBT_PROTOCOL_V3` in
`const.py`. No auto-detection signal found yet - manual override required.

---

## IOTBT 0xEA 0x81 status/notification frame

**Date**: 31 August 2026 (PR #101)

While capturing the v3 colour traffic above, also captured the device's
notification response to its own `0xEA 0x81` state query (sent by the app
right after connecting). Wrapped in a JSON envelope over the notify
characteristic:

```
{"code":0,"payload":"<hex>"}
```

Decoded inner payload:

```
ea 81 00 00 [X] 0a [4 bytes, MAC-independent, device-specific] f0 [hue] 64 64 00 00 00 00 00 00 00 00 00 00
```

The `[hue]` byte correctly mirrors live state (matched the active colour
in every sample), confirming this is a genuine, readable status frame -
useful for anyone adding state polling/sync for this device family.

**Resolved**: byte `[X]` (`0x3E` / 62 decimal on this unit) is the
device's **product ID**, not battery. Confirmed by matching it against the
same field in the service data (see above): both frames agree on this
byte *and* the adjacent one (service-data byte 11 / state-frame byte 5,
both `0x0a`), which rules out coincidence. Originally suspected as
battery percentage since it was constant across samples and the vendor
app doesn't expose battery at all - the fact that it also shows up
unchanged in the passively broadcast advertisement (not just in response
to a query) turned out to be exactly the right instinct that pointed away
from battery and toward a static identifier.

Full annotated capture, including this frame and the colour commands
below: https://gist.github.com/HelloPackets89/f7836b577a714576b206af4ca3574a1f


---

### Product 170: colour-temperature capture was unnecessary

**Date**: 7 November 2026 (issue #114)

We asked the reporter for a colour-temperature slider capture, but the Surplife app has no such slider for this device. The white button is brightness only (one fixed warm-white channel). See `iotbt_variant_findings.md`.

---

### Bug-report logs do not contain the advertisement data

**Date**: 28 November 2026 (issues #126, #130)

The advertisement parse in `device.update_from_advertisement` logs the raw service data
and flags2 at debug level, but none of the three logs attached to #126 and #130 had
those lines. A connected device stops advertising, and reporters enable debug logging
after setup, so the parse ran before logging was on. Do not assume a debug log will
show the service data.

Fix (PR #132): `device._log_identity_once` writes a `Device identity for <name>` line
before the first command of each debug session, from the last advertisement seen.

Related mistake: a draft reply told a reporter to find the service data under
"Settings > Devices & services > Bluetooth > Configure > Advertisement monitor". That
path was written from memory and the Home Assistant Bluetooth documentation does not
describe it. Do not give Home Assistant menu paths without checking them.

---

### `E0 02` effects ignored + `EA 81` mode 0x24/0x25 means the E0 01 family

**Date**: 28 November 2026 (issues #126, #130)

Product 253 (tree star, #130) looked like a v3 device: power and `E0 01 00 A1` colour
worked under the `v3` override, effects did not. The `EA 81` reply gave it away: byte 7
is `0x24` for solid colour and `0x25` for a scene, with the fx id in byte 8, exactly as
on product 197. `E0 02` effects are ignored on product 197 too. An IOTBT device showing
that combination should be tried on the E0 01 command set (`IOTBT_E0_PRODUCT_IDS`)
before anything else. Product 253 was added provisionally in 2.0.1-beta27.

Note the mode bytes are not uniform across the family: product 100 reports `0xA3`
(solid) and `0x71` (scene). See `protocol_docs/10_device_specific.md`.

### E0 01 products do not all have the same scene engines

**Date**: 28 November 2026 (issue #130, 2.0.1-beta27 test)

The 42 `E1 21` scene templates were captured from product 197, which has 22 animation
engines (fx byte, byte 4 of the payload). The tree star (product 253) ran 27 of the 42.
The 15 that failed are exactly the scenes with fx `0x19` or above; the star has the
engines up to `0x16` only. The star accepts an unsupported fx and echoes it in byte 8 of
its `EA 81` reply, so the state reply cannot tell you a scene failed: only the user's
eyes can. When a new E0 01 product reports some scenes dead, sort the failures by fx byte
before anything else. Unsupported scenes are hidden per product via
`const.IOTBT_E0_HIDDEN_SCENES_BY_PRODUCT` (2.0.1-beta28). Since the scenes from the
Dazzle Bright app were added (IDs 43-82) the rule is stored as an fx limit
(`const.IOTBT_E0_MAX_FX_BY_PRODUCT`) and `protocol.iotbt_e0_hidden_scenes` works out the
IDs, so new scenes are covered without editing a list.

Also from the same log: dimming a running scene with the IR remote changes no byte of the
`EA 81` reply, so scene brightness cannot be confirmed from notifications. Byte 3 of
`E1 21` is wired to the brightness slider on the strength of the #126 capture notes and
still needs a test by eye.

### The blutter dump has a call site for `EC 03`; the analysis notes said it had none

**Date**: 2 December 2026

`analysis/B_commands.md` and `D_effects_catalogue.md` (Dazzle Bright) say no caller of
`buildMusicModeHEXCommand` is visible, so the `EC 03` byte roles were guessed from
position. There is one: `voice_control_ii_music_biz_component/effect.dart`
`_onSendMusicModeCommand` calls `VoiceControlIICommandHandlerMixin.sendMusicModeCommand`,
a deduplicated mixin method blutter did not dump. Disassembling it from `libapp.so`
(`tools/mixin_dis.py 0x2febb70:0x2bc`) shows the argument map it logs: micOpen,
allBrightness, cmdMusicModeType, remnantLightOpen, sensitivity, colors, in the order the
builder writes bytes 2-6. When the notes say "no call site", grep the asm for the
`bl` target address and try `mixin_dis.py` before settling for inference.

Still unknown for `EC 03`: the contents of `defaultVoiceControlBeanMusicColorfulList`
(late static, initialiser not dumped) and what a device does with micOpen 0 versus 1.

### State replies lag commands; proxies replay old advert data

**Date**: 30 November 2026 (found while testing the issue #137 branch on Will's 0xA3 lights)

Two separate sources of stale state, both fixed in 2.0.1-beta29 (`device.py`):

1. **0x81 replies lag their command by 100-200 ms** (product 0xA3 and 0x1D). With
   commands sent back to back, each reply describes a state the device has already left.
   Applying it reverted the optimistic state, so the next colour went out at an old
   brightness and the `73 00` sound-reactive exit was skipped because `_effect` had been
   cleared. Fix: frames arriving within `STATE_SETTLE_SECONDS` (0.5 s) of the last
   non-query command are held and only the newest is applied once commands stop. Query
   replies are never held, because `query_state_and_wait` is waiting on them.
2. **Adverts can carry old states long after a session.** A 0xA3 light left on and blue
   was advertised as power OFF with two different older colours 52 s after disconnecting;
   in another run the advert took about 5 minutes to reflect the new state. beta29 added a
   guard that ignored any advert repeating a state seen earlier in the HA run. **Removed
   in beta32** (audit, 1 Dec 2026): the seen set was never cleared, so a remote, app or
   button returning a light to an earlier state was ignored for the rest of the HA run, on
   every device. IOTBT adverts carry power only, so those lights stopped tracking after one
   on/off round trip. The cure was worse than the disease (one product, temporary,
   self-correcting). Adverts apply as in v2.0.0 again.

   **Cause found, 2 Dec 2026 (fixed in beta34):** the light alternates two advert packets,
   a full one (flags, name, manufacturer data with the state) and a short one (flags and
   name only). habluetooth's `base_scanner` keeps a scanner's previous manufacturer and
   service data when a packet has none, and dispatches that stored copy with a fresh time
   and RSSI. Each proxy's stored copy is whatever full packet it last caught, which can be
   hours old and survives an HA restart through `.storage/bluetooth.remote_scanners`. HA's
   own Bluetooth diagnostics showed it: nine ESPHome proxies (all passive) had heard the
   light within one second; eight had a name-only last packet and held two different stale
   states (last night's "on, blue" and an older "off, red"), one had a full packet with the
   current state. Switching between proxies dispatched each stale copy in turn.

   Fix: `protocol.raw_advert_has_state(service_info.raw)` in the advert callback skips any
   advert whose raw packet has no manufacturer or service data AD field. `raw` is None
   for local BlueZ adapters, so those are unaffected. On perceptron, a 3-minute test right
   after a restart skipped 10 stale copies from 7 proxies and HA held the right state
   throughout. The debug line now includes the raw packet.

   Still unexplained: once (beta33, 09:55) heatotron2000 relayed a full packet with an old
   state ("off, red" while the light was off in sound reactive). Look for it in the raw
   packet logs before assuming the light never sends stale data itself.

### IOTBT segment Festival scenes were paired with the wrong names

**Date**: 1 December 2026 (issue #139, IOTBTD82 "BT SPI LED Controller", `ZJ_YBCUAS_HCQ2_1K`)

The 46 `E1 01` templates in `protocol.IOTBT_SEGMENT_EFFECT_SCENES` came from the issue
#83 capture, matched to names by write order. The reporter on #139 tapped every scene with
the app's names logged next to each write. 34 of 46 payloads matched byte for byte. The 12
Festival scenes (25-36) were all present, with names shifted four places: our 25-28 held
their 33-36 and our 29-36 held their 25-32. The colours settle it: the old "Thanksgiving"
was red/white/green/white (Christmas 2), and the old "Fathers Day" was pink/magenta
(Valentines Day). Fixed in 2.0.1-beta30 by rotating the templates, with names and ids left
alone. `tests/test_iotbt_segment_scenes.py` pins all 46 app payloads.

Lesson: when names come from write order, look for a whole tab sliding by a fixed offset,
and sanity-check names against palette colours.

Byte 3 of `E1 01` is scene brightness (1-100). Every one of the 46 captures has `0x64`,
but the #139 reporter tested by eye: Iceland Blue at 20 is clearly dimmer, and 100 restores
full brightness. The builder now puts HA's brightness there (beta30), and a brightness
change on a running scene re-sends the scene with the new byte 3.

### "Telink" is the vendor's curtain-light command set; families follow the app's launcher pages

**Date**: 2 December 2026 (decompile of the Dazzle Bright build, blutter asm)

The family this integration calls "Telink" (power `71`, colour `E2 0B <hue> <bri>`,
effects `E0 02`) is not a Telink mesh protocol. In the vendor app it is the curtain-light
command set: protocol `curtainLightE2` for colour
(`magichome2_send_command/src/curtain_light/builder.dart:6952-6979`,
`buildHEXColorFulSingleColorCmd`, bytes `E2 0B`) plus `common2_0` for the `E0 02` scenes
(`scene_data_v3`). Product 194 (IOTBT812) is a curtain-launcher product, which fits. The
`telink` override value, the `IOTBT_PROTOCOL_TELINK` constant and the user-visible strings
keep the old name; only comments and docs were corrected. Company ID `0x1102` in
manufacturer data is still Telink's, so the advert-parsing references to Telink stand.

The app picks a control page, and with it a command family, from a launcher table:
`findLauncher` walks `_allLauncherList` and takes the first launcher whose match list holds
the device's (transport, product ID) pair
(`magichome2_control_page/framework/launcher/launcher_all.dart:104-162`, order at
`:174-882`). The product database alone under-counts, because the launchers name many IDs
with no database row.

| Integration family | Vendor page | Launcher file |
|---|---|---|
| E0 01 (`IOTBT_E0_PRODUCT_IDS`) | `voiceControlPage`, `voiceControlIIPage`, `voiceControlSymphonyPage` | `launcher_voice_control.dart`, `launcher_voice_control_ii.dart`, `launcher_voice_control_symphony.dart` |
| segment (`IOTBT_SEGMENT_PRODUCT_IDS`) | `symphonyTabBarsPage` | `launcher_light_strip.dart` |
| "telink" (default) | curtain page | `launcher_curtain_light.dart` |

Both sets were extended to the whole page group on this evidence (25 E0 01 IDs, 34 segment
IDs). Those additions are not confirmed on hardware.

Pitfalls:

- The curtain launcher is not one family. 173 (segment, issue #83) and 194 (curtain set)
  are both in it, so curtain-launcher IDs are not added to either set without a capture.
- First match wins and `CurtainLightLauncher` comes before `LightStripLauncher`, so 605,
  which both match, is a curtain product. 604 is also matched by
  `SblProjectorLightLauncher` and 101, 104-107, 530 by `SBLTimerLauncher`, but both come
  later in the list than `LightStripLauncher`.
- 174 is in `LightStripLauncher` but declares `curtainLightE2`, so it is not listed.
- 134 is in `VoiceControlIILauncher` with 197, yet sits in `IOTBT_V3_PRODUCT_IDS` from
  issue #137. Left alone here; a retest is in progress on a separate branch.
- Held back as inferred only: 223, 2456 (database only, no launcher), 594, 595
  (`symphonyCarrierPage`), 624, 636 (`voiceControlSymphonyIIPage`).
- Advertised product IDs above 255 exist (514-609 here). `parse_service_data` reads bytes
  8-9 as a 16-bit big-endian value, so they need no special handling.

### IOTBT music modes 5, 6, 9, 10 and 11 do exist; `E1 01` field names

**Date**: 2 December 2026 (vendor "Dazzle Bright" app, blutter asm)

`build_iotbt_music_command` and `const.IOTBT_MUSIC_EFFECTS` said that only music modes
1, 2, 3, 4, 7, 8, 12 and 13 exist and that 5, 6, 9, 10 and 11 "don't exist". That came
from the old integration's list, not from the protocol. The app's `MusicTypeExt.value`
defines wire modes 1-26 (`const.IOTBT_SEGMENT_MUSIC_MODE_NAMES`). Byte 4 of `E1 05` is
that value, not the preset's list id: the page stores `MusicTypeExt.value(type)` in
`CommandSymphonyMusicParams`, and `buildSymphonyMusicHEXCommand` writes it as the third
byte after `E1 05`. The docstring also gave the payload as 46 bytes; the payload is 54.
The segment family now lists all 26; modes outside the old eight have not been seen on a
device. Bytes 5, 6 (direction 1-4 in the app) and 24 still go out as `0x00`.

The `E1 01` scene bytes have app names: byte 4 `performMode`, byte 5 `otherMode` (our old
`m1`), byte 6 `direction` (our old `m2`: 1 right, 2 left, 3 open, 4 close, 5 fRightLeft,
6 fOpenClose), byte 7 `density` (the "fixed" `0x64`), byte 9 `rotate`. The app's preset
table regenerates 44 of the 46 captured payloads byte for byte
(`tests/test_iotbt_segment_app_scenes.py`). Game and Volcanic Eruption differ from the app
table and keep the captured bytes. Scenes 47-77 come from that table alone, without a
capture.

Lesson: "does not exist" in an inherited comment usually means "was not in the list I
copied". Check the app before repeating the claim.

## Dazzle Bright decompile audit fixes

Source: blutter decompile of the Dazzle Bright app (white-label Surplife), reports in
`/home/will/source/jadx/projects/dazzlebright/analysis/` (`B_commands.md`,
`C_state_parsing.md`).

### SIMPLE effect speed drifted to about 24% on every state read

**Date**: 2 December 2026

Every SIMPLE effect not sent as `scene_data_v3` carries the speed as the inverted 1-31
byte (0x61, 0x38, `scene_data`, `scene_data_v2`; `ble_devices.json` declares speed min 1
max 31 for those two functions on every product). The 0x81 reply echoes that byte in byte 5
(issue #99 capture). The read-back decoded the byte as a percentage unless the product was
in `INVERTED_SPEED_PRODUCT_IDS`, so 80% was sent as 7, read as 7%, re-sent as 28, and so on
down to a fixed point near 24%.

Affected: 0x04, 0x06, 0x07, 0x0E, 0x10, 0x1A, 0x1B, 0x1E, 0x20, 0x25, 0x26, 0x27, 0x29,
0x33, 0x35, 0x3B, 0x44, 0x48 (those with `scene_data_v3` only below that firmware).

Fix: `LEDNetWFDevice.simple_effect_speed_inverted` mirrors the send path (inverted unless
the data-driven builder picks `scene_data_v3`) and the 0x81 SIMPLE-effect decode uses the
answer. The sent bytes are unchanged. `scene_data_v3` firmware is still read as a
percentage; what such firmware reports is unknown (the app's state mixins were not dumped).

The advert path had the same fault in the branch used when the caller does not pass
`simple_effects`: speed from `data[16]` (0x81 byte 4, which echoes 0x23) and brightness from
`data[17]` (0x81 byte 5, the speed byte). Fixed on 2 December 2026 with the issue #99 state
blocks as test vectors (`tests/test_simple_effect_advert.py`).

### Ring / FillLight: any options save wrote default LED settings

**Date**: 2 December 2026

**Products**: 0x53 (83), 0x1D (29), the `ADDRESSABLE_0x53` branch of
`__init__.async_options_updated`.

The branch compared the options with `device._led_count / _led_type / _color_order`.
Nothing fills those in at runtime for a ring (the 0x63 query is only sent by the config
flow, on a throwaway device object), so they were always `None` and every options save,
including one that only changed the disconnect delay, sent `62 00 3C 01 02 A1` (60 LEDs,
WS2812B, GRB, or whatever the form defaults were).

Fix: the branch now returns early when `CONF_LED_COUNT` is not in the options or the device
values are unknown (the rule the IOTBT segment branch already had), and
`_seed_ring_led_settings` takes the saved options as the baseline at setup. A write happens
only when the user changes an LED field in the form. The `62` command bytes are unchanged.

Dazzle Bright has no `62` builder at all (it sends `E1 08` / `E0 14` / `E1 0A` to product 83, and
product 29 is not in its database). ZENGGE does have `62` builders for the FillLight
(`set_light_data_usecase.dart:253-500`, `comman_for_fill_light.dart:3316-3464`), which are the app
source for the ring `62` form (correction from the 5 December 2026 audit).

### Sound Reactive sensitivity read through the effect-speed decoder

**Date**: 2 December 2026

**Products**: 0x08, 0x3C for the decode; every `has_builtin_mic` product for the shared
state.

The wire value is not inverted. The app sends sensitivity raw in `E0 10 <on> <style>
<sens>` and reads it raw from the `E0 12` reply, and `set_mic_info.sensitivity` is 0-100 in
the JSON. `build_sound_reactive_simple` (`73 <on> <sens> 0F cks`) was already right.

The fault was on the read side: `update_from_advertisement` passed the 0-100 sensitivity to
`convert_speed_from_adv`, which applies the inverted 1-31 effect-speed decode on 0x08 and
0x3C. Any sensitivity above 30 read back as 1%, and the next enable sent `73 01 01 0F`.

Sensitivity and effect speed also shared `_effect_speed`: enabling Sound Reactive after an
effect at 80% sent 80 as the sensitivity, and the next effect inherited the sensitivity as
its speed.

Fix: `_mic_sensitivity` holds the sensitivity. `effect_speed` returns it while Sound
Reactive is running, so the one slider still drives both. With no known sensitivity the
default is 50. Sent bytes are unchanged.

`parse_manufacturer_data` also rescaled advert sensitivities of 1-31 by 100/31 ("IR remote
scale"). The rule came in with `ad94841` (December 2025) with no capture behind it, and
nothing in the app supports it. Removed on 2 December 2026: the value is read as it is. Which
advert byte holds the sensitivity is still unconfirmed from the app (state mixins not dumped).

### `E1 08` / `E0 14` LED count is 16-bit, not one byte

**Date**: 2 December 2026

**Products**: IOTBT segment family (`is_iotbt_segment`).

**Wrong**: the builders, written from the issue #83 capture, treated the byte before the
LED count as a constant `00` and clamped the count to 255.

**Right** (blutter asm, read directly):

- `buildEffectLengthHEXCommand` (`command_protocol_lib/wifi&ble/symphony2.0_E1.dart`):
  `E1 08 <FF> <len_hi> <len_lo> <4 x packed colour> <last>`. The "constant block"
  `00 64 3C 64 78 64 00 00` is four preview colours in `(hue << 7) | sat` form (red, green,
  blue, none).
- `buildLEDSettingsCommand` (`command_protocol_lib/wifi&ble/common2.0_E0.dart`):
  `E0 14 01 00 <points_hi> <points_lo> <segments> 00`.

The `EA 81` parser already read the count as 16-bit (bytes 17-18), so a device reporting
more than 255 LEDs could not be saved back: the options form limit was 255 and the write
would have dropped the high byte.

Fix: both builders send the count big-endian over two bytes (bytes are identical for
counts up to 255) and the options form accepts up to 1000. The app's own upper limit was
not found.

This also explains the two "conflicting" `E0 14` captures in
`protocol_docs/17_device_configuration.md`: the full layout is
`E0 14 <mode> <icType> <points_hi> <points_lo> <segments> <wiringType>`, and the IOTBT812
"effect brightness" capture `E0 14 00 <1-4> 01 90 00 01` fits the IC-type page (mode 00,
IC index, 400 LEDs, wiring 01). That reading is inferred from the layout.

### State replies carry the product ID; use it before the first advert

**Date**: 2 December 2026

**Products**: every IOTBT family keyed on the advertised product ID
(`IOTBT_SEGMENT_PRODUCT_IDS`, `IOTBT_V3_PRODUCT_IDS`, `IOTBT_E0_PRODUCT_IDS`).

The integration only learned the real product ID from service data. A connected device
stops advertising, and a device added by name may not have been seen at all, so until the
first advert an IOTBT device stayed on product 0x00 and the default Telink command set.

The product ID is in every state reply:

- `EA 81` bytes 3-4, big-endian. `parserWifiBleV2DeviceInfoStateData` reads it there, and
  `_onBLEChannelDeviceUpdate` writes the advertised product ID there when it rebuilds a
  frame from an advert (blutter asm). The IOTBTC68 and product 62 captures agree.
- `0x81` byte 1 (8-bit). `parserWifiBleV1LightStandardState` takes it from a real reply.
  The 0xA3, 0x27 and 0x33 captures in this repo agree. `parse_state_response` still calls
  the byte "Mode"; that label is wrong.

The old Java says the same thing once the decompiler noise is removed:
`DeviceState2` reads `(b[3] << 8 | b[4]) & MeshAddress.ALL_NODES_ADDRESS`. That constant is
0xFFFF, substituted by jadx for a plain literal. It is not a mesh address and the mask is
not 0x7FFF. The constructor stops when the value is 0.

Fix: `_adopt_product_id_from_state` fills `_advertised_product_id` from either reply when
it is unset and the value is not 0. An advert value is never replaced, a later advert
replaces the state value, and the manual protocol override still wins.

### v7 advert in warm white was classed as IOTBT product 0x00

**Date**: 2 December 2026

**Products**: non-IOTBT-named BLE v7 devices that advertise service data plus state-only
manufacturer data (the issue #119 format).

`parse_manufacturer_data` tested `data[8:10] == 0 and data[1] in (0x23, 0x24)` for the old
"IOTBT with a 0x5Axx company ID" format before it tested for the v7 state-only format. In
a v7 frame `data[1 + c]` is state content `c`, and the app's
`parserWifiBleV2ColorCCTStateData` puts the colour value in content 7 and the colour
temperature % in content 8. So `data[8]` and `data[9]` are both 0 for a light in white
mode at its warm end, and that advert came back as `product_id 0x00`, format
`iotbt_5axx`. `config_flow._parse_discovery` then used product 0 instead of the
service-data product ID.

Frame used in the test: the real IOTWF1BB advert from issue #119
(`52 24 61 01 50 0F 00 00 00 64 64 ...`) with the colour temperature byte changed from
0x64 to 0x00. It is derived, not captured. No capture of a v7 CCT light at 0% is in the
repo.

Fix: the `iotbt_5axx` branch no longer runs when service data is present. Frames without
service data are unchanged.

Also settled by the app layout: in the v7 frame `data[9]` is colour temperature % and
`data[10]` is white brightness %, so the dimmer brightness read from `data[10]` is right.

### `EA 81` header: byte 5 is the version, not the mode

**Date**: 2 December 2026

`_parse_device_state2_response` stored bytes 3-4 as a mesh address masked with 0x7FFF and
byte 5 as the mode, and derived `is_effect_mode` from byte 5. Per the app
(`parserWifiBleV2DeviceInfoStateData`, `parserWifiBleV2ModeState`): bytes 3-4 are the
product ID, byte 5 is the version (`ledVersion`), byte 7 is the mode, byte 8 the mode
value and byte 9 the speed.

No behaviour depended on the wrong labels: nothing reads the mode fields of
`_last_state_response` for `EA 81` frames. Names, comments and the stored values were
corrected, and the mask was dropped. `is_effect_mode` is now always False for these
frames, because byte 7 means different things per family.
