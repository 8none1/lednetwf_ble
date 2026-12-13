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

## After 4.0.0-beta8 (issues #184, #190, #191)

Three issues were fixed and shipped in 4.0.0-beta8, then followed up through beta13. **#184 and #190 are closed**
(13 December 2026) and #191 is confirmed on the reporter's hardware. What follows is the reasoning behind each,
so a later session does not reopen a question that was already answered, or retry an approach that was already
measured and dropped.

### 1. Ceiling lamp (product 61): one light entity or two? **Decided: keep one.**

The lamp has a white centre panel and an RGB ring. The question raised was whether to expose them as two light
entities instead of one.

Facts, all from the issue #184 owner's log and confirmed by them on hardware **[device]**:

- The two halves **can be lit at once**. `E0 1A 00 02 23 23` gives a white panel and a coloured ring together, and the
  frame then reads byte 10 `0x5A` ("colorWithcct") with byte 16 `0x03`. This lamp is **not** a normal
  white-or-colour light, whatever the colour commands suggest.
- The two **colour commands are** mutually exclusive: `3B A1` lights the ring and drops the panel, `3B B1` lights the
  panel and drops the ring. So nothing a user does through ordinary light controls reaches the both-on state.
  `E0 1A`, i.e. `lednetwf_ble.set_channel_power`, is the only route to it.
- `E0 1A` relights a half at its stored colour, because the lamp keeps both halves' settings while they are off.

What two entities would fix: the two "which half owns the colour mode" rules in `_parse_device_state2_response`,
both of which only run when both halves are lit.

What two entities would **not** fix: the transitional frame. A `3B B1` is followed by about 2.6 s of frames claiming
both halves are on, so a separate ring entity would still briefly report itself lit when it is not.

Why one entity won, 12 December 2026:

- The both-on state is only reachable by deliberately calling an action. Nobody lands in it by accident, and the
  user who wants it has `set_channel_power` plus the `main_light_on` and `secondary_light_on` attributes.
- Splitting changes entity IDs and breaks the owner's dashboards, automations and scenes.
- Every colour change while both are lit would become two writes: the colour, then `E0 1A 00 02 23 00` to put the
  other half back.
- It is a structural change to a lamp nobody on the project owns, on the evidence of one reporter.

**Asked and answered, 12 December 2026.** The owner was asked whether both halves lit is their normal setting.
It is not: "mostly the ring alone, as mood lighting during movies... The disc alone is used occasionally... Both at
the same time is rare, so it was mainly to test the mechanism." So the state the colour-mode rules exist for is
the rare one, and the decision to keep a single entity is on firmer ground than when it was taken.

They also built a template select (Off / Disc / Ring / Both) on `set_channel_power` plus the two attributes, and
report it works on both lamps, which says the current API is sufficient from inside Home Assistant.

**The one surviving argument was withdrawn, 13 December 2026, and issue #184 is closed.** Voice control of the
ring alone was the single functional gap a one-entity design could not express. The owner has since said it "isn't
important enough to justify adding it to the integration": they would build two template switches on
`set_channel_power` themselves if they ever needed one, and Alexa already drives the lamps through the Briturn
cloud today.

So there is now **no open argument for splitting product 61**, and no reason to build the two `switch` entities
that were proposed as the cheaper alternative. Do not build either on the strength of this issue alone. A second
reporter asking for the same thing would be a new case; this one is settled.

If a second reporter ever makes the case, `LEDNetWFBackgroundLight` in `light.py` is the working precedent for a
second light entity on one device, and the open protocol question is what the whole-lamp power byte does when both
channels go off: the log never shows `pwr=23` with `ch=00`, so whether both-off reports the lamp as off is unknown.

### 1b. Issue #190: touch handling on the paint card. **Closed 13 December 2026, confirmed on iOS**

Closed by the reporter after testing 4.0.0-beta13 in both the Home Assistant iOS app and Safari on iOS: the
toolbar stays in view and the two-finger tap swaps mode. That is the first confirmation on WebKit, and it matters
because every measurement below is Blink-only. Three things were wrong in beta9 and all three are fixed:

- The sticky toolbar was **working**, and pinning the toolbar to viewport y=0, which is where Home Assistant's own
  `position: fixed` app header already sits. Measured on a real dashboard at 390x844: toolbar top 0, header bottom
  56, so the toolbar was completely hidden from the moment the card's top scrolled off. Fixed with
  `top: calc(var(--header-height, 56px) + var(--safe-area-inset-top, 0px))`, verified in the browser to pin at 56.
  `--header-height: 56px` is defined in the built frontend, so the fallback is only a safety net.
  Two theories were raised and both are **wrong**: `container-type: inline-size` on `ha-card` does not confine
  sticky or fixed (checked in Blink and WebKit), and the containing block is `div.body`, which is tall enough.
- Sharing one surface between painting and scrolling was tried in beta11 and **dropped in beta12**. See below.
- A two-finger tap on an unlocked grid painted the LEDs under both fingers, fixed after beta13. See below.

Why the first move is the only chance: iOS commits a touch to the scroller when it handles the **first**
`touchmove`, not at touchdown, and WebKit PR #2785 (July 2022) added layout tests showing a non-passive listener
that spends 100 ms before calling `preventDefault()` on move one still stops the scroll. After a scroll starts it
cannot be taken back: `touchmove` goes `cancelable: false` (WebKit bug 141456), Pointer Events 3 S4.1.3.1 says
pointer events cannot suppress panning, and a `touch-action` change is ignored from touchdown onwards. So the
listener must be non-passive, registered once at build time, and must veto move one.

**Measured in Chromium with synthetic touch** (`Input.dispatchTouchEvent` over CDP; Playwright cannot drive touch
through WebKit, so this is Blink only):

| first `touchmove` | result |
|---|---|
| `preventDefault()` immediately | nothing scrolls |
| finger still 400 ms, then `preventDefault()` | nothing scrolls |
| first move skipped, veto on the second | page scrolls 356 px, later moves `cancelable: false` |

So `preventDefault()` **does** beat an explicit `touch-action: pan-y`, settling the question the research left open.
But it only works on the first move, and the gesture is unrecoverable afterwards. That makes hold-to-paint
unreliable in principle: it wins only if **no** `touchmove` fires at all while the finger rests, and a finger on
glass twitches. The repo owner's own device confirmed it, holding for a second and still scrolling.

**Do not try to share the surface again.** The dead ends are: a noise floor that skips small first moves (spends
the one chance), flipping `touch-action` mid-gesture (ignored from touchdown, PE3 S8.2), and deciding from
`pointercancel` (arrives after the scroll is running).

beta12 therefore has two modes, `touch-action: none` for painting and `pan-y` for scrolling, with a **two-finger
tap** on the grid to swap.

**Two fingers do paint**, which beta12 and beta13 both got wrong: a browser fires `pointerdown` before
`touchstart`, so by the time `_onTouchStart` sees the second finger, finger one has already painted and finger
two is about to. `_onPointerDown` now spots a second **touch** pointer arriving during a live stroke, calls
`_abortStroke()` and paints nothing. Undo is free because `_set` only schedules the send (`SEND_DELAY_MS`), so
dropping the entry from `_pending` restores the old colour on screen as well as off the wire. A mouse is
unaffected, because `pointerType` decides rather than the presence of a live stroke. Checked in
`tools/check_paint_card.js`, which drives the real event order rather than the convenient one.

A single double-tap was considered and rejected: `SEND_DELAY_MS` is 80 ms and a double-tap window is ~300 ms, so the
first tap would already have reached the light and left a stray LED.

Also fixed: `_columns()` ignored group headings when sizing the grid to 55% of screen height, so a card with
groups came out taller than intended, which is what made the toolbar scroll out of reach in the first place.

**One thing left open, deliberately.** With the toolbar now staying in view, the reporter called the two-finger
tap "more of a bonus than necessary", so the card carries three ways to do one job: the Lock button, the gesture
and the hint line under the toolbar. Worth thinning after 4.0.0 is out, on more than one person's phone.

### 2. Issue #191: the point count is **settled**. Confirmed on the reporter's hardware

4.0.0-beta8 made `set_zones` fill `e0_zone_count`, the count the controller reports in `EA 81` bytes 25-26. The
open doubt was that the reporter's 150-bulb C9 string and his 500-LED string appeared to have **both** received 50
entries from the Aurelux app, which would be a coincidence if 50 were a per-LED count.

On 12 December he confirmed on beta9 that the two controllers report **different** counts: the C9 string (IOTBTDC2)
50, the 500-LED string (IOTBT55B) 25. The apparent 50/50 was his own misreading of the original capture. So the
count is read from the controller and is a **zone** count, not a bulb count: 3 bulbs per zone on one string, 20
LEDs per zone on the other. All six of his test patterns pass on both strings and an all-black pattern now
extinguishes both, which it never did before.

Two things that follow:

- **Write acknowledgements are not needed.** They were one of his three original changes. beta9 fixes the fault
  without them, so the `waitGattResponse = false` reading stands.
- **Segmentation is confirmed on the worst case available**, MTU 23: a 364-byte frame in 3 packets.

Still open: `led_count` is a misleading name on this family now, since a 500-LED string shows 25. Renaming it to a
zone count is a breaking change for anyone templating on the attribute, so it is for after 4.0.0, not before.

4.0.0-beta10 extends the same fill to the seven animated effects, which beta8 left sending the raw palette. See
DISCOVERIES.md for the asm chain. Unlike the static fault, no animated symptom has been observed: the change is
there because the app makes no distinction between the eight effects, and the reporter's dark-conditions retest is
the only thing that could show a symptom.

Write-with-response, the reporter's third change, was deliberately left out: `buildBleCommand` hard-codes
`waitGattResponse = false` (libapp `0x250fb64`). `_send_command_segmented` already takes `with_response`, so it is a
one-line A/B if the entry count turns out not to be the whole story.

### 3. Paint card screenshots: all retaken

Every image that showed the toolbar was retaken for the beta8/beta9 card. `paint-add-card.png` is the Add card
dialog and never showed the toolbar, so it was left alone.

Two scripts, in the repo this time, because the first version of the capture script lived only in a session
scratchpad and was lost, then written again from scratch:

- `tools/capture_card_screenshots.py` only reads. It applies the group headings with the card's own `setConfig`
  in the browser, so the dashboard it points at is never written to, and it prints a line confirming that.
- `tools/record_card_demo.py` **drives the light**: it repaints to record the GIF and plays an effect for
  `paint-effect-bar.png`, then restores the picture and switches the light off in a finally block. Set its
  `RESTORE_PATTERN` to the light's current picture before running it.

Worth knowing for next time: the old `paint-demo.gif` had the light's friendly name in it, which was a child's
name, in a public README. Both scripts now override the card title for that reason.

### 4. Paint card groups are configuration only, with no UI

Groups are set in the card's YAML, as issue #190 asked for. There is no way to select LEDs on the grid and name
them: the card editor's `groups` field is an `object` selector, which Home Assistant renders as a YAML box. The
**Groups** button only appears once the config has groups, so a card without them looks unchanged. **Lock** is
shown on every paint card, which makes it the quick test for whether a browser is still serving the cached old
JS. If a group-building UI is ever wanted, it is a separate piece of work and nobody has asked for it.

### 5. Issue #190: saved patterns were declined, with reasons

Groups and the scroll lock shipped. "Save patterns as custom effects" was answered on the issue rather than built:
the card's **Copy automation** button already exports a whole picture, and a named script is where it goes. The
reasons given were that a picture only makes sense at the LED count it was painted at while an effect name is just a
string, that an automation naming a saved pattern would break silently where a missing script is reported, and that
`.storage` is not editable, comparable or shareable. Do not reopen this without a new argument.
