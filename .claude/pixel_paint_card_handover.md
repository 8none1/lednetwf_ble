# Adding a pixel painting card to a Home Assistant LED integration

A handover note for an agent working on a custom integration for an addressable LED
controller. Nothing here is specific to one vendor or one transport. Written by the
agent on the LEDnetWF BLE integration, where the design described below is shipping.

Throughout, `my_leds` stands for your integration's domain. Replace it everywhere.

---

## 1. What the feature is

The user gets a Lovelace card showing their light as a grid of numbered LEDs. They pick
a colour and tap or drag across the grid. Each LED keeps the colour painted on it, so the
strip or curtain can show an arbitrary picture rather than one colour or a canned effect.
Alongside the grid the card offers a motion setting (still, twinkle, flow, and whatever
else the hardware supports), an effects tab that falls back to the light's normal effect
list, and a pattern tab that turns the whole picture into a short string for copying into
an automation.

The point of the card is that per-LED control is unusable through normal Home Assistant
UI. A service call with a list of 200 colours is not something anyone will hand-write
twice.

---

## 2. Architecture

Four parts, in dependency order:

1. **Device layer.** Your existing controller class gains a picture (a map of LED number
   to colour), a motion setting, and a method that sends a set of changes to the
   hardware.
2. **Storage.** Most LED controllers cannot report their current picture, so the
   integration remembers each one and restores the picture on restart.
3. **Websocket API.** Two commands, subscribe and update, registered by the integration.
   The card talks to the integration over them.
4. **Card.** One JavaScript file shipped inside the integration, served by the
   integration over HTTP and auto-loaded onto dashboards. No HACS frontend repository,
   no manual resource entry.

Why websocket rather than service calls and state attributes:

- A picture of 200 LEDs does not belong in a state attribute. Attributes are recorded in
  the database on every change and will flood the recorder.
- The card needs live updates when something else changes the picture (an automation, a
  second browser tab, a restart restoring stored pixels). A subscription gives that.
- Service calls give no return value. The card needs to know whether a send failed so it
  can show an error and roll back.

The one thing you must not forget: **websocket commands bypass the entity permission
check that service calls get**. Check permissions yourself in both handlers. See 4.4.

---

## 3. Data model

Keep this identical to ours unless the hardware forces otherwise. It is the part the
card and the integration must agree on.

- **LED numbering is 1-based** and contiguous, LED 1 to `led_count`. Physical wiring
  order. The card handles serpentine layouts at display time, never in the data.
- **A pixel is `[hue, saturation, value]`**: hue 0 to 359, saturation 0 to 100, value 1
  to 100. HSV rather than RGB because almost every LED protocol in this space carries
  hue and saturation, and because brightness then survives a colour change.
- **Value 0 means the LED is off.** The wire format for a change list uses `null`, the
  stored and broadcast format uses value 0. Pick one meaning per direction and document
  the choice.
- **The picture is sparse.** A map of LED number to colour, where a missing LED is off.
  Most pictures touch a handful of LEDs.
- **Motion** is a small dict: `{name, reverse, density, speed}`. `name` comes from a
  per-device list (see 4.6), `reverse` only applies to some motion names, `density` and
  `speed` are 1 to 100. Motion rides along with every paint command on our hardware;
  yours may send it separately.
- **LED count** is whatever the light reports, or whatever the user configured. The card
  cannot draw anything without the LED count, so plan for the "not known yet" state.

---

## 4. Integration side

### 4.1 Manifest

```json
"dependencies": ["frontend", "http", "websocket_api"]
```

Plus whatever transport you already depend on. Missing `frontend` is the usual reason
`add_extra_js_url` blows up at startup.

### 4.2 Wiring

Three hooks, in a new module (ours is `paint_api.py`):

- `async_setup(hass, config)`, once per installation: load stored pictures, register the
  two websocket commands.
- `async_setup_entry`, per device: hand the device its stored picture, subscribe to its
  changes so they get stored, and register the card the first time a device that can
  paint appears. Return the detach function and pass it to `entry.async_on_unload`.
- `async_remove_entry`, per device: drop the stored picture of a deleted device.

Registering the card only when a capable device exists matters. Installations with no
paintable hardware then never load the JavaScript, which is a real cost on a dashboard.

### 4.3 Serving the card

```python
CARD_FILE = Path(__file__).parent / "frontend" / "my-leds-paint-card.js"
CARD_URL = f"/{DOMAIN}/my-leds-paint-card.js"

async def _async_register_card(hass):
    content = await hass.async_add_executor_job(CARD_FILE.read_bytes)
    version = hashlib.sha1(content, usedforsecurity=False).hexdigest()[:10]
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(CARD_FILE), False)]
    )
    # The query string changes with the file, so browsers fetch the new version.
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")
```

Notes:

- Cache headers off, and a content hash in the query string. Without the hash your users
  will run an old card after every update and will report bugs you already fixed.
- `StaticPathConfig` needs Home Assistant 2024.7 or later. Fall back to
  `hass.http.register_static_path` behind `try/except ImportError` if you support older.
- Register exactly once. Guard with a flag, since several config entries will race.
- Wrap the whole thing in `try/except` and log. A card that fails to register must not
  stop the lights from working.

### 4.4 Websocket contract

Two commands. Keep the shapes; they are the result of several rewrites.

**`my_leds/paint/subscribe {entity_id}`**

Sends the picture immediately and again after every change:

```json
{
  "supported": true,
  "led_count": 200,
  "pixels": [[1, 0, 100, 100], [2, 240, 100, 50]],
  "pattern": "#FF0000*15, #0000FF*45",
  "motion": {"name": "still", "reverse": false, "density": 80, "speed": 100},
  "motions": ["still", "flowing_water", "twinkly"],
  "directional_motions": ["flowing_water"],
  "uses_density": true
}
```

The last three fields let one card serve several hardware families without knowing any
of them. The card renders the motion picker from `motions`, shows the direction toggle
only for names in `directional_motions`, and hides the density slider when
`uses_density` is false.

**`my_leds/paint/update {entity_id, pixels?, pattern?, replace?, full?, motion?}`**

- `pixels`: `[[led, hue, sat, value], ...]`, value 0 turns that LED off. Only the LEDs
  being changed.
- `pattern`: a pattern string instead of pixels, which replaces the whole picture.
  Reject a message carrying both.
- `replace`: the given pixels are the whole picture, so every LED left out goes off.
- `full`: send the whole picture to the hardware even if the integration believes the
  hardware already shows a given LED. The card's "Send all" button, for when the light
  and Home Assistant have drifted apart.
- `motion`: any subset of the motion fields.

Validate lengths with voluptuous at the schema level (`vol.Length(max=...)` on the pixel
list, a cap on pattern string length). A websocket client can send anything.

Error codes the card should recognise, each with a sentence the user can act on:
`not_found`, `not_ready` (device not set up yet), `not_supported`, `led_count_unknown`,
`send_failed`, plus `unauthorized` and `invalid_format`.

**Permissions.** Do this in both handlers:

```python
if not connection.user.permissions.check_entity(msg["entity_id"], POLICY_READ):
    connection.send_error(msg["id"], websocket_api.ERR_UNAUTHORIZED, "...")
    return
```

`POLICY_READ` for subscribe, `POLICY_CONTROL` for update. Service calls get this check
for free; websocket commands do not. Without the check a restricted user can read and
control a light they were never given.

### 4.5 Storage

`homeassistant.helpers.storage.Store`, one key for the integration, keyed by a stable
device address rather than by entity or config entry id:

```python
{"<address>": {"pixels": [[led, h, s, v], ...], "motion": {...}}}
```

Use `async_delay_save` with a delay of about 10 seconds, so dragging a brush across 50
LEDs does not write the file 50 times. Catch exceptions on load and start empty: a
storage file from a newer version after a downgrade must not stop the integration.

Keep the card subscriptions in this same object, keyed by address, **not** on the device
instance. Reloading a config entry builds a new device object, and an open card must
follow the light across the reload.

### 4.6 What your device class must expose

The checklist. Ours is `LEDNetWFDevice`; yours will differ in everything but these
names:

| Member | Purpose |
|---|---|
| `supports_paint` | Can this particular device paint single LEDs? |
| `paint_led_count` | LED count, or `None` when not known yet |
| `async_ensure_paint_led_count()` | Query the hardware for the count, cache it |
| `paint_pixels` | The current picture, as a map |
| `paint_motion` | The current motion settings |
| `paint_motion_names` | Motion names this device supports |
| `paint_directional_motions` | Which of those take a direction |
| `paint_uses_density` | Whether density applies |
| `paint_leds(changes, *, full, replace, motion)` | Apply and send. Returns success |
| `restore_paint(pixels, motion)` | Load a stored picture at startup |
| `add_paint_listener(cb)` | Notify on change, returns the remove function |
| `updated_paint_motion(dict)` | Merge a partial motion update, validating the name |
| `command_lock` | An asyncio lock serialising commands to this device |

`paint_leds` holds the only real complexity. It updates the stored picture first, works
out the smallest set of wire commands, sends them, and returns False if any send failed.
After a failure, mark the device so the next call sends the whole picture again. Do not
leave Home Assistant believing the hardware shows something it does not.

### 4.7 Services alongside the card

The card is for humans. Automations need services, and the same code path serves both:

- `paint_leds`: `leds` ("1-10, 15"), `rgb_color` or `hs_color`, `brightness`, `erase`,
  `replace`.
- `set_paint_pattern`: one `pattern` string.
- `set_paint_motion`: `motion`, `reverse`, `density`, `speed`.

Target by entity, `target.entity.integration: my_leds`. Give the card a "Copy
automation" button that produces a ready-made `set_paint_pattern` call for the picture
on screen; that one button removes most of the support questions about automating a
picture.

---

## 5. The card

One file, vanilla `HTMLElement` with a shadow root, no build step, no Lit import. Ours
is about 1100 lines and 57 KB. A build step in a custom integration is a maintenance
cost with no payoff here.

### 5.1 Lovelace API surface

- `setConfig(config)`: throw on anything invalid.
- `set hass(hass)`: subscribe on first call and whenever the configured entity changes.
- `getCardSize()`: estimate from the row count.
- `static getConfigForm()`: a selector schema, so the visual editor works without a
  separate editor element. The entity selector should filter to your integration:
  `{ entity: { domain: "light", integration: "my_leds" } }`.
- `static getStubConfig(hass)`: pick a plausible entity so the card preview is not blank.
- Register with `customElements.define` plus a `window.customCards.push({type, name,
  description})` entry, guarded by `if (!customElements.get(CARD_TYPE))`. The guard
  matters because the file can be loaded twice during a reload.

### 5.2 Card config

```yaml
type: custom:my-leds-paint-card
entity: light.my_lamp     # required
title: My lamp            # optional, defaults to the light's name
columns: 10               # optional, LEDs per row
serpentine: true          # optional, every other row drawn right to left
show_numbers: false       # optional
language: pl              # optional, defaults to the Home Assistant language
```

Default the column count so the grid occupies roughly half the screen height, with a
sensible floor. A 200 LED strip in one row is unusable on a phone.

### 5.3 Behaviour worth copying

- **Draw on a canvas**, not 200 DOM nodes. Use a `ResizeObserver` to redraw.
- **Batch the sends.** Collect changes in a pending map and flush on a timer of about
  80 ms. Dragging across 30 LEDs then becomes two or three commands rather than 30.
- **Three maps, not one**: confirmed pixels from the integration, pending changes not
  yet sent, and changes in flight. Draw the union. On failure, drop the in-flight map
  and let the next subscription message correct the display.
- **Tap an LED that already holds the brush colour to turn the LED off.** Discovered by
  watching how people actually use the grid.
- **Right mouse button is the eraser**, and a long press on touch.
- Tools worth having: brush, eraser, colour picker (take the colour under the finger),
  fill, clear (with a confirmation), send all, and a shift control that rotates the whole
  picture by one LED.
- Show "N of M LEDs lit" and the swatches already used in the picture. People repaint
  with a colour they used earlier far more often than they pick a new one.
- Put effects on a second tab, driven by the light's own `effect_list` attribute and
  `light.turn_on`. The card does not need to know your effect names.

### 5.4 What the user has to do

Nothing, if you serve the card as in 4.3. No resource to add, no HACS frontend
repository, no YAML. The card appears in the "Add card" picker as soon as one capable
device is set up.

Worth saying in your documentation anyway:

- A hard refresh is needed if their browser cached a previous version and your hash
  busting is wrong.
- YAML-mode dashboards still need the card added to the YAML by hand, since the
  dashboard is not editable in the UI. The resource itself is still automatic.
- Non-admin users need the entity in their permitted set.

---

## 6. Pattern strings

A whole picture as one line, for automations, for sharing, and for the card's copy
button:

```
#FF0000*15, #0000FF*45, off*10, #00FF00
```

One colour per LED from LED 1, `*N` repeats, `off` or `-` turns LEDs off, whitespace and
commas both separate. Parsing gives a change set for every LED from 1 to the LED count,
so applying a pattern always replaces the whole picture.

Round-tripping is the subtle part. Convert HSV to `#RRGGBB` for display, then choose the
hex code so that parsing the code back gives the same HSV where possible. Pick a cap on
the string length and enforce it in the websocket schema.

---

## 7. Transport rules

Generic, whatever the wire:

- **One command at a time per device.** Take an asyncio lock around every exchange,
  including the LED count query. Most of these controllers keep a single pending reply
  and will time out on overlapping requests.
- **Leave a gap between frames.** Ours needs about 50 ms. Too fast and the controller
  drops frames silently, which looks like a half-painted strip.
- **Work out the minimum commands.** If the protocol carries a colour plus a set of LED
  indices, group the picture by colour, one command per colour. If it carries one frame
  of every LED's colour, send one frame. Either way, do not send one command per LED.
- **Know when the hardware is showing something else.** After an effect, a power cycle,
  or any command from the vendor app, the picture in the integration is a guess. Track
  that state and send the whole picture on the next paint.
- **Cap the LED count** per protocol and refuse politely above the cap.
- **Query the LED count lazily**, on the first subscription, and only one query per
  device at a time. Send the subscription message again when the answer arrives so the
  card stops showing "waiting".

---

## 8. Tests

The parts worth unit testing, all without hardware:

1. Pixel list to map and back, including the off sentinel at both ends.
2. Pattern parse and format, with a round-trip test over random pictures.
3. Change planning: given a picture and a change set, assert the exact frames.
4. `replace` turning off the LEDs left out, and `full` forcing a whole-picture send.
5. Motion validation: an unknown name for that device is rejected.
6. The websocket handlers, including both permission denials and each error code.
7. Subscription survival across a config entry reload.
8. Restore from storage, including a corrupt stored picture.

Ours is about 120 tests over the painting feature. Most of the bugs found after release
were in the card, which is the untested part, so weigh a basic DOM test if you have the
appetite.

---

## 9. Pitfalls we hit

- Subscriptions kept on the device object died silently on every config entry reload.
- The card was registered per config entry, so a second light registered the static path
  twice and Home Assistant logged an error at startup.
- Without the content hash in the URL, browsers served a stale card for days.
- Websocket handlers without the permission check exposed lights to restricted users.
- Storing on every pixel change wrote the storage file hundreds of times during a drag.
- A failed send left the integration believing the hardware had the new picture, so the
  next incremental paint produced a picture that did not match the screen.
- Hue and saturation are not interchangeable between protocols: ours packs hue into 9
  bits across two bytes, so a naive byte-level copy from one family to another produced
  colours off by a degree or two and a confusing bug report.

---

## 10. Suggested order of work

1. Device layer: picture, motion, `paint_leds`, one protocol. Tests, no UI.
2. Services, so painting is usable from Developer Tools before any card exists.
3. Storage and restore.
4. Websocket subscribe and update, with permissions and errors.
5. Card: grid, brush, eraser, send batching. Ship it here.
6. Motion, patterns, effects tab, the extra tools.

Stopping after step 2 already gives a working feature for automations. Steps 4 and 5 are
what make the feature usable by a person, and are about two days of work together.
