#!/usr/bin/env python3
"""Record docs/images/paint-demo.gif and paint-effect-bar.png, then put the light back.

Unlike tools/capture_card_screenshots.py, which only reads, this **drives the
light**: it clears the picture, paints three bands and some single LEDs while
recording, then plays an effect for the still. Do not run it against a light in
a room somebody is using.

It restores afterwards, in a finally block so a crash still restores: it sends
RESTORE_PATTERN back and switches the light off. Set RESTORE_PATTERN to the
light's current picture first, which the card's Pattern tab shows under "This
picture as a pattern", or the picture will not come back.

    .venv/bin/playwright install chromium
    .venv/bin/python tools/record_card_demo.py        # edit the constants below

Then turn the video into the GIF the README uses (ffmpeg, cropped to the card,
trimmed past the setting-up):

    ffmpeg -y -ss 15 -i video/demo.webm \
      -vf "crop=404:640:8:58,fps=12,scale=340:-1:flags=lanczos,
           split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=3" \
      -loop 0 docs/images/paint-demo.gif

The crop is for a 420x900 viewport; check a frame and adjust if the card moves.

Two things this learnt the hard way. The first press on the canvas scrolls the
page, so it settles that before recording anything worth keeping. And the
canvas box is re-read for every stroke, because coordinates read once go stale
the moment the page moves and the strokes then land on the wrong LEDs.

The card title is overridden, because a light's friendly name is often a
person's name and these images go in a public README.
"""
import asyncio, json, urllib.request
from pathlib import Path
from playwright.async_api import async_playwright

URL = "http://homeassistant.local:8123"            # your Home Assistant
TOKEN = Path("~/.ha_token").expanduser().read_text().strip()   # never commit this
OUT = Path("docs/images")
VID = Path("video")
CARD = "lednetwf-paint-card"
DASH = "/dashboard-name/view"                      # the dashboard holding a paint card
ENTITY = "light.my_strip"                          # a light that can paint
TITLE = "Monitor strip"            # shown instead of the friendly name, often a person's
EFFECT = "Effect 1"                # for paint-effect-bar.png
RESTORE_PATTERN = "#FF0000*30, #FFFFFF*30, #0000FF*30"   # the light's picture BEFORE you run this

CURSOR = """
window.addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  c.style.cssText = 'position:fixed;left:-60px;top:-60px;width:22px;height:22px;margin:-11px 0 0 -11px;'
    + 'border-radius:50%;background:rgba(0,0,0,.25);border:2px solid #fff;box-shadow:0 0 0 1px #333;'
    + 'z-index:2147483647;pointer-events:none;transition:transform .08s';
  document.body.appendChild(c);
  document.addEventListener('mousemove', e => { c.style.left = e.clientX+'px'; c.style.top = e.clientY+'px'; }, true);
  document.addEventListener('mousedown', () => c.style.transform = 'scale(.7)', true);
  document.addEventListener('mouseup', () => c.style.transform = '', true);
});
"""


def service(domain, name, data):
    req = urllib.request.Request(
        f"{URL}/api/services/{domain}/{name}", method="POST",
        data=json.dumps(data).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status


def restore():
    print("restoring:", service("lednetwf_ble", "set_paint_pattern",
                                {"entity_id": ENTITY, "pattern": RESTORE_PATTERN}), end=" ")
    print("| off:", service("light", "turn_off", {"entity_id": ENTITY}))


async def run():
    VID.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(
            viewport={"width": 420, "height": 900}, device_scale_factor=2,
            record_video_dir=str(VID), record_video_size={"width": 420, "height": 900})
        await ctx.add_init_script(CURSOR)
        page = await ctx.new_page()
        await page.goto(f"{URL}/auth/authorize")
        await page.evaluate(
            "([t,u]) => localStorage.setItem('hassTokens', JSON.stringify("
            "{hassUrl:u, clientId:u+'/', access_token:t, token_type:'Bearer',"
            " expires_in:1e9, expires:Date.now()+1e12, refresh_token:''}))", [TOKEN, URL])
        await page.goto(URL + DASH)
        await page.locator(CARD).first.wait_for(timeout=40000)
        await page.wait_for_timeout(3000)

        cards = page.locator(CARD)
        entities = await cards.evaluate_all("els => els.map(e => e._config && e._config.entity)")
        index = entities.index(ENTITY)
        card = cards.nth(index)
        await card.evaluate("(el, t) => el.setConfig({...el._config, title: t})", TITLE)
        await page.wait_for_timeout(800)
        await card.scroll_into_view_if_needed()
        await page.wait_for_timeout(1200)

        # Empty the grid first: the reset re-renders the card, and anything
        # that re-renders can move the page under us.
        service("lednetwf_ble", "set_paint_pattern", {"entity_id": ENTITY, "pattern": "off"})
        await page.wait_for_timeout(3000)

        # Park the card at the top of the viewport and keep it there, so the
        # recording frames it and the coordinates below stay true.
        await card.evaluate("el => el.scrollIntoView({block: 'start'})")
        await page.wait_for_timeout(1500)

        async def canvas_box():
            b = await card.locator("canvas").bounding_box()
            if b["y"] < 0 or b["y"] + b["height"] > 900:
                await card.evaluate("el => el.scrollIntoView({block: 'start'})")
                await page.wait_for_timeout(800)
                b = await card.locator("canvas").bounding_box()
            return b

        cols, rows = 10, 9

        async def at(col, row):
            # Re-read every time: the first press scrolls the page a little,
            # and stale coordinates paint the wrong LED.
            b = await canvas_box()
            return (b["x"] + (b["width"] / cols) * (col + 0.5),
                    b["y"] + (b["height"] / rows) * (row + 0.5))

        # Settle the scroll before anything worth recording: the first press on
        # the canvas moves the page, and this gets that over with.
        sx, sy = await at(0, 0)
        await page.mouse.move(sx, sy)
        await page.mouse.down()
        await page.mouse.up()
        await page.wait_for_timeout(600)
        service("lednetwf_ble", "set_paint_pattern", {"entity_id": ENTITY, "pattern": "off"})
        await page.wait_for_timeout(2500)
        await card.evaluate("el => el.scrollIntoView({block: 'start'})")
        await page.wait_for_timeout(1200)
        print("settled canvas box:", {k: round(v) for k, v in (await canvas_box()).items()})

        async def swatch(n):
            await card.evaluate(
                "(el, i) => el.shadowRoot.querySelectorAll('.swatches .swatch')[i].click()", n)
            await page.wait_for_timeout(450)

        # Paint three bands, one colour per row pair, dragging along each row.
        for colour, band in ((0, 0), (3, 3), (5, 6)):
            await swatch(colour)
            for row in range(band, band + 3):
                x0, y = await at(0, row)
                x1, _ = await at(cols - 1, row)
                await page.mouse.move(x0, y)
                await page.mouse.down()
                steps = 18
                for i in range(1, steps + 1):
                    await page.mouse.move(x0 + (x1 - x0) * i / steps, y)
                    await page.wait_for_timeout(16)
                await page.mouse.up()
                await page.wait_for_timeout(260)

        # A few taps to show single LEDs going on and off.
        await swatch(8)
        for col in (1, 4, 7):
            x, y = await at(col, 4)
            await page.mouse.move(x, y)
            await page.mouse.down(); await page.wait_for_timeout(90); await page.mouse.up()
            await page.wait_for_timeout(380)
        await page.wait_for_timeout(1500)

        video = page.video
        await ctx.close()
        path = await video.path()
        Path(path).replace(VID / "demo.webm")
        print("video:", VID / "demo.webm")

        # Effect bar: a still of the card while the lamp plays an effect.
        ctx2 = await browser.new_context(viewport={"width": 1280, "height": 1400}, device_scale_factor=2)
        page2 = await ctx2.new_page()
        await page2.goto(f"{URL}/auth/authorize")
        await page2.evaluate(
            "([t,u]) => localStorage.setItem('hassTokens', JSON.stringify("
            "{hassUrl:u, clientId:u+'/', access_token:t, token_type:'Bearer',"
            " expires_in:1e9, expires:Date.now()+1e12, refresh_token:''}))", [TOKEN, URL])
        service("light", "turn_on", {"entity_id": ENTITY, "effect": EFFECT})
        await asyncio.sleep(4)
        await page2.goto(URL + DASH)
        await page2.locator(CARD).first.wait_for(timeout=40000)
        await page2.wait_for_timeout(4000)
        c2 = page2.locator(CARD).nth(index)
        await c2.evaluate("(el, t) => el.setConfig({...el._config, title: t})", TITLE)
        await page2.wait_for_timeout(800)
        await c2.scroll_into_view_if_needed()
        await page2.wait_for_timeout(1200)
        await c2.screenshot(path=str(OUT / "paint-effect-bar.png"))
        print("wrote paint-effect-bar.png")
        await browser.close()


try:
    asyncio.run(run())
finally:
    restore()
