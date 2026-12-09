# Effect Names Reference

**Updated**: 5 December 2026

This document lists the effect names Home Assistant shows for each device type, and, further down, the Symphony effect names from the old Zengge Android app.

The tables in the first part are generated from `const.py` and `protocol.py`. Automations refer to effects by name, so existing names are never changed.

## Effect lists by device type

| Effect type | Effects in Home Assistant | Source of the names |
|---|---|---|
| `SIMPLE` | 20 named effects, IDs 37-56 (plus "Sound Reactive" and "Candle Mode" on products that have them) | Old Zengge app. List in [06_effect_commands.md](06_effect_commands.md). |
| `SYMPHONY` controllers (0xA1-0xAD) | "Solid Color" and "Static Effect 2" to "Static Effect 10", then "Effect 1" to "Effect 100" | Numbered. The app's Function Mode effects have no names. |
| `SYMPHONY` strips (0x56, 0x80) | "Static Effect 2" to "Static Effect 10", "Effect 1" to "Effect 99", "Sound Reactive 1" to "Sound Reactive 15", "Cycle Modes" | Numbered |
| `ADDRESSABLE_0x53` ring lights | 113 named effects and "Cycle Through All Modes" | v1 integration (`const.ADDRESSABLE_0x53_EFFECTS`) |
| `IOTBT` curtain-light set and v3 | "Effect 1" to "Effect 12" (to "Effect 17" on product 194), and 8 music modes "Music 1, 2, 3, 4, 7, 8, 12, 13" | Numbered. Product 73 instead has the app's own 17 names ("Auto", "C1 Steady on", ...) and its 10 device-mic music modes ("Music C1 Twinkle", ...), see [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md#dual-colour-lights-product-73) |
| `IOTBT_SEGMENT` | **77 scenes and 26 music modes** | Vendor app, see below |
| `IOTBT_E0` string lights | **82 scenes and 9 music modes**, fewer on products 224, 231, 232 and 253. Products 87, 88, 100 and 195 have their own list of up to 43 scenes and 8 music modes. Product 253 has 10 music modes of its own. | Vendor apps, see below |

The Symphony Scene (1-44) and Build (1-300) names in the second part of this document are **not** used by the integration: Symphony controllers are sent `42` Function Mode effects, which are numbered 1-100.

## IOTBT segment family: 77 scenes (`E1 01`)

`const.IOTBT_SEGMENT_EFFECTS`. IDs 1-46 were captured from the Surplife app (issues #83, #139). IDs 47-77 come from the vendor app's preset table and have not been captured from a device. The ID is the position in the list, not a byte on the wire. Names are the app's, in title case without apostrophes.

| ID | Name | ID | Name | ID | Name |
|---|---|---|---|---|---|
| 1 | Game | 27 | Halloween 1 | 53 | Sunshine |
| 2 | Party | 28 | Halloween 2 | 54 | Starlit Sky |
| 3 | Trend | 29 | Valentines Day | 55 | Turkey Party |
| 4 | Sports | 30 | Thanksgiving | 56 | Pitchfork Music 1 |
| 5 | Holiday | 31 | Mothers Day | 57 | Pitchfork Music 2 |
| 6 | Dating | 32 | Forest Day | 58 | St Patricks Day |
| 7 | Meditation | 33 | Fathers Day | 59 | Pancake Day |
| 8 | Work | 34 | New Year | 60 | Carnival |
| 9 | Birthday | 35 | Childrens Day | 61 | Pumpkin Festival |
| 10 | Dinner | 36 | Easter | 62 | Puppet Festival |
| 11 | Iceland Blue | 37 | Summer Idyll | 63 | Easter Eggs |
| 12 | Glacier Express | 38 | Sea Dream | 64 | Candy Cane |
| 13 | Firefly Night | 39 | Love And Dreams | 65 | Carnival Day |
| 14 | Green Grass | 40 | Spring Fishing | 66 | The Spring Festival |
| 15 | Northern Lights | 41 | Neon World | 67 | Go Home |
| 16 | Dream Meteor | 42 | Dreamland | 68 | Inverted Image |
| 17 | Early Spring | 43 | Summer Wind | 69 | City Noise |
| 18 | Late Autumn | 44 | Planet Journey | 70 | Coffee Time |
| 19 | Midnight City | 45 | Warning | 71 | Tipsy |
| 20 | Volcanic Eruption | 46 | Color Collision | 72 | Secret Corner |
| 21 | Starry Night Sky | 47 | Coffee Around | 73 | Fireworks On Earth |
| 22 | Lightning And Thunder | 48 | Alice In Wonderland | 74 | Visual Feast |
| 23 | Meteor Shower | 49 | Disneyland | 75 | Wall Lamp |
| 24 | Dream Fireworks | 50 | Star Of Ocean | 76 | Market |
| 25 | Christmas 1 | 51 | Lighting Ceremony | 77 | Graffiti Wall |
| 26 | Christmas 2 | 52 | Angel |  |  |

## IOTBT segment family: 26 music modes (`E1 05`)

`const.IOTBT_SEGMENT_MUSIC_EFFECTS`. The number is the wire value of the music type. The eight modes that existed before 2.0.1-beta33 keep their plain "Music N" names. Only those eight have been seen on a device.

| ID | Name | ID | Name | ID | Name |
|---|---|---|---|---|---|
| 1 | Music 1 | 10 | Music 10 (Drums) | 19 | Music 19 (Colorful Flashes) |
| 2 | Music 2 | 11 | Music 11 (Flicker) | 20 | Music 20 (Static Colorful Strobe) |
| 3 | Music 3 | 12 | Music 12 | 21 | Music 21 (Colorful Twinkling Stars) |
| 4 | Music 4 | 13 | Music 13 | 22 | Music 22 (Flowing Color Strobe) |
| 5 | Music 5 (Star Burst) | 14 | Music 14 (Change Color) | 23 | Music 23 (Flowing Between) |
| 6 | Music 6 (Stroboscopic) | 15 | Music 15 (Meteor Fireworks) | 24 | Music 24 (Single Color Flashes) |
| 7 | Music 7 | 16 | Music 16 (Gradient Meteor Fireworks) | 25 | Music 25 (Flowing Color Strobe Fixed) |
| 8 | Music 8 | 17 | Music 17 (Bridge Fireworks) | 26 | Music 26 (Colorful Twinkling Stars Fixed) |
| 9 | Music 9 (Brightness Change) | 18 | Music 18 (Monkey Fireworks) |  |  |

The curtain-light set and v3 families are offered modes 1, 2, 3, 4, 7, 8, 12 and 13 only, as "Music N".

## IOTBT E0 01 string lights: 82 scenes (`E1 21`)

`const.IOTBT_E0_EFFECTS`. IDs 1-42 are the Aurelux app's list, captured on product 197 (issue #126). IDs 43-82 are the scenes the Dazzle Bright app has on top of those, built from that app's scene data and not captured from a device.

| ID | Name | ID | Name | ID | Name |
|---|---|---|---|---|---|
| 1 | Christmas 1 | 29 | Journey to the Planet | 57 | Trend |
| 2 | Christmas 2 | 30 | Dynamic Rhythm | 58 | Holiday |
| 3 | Christmas 3 | 31 | Champagne Party | 59 | Bonfire Party |
| 4 | Halloween 1 | 32 | Movie Night | 60 | Neon world |
| 5 | Halloween 2 | 33 | Astral Summit | 61 | Candlelight Dinner |
| 6 | Halloween 3 | 34 | Star Shining | 62 | Confession Surprise |
| 7 | Valentine's Day | 35 | Meteoric Crest | 63 | Dating |
| 8 | Thanksgiving | 36 | Dynamic Flow Line | 64 | Wedding Vow |
| 9 | Mother's Day | 37 | Science | 65 | Music Box Beats |
| 10 | Father's Day | 38 | Midnight City | 66 | Rose Petal |
| 11 | Forest Day | 39 | Advertising | 67 | Garden Picnic |
| 12 | New Year | 40 | Fireworks Festival | 68 | Night Lamp |
| 13 | Children's Day | 41 | Rainbow Water | 69 | Sunlight |
| 14 | Easter | 42 | Quality Stroke | 70 | Cozy |
| 15 | Birthday | 43 | Late autumn | 71 | Sports |
| 16 | St. Patrick's Day | 44 | Sea Wave | 72 | Work |
| 17 | Pumpkin Festival | 45 | Iceland Blue | 73 | Dinner |
| 18 | Puppet Festival | 46 | Glacier Express | 74 | Patio |
| 19 | Easter Eggs | 47 | Night of fireflies | 75 | Night View |
| 20 | Candy Cane | 48 | Green Meadow | 76 | Cloakroom |
| 21 | Carnival | 49 | Northern Lights | 77 | Rest |
| 22 | Lemon Festival | 50 | Fantasy Meteor | 78 | Read |
| 23 | Beer Festival | 51 | Early spring | 79 | Outdoor Lighting |
| 24 | Midsummer Festival | 52 | Volcanic Eruption | 80 | Childlike |
| 25 | Meteor Shower | 53 | Starry night sky | 81 | Camping |
| 26 | Fantasy Fireworks | 54 | Thunder and lightning | 82 | Meditation |
| 27 | Summer Wind | 55 | Game |  |  |
| 28 | Moonlight | 56 | Party |  |  |

IDs 83-118 are the scenes of the vendor app's `voiceControlPage` list (`SymphonyControl.defaultList`) that are not byte-identical to one of 1-82. Only products 87, 88, 100 and 195 are offered them. Names are the app's; three carry a suffix to stay unique (108, 110, 111).

| ID | Name | ID | Name | ID | Name |
|---|---|---|---|---|---|
| 83 | Candlelight | 95 | Colorful shooting stars | 107 | Gorgeous |
| 84 | Christmas | 96 | Building Blocks | 108 | Warmth (Cozy) |
| 85 | Colorful jump | 97 | Future | 109 | Halloween |
| 86 | Dynamic | 98 | Dream realm | 110 | Halloween 2 (Filling Breathe) |
| 87 | Colorful gradient | 99 | Colorful | 111 | Halloween 3 (Interval) |
| 88 | Dreamlike | 100 | Warning | 112 | Frightened |
| 89 | Colorful strobe | 101 | Christmas tree | 113 | Accumulation |
| 90 | Firefly | 102 | Warmth | 114 | Time Travel |
| 91 | Stars | 103 | Falling snow | 115 | Tunnel |
| 92 | Sparkling | 104 | Sublimation | 116 | Shine |
| 93 | Blossom | 105 | Collision | 117 | Flow |
| 94 | Fireworks | 106 | Segmentation | 118 | Spark |

Per-product lists (`protocol.iotbt_e0_hidden_scenes`):

| Product | Scenes shown | Hidden IDs | Reason |
|---|---|---|---|
| 253 (tree star) | 55 | 2, 6, 7, 8, 9, 10, 12, 16, 18, 23, 29, 32, 37, 38, 40, 48, 53, 55, 56, 58, 59, 67, 69, 71, 73, 77, 80 | The star has no animation engine above `0x16` (issue #130) |
| 224 | 79 | 15, 54, 76 | The app drops engines 1, 3, 7 and 16 for this product |
| 231, 232 | 73 | 16, 17, 18, 19, 20, 21, 22, 23, 24 | These products have their own scene table in the app. The table has no entry for the Aurelux-only scenes. The 73 names shown are sent with that table's payloads. |
| 100 | 40 | all of 1-82 except 5, 11, 15, 37, 41, 42, 57; and 94, 103, 104 | The app's `voiceControlPage` list. The seven IDs kept from 1-82 are byte-identical to scenes of that list. Below LED version 2 also 37, 116, 117, 118 (36 shown). |
| 195 | 24 | as product 100, and 37, 41, 42, 57, 95, 96, 105, 106, 108, 109, 111, 112, 113, 114, 115, 117 | The same list less the 18 engines the app removes for this product. Below LED version 2 also 116, 118 (22 shown). |
| 87, 88 | 43 | all of 1-82 except 5, 11, 15, 37, 41, 42, 57 | The same list at other speeds, with Fireworks, Falling snow and Sublimation. Below LED version 2 also 37, 116, 117, 118 (39 shown). |
| all others | 82 | 83-118 | |

Since the release after 2.0.1-beta35 products 87, 88, 100 and 195 are no longer offered the other 75 names of 1-82. The names kept are Halloween 2, Forest Day, Birthday, Science, Rainbow Water, Quality Stroke and Trend.

## IOTBT E0 01 string lights: 9 music modes (`EC 03`)

`const.IOTBT_E0_MUSIC_EFFECTS`. Not offered to products 87, 88, 100, 195, 253 and 514, which use `E1 24` in the app. Not yet confirmed on a device.

| ID | Name | ID | Name | ID | Name |
|---|---|---|---|---|---|
| 1 | Music: Sync Breath | 4 | Music: Jump | 7 | Music: Columnar Rhythm |
| 2 | Music: Async Breath | 5 | Music: Strobe | 8 | Music: Water |
| 3 | Music: Gradient | 6 | Music: Background Flicker | 9 | Music: Spectrum |

## IOTBT E0 01 string lights: music modes of products 87, 88, 100, 195, 253 and 514 (`E1 24`)

`const.IOTBT_E0_MUSIC_V2_VOICE_CONTROL_EFFECTS` and `const.IOTBT_E0_MUSIC_V2_SYMPHONY_EFFECTS`. The bytes each mode sends are in [20_scene_and_music_commands.md](20_scene_and_music_commands.md). Not yet confirmed on a device.

Products 87, 88, 100 and 195 (the app's names):

| Name | Name | Name | Name |
|---|---|---|---|
| Music: Breathe | Music: Flow | Music: Twinkle | Music: Brisk |
| Music: Cheerful | Music: Energy | Music: Relax | Music: Passion |

Products 253 and 514 (the app shows previews and no names; these are its enum identifiers):

| Name | Name | Name | Name | Name |
|---|---|---|---|---|
| Music: Star Burst | Music: Start Flash | Music: Colorful Amplification | Music: Flicker | Music: Segmented Flash |
| Music: Stroboscopic | Music: Specific Flash | Music: Drums | Music: Music Water | Music: Change Color |

---

# Symphony effect names from the old Zengge app

The rest of this document lists effect names extracted from the Zengge Android app
resources (`com.zengge.blev2.apk` v1.5.0, `res/values/strings.xml`). The integration does not use these names today. The Flutter apps (Surplife, Dazzle Bright) carry no numbered list or names for these effects, so the lists cannot be checked against the newer apps.

## Effect Types Overview

The Zengge app defines three categories of Symphony effects:

| Type | ID Range | Count | Java Source | Description |
|------|----------|-------|-------------|-------------|
| Scene Effects | 1-44 | 44 | `dd/i.java` method `f()` | Basic animations with color configuration UI |
| Build Effects | 100-399 (UI), 1-300 (internal) | 300 | `dd/i.java` method `i()` | Complex pre-defined animations |
| Settled Mode Effects | 1-10 | 10 | `ge/s1.java` - `ge/r1.java` | Simple static effects |

**Note on Build Effect IDs**: The Java code adds 99 to internal IDs for UI display, so
Build Effect #1 appears as ID 100 in the UI, #2 as 101, etc.

---

## Scene Effects (IDs 1-44)

Scene effects are basic animations that allow user customization of colors. The Java code
in `dd/i.java` method `f()` associates each effect with a `SymphonyEffectUIType` that determines
which color pickers are shown in the app.

### UI Types

- **UIType_StartColor_EndColor**: Two color pickers for gradient/transition
- **UIType_Only_ForegroundColor**: Single foreground color picker
- **UIType_ForegroundColor_BackgroundColor**: Two pickers for foreground and background
- **UIType_FirstColor_SecondColor**: Two alternating colors
- **UIType_Only_BackgroundColor**: Single background color picker
- **IType_NoColor**: No color customization (uses preset colors)

### Scene Effect List

| ID | Effect Name | UI Type |
|----|-------------|---------|
| 1 | Change gradually | StartColor_EndColor |
| 2 | Bright up and Fade gradually | Only_ForegroundColor |
| 3 | Change quickly | StartColor_EndColor |
| 4 | Strobe-flash | StartColor_EndColor |
| 5 | Running, 1point from start to end | ForegroundColor_BackgroundColor |
| 6 | Running, 1point from end to start | ForegroundColor_BackgroundColor |
| 7 | Running, 1point from the middle to the both ends | ForegroundColor_BackgroundColor |
| 8 | Running, 1point from the both ends to the middle | ForegroundColor_BackgroundColor |
| 9 | Overlay, from start to end | ForegroundColor_BackgroundColor |
| 10 | Overlay, from end to start | ForegroundColor_BackgroundColor |
| 11 | Overlay, from the middle to the both ends | ForegroundColor_BackgroundColor |
| 12 | Overlay, from the both ends to the middle | ForegroundColor_BackgroundColor |
| 13 | Fading and running, 1point from start to end | ForegroundColor_BackgroundColor |
| 14 | Fading and running, 1point from end to start | ForegroundColor_BackgroundColor |
| 15 | Olivary Flowing, from start to end | ForegroundColor_BackgroundColor |
| 16 | Olivary Flowing, from end to start | ForegroundColor_BackgroundColor |
| 17 | Running, 1point w/background from start to end | ForegroundColor_BackgroundColor |
| 18 | Running, 1point w/background from end to start | ForegroundColor_BackgroundColor |
| 19 | 2 colors run, multi points w/black background from start to end | FirstColor_SecondColor |
| 20 | 2 colors run, multi points w/black background from end to start | FirstColor_SecondColor |
| 21 | 2 colors run alternately, fading from start to end | FirstColor_SecondColor |
| 22 | 2 colors run alternately, fading from end to start | FirstColor_SecondColor |
| 23 | 2 colors run alternately, multi points from start to end | FirstColor_SecondColor |
| 24 | 2 colors run alternately, multi points from end to start | FirstColor_SecondColor |
| 25 | Fading out Flows, from start to end | FirstColor_SecondColor |
| 26 | Fading out Flows, from end to start | FirstColor_SecondColor |
| 27 | 7 colors run alternately, 1 point with multi points background, from start to end | Only_BackgroundColor |
| 28 | 7 colors run alternately, 1 point with multi points background, from end to start | Only_BackgroundColor |
| 29 | 7 colors run alternately, 1 point from start to end | NoColor |
| 30 | 7 colors run alternately, 1 point from end to start | NoColor |
| 31 | 7 colors run alternately, multi points from start to end | NoColor |
| 32 | 7 colors run alternately, multi points from end to start | NoColor |
| 33 | 7 colors overlay, multi points from start to end | NoColor |
| 34 | 7 colors overlay, multi points from end to start | NoColor |
| 35 | 7 colors overlay, multi points from the middle to the both ends | NoColor |
| 36 | 7 colors overlay, multi points from the both ends to the middle | NoColor |
| 37 | 7 colors flow gradually, from start to end | NoColor |
| 38 | 7 colors flow gradually, from end to start | NoColor |
| 39 | Fading out run, 7 colors from start to end | NoColor |
| 40 | Fading out run, 7 colors from end to start | NoColor |
| 41 | Runs in olivary, 7 colors from start to end | NoColor |
| 42 | Runs in olivary, 7 colors from end to start | NoColor |
| 43 | Fading out run, 7 colors start with white color from start to end | NoColor |
| 44 | Fading out run, 7 colors start with white color from end to start | NoColor |

---

## Build Effects (IDs 1-300, UI shows 100-399)

Build effects are complex pre-defined animations. These load from string resources named
`symphony_SymphonyBuild_1` through `symphony_SymphonyBuild_300`.

### Build Effect List

| ID | UI ID | Effect Name |
|----|-------|-------------|
| 1 | 100 | Circulate all modes |
| 2 | 101 | 7 colors change gradually |
| 3 | 102 | 7 colors run in olivary |
| 4 | 103 | 7 colors change quickly |
| 5 | 104 | 7 colors strobe-flash |
| 6 | 105 | 7 colors running, 1 point from start to end and return back |
| 7 | 106 | 7 colors running, multi points from start to end and return back |
| 8 | 107 | 7 colors overlay, multi points from start to end and return back |
| 9 | 108 | 7 colors overlay, multi points from the middle to the both ends and return back |
| 10 | 109 | 7 colors flow gradually, from start to end and return back |
| 11 | 110 | Fading out run, 7 colors from start to end and return back |
| 12 | 111 | Runs in olivary, 7 colors from start to end and return back |
| 13 | 112 | Fading out run, 7 colors start with white color from start to end and return back |
| 14 | 113 | Run circularly, 7 colors with black background, 1point from start to end |
| 15 | 114 | Run circularly, 7 colors with red background, 1point from start to end |
| 16 | 115 | Run circularly, 7 colors with green background, 1point from start to end |
| 17 | 116 | Run circularly, 7 colors with blue background, 1point from start to end |
| 18 | 117 | Run circularly, 7 colors with yellow background, 1point from start to end |
| 19 | 118 | Run circularly, 7 colors with purple background, 1point from start to end |
| 20 | 119 | Run circularly, 7 colors with cyan background, 1point from start to end |
| 21 | 120 | Run circularly, 7 colors with white background, 1point from start to end |
| 22 | 121 | Run circularly, 7 colors with black background, 1point from end to start |
| 23 | 122 | Run circularly, 7 colors with red background, 1point from end to start |
| 24 | 123 | Run circularly, 7 colors with green background, 1point from end to start |
| 25 | 124 | Run circularly, 7 colors with blue background, 1point from end to start |
| 26 | 125 | Run circularly, 7 colors with yellow background, 1point from end to start |
| 27 | 126 | Run circularly, 7 colors with purple background, 1point from end to start |
| 28 | 127 | Run circularly, 7 colors with cyan background, 1point from end to start |
| 29 | 128 | Run circularly, 7 colors with white background, 1point from end to start |
| 30 | 129 | Run circularly, 7 colors with black background, 1point from start to end and return back |
| 31 | 130 | Run circularly, 7 colors with red background, 1point from start to end and return back |
| 32 | 131 | Run circularly, 7 colors with green background, 1point from start to end and return back |
| 33 | 132 | Run circularly, 7 colors with blue background, 1point from start to end and return back |
| 34 | 133 | Run circularly, 7 colors with yellow background, 1point from start to end and return back |
| 35 | 134 | Run circularly, 7 colors with purple background, 1point from start to end and return back |
| 36 | 135 | Run circularly, 7 colors with cyan background, 1point from start to end and return back |
| 37 | 136 | Run circularly, 7 colors with white background, 1point from start to end and return back |
| 38 | 137 | Run circularly, 7 colors with black background, 1point from middle to both ends |
| 39 | 138 | Run circularly, 7 colors with red background, 1point from middle to both ends |
| 40 | 139 | Run circularly, 7 colors with green background, 1point from middle to both ends |
| 41 | 140 | Run circularly, 7 colors with blue background, 1point from middle to both ends |
| 42 | 141 | Run circularly, 7 colors with yellow background, 1point from middle to both ends |
| 43 | 142 | Run circularly, 7 colors with purple background, 1point from middle to both ends |
| 44 | 143 | Run circularly, 7 colors with cyan background, 1point from middle to both ends |
| 45 | 144 | Run circularly, 7 colors with white background, 1point from middle to both ends |
| 46 | 145 | Run circularly, 7 colors with black background, 1point from both ends to middle |
| 47 | 146 | Run circularly, 7 colors with red background, 1point from both ends to middle |
| 48 | 147 | Run circularly, 7 colors with green background, 1point from both ends to middle |
| 49 | 148 | Run circularly, 7 colors with blue background, 1point from both ends to middle |
| 50 | 149 | Run circularly, 7 colors with yellow background, 1point from both ends to middle |
| 51 | 150 | Run circularly, 7 colors with purple background, 1point from both ends to middle |
| 52 | 151 | Run circularly, 7 colors with cyan background, 1point from both ends to middle |
| 53 | 152 | Run circularly, 7 colors with white background, 1point from both ends to middle |
| 54 | 153 | Run circularly, 7 colors with black background, 1point from middle to both ends and return back |
| 55 | 154 | Run circularly, 7 colors with red background, 1point from middle to both ends and return back |
| 56 | 155 | Run circularly, 7 colors with green background, 1point from middle to both ends and return back |
| 57 | 156 | Run circularly, 7 colors with blue background, 1point from middle to both ends and return back |
| 58 | 157 | Run circularly, 7 colors with yellow background, 1point from middle to both ends and return back |
| 59 | 158 | Run circularly, 7 colors with purple background, 1point from middle to both ends and return back |
| 60 | 159 | Run circularly, 7 colors with cyan background, 1point from middle to both ends and return back |
| 61 | 160 | Run circularly, 7 colors with white background, 1point from middle to both ends and return back |
| 62 | 161 | Overlay circularly, 7 colors with black background from start to end |
| 63 | 162 | Overlay circularly, 7 colors with red background from start to end |
| 64 | 163 | Overlay circularly, 7 colors with green background from start to end |
| 65 | 164 | Overlay circularly, 7 colors with blue background from start to end |
| 66 | 165 | Overlay circularly, 7 colors with yellow background from start to end |
| 67 | 166 | Overlay circularly, 7 colors with purple background from start to end |
| 68 | 167 | Overlay circularly, 7 colors with cyan background from start to end |
| 69 | 168 | Overlay circularly, 7 colors with white background from start to end |
| 70 | 169 | Overlay circularly, 7 colors with black background from end to start |
| 71 | 170 | Overlay circularly, 7 colors with red background from end to start |
| 72 | 171 | Overlay circularly, 7 colors with green background from end to start |
| 73 | 172 | Overlay circularly, 7 colors with blue background from end to start |
| 74 | 173 | Overlay circularly, 7 colors with yellow background from end to start |
| 75 | 174 | Overlay circularly, 7 colors with purple background from end to start |
| 76 | 175 | Overlay circularly, 7 colors with cyan background from end to start |
| 77 | 176 | Overlay circularly, 7 colors with white background from end to start |
| 78 | 177 | Overlay circularly, 7 colors with black background from start to end and return back |
| 79 | 178 | Overlay circularly, 7 colors with red background from start to end and return back |
| 80 | 179 | Overlay circularly, 7 colors with green background from start to end and return back |
| 81 | 180 | Overlay circularly, 7 colors with blue background from start to end and return back |
| 82 | 181 | Overlay circularly, 7 colors with yellow background from start to end and return back |
| 83 | 182 | Overlay circularly, 7 colors with purple background from start to end and return back |
| 84 | 183 | Overlay circularly, 7 colors with cyan background from start to end and return back |
| 85 | 184 | Overlay circularly, 7 colors with white background from start to end and return back |
| 86 | 185 | Overlay circularly, 7 colors with black background from middle to both sides |
| 87 | 186 | Overlay circularly, 7 colors with red background from middle to both sides |
| 88 | 187 | Overlay circularly, 7 colors with green background from middle to both sides |
| 89 | 188 | Overlay circularly, 7 colors with blue background from middle to both sides |
| 90 | 189 | Overlay circularly, 7 colors with yellow background from middle to both sides |
| 91 | 190 | Overlay circularly, 7 colors with purple background from middle to both sides |
| 92 | 191 | Overlay circularly, 7 colors with cyan background from middle to both sides |
| 93 | 192 | Overlay circularly, 7 colors with white background from middle to both sides |
| 94 | 193 | Overlay circularly, 7 colors with black background from both ends to middle |
| 95 | 194 | Overlay circularly, 7 colors with red background from both ends to middle |
| 96 | 195 | Overlay circularly, 7 colors with green background from both ends to middle |
| 97 | 196 | Overlay circularly, 7 colors with blue background from both ends to middle |
| 98 | 197 | Overlay circularly, 7 colors with yellow background from both ends to middle |
| 99 | 198 | Overlay circularly, 7 colors with purple background from both ends to middle |
| 100 | 199 | Overlay circularly, 7 colors with cyan background from both ends to middle |
| 101 | 200 | Overlay circularly, 7 colors with white background from both ends to middle |
| 102 | 201 | Overlay circularly, 7 colors with black background from middle to both sides and return back |
| 103 | 202 | Overlay circularly, 7 colors with red background from middle to both sides and return back |
| 104 | 203 | Overlay circularly, 7 colors with green background from middle to both sides and return back |
| 105 | 204 | Overlay circularly, 7 colors with blue background from middle to both sides and return back |
| 106 | 205 | Overlay circularly, 7 colors with yellow background from middle to both sides and return back |
| 107 | 206 | Overlay circularly, 7 colors with purple background from middle to both sides and return back |
| 108 | 207 | Overlay circularly, 7 colors with cyan background from middle to both sides and return back |
| 109 | 208 | Overlay circularly, 7 colors with white background from middle to both sides and return back |
| 110 | 209 | Fading out run circularly, 1point with black background from start to end |
| 111 | 210 | Fading out run circularly, 1point with red background from start to end |
| 112 | 211 | Fading out run circularly, 1point with green background from start to end |
| 113 | 212 | Fading out run circularly, 1point with blue background from start to end |
| 114 | 213 | Fading out run circularly, 1point with yellow background from start to end |
| 115 | 214 | Fading out run circularly, 1point with purple background from start to end |
| 116 | 215 | Fading out run circularly, 1point with cyan background from start to end |
| 117 | 216 | Fading out run circularly, 1point with white background from start to end |
| 118 | 217 | Fading out run circularly, 1point with black background from end to start |
| 119 | 218 | Fading out run circularly, 1point with red background from end to start |
| 120 | 219 | Fading out run circularly, 1point with green background from end to start |
| 121 | 220 | Fading out run circularly, 1point with blue background from end to start |
| 122 | 221 | Fading out run circularly, 1point with yellow background from end to start |
| 123 | 222 | Fading out run circularly, 1point with purple background from end to start |
| 124 | 223 | Fading out run circularly, 1point with cyan background from end to start |
| 125 | 224 | Fading out run circularly, 1point with white background from end to start |
| 126 | 225 | Fading out run circularly, 1point with black background from start to end and return back |
| 127 | 226 | Fading out run circularly, 1point with red background from start to end and return back |
| 128 | 227 | Fading out run circularly, 1point with green background from start to end and return back |
| 129 | 228 | Fading out run circularly, 1point with blue background from start to end and return back |
| 130 | 229 | Fading out run circularly, 1point with yellow background from start to end and return back |
| 131 | 230 | Fading out run circularly, 1point with purple background from start to end and return back |
| 132 | 231 | Fading out run circularly, 1point with cyan background from start to end and return back |
| 133 | 232 | Fading out run circularly, 1point with white background from start to end and return back |
| 134 | 233 | Flows in olivary circularly, 7 colors with black background from start to end |
| 135 | 234 | Flows in olivary circularly, 7 colors with red background from start to end |
| 136 | 235 | Flows in olivary circularly, 7 colors with green background from start to end |
| 137 | 236 | Flows in olivary circularly, 7 colors with blue background from start to end |
| 138 | 237 | Flows in olivary circularly, 7 colors with yellow background from start to end |
| 139 | 238 | Flows in olivary circularly, 7 colors with purple background from start to end |
| 140 | 239 | Flows in olivary circularly, 7 colors with cyan background from start to end |
| 141 | 240 | Flows in olivary circularly, 7 colors with white background from start to end |
| 142 | 241 | Flows in olivary circularly, 7 colors with black background from end to start |
| 143 | 242 | Flows in olivary circularly, 7 colors with red background from end to start |
| 144 | 243 | Flows in olivary circularly, 7 colors with green background from end to start |
| 145 | 244 | Flows in olivary circularly, 7 colors with blue background from end to start |
| 146 | 245 | Flows in olivary circularly, 7 colors with yellow background from end to start |
| 147 | 246 | Flows in olivary circularly, 7 colors with purple background from end to start |
| 148 | 247 | Flows in olivary circularly, 7 colors with cyan background from end to start |
| 149 | 248 | Flows in olivary circularly, 7 colors with white background from end to start |
| 150 | 249 | Flows in olivary circularly, 7 colors with black background from start to end and return back |
| 151 | 250 | Flows in olivary circularly, 7 colors with red background from start to end and return back |
| 152 | 251 | Flows in olivary circularly, 7 colors with green background from start to end and return back |
| 153 | 252 | Flows in olivary circularly, 7 colors with blue background from start to end and return back |
| 154 | 253 | Flows in olivary circularly, 7 colors with yellow background from start to end and return back |
| 155 | 254 | Flows in olivary circularly, 7 colors with purple background from start to end and return back |
| 156 | 255 | Flows in olivary circularly, 7 colors with cyan background from start to end and return back |
| 157 | 256 | Flows in olivary circularly, 7 colors with white background from start to end and return back |
| 158 | 257 | Fading out run circularly, 7 colors each in black fading from start to end |
| 159 | 258 | Fading out run circularly, 7 colors each in red fading from start to end |
| 160 | 259 | Fading out run circularly, 7 colors each in green fading from start to end |
| 161 | 260 | Fading out run circularly, 7 colors each in blue fading from start to end |
| 162 | 261 | Fading out run circularly, 7 colors each in yellow fading from start to end |
| 163 | 262 | Fading out run circularly, 7 colors each in purple fading from start to end |
| 164 | 263 | Fading out run circularly, 7 colors each in cyan fading from start to end |
| 165 | 264 | Fading out run circularly, 7 colors each in white fading from start to end |
| 166 | 265 | Fading out run circularly, 7 colors each in black fading from end to start |
| 167 | 266 | Fading out run circularly, 7 colors each in red fading from end to start |
| 168 | 267 | Fading out run circularly, 7 colors each in green fading from end to start |
| 169 | 268 | Fading out run circularly, 7 colors each in blue fading from end to start |
| 170 | 269 | Fading out run circularly, 7 colors each in yellow fading from end to start |
| 171 | 270 | Fading out run circularly, 7 colors each in purple fading from end to start |
| 172 | 271 | Fading out run circularly, 7 colors each in cyan fading from end to start |
| 173 | 272 | Fading out run circularly, 7 colors each in white fading from end to start |
| 174 | 273 | Fading out run circularly, 7 colors each in black fading from start to end and return back |
| 175 | 274 | Fading out run circularly, 7 colors each in red fading from start to end and return back |
| 176 | 275 | Fading out run circularly, 7 colors each in green fading from start to end and return back |
| 177 | 276 | Fading out run circularly, 7 colors each in blue fading from start to end and return back |
| 178 | 277 | Fading out run circularly, 7 colors each in yellow fading from start to end and return back |
| 179 | 278 | Fading out run circularly, 7 colors each in purple fading from start to end and return back |
| 180 | 279 | Fading out run circularly, 7 colors each in cyan fading from start to end and return back |
| 181 | 280 | Fading out run circularly, 7 colors each in white fading from start to end and return back |
| 182 | 281 | 7 colors run circularly, each color in every 1 point with black background from start to end |
| 183 | 282 | 7 colors run circularly, each color in every 1 point with red background from start to end |
| 184 | 283 | 7 colors run circularly, each color in every 1 point with green background from start to end |
| 185 | 284 | 7 colors run circularly, each color in every 1 point with blue background from start to end |
| 186 | 285 | 7 colors run circularly, each color in every 1 point with yellow background from start to end |
| 187 | 286 | 7 colors run circularly, each color in every 1 point with purple background from start to end |
| 188 | 287 | 7 colors run circularly, each color in every 1 point with cyan background from start to end |
| 189 | 288 | 7 colors run circularly, each color in every 1 point with white background from start to end |
| 190 | 289 | 7 colors run circularly, each color in every 1 point with black background from end to start |
| 191 | 290 | 7 colors run circularly, each color in every 1 point with red background from end to start |
| 192 | 291 | 7 colors run circularly, each color in every 1 point with green background from end to start |
| 193 | 292 | 7 colors run circularly, each color in every 1 point with blue background from end to start |
| 194 | 293 | 7 colors run circularly, each color in every 1 point with yellow background from end to start |
| 195 | 294 | 7 colors run circularly, each color in every 1 point with purple background from end to start |
| 196 | 295 | 7 colors run circularly, each color in every 1 point with cyan background from end to start |
| 197 | 296 | 7 colors run circularly, each color in every 1 point with white background from end to start |
| 198 | 297 | 7 colors run circularly, each color in every 1 point with black background from start to end and return back |
| 199 | 298 | 7 colors run circularly, each color in every 1 point with red background from start to end and return back |
| 200 | 299 | 7 colors run circularly, each color in every 1 point with green background from start to end and return back |
| 201 | 300 | 7 colors run circularly, each color in every 1 point with blue background from start to end and return back |
| 202 | 301 | 7 colors run circularly, each color in every 1 point with yellow background from start to end and return back |
| 203 | 302 | 7 colors run circularly, each color in every 1 point with purple background from start to end and return back |
| 204 | 303 | 7 colors run circularly, each color in every 1 point with cyan background from start to end and return back |
| 205 | 304 | 7 colors run circularly, each color in every 1 point with white background from start to end and return back |
| 206 | 305 | 7 colors run circularly, each color in multi points with black background from start to end |
| 207 | 306 | 7 colors run circularly, each color in multi points with red background from start to end |
| 208 | 307 | 7 colors run circularly, each color in multi points with green background from start to end |
| 209 | 308 | 7 colors run circularly, each color in multi points with blue background from start to end |
| 210 | 309 | 7 colors run circularly, each color in multi points with yellow background from start to end |
| 211 | 310 | 7 colors run circularly, each color in multi points with purple background from start to end |
| 212 | 311 | 7 colors run circularly, each color in multi points with cyan background from start to end |
| 213 | 312 | 7 colors run circularly, each color in multi points with white background from start to end |
| 214 | 313 | 7 colors run circularly, each color in multi points with black background from end to start |
| 215 | 314 | 7 colors run circularly, each color in multi points with red background from end to start |
| 216 | 315 | 7 colors run circularly, each color in multi points with green background from end to start |
| 217 | 316 | 7 colors run circularly, each color in multi points with blue background from end to start |
| 218 | 317 | 7 colors run circularly, each color in multi points with yellow background from end to start |
| 219 | 318 | 7 colors run circularly, each color in multi points with purple background from end to start |
| 220 | 319 | 7 colors run circularly, each color in multi points with cyan background from end to start |
| 221 | 320 | 7 colors run circularly, each color in multi points with white background from end to start |
| 222 | 321 | 7 colors run circularly, each color in multi points with black background from start to end and return back |
| 223 | 322 | 7 colors run circularly, each color in multi points with red background from start to end and return back |
| 224 | 323 | 7 colors run circularly, each color in multi points with green background from start to end and return back |
| 225 | 324 | 7 colors run circularly, each color in multi points with blue background from start to end and return back |
| 226 | 325 | 7 colors run circularly, each color in multi points with yellow background from start to end and return back |
| 227 | 326 | 7 colors run circularly, each color in multi points with purple background from start to end and return back |
| 228 | 327 | 7 colors run circularly, each color in multi points with cyan background from start to end and return back |
| 229 | 328 | 7 colors run circularly, each color in multi points with white background from start to end and return back |
| 230 | 329 | 7 colors each in black run circularly, multi points from start to end |
| 231 | 330 | 7 colors each in red run circularly, multi points from start to end |
| 232 | 331 | 7 colors each in green run circularly, multi points from start to end |
| 233 | 332 | 7 colors each in blue run circularly, multi points from start to end |
| 234 | 333 | 7 colors each in yellow run circularly, multi points from start to end |
| 235 | 334 | 7 colors each in purple run circularly, multi points from start to end |
| 236 | 335 | 7 colors each in cyan run circularly, multi points from start to end |
| 237 | 336 | 7 colors each in white run circularly, multi points from start to end |
| 238 | 337 | 7 colors each in black run circularly, multi points from end to start |
| 239 | 338 | 7 colors each in red run circularly, multi points from end to start |
| 240 | 339 | 7 colors each in green run circularly, multi points from end to start |
| 241 | 340 | 7 colors each in blue run circularly, multi points from end to start |
| 242 | 341 | 7 colors each in yellow run circularly, multi points from end to start |
| 243 | 342 | 7 colors each in purple run circularly, multi points from end to start |
| 244 | 343 | 7 colors each in cyan run circularly, multi points from end to start |
| 245 | 344 | 7 colors each in white run circularly, multi points from end to start |
| 246 | 345 | 7 colors each in black run circularly, multi points from start to end and return back |
| 247 | 346 | 7 colors each in red run circularly, multi points from start to end and return back |
| 248 | 347 | 7 colors each in green run circularly, multi points from start to end and return back |
| 249 | 348 | 7 colors each in cyan run circularly, multi points from start to end and return back |
| 250 | 349 | 7 colors each in yellow run circularly, multi points from start to end and return back |
| 251 | 350 | 7 colors each in purple run circularly, multi points from start to end and return back |
| 252 | 351 | 7 colors each in blue run circularly, multi points from start to end and return back |
| 253 | 352 | 7 colors each in white run circularly, multi points from start to end and return back |
| 254 | 353 | Flows gradually and circularly, 6 colors with black background from start to end |
| 255 | 354 | Flows gradually and circularly, 6 colors with red background from start to end |
| 256 | 355 | Flows gradually and circularly, 6 colors with green background from start to end |
| 257 | 356 | Flows gradually and circularly, 6 colors with blue background from start to end |
| 258 | 357 | Flows gradually and circularly, 6 colors with yellow background from start to end |
| 259 | 358 | Flows gradually and circularly, 6 colors with purple background from start to end |
| 260 | 359 | Flows gradually and circularly, 6 colors with cyan background from start to end |
| 261 | 360 | Flows gradually and circularly, 6 colors with white background from start to end |
| 262 | 361 | Flows gradually and circularly, 6 colors with red background from end to start |
| 263 | 362 | Flows gradually and circularly, 6 colors with green background from end to start |
| 264 | 363 | Flows gradually and circularly, 6 colors with blue background from end to start |
| 265 | 364 | Flows gradually and circularly, 6 colors with yellow background from end to start |
| 266 | 365 | Flows gradually and circularly, 6 colors with purple background from end to start |
| 267 | 366 | Flows gradually and circularly, 6 colors with cyan background from end to start |
| 268 | 367 | Flows gradually and circularly, 6 colors with white background from end to start |
| 269 | 368 | Flows gradually and circularly, 6 colors with red background from start to end and return back |
| 270 | 369 | Flows gradually and circularly, 6 colors with green background from start to end and return back |
| 271 | 370 | Flows gradually and circularly, 6 colors with blue background from start to end and return back |
| 272 | 371 | Flows gradually and circularly, 6 colors with yellow background from start to end and return back |
| 273 | 372 | Flows gradually and circularly, 6 colors with purple background from start to end and return back |
| 274 | 373 | Flows gradually and circularly, 6 colors with cyan background from start to end and return back |
| 275 | 374 | Flows gradually and circularly, 6 colors with white background from start to end and return back |
| 276 | 375 | 7 colors run with black background from start to end |
| 277 | 376 | 7 colors run with red background from start to end |
| 278 | 377 | 7 colors run with green background from start to end |
| 279 | 378 | 7 colors run with blue background from start to end |
| 280 | 379 | 7 colors run with yellow background from start to end |
| 281 | 380 | 7 colors run with purple background from start to end |
| 282 | 381 | 7 colors run with cyan background from start to end |
| 283 | 382 | 7 colors run with white background from start to end |
| 284 | 383 | 7 colors run with black background from end to start |
| 285 | 384 | 7 colors run with red background from end to start |
| 286 | 385 | 7 colors run with green background from end to start |
| 287 | 386 | 7 colors run with blue background from end to start |
| 288 | 387 | 7 colors run with yellow background from end to start |
| 289 | 388 | 7 colors run with purple background from end to start |
| 290 | 389 | 7 colors run with cyan background from end to start |
| 291 | 390 | 7 colors run with white background from end to start |
| 292 | 391 | 7 colors run with black background from start to end and return back |
| 293 | 392 | 7 colors run with red background from start to end and return back |
| 294 | 393 | 7 colors run with green background from start to end and return back |
| 295 | 394 | 7 colors run with blue background from start to end and return back |
| 296 | 395 | 7 colors run with yellow background from start to end and return back |
| 297 | 396 | 7 colors run with purple background from start to end and return back |
| 298 | 397 | 7 colors run with cyan background from start to end and return back |
| 299 | 398 | 7 colors run with white background from start to end and return back |
| 300 | 399 | 7 colors run gradually + 7 colors run in olivary |

---

## Combination Effects (Build IDs 290-300)

The last 11 Build effects are combinations of basic patterns:

| ID | UI ID | Effect Name |
|----|-------|-------------|
| 290 | 389 | 7 colors run gradually + 7 colors run in olivary |
| 291 | 390 | 7 colors run gradually + 7 colors change quickly |
| 292 | 391 | 7 colors run gradually + 7 colors flash |
| 293 | 392 | 7 colors run in olivary + 7 colors change quickly |
| 294 | 393 | 7 colors run in olivary + 7 colors flash |
| 295 | 394 | 7 colors change quickly + 7 colors flash |
| 296 | 395 | 7 colors run gradually + 7 colors run in olivary + 7 colors change quickly |
| 297 | 396 | 7 colors run gradually + 7 colors run in olivary + 7 colors flash |
| 298 | 397 | 7 colors run gradually + 7 colors change quickly + 7 colors flash |
| 299 | 398 | 7 colors run in olivary + 7 colors change quickly + 7 colors flash |
| 300 | 399 | 7 colors run gradually + 7 colors run in olivary + 7 colors change quickly + 7 color flash |

---

## Effect Pattern Categories

Analyzing the effect names reveals systematic patterns:

### Direction Patterns

- **from start to end**: Animation flows left to right (or beginning to end of LED strip)
- **from end to start**: Animation flows right to left
- **from middle to both ends**: Animation expands from center
- **from both ends to middle**: Animation contracts to center
- **and return back**: Animation reverses direction after completing

### Animation Types

- **Change gradually**: Smooth color transitions
- **Change quickly**: Abrupt color changes
- **Strobe-flash**: Rapid on/off flashing
- **Running**: Point(s) moving along strip
- **Overlay**: Colors layering/stacking
- **Fading**: Colors fade in/out
- **Flows in olivary**: Flowing wave pattern
- **Circularly**: Continuous loop

### Color Patterns

- **7 colors**: Uses rainbow spectrum (Red, Orange, Yellow, Green, Cyan, Blue, Purple)
- **6 colors**: Rainbow minus one color
- **2 colors**: Alternating pair of colors
- **with [color] background**: Solid background color behind animation

### Point Patterns

- **1point**: Single LED moves
- **multi points**: Multiple LEDs move together
- **each color in every 1 point**: Each LED shows different color
- **each color in multi points**: Groups of LEDs show same color

---

## Java Source References

The effect names are loaded from Android string resources by the following Java code:

**Scene Effects** (`dd/i.java` method `f()`):

```java
// IDs 1-44 from symphony_SymphonyEffect1 through symphony_SymphonyEffect44
e(1, appO.getString(2131821815), SymphonyEffectUIType.UIType_StartColor_EndColor);
// ... continues through ID 44
```

**Build Effects** (`dd/i.java` method `i()`):

```java
// IDs 1-300 from symphony_SymphonyBuild_1 through symphony_SymphonyBuild_300
for (int i10 = 1; i10 <= 300; i10++) {
    arrayList.add(new ListValueItem(
        i10 + 99,  // UI ID = internal ID + 99
        String.valueOf(i10) + ". " + context.getString(
            context.getResources().getIdentifier(
                "symphony_SymphonyBuild_" + String.valueOf(i10),
                "string",
                context.getPackageName()
            )
        )
    ));
}
```

---

## Notes

1. **"Olivary"** appears to be a translation quirk - likely means "olive-shaped" or wave-like pattern
2. **Build Effect ID 1 "Circulate all modes"** cycles through all other effects automatically
3. Effect availability varies by device model and firmware version
4. Some effects may require specific LED chip types (WS2812B, etc.) to display correctly
