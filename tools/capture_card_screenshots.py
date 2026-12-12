#!/usr/bin/env python3
"""Screenshot the paint card against a real Home Assistant, for the README.

The card's look only exists in a browser, so the README images have to be taken
from a running Home Assistant with a light that can paint. This drives a
headless Chromium with Playwright and writes one PNG per shot.

    python3 -m venv .venv && .venv/bin/pip install playwright
    .venv/bin/playwright install chromium
    .venv/bin/python tools/capture_card_screenshots.py \
        --url http://homeassistant.local:8123 \
        --token-file ~/.ha_token \
        --dashboard /dashboard-name/view \
        --entity light.my_strip \
        --out docs/images

Put the long-lived access token in a file; never pass it on the command line,
where it would land in the shell history, and never commit it.

Group headings are applied with the card's own setConfig in the browser, so the
stored dashboard is never written to and there is nothing to undo afterwards.
The script reloads the page at the end and prints a line confirming the card is
back to the dashboard's own config.

Not retaken here, because both need the light driven rather than just read:
paint-effect-bar.png (an effect has to be playing) and paint-demo.gif (a
recording of painting, made with ffmpeg from a Playwright video).
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

CARD = "lednetwf-paint-card"

# Three stretches of a 90-LED monitor strip, to show what groups look like.
# Any ranges inside the light's LED count will do.
DEMO_GROUPS = [
    {"name": "Top edge", "from": 1, "to": 30},
    {"name": "Right side", "from": 31, "to": 60},
    {"name": "Bottom edge", "from": 61, "to": 90},
]

LOGIN = (
    "([token, url]) => localStorage.setItem('hassTokens', JSON.stringify("
    "{hassUrl: url, clientId: url + '/', access_token: token, token_type: 'Bearer',"
    " expires_in: 1e9, expires: Date.now() + 1e12, refresh_token: ''}))"
)


async def capture(args: argparse.Namespace) -> None:
    from playwright.async_api import async_playwright

    token = Path(args.token_file).expanduser().read_text().strip()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(
            viewport={"width": args.width, "height": args.height}, device_scale_factor=2
        )
        page = await ctx.new_page()
        # Authorising without a login form: write the token where the frontend looks.
        await page.goto(f"{args.url}/auth/authorize")
        await page.evaluate(LOGIN, [token, args.url])
        await page.goto(args.url + args.dashboard)
        await page.locator(CARD).first.wait_for(timeout=40000)
        await page.wait_for_timeout(3000)

        cards = page.locator(CARD)
        entities = await cards.evaluate_all("els => els.map(e => e._config && e._config.entity)")
        if args.entity not in entities:
            raise SystemExit(f"no paint card for {args.entity} on {args.dashboard}; found {entities}")
        card = cards.nth(entities.index(args.entity))
        await card.scroll_into_view_if_needed()
        await page.wait_for_timeout(1000)

        async def tab(name: str) -> None:
            await card.evaluate(
                "(el, t) => el.shadowRoot.querySelector(`[data-tab='${t}']`).click()", name
            )
            await page.wait_for_timeout(900)

        async def shot(name: str) -> None:
            await card.screenshot(path=str(out / name))
            print("wrote", out / name)

        await shot("paint-card.png")
        await tab("motion")
        await shot("paint-motion-tab.png")
        await tab("pattern")
        await page.wait_for_timeout(600)
        await shot("paint-pattern-tab.png")
        await tab("colour")

        await card.evaluate("(el, groups) => el.setConfig({...el._config, groups})", DEMO_GROUPS)
        await page.wait_for_timeout(1500)
        await shot("paint-card-groups.png")

        # setConfig only changed this browser's copy; a reload proves it.
        await page.reload()
        await page.locator(CARD).first.wait_for(timeout=40000)
        await page.wait_for_timeout(2500)
        clean = await cards.nth(entities.index(args.entity)).evaluate(
            "el => el._config.groups === undefined"
            " && el.shadowRoot.querySelector('[data-action=\"groups\"]').hidden"
        )
        print("dashboard unchanged:", clean)
        await browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", required=True, help="Home Assistant base URL")
    parser.add_argument("--token-file", required=True, help="file holding a long-lived access token")
    parser.add_argument("--dashboard", required=True, help="dashboard path, e.g. /dashboard-leds/strips")
    parser.add_argument("--entity", required=True, help="the light whose card to shoot")
    parser.add_argument("--out", default="docs/images", help="where to write the PNGs")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=1400)
    asyncio.run(capture(parser.parse_args()))


if __name__ == "__main__":
    main()
