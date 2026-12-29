# LEDnetWF BLE

> [!CAUTION]
> **Upgrading from 1.x? Delete every light and add it again.** See [Upgrading from 1.x](#upgrading-from-1x-you-must-re-add-your-lights). Upgrading from 2.x? See [Upgrading from 2.x](#upgrading-from-2x).

Home Assistant custom integration for Bluetooth LED lights built on the Zengge platform: strips, bulbs, controllers, ring lights and string lights that are set up with the Zengge, Surplife, MagicHome, Aurelux or Dazzle Bright phone apps. The integration talks to the light directly over Bluetooth Low Energy. No cloud account is needed.

## Supported devices

A light is picked up when its Bluetooth name starts with `LEDnetWF`, `IOTWF` or `IOTB`. Devices sold under these names are known to work:

- Zengge LEDnetWF controllers and strips
- YBCRG-RGBWW
- Magic Hue
- Bluetooth full colour selfie ring lights
- `IOTBT...` lamps, curtain lights and controllers sold with the Surplife and Briturn apps
- IR + Bluetooth Christmas string lights, trees and tree toppers sold with the Aurelux, Surplife, Dazzle Bright and Ollny apps (Minetom, Ollny and similar)
- Philips Chromabright string lights

Devices named `IOTBT...` come in several command families. The integration works out the family from the product ID the light advertises, see [IOTBT protocol](#iotbt-protocol).

New devices on this platform are released all the time. If your light is not supported, or only partly works, please [log an issue](#reporting-a-bug).

## Features

- Automatic discovery
- On / off, brightness, RGB colour
- White and colour temperature, on lights with white LEDs. Lights with a single warm-white LED (for example the sunset lamp, product 0x27, and the IOTBTC68 floor lamp) get a **white** mode with brightness only, because they have no colour temperature to set. In `light.turn_on`, use `white: <0-255>`
- Effects, with an **Effect Speed** slider. The effect list depends on the device family:
  - 20 classic effects on simple RGB controllers
  - numbered effects plus static two-colour effects on Symphony strip controllers, with a second light entity, **Background**, for the background colour. Background is available only while one of Static Effect 2 to 10 is running and shows as unavailable otherwise
  - 113 named effects on ring lights
  - 77 named scenes and 26 music modes on IOTBT segment lamps and strips
  - 82 named scenes and 9 music modes on IOTBT string lights, plus 9 warm-white scenes on strings with a warm-white LED (some products are shown a shorter list, matching what the vendor app offers)
  - the vendor app's 17 effects and 10 music modes on the IOTBT dual-colour string light (product 73, warm-white and fixed-colour LEDs), which has brightness but no colour picker
- A different colour on each zone of a string light, held still or moving, with the `lednetwf_ble.set_zones` action. See [Zone colours](#zone-colours-string-lights).
- The two halves of a ceiling lamp, the white centre panel and the RGB ring, switched separately with the `lednetwf_ble.set_channel_power` action. See [Ceiling lamps with two lights](#ceiling-lamps-with-two-lights).
- Each LED painted in its own colour, still or animated by the light, on IOTBT segment lamps, FillLight ring lights (0x1D) and Symphony strip controllers (0xA3, 0xA4, 0xA7, 0xA9). Paint by hand on a dashboard card, or send a picture from an automation as one line of text with the `lednetwf_ble.set_paint_pattern` action. See [Painting LEDs](#painting-leds).
- On IOTBT string lights and segment lamps the brightness slider dims a running scene. On string lights the Effect Speed slider also changes the speed of a running scene.
- Sound reactive mode on lights with a built-in microphone. While sound reactive mode is running, the Effect Speed slider sets the microphone sensitivity.
- Candle mode on the lights that have one
- Fade times (`transition`) on lights whose firmware fades natively
- State updates from Bluetooth advertisements, so Home Assistant follows changes made with a remote control or the vendor app without holding a connection
- Works with Bluetooth proxies, including proxies that scan passively
- LED hardware settings (LED count, chip type, colour order, segments) on the devices that have them

## Installation

### Requirements

The Home Assistant Bluetooth integration must be set up and working, with a local adapter or an ESPHome Bluetooth proxy in range of the light.

### HACS (recommended)

1. Open HACS.
2. Search for "LEDnetWF BLE" and open the result.
3. Click **Download**.
4. Restart Home Assistant.

HACS tells you when a new release is available. Beta releases can be installed from the same page, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md#installing-a-beta-release).

### Manual

1. Download the latest release from the [releases page](https://github.com/8none1/lednetwf_ble/releases).
2. Copy the `custom_components/lednetwf_ble` folder into the `custom_components` folder of your Home Assistant configuration directory.
3. Restart Home Assistant.

### Adding a light

Powered lights in range are discovered automatically and appear under **Settings** > **Devices & services**. Click **Add**, and optionally let the integration flash the light to confirm the right device was found. A light can also be added by hand with **Add integration** > **LEDnetWF BLE**.

## Options

Open the device in **Settings** > **Devices & services** > **LEDnetWF BLE** and click **Configure**. Only the options that apply to the device are shown.

### Disconnect delay

- **Default**: 30 seconds. **Range**: 0 to 300.
- How long the Bluetooth connection is kept open after the last command. A shorter delay frees the connection slot sooner. A longer delay makes the next command faster.
- **0 keeps the light connected all the time.** The integration connects at startup and holds one connection slot. After a dropped link the integration reconnects after 2 seconds. After a failed attempt the retry interval starts at 15 seconds and doubles up to 5 minutes, so a light that is out of range does not tie up the adapter. While Home Assistant holds the connection, the vendor app cannot connect. Use 0 for lights with a weak signal, where every new connection is slow.

### Always show as available

- **Default**: off.
- A light shows as unavailable when no Bluetooth adapter or proxy that can connect has heard it for about 3 to 8 minutes, for example after it is unplugged. Home Assistant does not send commands to an unavailable light.
- Turn this on if a light goes unavailable while it still works, for example when only one weak adapter or proxy reaches it and misses its adverts. The light then stays available, and every command tries to connect as usual.
- The cost: an unplugged light keeps showing its last state.

### LED settings

Shown for addressable devices. Many values are read from the light during setup. Set the values up in the vendor app first if you can, then make Home Assistant match.

| Option | Applies to | Values |
|---|---|---|
| LEDs per segment | Symphony strip controllers, IOTBT segment devices | 1 to 1000. Default 60. Total LEDs = LEDs per segment x segments |
| Number of LEDs | Ring lights and fill lights | 1 to 255. Default 60 |
| Number of segments | Symphony strip controllers (1 to 100), IOTBT segment devices (1 to 255) | Default 1 |
| LED chip type | Symphony strip controllers | SM16703, WS2812B, SM16716, SK6812, INK1003, WS2811, WS2801, WS2815, SK6812_RGBW, TM1914, UCS1903, UCS2904B. Default WS2812B |
| LED chip type | Ring lights and fill lights | WS2812B, SM16703, WS2811, UCS1903, SK6812, INK1003. Default WS2812B |
| Colour order | Symphony strip controllers, ring lights | RGB, RBG, GRB, GBR, BRG, BGR. Default GRB |
| Colour order | Simple RGB controllers | RGB, GRB, BRG. Default GRB |

LED settings are written to the light only when one of these fields is changed. For IOTBT segment devices the form shows the values read from the light.

There is no colour order option for IOTBT segment devices. Those lamps are sent a hue rather than
separate red, green and blue channels, and the lamp decides the channel order itself, so a strip wired in
a different order shows red as green. The fix is in the lamp: open it in the vendor app (Surplife, Magic
Home or Zengge) and run the **colour calibration** page once. The correction is stored in the lamp, so it
holds for Home Assistant too and survives a power cut. See
[Colours are wrong](TROUBLESHOOTING.md#colours-are-wrong-or-only-part-of-the-strip-lights-up).

### IOTBT protocol

Shown for devices named `IOTBT...`. These lights look almost identical over Bluetooth but use different command sets.

| Value | Meaning |
|---|---|
| `auto` (default) | Pick the command set from the product ID the light advertises. Use this unless something does not work. |
| `telink` | The vendor's curtain-light command set: single-hue colour and 12 to 17 numbered effects. The name is historical. The command set is not a Telink mesh protocol, but the value is kept so that saved settings stay valid. |
| `segment` | Per-segment colour, named scenes and music modes. Used by lamps and addressable strips. |
| `v3` | The newer command set of ordinary bulbs and mood lights. Colour works; numbered effects may not. |

String lights and tree toppers are recognised by product ID and have no manual value. Leave the option on `auto` for them.

If an IOTBT light turns on and off but colour or effects do nothing, try `segment`, `telink` and `v3` in turn. Changing the value reloads the device. If no value works, or colour only works on `v3` and effects do nothing, please log an issue with a debug log: the light is probably a model the integration does not know yet.

### Default transition

Shown only for lights whose firmware fades natively. The value is the fade time in seconds (0 to 60) used when a service call gives no `transition`. Leave the field blank to keep the light's own default.

## Zone colours (string lights)

IOTBT Christmas string lights (the E0 01 family: products such as 87, 88, 100, 134, 195, 197 and 253) split the string into zones, usually 16. The `lednetwf_ble.set_zones` action gives each zone its own colour, for patterns such as red and green alternating. It does the same as the vendor app's paint and smudge pages. Other lights reject the action with an error.

The action has no control on the light card. Call it from **Developer Tools > Actions**, or add it to an automation or script (**Add action**, then search for "Set zones").

| Field | Required | Values |
|---|---|---|
| `colors` | yes | A list of colours, one per zone, starting at zone 1. Each colour is `[R, G, B]`, or `[R, G, B, W]` where W drives the warm-white LED on lights that have one. Each value is 0-255. |
| `effect` | no | `static` (the default) holds every zone on its colour. `loop_right`, `loop_left`, `marquee_left`, `marquee_right`, `back_and_forth`, `blink` and `breath` move the colours along the string. |
| `speed` | no | 1-100, default 75. Animations only. |
| `brightness` | no | 0-255, default 255. Scales the colours and the white. |

Every effect, held still or animated, paints all the zones the light reports. A list shorter than that repeats along the string, so two colours give an alternating pattern, and a longer one is cut to the number of zones. A light that has not reported its zone count yet gets 16.

The zone count comes from the light itself and is not the number of bulbs: a 150-bulb string that reports 50 zones lights three bulbs per zone. The light entity shows the count as its LED count.

Red and green alternating, held still:

```yaml
action: lednetwf_ble.set_zones
target:
  entity_id: light.christmas_lights
data:
  colors:
    - [255, 0, 0]
    - [0, 255, 0]
```

Red, green and warm white moving along the string, slowly:

```yaml
action: lednetwf_ble.set_zones
target:
  entity_id: light.christmas_lights
data:
  colors:
    - [255, 0, 0]
    - [0, 255, 0]
    - [0, 0, 0, 255]
  effect: loop_right
  speed: 30
```

In an automation, for example to start the pattern at sunset:

```yaml
triggers:
  - trigger: sun
    event: sunset
actions:
  - action: lednetwf_ble.set_zones
    target:
      entity_id: light.christmas_lights
    data:
      colors: [[255, 0, 0], [0, 255, 0], [255, 255, 255]]
      effect: breath
```

After the action, Home Assistant shows the light as on with no effect selected. Picking a colour, white or an effect replaces the zone pattern. A `static` pattern survives turning the light off and on. The string may flicker briefly each time the zones change; the vendor app does the same. A `[0, 0, 0, 255]` entry only lights on strings with a warm-white LED (products 88 and 134); on the others the zone stays dark.

## Painting LEDs

Some lights can show a picture: every LED in its own colour, held still or animated by the light. The vendor apps call this Smear or static colourful mode. The integration adds a dashboard card for painting by hand, and three actions for automations and scripts:

- `lednetwf_ble.paint_leds` paints some LEDs in one colour.
- `lednetwf_ble.set_paint_pattern` paints a whole picture from one line of text, a [pattern](#patterns).
- `lednetwf_ble.set_paint_motion` sets how the light animates the picture.

These lights can paint:

| Light | Product ID | Motions | Tested |
|---|---|---|---|
| IOTBT segment lamps with one segment, for example the IOTBTB6D lamp | segment family, such as 170 | `still`, `flowing_water`, `twinkling_stars_strobe`, `twinkling_stars_flicker`, `twinkling_stars_breathe`, `stars_appear`, `stars_fade`, `accumulation` | product 170 |
| FillLight ring and circle lights | 0x1D | `still`, `stream`, `strobe`, `jump` | yes |
| Symphony strip controllers | 0xA3, 0xA4, 0xA7 | `still`, `running`, `strobe`, `jump` | 0xA3 |
| Symphony strip controllers with Twinkly | 0xA9 | as above, plus `twinkly` | no |

The product ID is the `product_id` attribute of the light (on IOTBT lights, `advertised_product_id`). Other lights reject the actions with an error, and the card says the light cannot paint. If you have one of the untested lights, please [report](#reporting-a-bug) whether painting works.

The light cannot report which LEDs are lit. The integration keeps the picture and its motion itself and saves them across restarts. The card and the actions share them, so a picture sent by an automation shows on the card, and the other way round.

### How many LEDs

The picture has one entry per LED in the light's **LED count** setting (see [LED settings](#led-settings)), which is the `led_count` attribute of the light. This is the number the controller is set to drive, not always the number on the strip. If the setting is higher than the real strip, the entries past the end of the strip go nowhere. If the setting is lower, the LEDs past the setting stay dark. To check, paint a pattern with a few equal bands, for example `#FF0000*10, #00FF00*10, #0000FF*10`, and count the bands on the light. The 0xA7 always takes 150 LEDs, as in the vendor app.

### The paint card

<img src="docs/images/paint-demo.gif" width="340" alt="Painting a strip with the LEDnetWF paint card">

**Adding the card**

1. Open a dashboard, click the pencil (top right) to edit it, then click **Add card**.
2. Pick the **By card** tab and search for **LEDnetWF paint**.
3. Click the card and set `entity` to a light that can paint.
4. Click **Save**.

<img src="docs/images/paint-add-card.png" width="600" alt="The LEDnetWF paint card in the Add card dialog">

Nothing else to install: the integration serves the card itself, once a light that can paint is set up. If the card is not in the list, refresh the browser page (Ctrl+F5, or Cmd+Shift+R on a Mac). On a YAML dashboard, add it by hand:

```yaml
type: custom:lednetwf-paint-card
entity: light.my_light
title: Monitor strip   # optional, the light's name if left out
columns: 10            # optional, LEDs per row
serpentine: true       # optional, every other row right to left, as the vendor app draws
show_numbers: false    # optional, LED numbers on the grid
language: en           # optional, en, de, es, fr, pl or pt
groups:                # optional, name the stretches the LEDs run along
  - name: Front eave
    from: 36
    to: 45
```

| Option | Required | Values |
|---|---|---|
| `entity` | yes | A LEDnetWF BLE light that can paint. |
| `title` | no | Card title. The default is the light's name. |
| `columns` | no | LEDs per row on the grid. By default the card uses at least 10 and adds more until the grid fits in about half the screen height, so the controls under it stay in view on a phone. |
| `serpentine` | no | `true` (the default) runs every other row right to left, as the vendor app draws the grid. `false` runs every row left to right. |
| `show_numbers` | no | `true` writes the LED number on each LED. |
| `language` | no | `en`, `de`, `es`, `fr`, `pl` or `pt`. The default is the language Home Assistant shows on that device, or English if the card does not have it. |
| `groups` | no | A list of stretches of LEDs, each with a `name`, a `from` and a `to`, to name the stretches the LEDs run along. See **Groups** below. |

**Painting**

<img src="docs/images/paint-card.png" width="331" alt="The paint card with a striped picture">

Pick a colour on the **Colour** tab, from the presets, from the colours already in the picture, or with the hue, saturation and brightness sliders. Then click or drag across the LEDs. Every stroke goes to the light as you make it. The grid numbers the LEDs from 1, in wiring order. The buttons along the top, from the left:

| Button | What it does |
|---|---|
| Brush | Paints with the brush colour. Clicking an LED that already has the brush colour turns it off. |
| Eraser | Turns LEDs off. The right mouse button erases with any tool. |
| Picker | Click an LED to take its colour for the brush. |
| Fill | Paints every LED with the brush colour. |
| Clear | Turns every LED off (it asks first). |
| Send all | Sends the whole picture again, for when the light and Home Assistant disagree, for example after the light lost power. |
| Groups | Turns the group headings on and off. Only shown when the card has `groups`. See **Groups** below. |
| Lock | Switches between painting and scrolling the page. A two-finger tap on the grid does the same. On a touch screen the card starts in scrolling mode. See **Scrolling past the card** below. |

The header counts the LEDs that are lit, and the row under the sliders lists the colours already in the picture, so a repainted stripe matches the one beside it.

Click the light's name in the header, the one with the small arrow, to open Home Assistant's own dialog for the light: on, off, brightness, colour, effects and history, with a link on to the device page. The card only paints. Everything else stays where Home Assistant already puts it.

**Scrolling past the card**

To paint, the grid has to take every touch, including the empty space between the LEDs. That leaves no way to scroll the dashboard past a tall card, so the card has two modes:

- **Scrolling**, the default on a phone or tablet: swipes move the page as they do anywhere else, and nothing is painted.
- **Painting**: the grid takes every touch, in any direction.

**Tap the grid with two fingers to swap between them.** The switch is under your finger wherever you are on a long card, which matters because the grid can be taller than the screen. The **Lock** button in the toolbar does the same thing, and the toolbar stays in view below Home Assistant's own header as you scroll.

The swap leaves the picture alone: the second finger undoes whatever the first one painted, and a pinch is not mistaken for a tap. With a mouse the card starts in painting mode, because a mouse never had the problem. The mode is per browser tab rather than a setting, so the card goes back to its starting state next time the dashboard loads, and nothing in the picture is lost either way.

A stroke the browser decides was a scroll after it had begun leaves the picture alone, so a swipe never sprinkles stray LEDs down the page.

**Groups**

A long run of numbered LEDs tells you nothing about where each one is. If the LEDs run along an eave, down a wall and over some steps, `groups` names each stretch:

```yaml
type: custom:lednetwf-paint-card
entity: light.outside
columns: 10
groups:
  - name: Front eave
    from: 1
    to: 35
  - name: Wall
    from: 36
    to: 47
  - name: Steps
    from: 48
    to: 60
```

<img src="docs/images/paint-card-groups.png" width="331" alt="The paint card with three named groups of LEDs">

Each group's LEDs start on a new row under its name, so the grid follows the building instead of one long run. The **Groups** button turns the headings off and back on.

LEDs outside every group keep their place and appear in a block of their own, without a heading, so a partial list of groups is fine. Ranges are counted from 1 and are inclusive at both ends. If two ranges claim the same LED, the one that starts first keeps it and the other is trimmed, so no LED is in two groups and no group name disappears.

**While an effect plays**

<img src="docs/images/paint-effect-bar.png" width="331" alt="The card while the light plays an effect, with the Show the picture button">

An effect replaces the picture on the light, and the light cannot report which LEDs are lit, so the grid would otherwise show a picture the light is not showing. While an effect plays, the header names it and a line under the grid says so. Painting, or **Show the picture**, sends the whole picture again and ends the effect.

**Motion tab**

<img src="docs/images/paint-motion-tab.png" width="331" alt="The Motion tab with the motion list, speed slider and shift buttons">

**Motion** animates the picture with the motions the light's own app offers (see the table above). The arrow button reverses the motions that have a direction: flowing water and accumulation on segment lamps, stream on FillLight lights. **Density** shows for the star motions, **Speed** for every motion. The arrows next to **Shift picture** move the whole picture one LED along.

**Pattern tab**

<img src="docs/images/paint-pattern-tab.png" width="331" alt="The Pattern tab with the picture as text and a ready-made automation">

The picture as one line of text, which you can copy, keep, paste back later or share. See [patterns](#patterns) for the format. Paste a pattern into the box and press **Apply** to paint it: a pattern always replaces the whole picture. **Copy automation** gives a ready-made `set_paint_pattern` action for this picture, to drop into an automation or a script.

Browsers only allow the clipboard on HTTPS pages. On a plain HTTP page the card tries the older copy command, and if that fails too, it selects the text so you can copy it yourself.

**Sending speed.** Changes go to the light as you paint. Segment lamps take one command per colour, so a picture with many colours takes longer to send. The other lights take the whole picture in one command.

### Patterns

A pattern is a whole picture as one line of text, one colour per LED from LED 1.

- A colour is an HTML colour code such as `#FF0000`. The `#` is optional, and upper or lower case both work.
- `off`, `-` or `#000000` turns an LED off.
- `#FF0000*10` repeats a colour 10 times, so a long strip needs only a short pattern. The count must be 1 or more.
- Commas, spaces and new lines all separate colours.
- LEDs after the end of the pattern are turned off. An empty pattern turns every LED off.
- Colours past the light's last LED are ignored, so one pattern works on lights of different lengths.

| Pattern | Picture |
|---|---|
| `#FF0000*15, #0000FF*45` | the first 15 LEDs red, the next 45 blue |
| `#FF0000, off, #00FF00, off` | LED 1 red, LED 3 green, the rest off |
| `#FF0000*3, #FFFFFF*3, #FF0000*3, #FFFFFF*3` | red and white stripes, three LEDs each |
| `ff8800 - - ff8800` | LEDs 1 and 4 orange |
| `off` | every LED off |

Segment lamps store colours as hue, saturation and brightness in whole percent, not as RGB, so a colour code is rounded to the nearest colour the lamp can show. For a copied pattern, the integration picks codes that come back as the same colour, so the pattern paints the same picture. Only some pale or dim colours have no exact code. Those colours can shift by a few degrees of hue, too little to see.

### Making your own patterns

There are three ways to make a pattern.

1. **Paint the picture on the card.** Open the **Pattern** tab and press **Copy pattern**, or **Copy automation** for a complete action. Paste the result into an automation or a script.
2. **Write the pattern by hand**, using the rules above. Start from a few bands of colour and use `*` to repeat.
3. **Build the pattern with a template.** The `pattern` field takes a template like any other action field, so the picture can follow a sensor, the time or anything else Home Assistant knows. The light's `led_count` attribute gives the number of LEDs. In the YAML editor, put a template after `>` on its own lines, as below. Try a template under **Developer tools > Template** first: the result should be a pattern.

Quote a pattern in YAML when it is on one line: a `#` outside quotes starts a comment.

Show a saved picture at sunset:

```yaml
triggers:
  - trigger: sun
    event: sunset
actions:
  - action: lednetwf_ble.set_paint_pattern
    target:
      entity_id: light.iotbtb6d
    data:
      pattern: "#FF0000*15, #0000FF*45"
```

Red and white stripes along the whole light, moving:

```yaml
actions:
  - action: lednetwf_ble.set_paint_pattern
    target:
      entity_id: light.living_room_strip
    data:
      pattern: >
        {{ (['#FF0000*3', '#FFFFFF*3'] * 50) | join(', ') }}
  - action: lednetwf_ble.set_paint_motion
    target:
      entity_id: light.living_room_strip
    data:
      motion: running
      speed: 40
```

The repeats past the end of the light are ignored, so the same action works on short and long lights.

A gradient from red at LED 1 to blue at the last LED:

```yaml
action: lednetwf_ble.set_paint_pattern
target:
  entity_id: light.circle_light
data:
  pattern: >
    {% set n = state_attr('light.circle_light', 'led_count') | int(0) %}
    {% for i in range(n) %}
    #{{ '%02X%02X%02X' | format((255 * (n - 1 - i) / (n - 1)) | int, 0, (255 * i / (n - 1)) | int) }}
    {% endfor %}
```

A bar that shows a phone's battery level, green for the charged part and off for the rest, updated whenever the level changes:

```yaml
triggers:
  - trigger: state
    entity_id: sensor.phone_battery_level
actions:
  - action: lednetwf_ble.set_paint_pattern
    target:
      entity_id: light.circle_light
    data:
      pattern: >
        {% set leds = state_attr('light.circle_light', 'led_count') | int(0) %}
        {% set lit = (states('sensor.phone_battery_level') | int(0) * leds / 100) | round(0) | int %}
        {{ '#00FF00*%d' % lit if lit > 0 else 'off' }}
```

A script that shows one of several saved pictures by name. Call it with `script.show_picture` and `picture: christmas`, for example from a button or a dropdown helper:

```yaml
alias: Show picture
fields:
  picture:
    example: christmas
variables:
  pictures:
    christmas: "#FF0000*3, #00FF00*3, #FF0000*3, #00FF00*3, #FFFFFF*6"
    halloween: "#FF6600*4, #6600CC*4, #FF6600*4, #6600CC*4"
    night: "#FF8800*2, off*10, #FF8800*2, off*10"
sequence:
  - action: lednetwf_ble.set_paint_pattern
    target:
      entity_id: light.circle_light
    data:
      pattern: "{{ pictures[picture] }}"
```

### The paint_leds action

| Field | Required | Values |
|---|---|---|
| `leds` | no | LED numbers from 1: one number, a list, or text such as `"1-10, 15"`. Empty means every LED. |
| `rgb_color` | one of these two, unless `erase` | `[R, G, B]`, each 0-255. |
| `hs_color` | | `[hue, saturation]`, hue 0-360, saturation 0-100. |
| `brightness` | no | 0-255, default 255. 0 turns the LEDs off. |
| `erase` | no | `true` turns the chosen LEDs off. |
| `replace` | no | `true` turns off every LED that is not chosen. |

The first ten LEDs red, the rest unchanged:

```yaml
action: lednetwf_ble.paint_leds
target:
  entity_id: light.iotbtb6d
data:
  leds: "1-10"
  rgb_color: [255, 0, 0]
```

Only LEDs 1, 3 and 5 lit, in dim blue:

```yaml
action: lednetwf_ble.paint_leds
target:
  entity_id: light.iotbtb6d
data:
  leds: [1, 3, 5]
  hs_color: [240, 100]
  brightness: 80
  replace: true
```

### The set_paint_pattern action

| Field | Required | Values |
|---|---|---|
| `pattern` | yes | A [pattern](#patterns), or a template that gives one. The pattern replaces the whole picture. |

A mistake in the pattern stops the action with an error that names the bad entry, counted from 1. The motion settings stay as they are: use `set_paint_motion` to change the motion. Examples are under [Making your own patterns](#making-your-own-patterns).

### The set_paint_motion action

| Field | Required | Values |
|---|---|---|
| `motion` | no | One of the light's motions, see the table at the top of [Painting LEDs](#painting-leds). A motion the light does not have stops the action with an error. |
| `reverse` | no | `true` runs the motion the other way: flowing water and accumulation on segment lamps, stream on FillLight lights. |
| `density` | no | 1-100, default 80. Used by the star motions on segment lamps. |
| `speed` | no | 1-100, default 100. |

Fields left out keep their value. The painted LEDs flowing slowly the other way on a segment lamp:

```yaml
action: lednetwf_ble.set_paint_motion
target:
  entity_id: light.iotbtb6d
data:
  motion: flowing_water
  reverse: true
  speed: 20
```

### Behaviour

- After painting, Home Assistant shows the light as on with no effect selected.
- Picking a colour, white or an effect on the light replaces the picture on the light. The integration keeps the picture: the next paint sends all of it again.
- Changes made in the vendor app do not reach the picture. Use **Send all** to put the picture back on the light.
- Most of these lights take one Bluetooth connection at a time. While the vendor app or another computer is connected to the light, Home Assistant shows it as unavailable and the card waits for it.
- The motion applies to the whole picture and stays when you paint more LEDs. `motion: still` stops it.
- Segment lamps with more than one segment cannot paint yet: no capture of one exists.

## Ceiling lamps with two lights

Product 0x3D ceiling lamps (sold as Briturn, among others) are two lights in one fitting: a white centre panel and an RGB ring around it. The vendor app shows them as **Main light** and **Secondary light** on two tabs, and the lamp keeps a separate on/off for each.

Home Assistant controls the lamp as one light, as the app does. Picking a colour temperature lights the centre panel and picking a colour lights the ring, and each turns the other off, which is the lamp's own behaviour rather than a limit of the integration.

The `lednetwf_ble.set_channel_power` action switches the two halves on their own, which the light card cannot do. Other lights reject the action with an error.

| Field | Required | Values |
|---|---|---|
| `main` | no | The white centre panel: `on`, `off`, or `unchanged` (the default). |
| `secondary` | no | The RGB ring: `on`, `off`, or `unchanged` (the default). |

At least one of the two has to be `on` or `off`.

Ring on, centre panel off:

```yaml
action: lednetwf_ble.set_channel_power
target:
  entity_id: light.ceiling_lamp
data:
  main: "off"
  secondary: "on"
```

The lamp reports which half is lit, under the `main_light_on` and `secondary_light_on` attributes of the light, so an automation can read the two back:

```yaml
{{ state_attr('light.ceiling_lamp', 'secondary_light_on') }}
```

The light entity itself is on while either half is lit, so turning one half off while the other stays on leaves the entity on. The ordinary on/off on the light card is unchanged, switching the lamp as the app's power button does.

## Bluetooth scanning, connections and proxies

Scanning and connections are separate things and use separate resources.

### Scanning

Scanning is how Home Assistant receives advertisements. Scanning never uses a connection slot.

- **Passive scanning**: Home Assistant only listens.
- **Active scanning**: Home Assistant also sends a scan request and receives the scan response. On these lights the scan response carries the live state.

The integration works in either mode. Discovery and control work with passive scanning. Active scanning adds live state: the entity follows changes made with a remote or the vendor app without a connection.

Scanners that cannot make connections, such as Shelly devices with Bluetooth scanning turned on, also count. From 3.0.2-beta3 their advertisements update the light's state. Control still needs a local adapter or an ESPHome proxy with `bluetooth_proxy:`, because a command needs a connection. A light heard only by such scanners shows as unavailable, unless [Always show as available](#always-show-as-available) is on.

Adverts that reach Home Assistant through a proxy without state of their own are ignored. This stops Home Assistant showing an old state that a proxy had remembered.

### Connections

A connection is made only when the integration sends a command. Each connection uses one of the adapter's or proxy's connection slots, and is dropped again after the disconnect delay. If you are short of slots, shorten the disconnect delay. The scanning mode has no effect on connection slots.

### Availability

A light is available while Home Assistant is connected to it, or while an adapter or proxy that can connect has heard it in the last few minutes. Home Assistant forgets a light after about 3 minutes without an advertisement and checks every 5 minutes, so an unplugged light shows as unavailable within about 3 to 8 minutes. It is available again as soon as Home Assistant hears it.

- A connected light stops advertising, so the connection counts on its own. After a connection closes, the light stays available for 60 seconds while it starts advertising again.
- While the vendor app is connected to the light, the light does not advertise, so Home Assistant shows it as unavailable after a few minutes.
- Home Assistant does not send commands to an unavailable light. If a light that still works goes unavailable now and then, because its adverts are missed, turn on [Always show as available](#always-show-as-available).

Up to 3.0.2-beta4, a light that had answered once stayed available until Home Assistant restarted, even when unplugged.

### ESPHome proxy notes

- ESPHome has two unrelated settings that are easy to confuse: `esp32_ble_tracker: scan_parameters: active: true` (scanning mode) and `bluetooth_proxy:` (connections, required for control).
- Active scanning adds very little load on an ESP32. Connections are the expensive part.
- The main reason to keep a proxy passive is battery-powered Bluetooth devices nearby: active scanning makes those devices answer scan requests, which drains their batteries. The scanning mode is set per proxy, so use active scanning near mains-powered lights and passive scanning near battery devices.

## Upgrading from 1.x: you must re-add your lights

> [!CAUTION]
> **Every light added with a 1.x release must be deleted and added again.** There is no automatic migration from 1.x.

Version 2 was a rewrite, and 3.x builds on it. A light added under 1.x is missing the device data the integration now relies on. If you skip this step the light is treated as an unknown device: controls are missing, and brightness, colour and effects may do nothing or send the wrong commands.

Do this for **each** light, in this order:

1. In **Settings** > **Devices & services** > **LEDnetWF BLE**, delete the light.
2. Install the new release and restart Home Assistant.
3. Add the light again when it is discovered, or with **Add integration** > **LEDnetWF BLE**.
4. Fix any automations, scenes and dashboards that used the old entity IDs or effect names.

From 3.0.2, a light still set up by 1.x shows a notice under **Settings** > **Repairs** with these steps. The notice goes away once the device is deleted.

Lights added with any 2.x release (including the betas) do not need to be re-added.

## Upgrading from 2.x

No re-adding is needed. Most lights keep working as they were. Check these if you have them:

1. **Effect names changed on some lights.** IOTBT segment lamps have named scenes instead of "Effect 1" to "Effect N". IOTBT string lights 87, 88, 100 and 195 use the vendor app's scene list, so some scene names changed. Product 134 has the string-light scenes instead of "Effect 1" to "Effect 12". Re-pick effects in automations and scenes that use these lights.
2. **About 60 IOTBT product IDs now detect their command set automatically.** If you set the [IOTBT protocol](#iotbt-protocol) option by hand, try setting it back to `auto`.
3. **The sunset lamp (0x27)** has a white mode instead of a colour temperature slider. The lamp has a single warm-white LED, so the slider never changed anything.
4. **IOTBT lights no longer list "Sound Reactive"**, which they ignored. Their own music modes are still there.
5. **Products 0xA1, 0xA2, 0x06, 0x08, 0x3C, 0x44, 0x48 and 0x54** get the vendor app's own power and colour commands. If something worked on 2.0.0 and stops working, please [log an issue](#reporting-a-bug) with a debug log and your product ID.
6. **The `led_version` attribute on IOTBT lights** shows the real LED version. The old value was the firmware version.

## Reporting a bug

Please [open an issue](https://github.com/8none1/lednetwf_ble/issues) and include:

1. The Bluetooth name of the light (for example `IOTBT65C` or `LEDnetWF02001D0CDA81`), where you bought the light, and which phone app controls it.
2. What works and what does not: power, colour, brightness, white, effects.
3. Your Home Assistant version, the integration version, and how Bluetooth reaches the light (USB adapter, ESPHome proxy).
4. A debug log covering at least one command. [TROUBLESHOOTING.md](TROUBLESHOOTING.md) explains how to capture a debug log.
5. From 3.0.2-beta3, the light's diagnostics file (**Download diagnostics** in the light's three-dot menu on the integration page).

These log lines tell us the most, so please check they are in the file:

- `Device identity for ...`: written before the first command of each debug session. The line gives the product IDs, firmware versions and raw advertisement data that identify the model.
- `Sending to ...`: the bytes of every command sent to the light.
- `Advert via ... raw=...`: the advertisements received from the light, with the raw packet.

For a light that is not supported at all, a capture of the vendor app controlling the light is the most useful thing you can send. See the [BLE traffic sniffing guide](SNIFFING_BLE_TRAFFIC.md).

## Developer documentation

- [protocol_docs/INDEX.md](protocol_docs/INDEX.md): the BLE protocol, as worked out from captures and from the decompiled vendor apps
- [SNIFFING_BLE_TRAFFIC.md](SNIFFING_BLE_TRAFFIC.md): capturing traffic and decompiling the vendor app
- `python3 -m pytest tests -q` runs the test suite

## Credits

- https://github.com/dave-code-ruiz/elkbledom for most of the original Home Assistant integration code
- https://openclipart.org/detail/185270/light-bulb-icon for the original icon
- [iceludek](https://github.com/iceludek) (Wojciech Górecki) for per-LED painting and the paint card (#173)
- [Vivswan](https://github.com/Vivswan) (Vivswan Shah) for availability following Bluetooth presence (#177), and for finding and fixing the stale service cache that left a light unreachable until a restart (#212)
- Everyone who has provided captures, logs and test reports. Captures are what make support for new devices possible.

Special thanks to those who bought me a coffee:

- [DasMiMiMi](https://github.com/DasMiMiMi)

## Support

Adding support for new lights usually means buying one. If you would like to help with that cost you can make a small contribution at https://coff.ee/8none1. There is no obligation, and the software is free to use. Any money raised goes only towards lights to build support for. A contribution does not buy a bug fix or support for a particular light. Issues where hardware is needed are listed here: https://github.com/8none1/lednetwf_ble/labels/needs_hardware
