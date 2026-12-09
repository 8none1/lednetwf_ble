# Command audit backlog (December 2026)

What the 5 December 2026 command audit found that 3.0.1 does **not** fix, and what was decided for each item.
No GitHub issues were opened for these: this file is the record.

Full report, with evidence and proposed fixes for every ID:
`/home/will/source/jadx/projects/lednetwf/analysis/COMMAND_AUDIT.md` (outside the repo, next to the ZENGGE decompile).
IDs below match that report. "Needs capture" means: do nothing until a user log or HCI capture from that product confirms it.

## Fixed in 3.0.1 (for reference)

H1 LedType names per product, M1/M2 0x63 reply and music 30/10, M3 (LED settings hidden on 0xA1), M4 0x33 colour order,
M6 SIMPLE advert speed, M9 0x56/0x80 Sound Reactive N, M11 music sensitivity, M12 segment scene preset speed,
M15 E1 05 on v3, M19 single-white CCT, M23 v7 light stored as 0x00, `classic_effects-10` speed floor 1,
`classic_effects-11` speed reset to 50, `iotbt_e0-music195`, `iotbt_segment-hsv-rounding`, `state_parsing-v1_1-cct-lamps`,
`led_settings-ring-query` (0x1D only), `led_settings-ring-parse-16bit`, `led_settings-01-63-prefix`, `adverts_routing-03`,
`inline_probe_restore_family`, debug logging for M18 and for writes longer than the MTU.
Check the 3.0.1 PR for anything an implementer dropped on re-checking.

Known leftovers from the 3.0.1 reviews:
- `convert_speed_from_inverted_31` still floors at 1%, so a stored 0% reads back as 1% and is then sent as 0x1E, not 0x1F. Changing the floor changes every inverted product's read-back; leave unless reported.
- 0x33 colour order is read only from a static-mode 0x81 reply. If the light is running an effect the order is not sent, and a warning says so.
- Ring/FillLight: a 16-bit LED count is read but capped at 255, because the `62 00 cnt` write and the form hold one byte.
- A3-A9 RGBW firmware (`01 63` replies) still gets the `m(false)` IC names; the app uses the 7-entry `m(true)` table (`ue/i.java:196-205`).
- The MTU debug line shows 23 on most BlueZ hosts (bleak does not acquire the MTU), so it only tells something on other backends.

## Deferred to a beta (worth doing, needs hardware confirmation)

| ID | What | Why deferred |
|---|---|---|
| M16 `state_parsing-simple-white-readback` | SIMPLE RGBW/RGBCW white mode read from byte 4, which is colour order + wiring | **Done** for RGBCW bulbs 0x35, 0x0E, 0x1E, 0x29, 0x3B after the issue #106 capture (6 December 2026, `RGBCW_BULB_STATE_PRODUCT_IDS`). The RGBW products (4, 32, 37, 38, 68, 84) and controllers 0x06/0x07 are unchanged. |
| M17 `state_parsing-cct-products` | CCT-only products never read back colour temperature; brightness from wrong bytes | Same: capture first |
| `adverts_routing-15` | Format B advert white read as percentages instead of WW/CW levels | V1 products only, after one capture |
| M18 `state_parsing-a1-u16-mode` | 0xA1 mode is 16 bits (bytes 3-4) | 3.0.1 logs the raw bytes; decide from a user log |
| M3 full fix | 0xA1 LED settings: 13-byte `62` write with IC timing table, 12-byte reply | 3.0.1 only hides the settings on 161 |
| Segment colour read-back | Apply `EA 81` colour on the segment family with the E0 01 rule (drop the frame within 2 s of our own command) | The rule is new on E0 01; see how it behaves there first. Doc 08 |
| Advert colour on IOTBT lights (#166) | Decode colour, mode, scene and speed from IOTBT adverts; today only power is read | In PR (not merged), branch `feat/166-advert-state`: the apps' rules (no advert state while connected, skip an advert equal to the last one) plus 60 s after a disconnect and 5 s after a command; V2 state through the `EA 81` parser. Still needs a capture showing whether adverts lag. Tracked in issue #166 |

## Missing features (decisions, 5 December 2026)

| # | Feature | Decision |
|---|---|---|
| 1 | Native transitions (fade field already in 3B/E0 01 builders) | Yes, as a config option, not a UI switch |
| 3 | Standalone brightness `3B 01` for ~40 products | Yes, beta only; keep the #99 rule |
| 4 | Per-segment colours on the segment family via `set_zones` + E1 03 | Yes, beta |
| 5 | Colour temperature on 62, segment lamps with a white tab, 0xA3/A4/A6, RGBW curtains | Yes, after a capture |
| 7 | Fuller state read-back (E0 family EA 81 speed/HSV/CCT, mic state) | E0 01 part done 6 December 2026 for 197, 253, 100 (colour, scene speed, scene/preset running; stale-reply rule in doc 08). CCT, mic state and the other products still open |
| 10 | Candle on more products via `E0 03` | No for now: Candle Mode already exists on 0x08/0x3C/0x54/0x5B; E0 03 needs a capture |
| 2 | Power-on behaviour (E0 0B / E0 0C) | Not now: low value |
| 6 | Device-side sleep timer | No |
| 8, 9, 11-23 | Version-based state query, E0 02 preset IDs, E4 11 speed-only, more mic products, IC type/wiring for E1/E0, colour order on more products, RGBW/RGBWW modes, product DB v43, custom dynamic effects, scene parameters, curtain extras | Not decided; pick up case by case when a user asks |
| 24 | Phone-mic streaming, device timers, carousels, file transfer, curtain DIY/text | Won't do |

## Needs capture before any change

| ID | What |
|---|---|
| `EC 01` on 253 / 514 | Static multi-colour (`buildP3StaticColorfulCmd`), the app's colourful tab. Not implemented |
| `EC 07` on 203 / 231 / 232 / 2456 | Dazzle's database gives these `p3_random_colorful`; ZENGGE sends `EC 07` on 134 and 197 only, which is all the integration offers |
| M5 | LEDnetWF-named 170-173, 83, 86 get legacy Symphony commands; both apps use E1/E0 (or E2) |
| M7 `classic_effects-02` | E0 02 IDs 37-56 on classic SIMPLE v3; app uses 1-36 RGB, 37-44 CCT |
| M8 `classic_effects-06` | 0x54 gets Candle Mode and 0x38 effects its DB row does not declare |
| M10 `music-02` | Mini mic controllers at LED v3+ get `73`, app sends `E0 10` |
| M13 | rgb_w_mix / rgb_cw_mix segment products get E1 03 / E1 01; Dazzle sends E1 22 / E1 21 |
| M14 | `set_zones` sends EC 13 even when device-state version < 6; apps send E1 23 there |
| M20, M21 | 0x31 9-byte colour fallback; 0xA2 `46` colour template |
| M22 | 0x71 power sends the JSON form `71 23/24 0F cks`; app pages send bare `71 23/24` |
| `classic_effects-04` | 0x56/0x80 effect IDs <= 10 read back as Static Effect N |
| `classic_effects-07` | Candle always `39`; Dazzle sends only `E0 03` for candle_data_v2 products |
| `iotbt_e0-colour-voicecontrolpage` | 87/195 get C1 with a 200 ms fade; app sends A1 with no fade |
| #160 IC type 52 | IOTBT279 (0xAA, ble 7, led 12, fw 89) reports `EA 81` byte 16 = 52 (confirmed by the reporter on 3.0.1). No IC table we hold names 52, and 0xAA falls back to the `LedType` names. Find which table the app uses for this value before adding a name or offering IC type writes on 0xAA |

## Won't fix (decided)

| ID | Why |
|---|---|
| `classic_effects-05` | SYMPHONY fallback names for unknown products: not worth it |
| `template-noncontig`, `template-setonline`, `template-opcode-ignored` | Latent; no current template needs them. Fix only if a template-built write fails |
| `transport-no-fragment`, `iotbt_e0-no-fragmentation` | No failures seen; the stack's MTU covers the longest write (232 B). 3.0.1 logs oversize writes |
| `transport-v1-write`, M25 | v1 header / segmented notifications: only if a ble_version >= 8 device misbehaves |
| `seq-no-reset`, `json-code-nonzero`, `classic_effects-12`, `classic_effects-20`, `state_parsing-settled-1-masked` | No user impact |

## Home Assistant integration audit (7 December 2026, after #168)

Issue #168 found that the device info carried no Bluetooth connection, so the lights showed as unknown devices on
HA's Bluetooth map. A follow-up audit compared the integration with HA's Bluetooth integrations (led_ble,
yalexs_ble) and the quality scale rules. Fixed in PR #169 (#168) and PR #170:

- Setup retries (`ConfigEntryNotReady`) for a product-0x00 light with no stored advert.
- Entity callbacks registered in `async_added_to_hass` (disabled entities wrote state with `hass` unset).
- Advert callback: `connectable=False` and an explicit `ACTIVE` mode (`BluetoothChange.ADVERTISEMENT` had been
  passed as the scanning mode).
- Link closed on `EVENT_HOMEASSISTANT_STOP`.
- Model and firmware learnt after setup pushed to the device registry.
- Diagnostics download.
- Polling only while the state is unknown.
- Entity names from translation keys (de, es, fr, pt).
- Firmware number from manufacturer data, plus the v6 high bits in both forms (was `adverts_routing-07`).
- Repairs notice for an entry made by 1.x (`model` in the data, no product ID key), cleared when the entry is
  deleted.

Decided against (Will, 7 December 2026):

| Finding | Why |
|---|---|
| Lights never go unavailable once seen | Intended. A light that is briefly out of range must stay controllable. |
| Failed commands return success to HA | Intended. Bluetooth is unreliable; an error on every missed write would be noise. |
| Background light "unavailable" when no static effect runs | Intended. Staying available and rejecting `turn_on` trades one oddity for another. |
| Migrating 1.x entries | Not possible. 1.x `model` is the first manufacturer-data byte, not a product ID, so the old data does not say what the light is. A Repairs notice tells the user to delete and re-add instead (3.0.2). |

Not done, not yet discussed:

- Translations: de, es, fr and pt each lack about 26 newer keys (HA falls back to
  English), and `chef.json` is not a language HA loads.

Released: #169 and #170 in 3.0.2-beta3; #171 (1.x Repairs notice) and #167 (advert freshness rules, #166) in
3.0.2-beta4 (7 December 2026). The #166 remote test (state change by remote while HA is not connected) is still
open.

Why these went unnoticed: the tests stub Home Assistant and cover only protocol and state logic, and CI runs only
hassfest and HACS validation. Nothing loads an entry or checks the registries.

## Other low risks, no action unless a report points here

`power_brightness-bright-not-version-checked`, `colour_white_cct-9`, `colour_white_cct-14`, `inline_colour31_template_vs_builder`,
`classic_effects-08`, `music-04`, `music-05`, `music-15` (`music-07` is in the #166 PR), `led_settings-a1-query-conflict`, `led_settings-limits`,
`iotbt_telink_v3-v3-fw-gate`, `iotbt_e0-zones-voicecontrolpage`, `iotbt_e0-smear-byte2`, `iotbt_e0-cmd-family`,
`state_parsing-no-checksum`, `state_parsing-dimmer-mode-test`, `state_parsing-unknown-product-default`, M24 `adverts_routing-02`,
`adverts_routing-05`, `adverts_routing-06`, `adverts_routing-09`, `adverts_routing-10`.
See the report for the one-line fix proposed for each.
