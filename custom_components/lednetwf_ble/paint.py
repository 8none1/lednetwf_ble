"""Paint pictures for segment-family lamps (0xE1 0x0D): the model and the command plan.

The lamp cannot report what its LEDs show, so the integration keeps the
picture: a map from LED number (1-based) to a colour. A colour is
(hue 0-359, saturation 0-100, value 1-100); an LED that is not in the map is
off. The vendor app keeps its canvas the same way.

No Home Assistant imports, so the tests can run without Home Assistant.
"""
from __future__ import annotations

import colorsys
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any

Colour = tuple[int, int, int]

# Sent to turn LEDs off. V = 0 does it; hue and saturation were 0 and 100
# when this was tested on the lamp.
OFF_COLOUR: Colour = (0, 100, 0)

# Pause between the commands of one picture. The vendor app sends one command
# per touch; 50 ms between commands worked on a product 170 lamp.
COMMAND_GAP_SECONDS = 0.05

# How the lamp animates the picture: byte 2 of the paint command. Names follow
# the vendor app's "Efekt dynamiczny" sheet (Magic Home Pro 1.6.5, product 170),
# in its order. 0, 1, 3 and 8 are the app's first choice of each effect. 3, 4
# and 5 are the three options of twinkling stars; compared with the app on the
# lamp, 3 is flicker and 4 breathe, which leaves 5 for strobe. 6 and 7 are the
# blinking stars' options, seen on the lamp as stars appearing and stars going
# out. The app also sent 2 when its direction arrow changed; direction byte 2
# reverses the flow on its own, so 2 is not offered.
MOTIONS: dict[str, int] = {
    "still": 0,
    "flowing_water": 1,
    "twinkling_stars_strobe": 5,
    "twinkling_stars_flicker": 3,
    "twinkling_stars_breathe": 4,
    "stars_appear": 6,
    "stars_fade": 7,
    "accumulation": 8,
}
# Motions the direction byte changes (tested on the lamp)
DIRECTIONAL_MOTIONS = frozenset({"flowing_water", "accumulation"})


@dataclass(frozen=True)
class Motion:
    """Motion settings, sent in every paint command (the app does the same)."""

    name: str = "still"
    reverse: bool = False
    density: int = 80  # 1-100, the app's default
    speed: int = 100  # 1-100, the app's default

    def command_args(self) -> dict[str, int]:
        """Keyword arguments for protocol.build_iotbt_segment_paint_command."""
        return {
            "motion": MOTIONS[self.name],
            "direction": 2 if self.reverse else 1,
            "density": self.density,
            "speed": self.speed,
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def updated(self, settings: Mapping[str, Any]) -> Motion:
        """A copy with the given settings changed. Raises ValueError for a bad one."""
        changes: dict[str, Any] = {}
        for key, value in settings.items():
            if value is None:
                continue
            if key == "name":
                if value not in MOTIONS:
                    raise ValueError(f"unknown motion {value!r}")
                changes[key] = value
            elif key == "reverse":
                changes[key] = bool(value)
            elif key in ("density", "speed"):
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError(f"{key} must be a number, not {value!r}")
                changes[key] = max(1, min(100, int(round(value))))
            else:
                raise ValueError(f"unknown motion setting {key!r}")
        return replace(self, **changes)

    @classmethod
    def from_dict(cls, data: Any) -> Motion:
        """From storage. Falls back to the defaults for anything unreadable."""
        motion = cls()
        if not isinstance(data, Mapping):
            return motion
        for key in ("name", "reverse", "density", "speed"):
            try:
                motion = motion.updated({key: data.get(key)})
            except ValueError:
                continue
        return motion


_RANGE = re.compile(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?")


def normalise_colour(colour: Iterable[float]) -> Colour | None:
    """Clamp (hue, saturation, value) to the wire ranges. Value 0 is off: None."""
    hue, sat, val = (int(round(float(x))) for x in colour)
    val = max(0, min(100, val))
    if val == 0:
        return None
    return hue % 360, max(0, min(100, sat)), val


def colour_from_rgb(rgb: Iterable[int], brightness: int = 255) -> Colour | None:
    """[R, G, B] 0-255 and brightness 0-255 to a paint colour.

    Rounded as build_iotbt_segment_color_command rounds (the app's round()).
    """
    red, green, blue = (max(0, min(255, int(c))) / 255.0 for c in rgb)
    hue, sat, val = colorsys.rgb_to_hsv(red, green, blue)
    value = int(val * max(0, min(255, brightness)) * 100 / 255 + 0.5)
    return normalise_colour((int(hue * 360 + 0.5) % 360, int(sat * 100 + 0.5), value))


def colour_from_hs(hs_color: Iterable[float], brightness: int = 255) -> Colour | None:
    """Home Assistant hs_color [hue 0-360, saturation 0-100] and brightness 0-255."""
    hue, sat = (float(x) for x in hs_color)
    return normalise_colour((hue, sat, max(0, min(255, brightness)) * 100 / 255))


def parse_leds(spec: Any, led_count: int) -> set[int]:
    """LED numbers from a number, a string such as "1-10, 15" or "all", or a list of those.

    None, an empty string and an empty list mean every LED: the action's text
    field sends "" once it has been cleared. Raises ValueError for anything
    else, and for an LED outside 1 to led_count.
    """
    if spec is None or (isinstance(spec, str) and not spec.strip()) or (
        isinstance(spec, (list, tuple, set)) and not spec
    ):
        return set(range(1, led_count + 1))
    items = spec if isinstance(spec, (list, tuple, set)) else [spec]
    leds: set[int] = set()
    for item in items:
        if isinstance(item, bool):
            raise ValueError(f"not an LED number: {item!r}")
        if isinstance(item, int):
            spans = [(item, item)]
        elif isinstance(item, str):
            if item.strip().lower() == "all":
                leds.update(range(1, led_count + 1))
                continue
            spans = []
            for part in item.split(","):
                if not part.strip():
                    continue
                match = _RANGE.fullmatch(part)
                if match is None:
                    raise ValueError(f"not an LED number or range: {part.strip()!r}")
                first, last = int(match[1]), int(match[2] or match[1])
                spans.append((min(first, last), max(first, last)))
        else:
            raise ValueError(f"not an LED number or range: {item!r}")
        for first, last in spans:
            if first < 1 or last > led_count:
                bad = first if first < 1 else last
                raise ValueError(f"LED {bad} is outside 1-{led_count}")
            leds.update(range(first, last + 1))
    return leds


def apply_changes(
    pixels: Mapping[int, Colour], changes: Mapping[int, Colour | None]
) -> tuple[dict[int, Colour], dict[int, Colour | None]]:
    """Return the new picture and the changes that differ from the old one."""
    new = dict(pixels)
    effective: dict[int, Colour | None] = {}
    for led, colour in changes.items():
        if new.get(led) == colour:
            continue
        effective[led] = colour
        if colour is None:
            new.pop(led, None)
        else:
            new[led] = colour
    return new, effective


def plan_commands(
    pixels: Mapping[int, Colour],
    changes: Mapping[int, Colour | None],
    led_count: int,
    full: bool = False,
) -> list[tuple[Colour, list[int]]]:
    """(colour, LEDs) pairs, one 0xE1 0x0D command each, that bring the lamp to `pixels`.

    pixels is the picture after `changes`. Without `full`, only the colours in
    `changes` are sent, each with every LED of that colour (the app does the
    same), plus one command that turns off the LEDs `changes` cleared. With
    `full`, every colour is sent and every LED outside the picture is turned
    off: for when the lamp may be showing something else. The off command
    comes first.
    """
    if full:
        off = [led for led in range(1, led_count + 1) if led not in pixels]
        colours = set(pixels.values())
    else:
        off = sorted(led for led, colour in changes.items() if colour is None)
        colours = {colour for colour in changes.values() if colour is not None}
    plan: list[tuple[Colour, list[int]]] = []
    if off:
        plan.append((OFF_COLOUR, off))
    for colour in sorted(colours):
        plan.append((colour, sorted(led for led, c in pixels.items() if c == colour)))
    return plan


def motion_command(pixels: Mapping[int, Colour], led_count: int) -> tuple[Colour, list[int]]:
    """One (colour, LEDs) pair to carry new motion settings to the lamp.

    The motion applies to the whole picture, so the app re-sends just one
    colour's command when a setting changes. This picks the colour with the
    most LEDs; with an empty picture, the off command for every LED.
    """
    if not pixels:
        return OFF_COLOUR, list(range(1, led_count + 1))
    counts: dict[Colour, int] = {}
    for colour in pixels.values():
        counts[colour] = counts.get(colour, 0) + 1
    colour = max(sorted(counts), key=lambda c: counts[c])
    return colour, sorted(led for led, c in pixels.items() if c == colour)


def pixels_to_list(pixels: Mapping[int, Colour]) -> list[list[int]]:
    """[[led, hue, saturation, value], ...] sorted by LED, for storage and the card."""
    return [[led, *pixels[led]] for led in sorted(pixels)]


def pixels_from_list(entries: Iterable[Iterable[Any]], led_count: int | None = None) -> dict[int, Colour]:
    """Inverse of pixels_to_list. Skips malformed entries and LEDs past led_count."""
    pixels: dict[int, Colour] = {}
    for entry in entries:
        try:
            led, hue, sat, val = (int(x) for x in entry)
        except (TypeError, ValueError):
            continue
        colour = normalise_colour((hue, sat, val))
        if led >= 1 and (led_count is None or led <= led_count) and colour is not None:
            pixels[led] = colour
    return pixels


def changes_from_list(entries: Iterable[Iterable[Any]], led_count: int) -> dict[int, Colour | None]:
    """[[led, hue, saturation, value], ...] from the card; value 0 turns the LED off.

    Raises ValueError for a malformed entry or an LED outside 1 to led_count.
    """
    changes: dict[int, Colour | None] = {}
    for entry in entries:
        try:
            led, hue, sat, val = (int(x) for x in entry)
        except (TypeError, ValueError) as err:
            raise ValueError(f"not an [led, hue, saturation, value] entry: {entry!r}") from err
        if not 1 <= led <= led_count:
            raise ValueError(f"LED {led} is outside 1-{led_count}")
        changes[led] = normalise_colour((hue, sat, val))
    return changes
