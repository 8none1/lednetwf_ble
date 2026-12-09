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


# --- Adverts after a session --------------------------------------------------------
# beta29-31 ignored any advert repeating a state seen earlier in the HA run, to
# hide stale 0xA3 adverts. That also dropped every real remote/app change back to
# an earlier state, on every device (audit, 1 Dec 2026), so it was removed. Adverts
# apply as in v2.0.0, except that an advert whose manufacturer data equals the
# last advert applied is skipped (the apps' last-value check, issue #166). So
# each fake advert below carries bytes that stand for its state, as real ones do.

def _advert(monkeypatch, power: bool, rgb: tuple[int, int, int]) -> None:
    monkeypatch.setattr(
        device_mod.protocol, "parse_manufacturer_data",
        lambda *a, **k: {"power_state": power, "color_mode": "rgb", "rgb": rgb},
    )


def _off_frame() -> bytes:
    """ORANGE with the power byte set to off (0x24), checksum recomputed."""
    body = bytearray(ORANGE[:-1])
    body[2] = 0x24
    return bytes(body) + bytes([sum(body) & 0xFF])


def _session(d: LEDNetWFDevice, frame: bytes) -> None:
    """HA talks to the light: a state reply over the connection applies."""
    d._handle_state_frame(frame)


def test_advert_applies_before_any_command(clock, monkeypatch):
    d = make_symphony()
    _advert(monkeypatch, power=False, rgb=(89, 0, 0))
    assert d.update_from_advertisement({0x5A02: b"x"}) is True
    assert d.is_on is False


def test_remote_returning_to_earlier_state_applies(clock, monkeypatch):
    # Remote: on red. HA: off. Remote: on red again. The second "on red" must apply.
    d = make_symphony()
    _advert(monkeypatch, power=True, rgb=(255, 0, 0))
    assert d.update_from_advertisement({0x5A02: b"on red"}) is True
    _advert(monkeypatch, power=False, rgb=(255, 0, 0))
    assert d.update_from_advertisement({0x5A02: b"off red"}) is True
    _session(d, _off_frame())  # HA turns it off over the connection
    assert d.is_on is False
    _advert(monkeypatch, power=True, rgb=(255, 0, 0))
    assert d.update_from_advertisement({0x5A02: b"on red"}) is True
    assert d.is_on is True


def test_power_only_adverts_track_every_toggle(clock, monkeypatch):
    # IOTBT adverts carry power only; every toggle must come through.
    d = make_symphony()
    _session(d, ORANGE)
    seen = []
    for power in (False, True, False, True, False):
        monkeypatch.setattr(
            device_mod.protocol, "parse_manufacturer_data",
            lambda *a, p=power, **k: {"power_state": p},
        )
        d.update_from_advertisement({0x5A02: b"on" if power else b"off"})
        seen.append(d.is_on)
    assert seen == [False, True, False, True, False]
