"""Stale state replies while commands are going out (replayed from a 0xA3 log)."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from lednetwf_ble import device as device_mod
from lednetwf_ble.device import LEDNetWFDevice, STATE_SETTLE_SECONDS

# Real 0xA3 frames from 2026-11-30. The first is a late reply describing the
# light before the test (red at 34%); the last is the light settled on orange.
STALE_RED = bytes.fromhex("81A323610B325900000003005A9B")
SOUND = bytes.fromhex("81A32362013200FF000003005A38")
ORANGE = bytes.fromhex("81A323610B32572B000003005AC4")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(device_mod.time, "monotonic", c)
    return c


def make_symphony() -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:62:D9:AB", "LEDnetWF0200A362D9AB", product_id=0xA3)
    return d


def test_frame_with_no_recent_command_applies_at_once(clock):
    d = make_symphony()
    d._handle_state_frame(ORANGE)
    assert d._held_state_frame is None
    assert d.rgb_color == (255, 126, 0)


def test_stale_frame_does_not_clobber_optimistic_state(clock):
    d = make_symphony()
    d._effect = "Sound Reactive"
    d._brightness = 128
    d._last_command_time = clock.now
    clock.now += 0.02
    d._handle_state_frame(STALE_RED)
    # Held: the colour path still sees Sound Reactive and the 50% brightness,
    # so it sends the exit command and the right brightness.
    assert d.effect == "Sound Reactive"
    assert d.brightness == 128
    assert d._held_state_frame == STALE_RED


def test_newest_held_frame_applied_after_commands_stop(clock):
    d = make_symphony()
    d._last_command_time = clock.now
    for frame in (STALE_RED, SOUND, ORANGE):
        clock.now += 0.05
        d._handle_state_frame(frame)
    assert d._held_state_frame == ORANGE
    clock.now = d._last_command_time + STATE_SETTLE_SECONDS + 0.01
    d._apply_held_state()
    assert d._held_state_frame is None
    assert d.rgb_color == (255, 126, 0)
    assert d.effect is None


def test_new_command_during_hold_postpones_apply(clock):
    d = make_symphony()
    d._effect = "Sound Reactive"
    d._last_command_time = clock.now
    d._handle_state_frame(STALE_RED)
    clock.now += STATE_SETTLE_SECONDS - 0.1
    d._last_command_time = clock.now  # another command
    clock.now += 0.15
    d._apply_held_state()
    # Still inside the new command's window: nothing applied yet.
    assert d.effect == "Sound Reactive"
    assert d._held_state_frame == STALE_RED


def test_query_reply_is_never_held(clock):
    d = make_symphony()
    d._last_command_time = clock.now
    d._pending_state_response = asyncio.Event()
    d._handle_state_frame(ORANGE)
    assert d._pending_state_response.is_set()
    assert d.rgb_color == (255, 126, 0)


# --- Replayed adverts after a session ---------------------------------------------
# Seen 2026-11-30 on a 0xA3 light left on and blue: 52 s after disconnecting it
# advertised power OFF with two older colours, (89,0,0) and (87,43,0).

def _advert(monkeypatch, power: bool, rgb: tuple[int, int, int]) -> None:
    monkeypatch.setattr(
        device_mod.protocol, "parse_manufacturer_data",
        lambda *a, **k: {"power_state": power, "color_mode": "rgb", "rgb": rgb},
    )


def _send(d: LEDNetWFDevice, monkeypatch) -> None:
    """Stand-in for a command over the connection."""
    d._had_session = True
    d._is_on = True


def test_advert_applies_before_any_session(clock, monkeypatch):
    d = make_symphony()
    _advert(monkeypatch, power=False, rgb=(89, 0, 0))
    assert d.update_from_advertisement({0x5A02: b"x"}) is True
    assert d.is_on is False


def test_replayed_advert_after_session_is_ignored(clock, monkeypatch):
    d = make_symphony()
    for rgb in ((89, 0, 0), (87, 43, 0)):
        _advert(monkeypatch, power=False, rgb=rgb)
        d.update_from_advertisement({0x5A02: b"x"})
    _send(d, monkeypatch)  # HA turns it on, blue
    for rgb in ((89, 0, 0), (87, 43, 0)):
        _advert(monkeypatch, power=False, rgb=rgb)
        assert d.update_from_advertisement({0x5A02: b"x"}) is False
    assert d.is_on is True


def test_new_advert_state_after_session_applies(clock, monkeypatch):
    # A remote or the app produces a state not advertised before.
    d = make_symphony()
    _advert(monkeypatch, power=False, rgb=(89, 0, 0))
    d.update_from_advertisement({0x5A02: b"x"})
    _send(d, monkeypatch)
    _advert(monkeypatch, power=True, rgb=(0, 255, 0))
    assert d.update_from_advertisement({0x5A02: b"x"}) is True
    assert d.is_on is True
    assert d.rgb_color == (0, 255, 0)


def test_seen_states_are_bounded(clock, monkeypatch):
    d = make_symphony()
    for i in range(device_mod.MAX_SEEN_ADVERT_STATES + 10):
        _advert(monkeypatch, power=False, rgb=(i, 0, 0))
        d.update_from_advertisement({0x5A02: b"x"})
    assert len(d._seen_advert_states) == device_mod.MAX_SEEN_ADVERT_STATES
