"""A stale service cache is refreshed, and a failed connect disconnects (issue #211).

A lamp whose cached GATT table no longer held the notify characteristic failed
every command with "Characteristic 0000ff02-... was not found!" until Home
Assistant restarted: the cached table was trusted blind and never cleared. Each
failed attempt also left the Bluetooth link connected with nobody holding it,
so the lamp, one central at a time, could not be reached from its own app.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble import device as device_mod
from lednetwf_ble.const import NOTIFY_CHARACTERISTIC_UUID, WRITE_CHARACTERISTIC_UUID
from lednetwf_ble.device import LEDNetWFDevice

BOTH = (WRITE_CHARACTERISTIC_UUID, NOTIFY_CHARACTERISTIC_UUID)


class _Client:
    """A connected client whose service table holds `uuids`, logging its calls to `events`."""

    def __init__(self, name: str, uuids: tuple[str, ...], events: list[str]) -> None:
        self.is_connected = True
        self.services = MagicMock()
        self.services.get_characteristic = lambda uuid: MagicMock() if uuid in uuids else None
        self.start_notify = AsyncMock(side_effect=lambda *a: events.append(f"{name}.start_notify"))
        self.stop_notify = AsyncMock()
        def cleared() -> bool:
            events.append(f"{name}.clear_cache")
            return True  # as BleakClientWithServiceCache.clear_cache reports a real clear

        self.clear_cache = AsyncMock(side_effect=cleared)
        self.disconnect = AsyncMock(side_effect=lambda: events.append(f"{name}.disconnect"))


def _lamp(monkeypatch: pytest.MonkeyPatch, clients: list[_Client], events: list[str]) -> LEDNetWFDevice:
    """A lamp whose successive connects return `clients`, each connect logged to `events`."""
    queue = iter(clients)

    async def connect(*args, **kwargs) -> _Client:
        events.append("connect")
        return next(queue)

    monkeypatch.setattr(device_mod, "establish_connection", connect)
    return LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBT2D9", product_id=0x00)


@pytest.mark.parametrize("absent", BOTH, ids=["ff01", "ff02"])
def test_stale_table_is_cleared_and_connected_once_more(
    monkeypatch: pytest.MonkeyPatch, absent: str
) -> None:
    events: list[str] = []
    stale = _Client("stale", tuple(uuid for uuid in BOTH if uuid != absent), events)
    fresh = _Client("fresh", BOTH, events)
    lamp = _lamp(monkeypatch, [stale, fresh], events)

    assert asyncio.run(lamp._ensure_connected()) is fresh

    assert events == [
        "connect", "stale.clear_cache", "stale.disconnect", "connect", "fresh.start_notify",
    ]
    assert lamp._client is fresh


def test_second_miss_disconnects_and_names_the_characteristic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    first = _Client("first", (NOTIFY_CHARACTERISTIC_UUID,), events)
    second = _Client("second", (WRITE_CHARACTERISTIC_UUID,), events)
    lamp = _lamp(monkeypatch, [first, second], events)

    with pytest.raises(device_mod.BleakError, match=NOTIFY_CHARACTERISTIC_UUID):
        asyncio.run(lamp._ensure_connected())

    assert events == [
        "connect", "first.clear_cache", "first.disconnect", "connect", "second.disconnect",
    ]
    assert lamp._client is None


def test_failed_start_notify_disconnects(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    client = _Client("client", BOTH, events)

    async def fail(*args) -> None:
        events.append("client.start_notify")
        raise device_mod.BleakError("Characteristic ff02 was not found!")

    client.start_notify.side_effect = fail
    lamp = _lamp(monkeypatch, [client], events)

    with pytest.raises(device_mod.BleakError):
        asyncio.run(lamp._ensure_connected())

    assert events == ["connect", "client.start_notify", "client.disconnect"]
    assert lamp._client is None


def test_setup_timeout_during_start_notify_disconnects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The config flow's 15 s wait_for cancels a connect in progress (config_flow._test_device)."""
    events: list[str] = []
    client = _Client("client", BOTH, events)

    async def hang(*args) -> None:
        events.append("client.start_notify")
        await asyncio.Event().wait()

    client.start_notify.side_effect = hang
    lamp = _lamp(monkeypatch, [client], events)

    with pytest.raises(TimeoutError):
        asyncio.run(asyncio.wait_for(lamp._ensure_connected(), 0.05))

    assert events == ["connect", "client.start_notify", "client.disconnect"]
    assert lamp._client is None


def test_cleanup_disconnect_timeout_keeps_the_connect_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """bleak's BlueZ disconnect() raises TimeoutError after 10 s, which must not replace the connect error."""
    events: list[str] = []
    client = _Client("client", BOTH, events)
    client.start_notify.side_effect = device_mod.BleakError("Characteristic ff02 was not found!")
    client.disconnect.side_effect = TimeoutError()
    lamp = _lamp(monkeypatch, [client], events)

    with pytest.raises(device_mod.BleakError, match="ff02"):
        asyncio.run(lamp._ensure_connected())

    client.disconnect.assert_awaited_once()
    assert lamp._client is None


def test_stale_disconnect_timeout_is_a_failed_connect(monkeypatch: pytest.MonkeyPatch) -> None:
    """A stale link whose disconnect fails is not reconnected over: the attempt ends, the next command starts clean."""
    events: list[str] = []
    stale = _Client("stale", (), events)
    stale.disconnect.side_effect = TimeoutError()
    fresh = _Client("fresh", BOTH, events)
    lamp = _lamp(monkeypatch, [stale, fresh], events)

    with pytest.raises(device_mod.BleakError, match="Timed out"):
        asyncio.run(lamp._ensure_connected())

    assert events == ["connect", "stale.clear_cache"]
    # Both disconnects raised before recording themselves: the refresh's own,
    # and the cleanup's on the way out.
    assert stale.disconnect.await_count == 2
    fresh.start_notify.assert_not_awaited()
    assert lamp._client is None


def test_clear_cache_timeout_is_a_failed_connect(monkeypatch: pytest.MonkeyPatch) -> None:
    """An ESPHome proxy that does not answer raises TimeoutError, which callers handle only as BleakError."""
    events: list[str] = []
    stale = _Client("stale", (), events)
    stale.clear_cache.side_effect = TimeoutError("Timeout waiting for BluetoothDeviceClearCacheResponse")
    lamp = _lamp(monkeypatch, [stale], events)

    with pytest.raises(device_mod.BleakError, match="Timed out"):
        asyncio.run(lamp._ensure_connected())

    assert events == ["connect", "stale.disconnect"]
    assert lamp._client is None


def test_a_replaced_clients_late_disconnect_keeps_the_fresh_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The stale client is disconnected mid-connect, so its callback can land late."""
    events: list[str] = []
    stale = _Client("stale", (), events)
    fresh = _Client("fresh", BOTH, events)
    lamp = _lamp(monkeypatch, [stale, fresh], events)

    assert asyncio.run(lamp._ensure_connected()) is fresh

    lamp._on_disconnected(stale)

    assert lamp._client is fresh


def test_the_current_clients_disconnect_still_clears_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    client = _Client("client", BOTH, events)
    lamp = _lamp(monkeypatch, [client], events)

    assert asyncio.run(lamp._ensure_connected()) is client

    lamp._on_disconnected(client)

    assert lamp._client is None


def test_a_failed_connect_is_not_a_dropped_link(monkeypatch: pytest.MonkeyPatch) -> None:
    """The cleanup disconnect fires bleak's callback, and a link never held is not a drop.

    Counting one would keep an unreachable light available for the
    after-disconnect time and ignore its adverts for as long.
    """
    events: list[str] = []
    client = _Client("client", BOTH, events)
    client.start_notify.side_effect = device_mod.BleakError("Characteristic ff02 was not found!")
    captured: dict[str, object] = {}

    async def connect(*args, **kwargs) -> _Client:
        events.append("connect")
        captured["callback"] = kwargs["disconnected_callback"]
        return client

    def disconnect() -> None:
        events.append("client.disconnect")
        captured["callback"](client)  # bleak reports the drop from inside disconnect()

    client.disconnect.side_effect = disconnect
    monkeypatch.setattr(device_mod, "establish_connection", connect)
    lamp = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBT2D9", product_id=0x00)

    with pytest.raises(device_mod.BleakError):
        asyncio.run(lamp._ensure_connected())

    # start_notify raises instead of recording itself, as in the test above.
    assert events == ["connect", "client.disconnect"]
    assert lamp._last_disconnect_time == float("-inf")
    assert not lamp._link_lost.is_set()


def test_the_retry_asks_for_discovery_and_one_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Recovery must not rest on the clear having emptied every cache the backend consults."""
    events: list[str] = []
    stale = _Client("stale", (), events)
    fresh = _Client("fresh", BOTH, events)
    queue = iter([stale, fresh])
    calls: list[dict] = []

    async def connect(*args, **kwargs) -> _Client:
        calls.append(kwargs)
        return next(queue)

    monkeypatch.setattr(device_mod, "establish_connection", connect)
    lamp = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "IOTBT2D9", product_id=0x00)

    assert asyncio.run(lamp._ensure_connected()) is fresh

    assert calls[0]["use_services_cache"] is True
    assert calls[0]["max_attempts"] == 3
    assert calls[1]["use_services_cache"] is False
    assert calls[1]["max_attempts"] == 1


def test_both_missing_characteristics_are_named(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    first = _Client("first", (), events)
    second = _Client("second", (), events)
    lamp = _lamp(monkeypatch, [first, second], events)

    with pytest.raises(device_mod.BleakError) as raised:
        asyncio.run(lamp._ensure_connected())

    assert WRITE_CHARACTERISTIC_UUID in str(raised.value)
    assert NOTIFY_CHARACTERISTIC_UUID in str(raised.value)
    assert "after refreshing the service cache" in str(raised.value)


def test_a_cache_that_could_not_be_cleared_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    """clear_cache returns False on a bleak build without it, so the log must not claim a refresh."""
    events: list[str] = []
    first = _Client("first", (), events)
    first.clear_cache.side_effect = None
    first.clear_cache.return_value = False
    second = _Client("second", (), events)
    lamp = _lamp(monkeypatch, [first, second], events)

    with pytest.raises(device_mod.BleakError, match="could not be cleared"):
        asyncio.run(lamp._ensure_connected())


def test_any_connect_error_reaches_the_caller_as_a_bleak_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_send_command and the keep-alive loop turn a BleakError into a logged failure."""
    events: list[str] = []
    stale = _Client("stale", (), events)
    stale.clear_cache.side_effect = AttributeError("'NoneType' object has no attribute 'clear_cache'")
    lamp = _lamp(monkeypatch, [stale], events)

    with pytest.raises(device_mod.BleakError, match="AttributeError while connecting"):
        asyncio.run(lamp._ensure_connected())

    assert events == ["connect", "stale.disconnect"]
    assert lamp._client is None


def test_the_cleanup_disconnect_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    """A disconnect that never answers must not hold the config flow's 15 s budget."""
    monkeypatch.setattr(device_mod, "CLEANUP_DISCONNECT_TIMEOUT", 0.01)
    events: list[str] = []
    client = _Client("client", BOTH, events)
    client.start_notify.side_effect = device_mod.BleakError("Characteristic ff02 was not found!")

    async def hang() -> None:
        await asyncio.Event().wait()

    client.disconnect.side_effect = hang
    lamp = _lamp(monkeypatch, [client], events)

    with pytest.raises(device_mod.BleakError, match="ff02"):
        asyncio.run(lamp._ensure_connected())

    assert lamp._client is None


def test_disconnect_keeps_a_client_stored_while_it_was_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The idle timer's disconnect must not drop a reconnect that finished meanwhile."""
    events: list[str] = []
    old = _Client("old", BOTH, events)
    fresh = _Client("fresh", BOTH, events)
    lamp = _lamp(monkeypatch, [], events)
    lamp._client = old

    async def replace() -> None:
        events.append("old.disconnect")
        lamp._client = fresh  # a reconnect finishing mid-disconnect

    old.disconnect.side_effect = replace

    asyncio.run(lamp._disconnect())

    assert lamp._client is fresh
