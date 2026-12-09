"""Paint card subscriptions (paint_api.ws_paint_subscribe) survive an entry reload.

A reload makes a new LEDNetWFDevice for the same light. The subscription used
to hang on the old device object, so an open card stopped getting pictures.
"""
from __future__ import annotations

import asyncio
import sys
import types
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble import paint
from lednetwf_ble.const import DOMAIN
from lednetwf_ble.device import LEDNetWFDevice

SERVICE_UUID_5A00 = "00005a00-0000-1000-8000-00805f9b34fb"
ADV_PRODUCT_170 = bytes.fromhex("80070865F0065C6800AA210A0107")
STATE_PAINT = bytes.fromhex(
    "ea 81 01 00 aa 09 23 66 01 64 f0 00 64 64 00 00 01 00 c8 ff ff ff ff 01 00 00 01"
)
ADDRESS = "08:65:F0:4E:4B:6D"
ENTITY_ID = "light.iotbtb6d"
ENTRY_ID = "entry1"


def _module(name: str, **attrs) -> types.ModuleType:
    mod = sys.modules.get(name)
    if mod is None:
        mod = sys.modules[name] = types.ModuleType(name)
    for key, value in attrs.items():
        if not hasattr(mod, key):
            setattr(mod, key, value)
    return mod


def _load_paint_api():
    """Import paint_api with the Home Assistant names it uses stubbed."""
    if "lednetwf_ble.paint_api" in sys.modules:
        return sys.modules["lednetwf_ble.paint_api"]
    _module(
        "voluptuous", Required=MagicMock(), Optional=MagicMock(), In=MagicMock(),
        All=MagicMock(), Range=MagicMock(), Length=MagicMock(),
    )
    components = _module("homeassistant.components")
    components.websocket_api = _module(
        "homeassistant.components.websocket_api",
        websocket_command=lambda schema: (lambda func: func),
        async_response=lambda func: func,
        async_register_command=MagicMock(),
        event_message=lambda msg_id, event: {"id": msg_id, "type": "event", "event": event},
        ActiveConnection=MagicMock,
        ERR_NOT_FOUND="not_found",
        ERR_NOT_SUPPORTED="not_supported",
        ERR_INVALID_FORMAT="invalid_format",
        ERR_UNAUTHORIZED="unauthorized",
    )
    _module("homeassistant.auth")
    _module("homeassistant.auth.permissions")
    _module(
        "homeassistant.auth.permissions.const", POLICY_CONTROL="control", POLICY_READ="read",
    )
    components.frontend = _module("homeassistant.components.frontend", add_extra_js_url=MagicMock())
    helpers = _module("homeassistant.helpers")
    helpers.entity_registry = _module("homeassistant.helpers.entity_registry", async_get=MagicMock())
    helpers.storage = _module("homeassistant.helpers.storage", Store=MagicMock())
    from lednetwf_ble import paint_api

    return paint_api


@pytest.fixture
def paint_api():
    return _load_paint_api()


def _lamp() -> LEDNetWFDevice:
    device = LEDNetWFDevice(MagicMock(), ADDRESS, "IOTBTB6D", product_id=0x00)
    device.update_from_advertisement({}, {SERVICE_UUID_5A00: ADV_PRODUCT_170})
    device._parse_device_state2_response(STATE_PAINT)  # LED count 200
    device._send_command = AsyncMock(return_value=True)
    return device


@pytest.fixture
def hass(paint_api, monkeypatch):
    monkeypatch.setattr(paint, "COMMAND_GAP_SECONDS", 0)
    hass = MagicMock()
    hass.async_create_task = lambda coro: coro.close()  # card registration: not under test here
    hass.data = {paint_api.DATA_PAINT: paint_api._PaintData(MagicMock(), {}), DOMAIN: {}}
    entry = SimpleNamespace(platform=DOMAIN, config_entry_id=ENTRY_ID)
    registry = SimpleNamespace(async_get=lambda entity_id: entry if entity_id == ENTITY_ID else None)
    monkeypatch.setattr(paint_api.er, "async_get", lambda _hass: registry)
    return hass


def _set_up(paint_api, hass) -> tuple[LEDNetWFDevice, object]:
    """What async_setup_entry does for the paint picture."""
    device = _lamp()
    hass.data[DOMAIN][ENTRY_ID] = device
    return device, paint_api.async_attach_device(hass, device)


def _user(allowed: bool = True) -> SimpleNamespace:
    return SimpleNamespace(permissions=SimpleNamespace(check_entity=lambda entity_id, policy: allowed))


def _card(paint_api, hass, msg_id: int = 7) -> SimpleNamespace:
    connection = SimpleNamespace(
        subscriptions={}, send_message=MagicMock(), send_result=MagicMock(), send_error=MagicMock(),
        user=_user(),
    )
    paint_api.ws_paint_subscribe(
        hass, connection, {"id": msg_id, "type": f"{DOMAIN}/paint/subscribe", "entity_id": ENTITY_ID}
    )
    connection.send_error.assert_not_called()
    return connection


def _last_pixels(connection) -> list[list[int]]:
    return connection.send_message.call_args.args[0]["event"]["pixels"]


def test_card_gets_picture_now_and_after_a_paint(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    card = _card(paint_api, hass)
    assert card.send_message.call_count == 1
    assert _last_pixels(card) == []
    assert asyncio.run(device.paint_leds({1: (0, 100, 100)}))
    assert _last_pixels(card) == [[1, 0, 100, 100]]


def test_card_follows_a_reload(paint_api, hass):
    old, detach = _set_up(paint_api, hass)
    card = _card(paint_api, hass)
    assert asyncio.run(old.paint_leds({1: (0, 100, 100)}))

    # Reload: the entry unloads, then a new device takes over the same light
    detach()
    new, _detach = _set_up(paint_api, hass)
    assert new.paint_pixels == {1: (0, 100, 100)}  # restored from the store
    sent_before = card.send_message.call_count
    assert asyncio.run(new.paint_leds({2: (120, 100, 100)}))

    assert card.send_message.call_count == sent_before + 1
    assert _last_pixels(card) == [[1, 0, 100, 100], [2, 120, 100, 100]]


def test_closed_card_is_forgotten(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    card = _card(paint_api, hass)
    other = _card(paint_api, hass, msg_id=8)
    card.subscriptions[7]()
    assert asyncio.run(device.paint_leds({1: (0, 100, 100)}))
    assert card.send_message.call_count == 1  # only the picture on subscribe
    assert _last_pixels(other) == [[1, 0, 100, 100]]
    other.subscriptions[8]()
    assert hass.data[paint_api.DATA_PAINT].subscribers == {}


def test_unloadable_store_does_not_stop_setup(paint_api, monkeypatch):
    # e.g. a storage version written by a later release, after a downgrade
    store = MagicMock()
    store.async_load = AsyncMock(side_effect=RuntimeError("unsupported storage version"))
    monkeypatch.setattr(paint_api, "Store", MagicMock(return_value=store))
    monkeypatch.setattr(paint_api, "_async_register_card", AsyncMock())
    hass = MagicMock()
    hass.data = {}
    asyncio.run(paint_api.async_setup_paint(hass))
    assert hass.data[paint_api.DATA_PAINT].pictures == {}


@pytest.mark.parametrize("stored", [
    {"pixels": None, "motion": None},
    {"pixels": 5},
    {"pixels": [[1, 2]], "motion": "fast"},
])
def test_bad_stored_picture_does_not_stop_the_light(paint_api, hass, stored):
    hass.data[paint_api.DATA_PAINT].pictures[ADDRESS] = stored
    device, detach = _set_up(paint_api, hass)
    assert callable(detach)
    assert device.paint_pixels == {}


def test_user_without_permission_cannot_read_or_paint(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    connection = SimpleNamespace(
        subscriptions={}, send_message=MagicMock(), send_result=MagicMock(), send_error=MagicMock(),
        user=_user(allowed=False),
    )
    paint_api.ws_paint_subscribe(
        hass, connection, {"id": 1, "type": f"{DOMAIN}/paint/subscribe", "entity_id": ENTITY_ID}
    )
    assert connection.send_error.call_args.args[1] == "unauthorized"
    assert connection.subscriptions == {}
    asyncio.run(paint_api.ws_paint_update(hass, connection, {
        "id": 2, "type": f"{DOMAIN}/paint/update", "entity_id": ENTITY_ID,
        "pixels": [[1, 0, 100, 100]], "replace": False, "full": False,
    }))
    assert connection.send_error.call_args.args[1] == "unauthorized"
    device._send_command.assert_not_called()


def test_empty_picture_no_op_does_not_blank_the_lamp(paint_api, hass):
    # set_paint_motion with nothing changed, or Send all with no picture
    device, _detach = _set_up(paint_api, hass)
    assert asyncio.run(device.paint_leds({}, full=True))
    device._send_command.assert_not_called()


def test_paint_stops_when_the_device_is_stopping(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    device._stopping = True
    assert not asyncio.run(device.paint_leds({1: (0, 100, 100)}))
    device._send_command.assert_not_called()


def test_card_registered_only_for_a_light_that_can_paint(paint_api, hass, monkeypatch):
    register = AsyncMock()
    monkeypatch.setattr(paint_api, "_async_register_card", register)
    created = []
    hass.async_create_task = lambda coro: created.append(coro)
    other = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "Strip", product_id=0x33)
    paint_api.async_attach_device(hass, other)
    assert created == []
    _set_up(paint_api, hass)
    assert len(created) == 1
    asyncio.run(created[0])
    register.assert_awaited_once()


def test_deleted_light_forgets_its_picture(paint_api, hass):
    data = hass.data[paint_api.DATA_PAINT]
    data.pictures[ADDRESS] = {"pixels": [[1, 0, 100, 100]]}
    paint_api.async_forget_device(hass, ADDRESS)
    assert ADDRESS not in data.pictures
