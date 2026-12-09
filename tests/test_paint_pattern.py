"""Paint pattern strings (pattern.py): parse, format and round trip."""
from __future__ import annotations

import pytest

from lednetwf_ble import paint, pattern

RED, GREEN, BLUE, WHITE = (0, 100, 100), (120, 100, 100), (240, 100, 100), (0, 0, 100)


def test_parse_one_colour_per_led_and_rest_off():
    changes = pattern.parse_pattern("#FF0000, 00ff00 #0000Ff", 5)
    assert changes == {1: RED, 2: GREEN, 3: BLUE, 4: None, 5: None}


def test_parse_separators_and_new_lines():
    assert pattern.parse_pattern(" #FF0000,,\n\t#00FF00 ,", 2) == {1: RED, 2: GREEN}


@pytest.mark.parametrize("off", ["off", "OFF", "-", "#000000", "000000"])
def test_parse_off(off):
    assert pattern.parse_pattern(f"#FF0000, {off}, #FF0000", 3) == {1: RED, 2: None, 3: RED}


def test_parse_repeats():
    changes = pattern.parse_pattern("#FF0000*3, off*2, #0000FF * 2", 8)
    assert changes == {1: RED, 2: RED, 3: RED, 4: None, 5: None, 6: BLUE, 7: BLUE, 8: None}


def test_parse_empty_turns_everything_off():
    assert pattern.parse_pattern("", 3) == {1: None, 2: None, 3: None}
    assert pattern.parse_pattern("  \n", 2) == {1: None, 2: None}


def test_parse_longer_than_the_lamp_ignores_the_rest():
    assert pattern.parse_pattern("#FF0000*1000000000, #00FF00", 3) == {1: RED, 2: RED, 3: RED}
    assert pattern.parse_pattern("#FF0000, #00FF00, #0000FF", 2) == {1: RED, 2: GREEN}


@pytest.mark.parametrize("text, position", [
    ("#FF0000, red", 2),
    ("#FF00", 1),
    ("#FF0000, #GG0000", 2),
    ("#FF0000*0", 1),
    ("#FF0000*x", 1),
    ("#FF0000*", 1),
    ("#FF0000*-2", 1),
    ("#FF0000, off, #FF0000*2*3", 3),
    ("##FF0000", 1),
])
def test_parse_errors_name_the_entry(text, position):
    with pytest.raises(ValueError, match=rf"^entry {position} "):
        pattern.parse_pattern(text, 10)


def test_parse_error_past_the_lamp_is_still_reported():
    # A typo must not pass on a short lamp and fail on a long one.
    with pytest.raises(ValueError, match="entry 3"):
        pattern.parse_pattern("#FF0000, #FF0000, oops", 1)


def test_parse_rejects_non_text():
    with pytest.raises(ValueError):
        pattern.parse_pattern(None, 3)  # type: ignore[arg-type]


def test_format_runs():
    pixels = {led: RED for led in range(1, 16)} | {led: BLUE for led in range(16, 61)}
    assert pattern.format_pattern(pixels, 60) == "#FF0000*15, #0000FF*45"


def test_format_single_entries_gaps_and_trailing_off():
    pixels = {1: RED, 2: GREEN, 5: WHITE, 6: WHITE}
    assert pattern.format_pattern(pixels, 10) == "#FF0000, #00FF00, off*2, #FFFFFF*2"


def test_format_empty_picture_and_leds_past_the_count():
    assert pattern.format_pattern({}, 10) == "off"
    assert pattern.format_pattern({20: RED}, 10) == "off"
    assert pattern.format_pattern({1: RED, 20: RED}, 10) == "#FF0000"


def test_round_trip_picture():
    pixels = {1: RED, 2: RED, 3: (30, 100, 100), 7: (200, 60, 80), 8: (300, 100, 50), 10: WHITE}
    text = pattern.format_pattern(pixels, 12)
    changes = pattern.parse_pattern(text, 12)
    assert {led: c for led, c in changes.items() if c is not None} == pixels


def test_round_trip_strong_colours_exactly():
    # Saturation and brightness of 50% or more always come back exactly.
    for hue in range(0, 360, 7):
        for sat in range(50, 101, 5):
            for val in range(50, 101, 5):
                colour = (hue, sat, val)
                assert pattern.parse_pattern(pattern.hex_from_colour(colour), 1)[1] == colour


def test_round_trip_paler_colours_stay_close():
    # From 20% saturation and brightness: within 3 degrees and 1%.
    for hue in range(0, 360, 3):
        for sat in range(20, 50, 3):
            for val in range(20, 50, 3):
                colour = (hue, sat, val)
                back = pattern.parse_pattern(pattern.hex_from_colour(colour), 1)[1]
                sat_val_steps, hue_degrees = pattern._distance(back, colour)
                assert sat_val_steps <= 1 and hue_degrees <= 3, (colour, back)


def test_dim_colours_never_turn_off():
    for hue in range(0, 360, 15):
        for sat in range(0, 101, 10):
            for val in range(1, 20):
                colour = paint.normalise_colour((hue, sat, val))
                assert pattern.parse_pattern(pattern.hex_from_colour(colour), 1)[1] is not None


def test_rgb_round_trip_of_typical_hex_codes():
    for code in ("#FF0000", "#00FF00", "#0000FF", "#FFFFFF", "#FF8000", "#FFFF00", "#800080"):
        assert pattern.hex_from_colour(pattern.parse_pattern(code, 1)[1]) == code
