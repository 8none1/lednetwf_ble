"""Availability follows Bluetooth presence, not the last known state (issue #176).

A light that had answered once stayed available after it was unplugged:
available returned True whenever is_on was known, so presence was never
consulted again, and neither a dropped link nor a silent address re-rendered
the entities.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from lednetwf_ble import device as device_module
from lednetwf_ble.device import LEDNetWFDevice


@pytest.fixture
def presence():
    """Bluetooth presence of the light, flipped by the test through presence["seen"]."""
    seen = {"seen": False}
    with patch.object(
        device_module.bluetooth, "async_address_present", lambda *args, **kwargs: seen["seen"]
    ):
        yield seen


def _light() -> LEDNetWFDevice:
    return LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF", product_id=0x08)


def test_available_is_connected_or_on_air_never_the_last_state(presence):
    d = _light()
    d._is_on = True
    assert d.available is False  # the old code returned True: the unplugged light stayed on

    d._client = MagicMock(is_connected=True)
    assert d.available is True  # a connected light stops advertising, so the link counts alone

    d._client = None
    d._is_on = None
    presence["seen"] = True
    assert d.available is True  # on air without a state yet: commandable, as #88 intended


def test_entities_re_render_once_per_availability_change(presence):
    d = _light()
    renders = MagicMock()
    d.register_callback(renders)

    d.update_availability()
    d.update_availability()
    assert renders.call_count == 1  # the first look renders, a repeat with no change does not

    d._client = MagicMock(is_connected=True)
    d._notify_callbacks()
    assert renders.call_count == 2  # a state push while connected shows the light available

    d._on_disconnected(MagicMock())
    assert renders.call_count == 2  # link dropped: still available for the after-disconnect time
    d._hass.loop.call_later.assert_called()  # a check is due when that time is up

    d._last_disconnect_time -= device_module.AVAILABLE_AFTER_DISCONNECT_SECONDS
    d._availability_check_due()
    assert renders.call_count == 3  # time up, address still absent: unavailable

    presence["seen"] = True
    d.update_availability()
    assert renders.call_count == 4  # the next advert: available again


def test_available_just_after_a_disconnect_even_when_home_assistant_forgot_the_address(presence):
    """A long link outlasts Home Assistant's memory of the address (about 195 s).

    Without the after-disconnect time, every drop of such a link showed the
    light unavailable until its next advert.
    """
    d = _light()
    d._client = MagicMock(is_connected=True)
    assert d.available is True
    d._on_disconnected(MagicMock())
    assert d.available is True
    d._last_disconnect_time -= device_module.AVAILABLE_AFTER_DISCONNECT_SECONDS
    assert d.available is False


def test_stop_cancels_the_availability_check(presence):
    import asyncio

    d = _light()
    d._on_disconnected(MagicMock())
    timer = d._availability_timer
    assert timer is not None
    asyncio.run(d.stop())
    timer.cancel.assert_called_once()
    assert d._availability_timer is None
