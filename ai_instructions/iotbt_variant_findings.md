# Findings: distinguishing IOTBT command-set variants (IOTBT812 vs IOTBT6BA segment lamp)

> **Historical investigation log (June to November 2026).** Kept because the capture evidence and the
> reasoning are referenced from code comments. Sections are in the order they were written, and later
> sections correct earlier ones. For the current picture read
> `protocol_docs/19_iotbt_families_and_routing.md`. Known to be superseded in this file:
> "Telink" as the name of a protocol (the family is the vendor's curtain-light command set),
> `0x80` as a "status byte", `led_version` / `mesh_address` as names for service data bytes 10 and
> 8-9 (firmware version and product ID), and `E0 14` having "two conflicting meanings" (one command,
> see doc 19). The task brief this file answers is in `archive/iotbt_variant_investigation.md`.

Investigation of `iotbt_variant_investigation.md`. Sources used:
- Decompiled Surplife app at `/home/will/source/jadx/projects/surplife/`
- Our own protocol parser `custom_components/lednetwf_ble/protocol.py`
- **The #83 btsnoop HCI capture** (GitHub issue #83 attachment), which turned out to be
  the decisive evidence. It contains IOTBT6BA's real advertisement **and** the app's
  unencrypted GATT writes to it.

---

## TL;DR

- **The leading hypothesis is WRONG.** `ble_version` does NOT distinguish the two devices:
  **both IOTBT6BA and IOTBT812 advertise `ble_version = 0x07`.** Do not key on it.
- The two devices differ only in service-data **bytes 8-13**. In our parser's terms
  (`parse_service_data`, the 14-byte branch, protocol.py:2210-2240) the class-level
  differences are **`led_version` (byte 10)** and **`mode` (byte 11)**:

  | field (our name)      | byte | IOTBT6BA (segment, WORKS) | IOTBT812 (BROKEN) |
  |-----------------------|------|---------------------------|-------------------|
  | sta                   | 0    | 0x80                      | 0x80              |
  | **ble_version**       | 1    | **0x07**                  | **0x07**          |
  | mac                   | 2-7  | 08:65:F0:BB:B6:BA         | 08:65:F0:17:58:12 |
  | mesh_address (8-9 BE) | 8-9  | 0x00AD                    | 0x00C2            |
  | **led_version**       | 10   | **0x1F (31)**             | **0x0E (14)**     |
  | **mode**              | 11   | **0x0A (10)**             | **0x03 (3)**      |
  | flags                 | 12   | 0x01                      | 0x01              |
  | flags2                | 13   | 0x0D (13)                 | 0x05 (5)          |

  `mesh_address` (8-9) and `mac` are per-device, not class signals. The usable
  class discriminators are **`led_version`** and **`mode`**.

- **IOTBT6BA's segment command set is fully confirmed** from the capture (unencrypted,
  byte-for-byte below). It matches our existing builders.
- **IOTBT812's correct colour/effect commands are NOT recoverable** from available
  evidence (see "What we cannot determine" below). They are built in the app's Flutter/Dart
  layer, which is an AOT snapshot and is not decompiled; the segment opcodes appear nowhere
  in the decompiled Java or the JSON assets; and there is no HCI capture of the app driving
  an IOTBT812. The fallback in the brief applies: capture an HCI snoop of the app changing
  colour / running an effect on IOTBT812, exactly as was done for #83.

---

## Discriminator

**Field: NOT `ble_version`.** Proven from the #83 capture: IOTBT6BA's service-data advert is
`80 07 08 65 F0 BB B6 BA 00 AD 1F 0A 01 0D` (byte 1 = `0x07`), identical `ble_version` to
IOTBT812's `80 07 08 65 F0 17 58 12 00 C2 0E 03 01 05` (byte 1 = `0x07`).

This also lines up with how `ble_version` is actually used in the app: in
`surplife/sources/sources/com/zengge/hagallbjarkan/device/ZGHBDevice.java` the `>=5`/`>=6`/`>=7`
checks (lines 116, 147, 152, 188) only change how the **advertisement/state packet is parsed**
(packet layout, firmware-version width, 25-byte state at offset 3 for v7), not which colour/effect
command family is built. Our own `protocol_docs/02_manufacturer_data.md` (lines 98-107, 202)
encodes the same `>=7` parse tiers. So `ble_version` was never a command-family selector; it is a
wire-format version, and here it is the same on both devices.

**Recommended discriminator: `led_version` (byte 10) and/or `mode` (byte 11).**
IOTBT6BA (confirmed-working segment lamp) is `led_version = 0x1F`, `mode = 0x0A`. IOTBT812
(confirmed-broken) is `led_version = 0x0E`, `mode = 0x03`. Both fields are already parsed by
`parse_service_data` (protocol.py:2215-2216) and stored on the device
(`device.py:2110-2111`, `self._led_version`), so no new parsing is needed.

**Caveat / honesty:** with only two devices we cannot be certain *which* of `led_version` /
`mode` is the field the app keys on (that decision lives in non-decompiled Dart). What we can
say for certain is that the **current detection is too broad** and that is the actual bug:
`is_iotbt_segment_from_manu_data` (protocol.py:2486-2525) returns `True` for *any* non-Telink
`0x5A**` device, so it routes IOTBT812 onto the segment command set too. The safe fix is to
narrow segment routing rather than widen it (see "Recommended safe fix").

---

## IOTBT6BA segment command set (CONFIRMED from #83 capture)

All writes go to GATT handle `0x0003` and use the standard wrapped envelope
`00 <seq> 80 00 00 <plen-1> <plen> | <payload>` (the `00 80 00 00` wrapper this integration
already uses). Payloads below are the bytes *after* the 7-byte envelope. Every payload starts
with the constant `0B`.

### Power - opcode `0x3B` (matches `build_iotbt_segment...`/`build_color_command_0x3B` family)
```
0B 3B 24 00 00 00 00 00 00 00 32 00 00 91
   ^^ ^^                      ^^       ^^
   |  power: 0x24=OFF 0x23=ON |        checksum
   opcode 0x3B                0x32=50
```
This is the command the owner confirmed works on **both** devices.

### Colour - opcode `0xE1 0x03` per-segment HSV (matches `build_iotbt_segment_color_command`)
```
0B E1 03 00 14 00 00 14  [A1 HH SS VV] x20
      ^^^^^ ^^                 ^^ ^^ ^^
      |     0x14 = 20 segments hue sat val   (per-segment, A1 = segment marker)
      colour opcode
```
e.g. solid red-ish `A1 00 64 64` x20 (H=0, S=100, V=100); white `A1 00 00 64`;
the count field (`00 14`) and the trailing `00 00 14` track the 20-segment payload.

### Effect / scene - opcode `0xE1 0x01` palette (matches `build_iotbt_segment_effect_command`)
```
0B E1 01 00 64 <effid> 00 01 64 <speed> 00 A1 00 00 00 <n>  [A1 HH SS VV] x n
      ^^^^^ ^^ ^^       ^^             ^^                ^^
      |     |  effect   speed (e.g.    |                 palette colour count
      |     brightness=0x64=100        envelope          (each A1 H S V)
      effect opcode
```
Observed effect IDs 0x02/0x03/0x05/0x09/0x14, speeds 0x14-0x50, palettes of 3-7 colours.

These three confirm the existing `protocol.py` builders are correct for the IOTBT6BA class.

---

## What we cannot determine (and why)

**IOTBT812's correct colour and effect commands.** None of the available artifacts contain them:

1. **JSON assets** (`ble_devices.json`, `wifi_dp_cmd.json`, etc. under
   `surplife/.../magichome2_home_data_provide/assets/`) are keyed by `productId` and only hold
   the standard WiFi/LEDnetWF templates (`0x31`/`0x41`/`0x42`/`0x38`). The segment opcodes
   `0xE1 0x03` / `0xE1 0x01` / `0xE0 0x02` **appear nowhere** in any JSON asset (verified by
   grep across the whole assets dir). The `0x5A00` IOTBT devices are not in the productId DB at
   all - they go through the ZGHB (`com.zengge.hagallbjarkan`) path, which is why this
   integration force-sets `product_id = 0`.
2. **Decompiled Java** (`com.zengge.hagallbjarkan.*`) is only the BLE transport/framing layer
   (`HBConnectionImpl`, `ZGHBWriteUtils`, `UpperTransportLayer`); it contains no colour/effect
   opcodes. The command *bytes* are assembled in the Flutter/Dart layer, which is shipped as an
   AOT snapshot in `flutter_assets/` and is not present as readable source.
3. **No IOTBT812 HCI capture exists.** The #83 capture is IOTBT6BA only.

So we cannot say from the app whether IOTBT812 wants standard `0x41`/`0x3B` colour, a different
segment parameterisation, or something else. The hypothesis in the brief (IOTBT812 is a plain
addressable LEDnetWF) is plausible (it accepts `0x3B` power and has a lower `led_version`) but
**unproven**.

**Fallback (recommended): capture IOTBT812.** Snoop the Surplife app while it changes colour and
runs an effect on the IOTBT812, decode the handle-`0x0003` writes exactly as above. That will
give the real templates in one session. (Owner has the app and the device.)

---

## Recommended safe fix (does not regress IOTBT6BA)

The bug is that `is_iotbt_segment_from_manu_data` (protocol.py:2486) treats every non-Telink
`0x5A**` device as a segment device, so IOTBT812 is wrongly sent `0xE1 03`/`0xE1 01`.

1. **Narrow segment detection** to the confirmed-working profile. Make the segment route depend on the
   service-data identity, e.g. require `led_version >= some_threshold` and/or `mode == 0x0A`,
   using the values already parsed into `self._led_version` / `mode`. IOTBT6BA = `led_version
   0x1F`, `mode 0x0A`; IOTBT812 = `led_version 0x0E`, `mode 0x03`. This keeps 6BA on the segment
   path and pulls 812 off it.
2. **Until 812's real commands are captured**, do not send 812 the segment colour/effect
   commands (they do nothing). Power (`0x3B`) is safe and works.
3. Once an IOTBT812 capture exists, add its colour/effect builders and route 812 to them on the
   same `led_version`/`mode` discriminator.

---

## ⚠️ Caveat added after dispatch review (do NOT just narrow detection)

The "narrow segment detection" fix above is **not safe as written**. It traces the detection
(`protocol.py`) but not the command dispatch (`device.py`). The power/colour dispatch is a
three-way `if/elif/else`:

```python
if self.is_iotbt_segment:   build_power_command_0x3B()   # 0x3B  <- 812 is here now; power WORKS
elif self.is_iotbt:         build_iotbt_power_command()  # 0x71 Telink
else:                       build_power_command_0x3B()   # 0x3B
```
(`device.py:1276-1283` power, `1290-1299` power off, `1378-1393` colour.)

If we narrow `is_iotbt_segment` to exclude IOTBT812, it falls to `elif self.is_iotbt` (it is
name-forced `product_id 0x00`, so `is_iotbt` is True) and gets **`0x71` Telink power**, which
**breaks the power that currently works**, plus `0xE2` colour (still wrong). Net regression.

Therefore a correct fix must route the 812-class to the **`else` / standard `0x3B`** path
(0x3B power + `build_color_command_0x3B`), NOT let it fall to the Telink `elif`. That likely
means making 812-class neither `is_iotbt_segment` nor `is_iotbt`, keyed on `led_version`/`mode`.
Whether standard `0x3B` colour actually drives an 812 is **unproven** and still needs the HCI
capture before we change anything. Until then: change nothing, 812 keeps working power.

## IOTBT812 commands - DECODED from capture (pcap/surplife.pcapng, 2026-06-27)

Owner captured the Surplife app driving IOTBT812 (MAC 08:65:F0:17:58:12). 125 GATT writes to
handle 0x0003, standard `00 <seq> 80 00 00 <len> <len+1> 0a` envelope. Payloads (after envelope):

| Action | Payload | Opcode | Matches our builder? |
|---|---|---|---|
| Power on / off | `71 23` / `71 24` | `0x71` (Telink) | `build_iotbt_power_command` ✓ |
| Colour (hue+bri) | `E2 0B <hue> <0xE0\|level>` e.g. `e20b51ff` `e20ba1ff` `e20b01e0..ff` | `0xE2` (Telink) | `build_iotbt_color_command` ✓ **exact** |
| Effect select (54 writes) | `E0 02 00 <id> <speed> <bri>`, id `0x01`..`0x11` (1-17) | `0xE0 0x02` (Telink) | `build_iotbt_effect_command` ✓ format; IDs 13-17 enabled for product 194 via `IOTBT_EFFECT_COUNT_BY_PRODUCT` |
| Effect brightness | `E0 14 00 <lvl> 01 90 00 01`, lvl 1-4 | `0xE0 0x14` | not implemented |
| Effect speed | `E0 0E 01` | `0xE0 0x0E` | not implemented (we use the speed byte in 0xE0 0x02) |
| IC type | `E1 0A 01 <t> 00`, t: 1=Common 2=SM16703P 3=WS2812E 4=UC1903B | `0xE1 0x0A` | not implemented |
| (one) scene | `E1 01 00 64 65 00 01 64 50 00 A1 ...palette` (effect 0x65) | `0xE1 0x01` | exists (segment effect) |

**Conclusion: IOTBT812 is the old-Telink command family** (`0x71`/`0xE2`/`0xE0 0x02`), NOT segment,
despite advertising in the `0x5A00` family. Our existing Telink builders are byte-exact for power
and colour. So the fix is **detection-only**: route 812-class to the standard IOTBT (Telink) path.

This resolves the earlier "narrowing breaks power" caveat: `0x71` IS 812's correct power, so letting
it fall to the `elif self.is_iotbt` (Telink) branch in `device.py:1279` is exactly right. (The
`0x3B` power we currently send also happens to work - the device tolerates it - but `0xE1 0x03`
colour does not, which is the actual breakage.)

### Recommended fix
Narrow segment detection so only the 6BA-class profile routes to segment, keyed on
**`led_version`** (6BA `0x1F` segment vs 812 `0x0E` Telink) - preferred over `mode` because
led_version looks like a stable firmware attribute whereas `mode` may be operating state. Default
the rest of the `0x5A**` family to Telink. CAVEAT: this is a 2-device heuristic; the exact
threshold is unconfirmed. More captures from other segment/Telink units would let us set it
properly.

### Bonus follow-ups (not required for the core fix)
- ~~IOTBT (Telink) effect list is only 12 in `const.IOTBT_EFFECTS`; this device has ~50.~~ Done:
  the captures select effect IDs 1-17 (54 `E0 02` writes, the "~50" was the write count, not the
  ID range). Product 194 now offers 17 effects through `IOTBT_EFFECT_COUNT_BY_PRODUCT`.
- IC-type config (`0xE1 0x0A 01 <t> 00`) could become an LED-type setting for Telink IOTBT.

## Confidence

- **HIGH**: `ble_version` is identical (0x07) on both and is not the discriminator. (Direct
  bytes from the #83 capture.)
- **HIGH**: IOTBT6BA segment command bytes (power `0x3B`, colour `0xE1 0x03`, effect `0xE1 0x01`)
  - read directly from the app's own writes.
- **HIGH**: current detection over-matches (catches 812) - that is the root bug.
- **MEDIUM**: `led_version`/`mode` are the right class discriminators. Strong (they are the only
  stable class-level differences and are already parsed) but unconfirmed against the app's Dart
  selection logic, and based on a sample of two devices.
- **NOT DETERMINED**: IOTBT812's correct colour/effect command bytes - require an HCI capture of
  the app driving an IOTBT812.

## Raw evidence (for re-verification)
- IOTBT6BA service-data advert (UUID 0x5A00):
  `80 07 08 65 F0 BB B6 BA 00 AD 1F 0A 01 0D`
- IOTBT6BA manufacturer-data state broadcast (company 0x5A00):
  `80 24 25 09 64 F0 1C E4 64 00 00 01 00 39 FF FF FF FF 01 00 00 01 00 00 00 00 00`
- IOTBT812 service-data advert (from brief):
  `80 07 08 65 F0 17 58 12 00 C2 0E 03 01 05`
- Capture parsed from `FS/data/log/bt/btsnoop_hci.log` inside the #83 bugreport zip
  (https://github.com/user-attachments/files/29181974/btsnoop_hci.log.zip).

## POST-firmware-update comparison (pcap/surplife_after_upgrade.pcapng, 2026-06-27)

Owner updated IOTBT812's firmware via the Surplife app and re-captured the same actions.

**Protocol opcodes UNCHANGED** - still Telink: `0x71` power, `0xE2` colour, `0xE0 0x02` effects,
`0xE1 0x0A` IC type (now 5 types; new "Common RGBW" = `E1 0A 01 05 02`). Our command builders
remain correct for the payloads.

**But two things changed:**

1. **Advert fields shifted (discriminator is now unreliable):**

   | field | 812 PRE | 812 POST | 6BA (segment) |
   |---|---|---|---|
   | ble_version | 0x07 | 0x08 | 0x07 |
   | led_version | 0x0E | **0x1D** | 0x1F |
   | mode | 0x03 | 0x06 | 0x0A |

   Post-update service data: `80 08 08 65 F0 17 58 12 00 C2 1D 06 01 05`.
   `led_version` moved 0x0E→0x1D, adjacent to 6BA's 0x1F, so it no longer separates Telink from
   segment.

   **ADDENDUM 31 August 2026: `led_version` is mislabelled. Byte 10 is the firmware
   version.** That is why it "shifted": a firmware update is exactly what changes a firmware
   version byte. 0x0E -> 0x1D is 14 -> 29, and the app's own version checks talk in those terms
   (`deviceMinVer: 10`, "firmware >= 11"). An LED *hardware* version would not move.

   The 14-byte service data appears to be the standard 16-byte ZengGe layout with the 2-byte
   manufacturer prefix (`mfr_hi`/`mfr_lo`) omitted. Every field then lines up:

   | byte | our name | 16-byte layout, shifted by -2 | evidence |
   |------|----------|-------------------------------|----------|
   | 0 | sta | sta | same in both |
   | 1 | ble_version | ble_version (16-byte byte 3) | same in both, and it did bump 7->8 |
   | 2-7 | mac | mac (bytes 4-9) | same in both |
   | 8-9 | mesh_address | **product_id, big-endian** (bytes 10-11) | unchanged across the update |
   | 10 | led_version | **firmware_ver_lo** (byte 12) | 14 -> 29 across a firmware update |
   | 11 | mode | **led_version** (byte 13) | 3 -> 6; see caveat |
   | 12 | flags | check_key + fw_hi (byte 14) | unchanged (fw stayed under 64) |
   | 13 | flags2 | firmware_flag (byte 15) | unchanged |

   Confidence, honestly:

   - **HIGH that byte 10 is a firmware version, not an LED version.** The 14 -> 29 jump on a
     firmware update is decisive, and it is the single fact that explains why every
     advert-based discriminator we tried kept moving.
   - **MEDIUM on the whole -2 realignment.** All eight fields line up and nothing contradicts
     it, but it is inferred from the layout, not read out of the app's parser. I did not find
     the app code that decodes the 14-byte form; `ADVModel` is the non-connect mesh ADV
     format, which is a different thing.
   - **CONFIRMED (upgraded from LOW, same day) that bytes 8-9 are the product ID.** See
     the section below: PR #101's reporter supplied their service data and their `0xEA 0x81`
     state frame, and the same value appears in both, in two fields we label "mesh address",
     and it resolves to a real product whose declared capabilities match the device's
     observed behaviour exactly. `0x00AD` = 173 is also a real product ID (an `hc3`
     matrix/curtain device declaring `switch_led_v3` and `colour_data_v3`). Only
     `0x00C2` = 194 is in neither database, which is consistent with a product newer than
     this app version.

   **Why this matters more than the immediate PR**: if bytes 8-9 really are the product ID,
   then `parse_service_data` is discarding it and hardcoding `product_id: 0` for every
   14-byte device, and `parse_manufacturer_data` separately forces `product_id = 0x00` for
   any device whose name starts "IOTBT" (protocol.py:1869, an early return that also throws
   away ble_version and all state). We would be manufacturing the very ambiguity that the
   flags2 heuristic then tries to guess its way out of. Worth resolving before adding more
   heuristics.

   **Cheapest way to settle it**: one advert from a device whose real product ID we can
   corroborate another way. PR #101's reporter has been asked for their raw service data;
   their byte 10 is 68, which under this reading means firmware 68, and their bytes 8-9 would
   be the test case. Failing that, find the 14-byte parse in the app's Dart/Java.

   Byte 11 caveat: under the realignment it is `led_version`, and it moved 3 -> 6 on the
   update, which an LED hardware version arguably should not. Either the vendor bumped it, or
   the realignment is off. It is still a better discriminator candidate than byte 10, and it
   was originally dismissed only on the guess that "mode" meant operating state. **Conclusion: auto-detecting Telink vs segment from advert fields is not reliable
   across firmware. The manual override (Auto/Telink/Segment) must be the primary mechanism.**

2. **Transport framing changed, keyed to `ble_version`:**
   - ble_version 7 (PRE / 6BA): header `00 seq 80 00 <lenHi> <lenLo> <len+1> <cmdfam>` (8 bytes,
     1-byte len+1). Notifications start `0x04`.
   - ble_version 8 (POST): header `01 seq 80 00 <lenHi> <lenLo> <len+1Hi> <len+1Lo> <cmdfam>`
     (9 bytes, 2-byte len+1), version byte `0x01`. Notifications start `0x05`.

   Example power: PRE `0004800000 02 03 0a 7124` vs POST `0104800000 02 00 03 0a 7124`.

   `wrap_command` only emits the v0 (8-byte) header, so a ble_version-8 device will likely reject
   ALL writes (incl. power). This is NOT IOTBT-specific - it affects any LEDnetWF device whose
   firmware reaches ble_version 8. **wrap_command should branch on advertised ble_version
   (>=8 → v1 framing).** Likely higher priority than the Telink/segment split.

   **Update (2026-10-27):** an IOTBT925 on exactly this post-update firmware (service data
   `80 08 08 65 F0 08 C9 25 00 C2 1D 06 01 05`: product 194, ble_version 8, firmware 29) turns on
   and off fine with the v0 header, so this firmware still accepts v0 writes. The app's switch to
   v1 (`ZGHBWriteUtils.getWriteVersion()`: `bleVersion >= 8`) is still the safer long-term target.

## IOTBT segment "LEDs per segment" - confirmed fix + read-back format (issue #83, 2026-06-28)

samoswall confirmed setting LEDs-per-segment works in 2.0.1-beta9, and provided a clean HCI
capture (lednum2.zip) of the Save action.

**Set sequence (app -> device), confirmed byte-for-byte:**
```
E1 08 FF 00 <leds> 00 64 3C 64 78 64 00 00 <segs>   <- live PREVIEW, one per keystroke
E0 14 01 00 00 <leds> <segs> 00                     <- COMMIT, sent on Save (e.g. ...3C 01 00 = 60/1)
```
We now send preview then commit (build_iotbt_segment_led_settings_command +
build_iotbt_segment_led_commit_command). The device may restart to apply (brief disconnect).

**Read-back format (device -> app, 0xEA 0x81 state response payload):**
- `payload[16]`   = segment count
- `payload[17:19]` = LEDs per segment, big-endian
Verified by the 57 -> 60 change in the capture (`...01 00 39...` -> `...01 00 3C...`).

**Decision (Will, 2026):** NOT implementing read-back or sensors for this. The LED count
stays a write-only config item, as it is now; the read-back data isn't worth surfacing. The
format is recorded here only in case that changes.

---

# A third variant: the 0xE0 0x01 colour family (PR #101)

**Date**: 31 August 2026. Source: PR #101, reporter's own HCI snoop capture of the vendor
app. Not independently verified by us; the byte-level decode below is ours.

## The device

Briturn app / JM Zengge "ZJ-BBLA-RGBWW" battery-powered mood light.

| Field | Value |
|-------|-------|
| product_id | 0x00 |
| effect_type | IOTBT |
| ble_version | 7 |
| led_version | 68 (0x44) |
| flags2 (service data byte 13) | **not yet supplied** |

`led_version = 68` matches neither device we had data for (IOTBT6BA `0x1F`/31, IOTBT812
`0x0E`/14), which is consistent with this being a third class rather than either of the two
we already know.

## What does and does not work on it

| Command | Result |
|---------|--------|
| Power `0x71 0x23`/`0x24` | works |
| Colour `E2 0B <hue> <0xE0\|level>` (our Telink builder) | **accepted over BLE, silently ignored** |
| Colour `E2 0B` with unquantised hue | ignored |
| Colour `0x3B` HSV | ignored - **retested with our builder's exact bytes** |
| Colour `0x31` legacy RGB | ignored (per reporter) |
| Colour `E0 01 00 A1 ...` (below) | **works** |

Note the awkward combination: Telink power works, Telink colour does not. So power success is
not evidence of command family, which is the same trap flagged for IOTBT812 further up this
document.

## The working colour command

| Colour | Payload (after the standard 8-byte envelope) |
|--------|---------------------------------------------|
| red (0 deg) | `e0 01 00 a1 00 64 64 00 00 00 00 14 00 00` |
| yellow (60 deg) | `e0 01 00 a1 1e 64 64 00 00 00 00 14 00 00` |
| blue (240 deg) | `e0 01 00 a1 78 64 64 00 00 00 00 14 00 00` |

Reporter verified the full hue range and a 5-100% brightness sweep, both from a standalone
bleak script and through the HA entity.

**This is not a new encoding.** The PR describes it as "hue = degrees / 2, then saturation",
but `a1 <b1> <b2> <bright>` is the `0x3B` solid-colour command's mode byte plus the standard
packed hue+sat pair plus brightness. The two readings are numerically identical for every
even hue at saturation <= 100, and the three test colours are all even-hue saturated
primaries, so the capture cannot distinguish them. See `DISCOVERIES.md`. The same four bytes
turn up as each palette entry in `IOTBT_SEGMENT_EFFECT_SCENES`, so all three IOTBT families
we know of use this one colour encoding.

Byte 9 of the inner body is `0x14` while setting red, yellow and blue, so it is not the
blue channel. It sits where the app's `temp_value_v2` template hardcodes `0x1e`, i.e. it
looks like a transition/gradient parameter.

## Open questions - ALL RESOLVED (31 August 2026, PR #101 merged in 2.0.1-beta13)

1. **Does the plain `0x3B` colour command work? NO.** The reporter tested the exact bytes our
   builder emits:
   ```
   00 00 80 00 00 0d 0e 0b 3b a1 00 64 64 00 00 ff 00 00 00 00 a3   (red)
   00 00 80 00 00 0d 0e 0b 3b a1 78 64 64 00 00 00 00 ff 00 00 1b   (blue)
   ```
   Neither drives the lamp. **The `E0 01` envelope is load-bearing**, not merely a different
   way of saying the same thing, so a separate builder genuinely was needed and this was not
   a detection-only fix. Worth remembering: the payload being identical to a command the
   device ignores does not mean the device will accept it unwrapped.
2. **Where did the inner `3b` go? It is genuinely absent.** Offset 3 holds `0xa1` (the mode
   byte) in all three captured colours. So the colour v3 form follows the `scene_data_v3`
   pattern (`e0 02` replaces `38`) rather than the `switch_led_v3` pattern (`e001{preview}`
   keeps the inner `3b`). Both patterns exist in the app; do not assume either.
3. **cmd_family is `0x0a`**, read directly from envelope byte 7 of the capture, not inferred.
   The family byte is **not** consistent across IOTBT families:

   | Capture | Family byte used for state-changing commands |
   |---------|----------------------------------------------|
   | IOTBT812 (Telink), 125 writes incl. `E0 02` effects | `0x0a` |
   | ZJ-BBLA-RGBWW (v3), `E0 01` colour | `0x0a` |
   | IOTBT6BA / IOTBT4B0 (segment) | `0x0b`, with `0x0a` reserved for queries |

4. **flags2 = `0x01`** on this device (bit `0x08` clear, so it auto-detects as non-segment,
   which is why the v3 override reaches the dispatch at all). Not used for detection: see
   below, there is a much better signal.

## Fix as shipped (2.0.1-beta13)

Not a swap of `build_iotbt_color_command`. That function is reached only from the
`elif self.is_iotbt` branch in `set_rgb_color`, which is the Telink family, and the `0xE2`
form there is byte-exact against the IOTBT812 capture. Replacing it would have traded one
working family for another. What landed instead:

1. `build_iotbt_v3_color_command()` alongside the untouched Telink builder, using a new
   shared `pack_hue_saturation()` helper that `build_color_command_0x3B()` now also uses, so
   the two cannot drift. Verified byte-identical output for `0x3B` across 2592 colour and
   brightness combinations before merging, since that path serves every Symphony and
   addressable device.
2. `IOTBT_PROTOCOL_V3` added to `CONF_IOTBT_PROTOCOL` (`auto`/`telink`/`segment`/`v3`), with
   an `is_iotbt_v3` property and a dispatch branch ordered before `is_iotbt`. Note
   `is_iotbt_segment` had to learn to return `False` for the `v3` override too, otherwise a
   v3 device that auto-detected as segment would silently keep getting segment commands.
3. **No auto-detection.** Override-only, on purpose. See below: the right signal is the
   product ID, and that deserves doing properly rather than as a fourth heuristic.

Brightness note: the `val` byte floors at 1, matching the segment builder, so a dim
`rgb_color` at low brightness cannot round down to 0 and read as "off".

## Bonus: 0xEA 0x81 state frame from this device

Reporter's capture of the response to an `EA 81` state query:

```
EA 81 00 00 3E 0A 23 61 2B 40 F0 <hue> 64 64 00 ...
```

The `<hue>` byte tracks live state, so this is a genuinely readable status frame for this
class. **Byte 4 (`0x3E`) is the product ID, 62** - see the confirmation section at the end of
this document. It was originally logged as unidentified, with battery percent as a guess.

Byte 5 (`0x0A`) matches service-data byte 11 on the same device, i.e. `led_version` under the
realignment. Bytes 6-7 are `0x23` power-on and `0x61` colour mode, matching the standard state
layout.

Still untested: given `64 64` follows the hue byte, the `<hue> 64 64` run is probably the same
packed-hue-high-byte / low-byte / brightness triple as the colour command, which would make
byte 11 the hue *high byte* rather than a whole hue. Nobody has driven the device to an odd
hue and re-read the frame to check.

Full annotated capture (contributor's gist, linked from `DISCOVERIES.md`):
https://gist.github.com/HelloPackets89/f7836b577a714576b206af4ca3574a1f

---

# Caveat surfaced while writing the above: 0xE0 0x14 has two conflicting meanings

Our notes now attribute `E0 14` to two different things:

- **Effect brightness** on IOTBT812: `E0 14 00 <lvl> 01 90 00 01`, lvl 1-4 (table further up
  this document).
- **LED count commit** on IOTBT6BA segment: `E0 14 01 00 00 <leds> <segs> 00`
  (`build_iotbt_segment_led_commit_command`, confirmed byte-for-byte from the samoswall
  capture).

Both are from real captures, so both payloads are real, but at most one of the *labels* can
be generally right. Note the third byte differs (`00` vs `01`), which is the position the
app's v3 templates call `{preview}`. That may be the discriminator, or `{preview}` may simply
not apply to this sub-command. Unresolved; do not rely on either label as the meaning of
`E0 14` in general.


---

# CONFIRMED: bytes 8-9 are the product ID (PR #101 reporter data, 31 August 2026)

The reporter supplied both frames from the same device. The same two-byte value appears in
each, in the field we label "mesh address" in both places:

```
service data (14 byte):  5b 07 08 [xx xx xx xx xx] 00 3e 44 0a 01 01
                                                   ^^^^^ bytes 8-9
0xEA 0x81 state frame:   ea 81 00 00 3e 0a 23 61 2b 40 f0 <hue> 64 64 ...
                                  ^^^^^ bytes 3-4
```

`0x003E` = **62**, and byte 11 of the service data (`0x0a`) equals byte 5 of the state frame
(`0x0a`), so the two frames agree on two adjacent fields, not just one.

Product 62 in `ble_devices.json`, checked against what the device actually does:

| Declared function | Matches observed behaviour? |
|---|---|
| `colour_data_v3` | **yes** - the `E0 01` colour command this PR adds |
| `switch_led_v3` | consistent (the `e001{preview}` power form) |
| `state_upload_v2` (`ea818a8b`) | **yes** - the device answers this query |
| `temp_value_v2` | matches the "RGBWW" in the model name; see below |
| `protocols: common, common1_0, common2_0` | `common2_0` **is** the v3 command family |
| `stateProtocol: ...V1, ...V2` | matches the v2 state frame it returns |

So the device speaks v3 **because of its product ID**, which the vendor app looks up. There is
no advert heuristic to find: the answer was in bytes 8-9 all along, and we were discarding it.

The reporter had independently narrowed `0x3E` down themselves, noting it was constant, present
in the passive advertisement as well as the notification, and therefore "a point for it being a
static device/firmware sub-identifier" rather than the battery level they first guessed. Correct
reasoning; it is the product ID.

## Consequences, and what was done about them (PR #103, shipped in 2.0.1-beta14)

1. **The mislabelled fields are fixed.** `parse_service_data`'s 14-byte branch now reports
   `advertised_product_id` (bytes 8-9), `firmware_ver` (byte 10) and `led_version` (byte 11)
   with their correct meanings, and logs the product ID at info level so bug reports carry
   it. `mesh_address` is kept as an alias for the same value. The clincher for the layout was
   that `parse_manufacturer_data`'s "Format B" branch, in the same file, already reads
   exactly these offsets correctly - the correct layout was in the codebase all along, about
   twelve hundred lines away.
   **Confirmed live on hardware (1 September 2026)**: with the manual override cleared back
   to `auto`, colour works on the ZJ-BBLA-RGBWW, and the device logs
   `advertised_product_id=0x3E (62), fw_ver=68, led_ver=10`. So the relabelling and the
   product-ID detection path are both verified on a real device, not just against stored
   captures.
2. **v3 detection now uses the product ID, not `flags2`.** `IOTBT_V3_PRODUCT_IDS` (currently
   just product 62) drives `is_iotbt_v3`, sourced from the vendor's own device database
   rather than another byte heuristic. `is_iotbt_segment` returns `False` for a known-v3
   product, otherwise a v3 device whose `flags2` bit happened to be set would be routed to
   segment commands, since the segment branch is checked first in the dispatch.
3. **`product_id` still resolves as `0x00` for capability lookup, deliberately.** Honouring
   the real ID there would re-resolve capabilities, and therefore the command family, for
   every IOTBT device at once. Concretely: product 173 resolves to `Symphony_Curtain` with
   `effect_type: SYMPHONY`, which would take IOTBT6BA off the segment path it currently needs
   and works on. Needs hardware to test.
4. **Product 62 is still not in `PRODUCT_CAPABILITIES`,** so the ZJ-BBLA-RGBWW is still
   missing colour temperature it should have: it declares `temp_value_v2` and its model name
   ends in RGBWW, but forced to `product_id = 0x00` it inherits
   `has_ww: False, has_cw: False`. This is the clearest next step and it needs the device.
   Note the name-lookup hit for `62` in const.py is an entry in `SYMPHONY_SCENE_EFFECTS`
   ("Blue Ring"), an effect name, not a product.
5. **The DeviceState2 doc table was wrong the same way** and is corrected in this branch.
   `protocol_docs/17_device_configuration.md` labelled bytes 3-4 of the `0xEA 0x81` response
   "Device mesh address (big-endian, & 0x7FFF)" and byte 5 "Mode". The `& 0x7FFF` mask is
   itself a hint that whoever wrote `DeviceState2.java` was unsure what the field was. The
   parser for that response is not yet updated to expose the product ID from it; the
   advertisement is the more useful source since it needs no connection.

## What this does not settle

- Whether reading the product ID is sufficient to pick the command family in general.
  Product 173 (IOTBT6BA, segment) also declares `colour_data_v3`, yet that device uses the
  segment `0xE1 0x03` command. So the declared function list narrows the family but does not
  fully determine it. Still a far better signal than `flags2`.
- Product 194 (IOTBT812) is in neither database, so a product-ID-driven path needs a sane
  fallback for unknown IDs.

# A fourth variant: IOTBTC68 floor lamp, product 170 / 0xAA (issue #114, 6 November 2026)

## The device

| Field | Value |
|---|---|
| BLE name | IOTBTC68 (RGB+IC and warm white floor lamp) |
| Service data | `80 07 08 65 F0 06 5C 68 00 AA 21 0A 01 07` |
| Product ID (bytes 8-9) | `0x00AA` = **170**, `Symphony_Line` in `const.py`, protocol `symphonyE1` in `ble_devices.json` |
| ble_version / led_version / flags2 | 7 / 10 / `0x07` |

## Why auto-detection failed

`flags2` bit `0x08` is clear, so `is_iotbt_segment_from_flags2` chose Telink. The lamp needs the
segment command set. This is the third device to disagree with the flags2 heuristic. The issue
reply first said `0xAA` was a mesh address; that was wrong, bytes 8-9 are the product ID (see
the CONFIRMED section above).

Reporter's manual override results: `segment` gives colour, brightness, effects and speed. `v3`
gives colour and speed only. `telink` (auto) gives power and speed only.

## Commands (from the Surplife app capture, btsnoop, one action at a time)

| Action | Command |
|---|---|
| Power | `71 23` / `71 24` (the integration's segment path sends `0x3B`; works per the reporter) |
| Static colour | `e1 03 00 14 00 00 14` + 20 x `a1 H S V` |
| Scene | `e1 01 00 64 <scene> 00 01 64 <speed> 00 a1 00 00 00 <n> [a1 H S V] x n` |
| White mode | `e0 01 00 b1 00 00 00 00 <bri 0-100> 00 00 14 00 00` (colour-temperature byte not yet known) |
| State query | `ea 81` |

## `0xEA 0x81` state frame (payload offsets, payload[0] = `0xEA`)

| Byte | Meaning |
|---|---|
| 6 | Power: `0x23` on, `0x24` off |
| 7 | `0x24` static colour, `0x25` white mode or scene |
| 8 | With byte 7 = `0x25`: `0x6F` white mode, otherwise the scene id. `0x01` is ambiguous on its own (scene 1 also reports it), so read byte 7 first |
| 9 | Effect speed 1-100 |
| 11-12 | Hue and saturation as `(hue << 7) \| sat`: hue = byte11 * 2 + (byte12 >> 7), sat = byte12 & 0x7F |
| 13 | Value 0-100 |
| 15 | White-mode brightness 0-100 (reports one less than sent at low levels) |
| 16, 17-18 | Segment count, LEDs per segment (already parsed) |

The colour bytes (11-13) lag by one command, so the integration only logs them. The `FF/16/6E`
values in byte 8 seen in the reporter's first log were remote scene ids, not brightness.

## What was done (branch `fix/iotbt-170-segment`)

- `IOTBT_SEGMENT_PRODUCT_IDS = {170, 173}` in `const.py`; a listed product is segment whatever
  flags2 says. Manual overrides still win and v3 products still return False.
- `protocol.parse_iotbt_segment_state2()`, used only when `is_iotbt_segment`: white brightness
  and scene speed update state; static colour does not.
- Tests: `tests/` (33 passing), built from the capture.

## White mode (issue #114, reporter comment 2026-11-07)

Product 170's Surplife app has no colour-temperature slider. The white button is brightness
only, and the white LEDs are one fixed warm-white channel, so no colour-temperature command
exists to capture. White mode command (cmd_family 0x0a wrapper, same as other IOTBT commands),
seen in the issue #114 btsnoop capture:

`e0 01 00 b1 00 00 00 00 <bri 0x00-0x64> 00 00 14 00 00`

The state frame then shows byte 7 = `0x25`, byte 8 = `0x6F`, byte 15 = brightness.

## Still open

- Scene byte to effect name: several `IOTBT_SEGMENT_EFFECT_SCENES` entries share a scene byte.
- Layout only verified on this lamp; no IOTBT6BA `EA 81` frame checked.

---

# A fifth variant: the E0 01 string-light family (issues #126 and #130, PR #129, November 2026)

Full command and state layout: `protocol_docs/10_device_specific.md`, section
"IOTBT E0 01 string lights". Summary of what matters for variant detection:

| Product | Device | flags2 | Heuristic would pick | Status |
|---|---|---|---|---|
| 197 (0xC5) | Minetom / Aurelux string lights, IOTBT6E0, firmware 0x08 | `0x2A` | segment (wrong) | Confirmed, 2.0.1-beta25 |
| 197 (0xC5) | Surplife-app string lights, IOTBT26B / IOTBT499, firmware 43 | `0x07` | Telink (wrong) | Confirmed, 2.0.1-beta26 |
| 100 (0x64) | Surplife-app Christmas string lights | `0x05` | Telink (wrong) | Confirmed, 2.0.1-beta26 |
| 253 (0xFD) | Surplife Christmas tree star, IOTBTAF1, firmware 0x07 | not captured | unknown | Confirmed, 2.0.1-beta27 (27 of 42 scenes) |

- flags2 is useless for this family: the same product ID appears with bit `0x08` set
  and clear. Routing is by advertised product ID (`const.IOTBT_E0_PRODUCT_IDS`), checked
  before the segment and v3 product lists and before the flags2 heuristic. A manual
  telink / segment / v3 override still wins.
- None of these product IDs is in the vendor `ble_devices.json`.
- Product 253 was added without a capture, on the strength of the `EA 81` state layout
  and the ignored `E0 02` effects (see `DISCOVERIES.md`). A tester on 2.0.1-beta27
  confirmed `E0 01 00 23/24` power, `C1` colour, brightness and 27 of the 42 `E1 21`
  scenes. The 15 failures are the scenes with fx >= `0x19`, an engine set the star does
  not have; they are hidden for 253 by `const.IOTBT_E0_MAX_FX_BY_PRODUCT`.

## Still open for this family

- Parse the `EA 81` state reply (mode byte differs: `0x24`/`0x25` on 197 and 253,
  `0xA3`/`0x71` on 100).
- Speed on a running `E1 21` scene: byte 8 follows the slider (1-100 direct) since
  2.0.1-beta29, unconfirmed by eye.
- Brightness on a running `E1 21` scene: byte 3 follows the slider since 2.0.1-beta28,
  unconfirmed by eye. The `EA 81` reply does not reflect remote dimming. Asked on #130.
- The 5 `EC 07` multi-colour presets.
