# 🎨 Paint your lights, one LED at a time

Beta. This release adds **LED painting**: every LED in its own colour, held still or animated by the light. Paint by hand on a new dashboard card, or send a whole picture from an automation as one line of text.

Thanks to @iceludek for the original painting code, the paint card and the actions (#173).

People have asked for painting for a long time, and several offered pull requests. I held back, because it adds a lot of code for a feature only some lights have. There has been enough demand now that adding it just before Christmas seemed the right thing to do.

## Which lights

| Light | Product ID | Motions |
|---|---|---|
| IOTBT segment lamps with one segment, for example the IOTBTB6D lamp | segment family, such as 170 | still, flowing water, three twinkling stars motions, stars appear, stars fade, accumulation |
| FillLight ring and circle lights | 0x1D | still, stream, strobe, jump |
| Symphony strip controllers | 0xA3, 0xA4, 0xA7 | still, running, strobe, jump |
| Symphony strip controllers with Twinkly | 0xA9 | as above, plus twinkly |

Tested on products 170, 0x1D and 0xA3. Products 0xA4, 0xA7 and 0xA9 are untested: if you have one, please say whether painting works.

## The paint card

Add a card of type `custom:lednetwf-paint-card`, listed in the card picker as **LEDnetWF paint**. Reload the browser page after upgrading.

```yaml
type: custom:lednetwf-paint-card
entity: light.my_light
```

- Tap or drag on the LED grid to paint. Fill, clear, eraser, colour picker and **Shift picture** are included.
- **Motion** animates the picture with the motions the light's own app offers, with speed, and density for the star motions.
- **Effects** plays the light's built-in effects. Painting again brings the picture back.
- **Pattern** copies the picture as text, or a complete automation action, and paints a pasted pattern.
- Available in English, German, Spanish, French, Polish and Portuguese.

The card loads only when a light that can paint is set up. Nothing changes for other lights.

## Patterns: pictures as text

A pattern is a whole picture as one line of text, one HTML colour code per LED, starting at LED 1.

| Pattern | Picture |
|---|---|
| `#FF0000*15, #0000FF*45` | 15 red LEDs, then 45 blue |
| `#FF0000, off, #00FF00, off` | LED 1 red, LED 3 green, the rest off |
| `#FF0000*3, #FFFFFF*3, #FF0000*3, #FFFFFF*3` | red and white stripes |

`*N` repeats a colour, and `off` or `-` turns an LED off. LEDs after the pattern go off, and entries past the end of the light are ignored.

## New actions

- `lednetwf_ble.set_paint_pattern` paints a whole picture from a pattern.
- `lednetwf_ble.paint_leds` paints chosen LEDs in one colour, for example `leds: "1-10"`.
- `lednetwf_ble.set_paint_motion` sets the motion, speed, direction and density.

Show a picture at sunset:

```yaml
triggers:
  - trigger: sun
    event: sunset
actions:
  - action: lednetwf_ble.set_paint_pattern
    target:
      entity_id: light.my_light
    data:
      pattern: "#FF0000*3, #00FF00*3, #FF0000*3, #00FF00*3, #FFFFFF*6"
```

The pattern field takes templates, so a picture can follow a sensor. A battery level bar:

```yaml
pattern: >
  {% set leds = state_attr('light.my_light', 'led_count') | int(0) %}
  {% set lit = (states('sensor.phone_battery_level') | int(0) * leds / 100) | round(0) | int %}
  {{ '#00FF00*%d' % lit if lit > 0 else 'off' }}
```

The README has more examples, among them a gradient, moving stripes and a script that switches between saved pictures: [Painting LEDs](https://github.com/8none1/lednetwf_ble#painting-leds).

## Availability

- A light now shows as unavailable within about 3 to 8 minutes of losing power, and is available again as soon as Home Assistant hears it. Before, a light that had answered once stayed available with its last state (issue #176, PR #177, thanks @Vivswan).
- After a connection ends, a light stays available for 60 seconds while it starts advertising again. The Background light entity now follows its light's availability.
- Home Assistant does not send commands to an unavailable light. A light heard only by scanners that cannot connect, such as a Shelly, now shows as unavailable.
- New option, **Always show as available**, in the light's options, off by default. Turn it on if a light goes unavailable while it still works, for example when few Bluetooth adapters or proxies reach it. An unplugged light then keeps showing its last state. See [Availability](https://github.com/8none1/lednetwf_ble#availability).

## New light: product 73

- The IOTBT dual-colour string light (product 73, for example the Starway SW-LSL-80-800) gets the vendor app's 17 effects and 10 music modes, and brightness without the colour picker it cannot use (PR #163, thanks @APStract-se).

## Also changed

- Commands too long for one Bluetooth packet are now split into several packets, as the vendor apps do.
- The picture is saved across restarts. A damaged saved picture cannot stop lights loading.
- The card checks the Home Assistant user's permissions for the light.

Everything from 3.0.2-beta1 to beta4 is included. The full 4.0.0 release is planned for next week, so please report problems with this beta before then.
