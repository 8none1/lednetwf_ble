"""Paint patterns in lednetwf_ble.set_paint_pattern and the paint card websocket."""
from __future__ import annotations

import asyncio
import sys
import types
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble import paint
from lednetwf_ble.const import DOMAIN

# The paint card tests stub Home Assistant for paint_api and set up a lamp.
from test_paint_card_subscription import (  # noqa: F401 - fixtures
    ENTITY_ID, _card, _set_up, _user, hass, paint_api,
)

RED, BLUE = (0, 100, 100), (240, 100, 100)


# ----- websocket -----

def _update(paint_api, hass, connection=None, **fields):
    connection = connection or SimpleNamespace(
        send_result=MagicMock(), send_error=MagicMock(), user=_user(),
    )
    msg = {"id": 3, "type": f"{DOMAIN}/paint/update", "entity_id": ENTITY_ID,
           "pixels": [], "replace": False, "full": False, **fields}
    asyncio.run(paint_api.ws_paint_update(hass, connection, msg))
    return connection


def test_picture_carries_the_pattern(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    card = _card(paint_api, hass)
    event = card.send_message.call_args.args[0]["event"]
    assert event["pattern"] == "off"
    assert event["uses_density"] is True
    assert event["motions"] == list(paint.MOTIONS)
    assert event["directional_motions"] == sorted(paint.DIRECTIONAL_MOTIONS)
    assert asyncio.run(device.paint_leds({led: RED for led in range(1, 4)} | {5: BLUE}))
    assert card.send_message.call_args.args[0]["event"]["pattern"] == "#FF0000*3, off, #0000FF"


def test_picture_uses_the_lights_own_motions(paint_api, hass, monkeypatch):
    device, _detach = _set_up(paint_api, hass)
    cls = type(device)
    monkeypatch.setattr(cls, "paint_motion_names", property(lambda self: ["still", "jump"]))
    monkeypatch.setattr(cls, "paint_directional_motions", property(lambda self: frozenset({"jump"})))
    monkeypatch.setattr(cls, "paint_uses_density", property(lambda self: False))
    event = paint_api._picture(device)
    assert event["motions"] == ["still", "jump"]
    assert event["directional_motions"] == ["jump"]
    assert event["uses_density"] is False


def test_update_with_a_pattern_replaces_the_picture(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    assert asyncio.run(device.paint_leds({100: BLUE}))
    connection = _update(paint_api, hass, pattern="#FF0000*2, -, #0000FF")
    connection.send_error.assert_not_called()
    connection.send_result.assert_called_once_with(3)
    assert device.paint_pixels == {1: RED, 2: RED, 4: BLUE}


def test_update_with_a_bad_pattern_is_refused(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    connection = _update(paint_api, hass, pattern="#FF0000, blue")
    code, message = connection.send_error.call_args.args[1:]
    assert code == "invalid_format"
    assert "entry 2" in message
    device._send_command.assert_not_called()


def test_update_refuses_pixels_and_a_pattern_together(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    connection = _update(paint_api, hass, pattern="#FF0000", pixels=[[1, 0, 100, 100]])
    assert connection.send_error.call_args.args[1] == "invalid_format"
    device._send_command.assert_not_called()


def test_update_with_a_pattern_checks_permission(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    connection = SimpleNamespace(send_result=MagicMock(), send_error=MagicMock(), user=_user(False))
    _update(paint_api, hass, connection, pattern="#FF0000")
    assert connection.send_error.call_args.args[1] == "unauthorized"
    device._send_command.assert_not_called()


def test_update_with_an_unknown_motion_is_refused(paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    connection = _update(paint_api, hass, motion={"name": "spin"})
    assert connection.send_error.call_args.args[1] == "invalid_format"
    device._send_command.assert_not_called()


# ----- lednetwf_ble.set_paint_pattern -----

def _module(name: str, **attrs) -> types.ModuleType:
    mod = sys.modules.get(name)
    if mod is None:
        mod = sys.modules[name] = types.ModuleType(name)
        parent, _, child = name.rpartition(".")
        if parent in sys.modules and not hasattr(sys.modules[parent], child):
            setattr(sys.modules[parent], child, mod)
    for key, value in attrs.items():
        if not hasattr(mod, key):
            setattr(mod, key, value)
    return mod


class _LightEntity:
    entity_id = ENTITY_ID

    def async_write_ha_state(self) -> None:
        pass


def _load_light():
    """Import light.py with the Home Assistant names it uses stubbed."""
    if "lednetwf_ble.light" in sys.modules:
        return sys.modules["lednetwf_ble.light"]
    _module("voluptuous", **{name: MagicMock() for name in (
        "Required", "Optional", "Exclusive", "All", "Any", "Coerce", "Range", "Length",
        "ExactSequence", "In",
    )})
    _module("homeassistant.components")
    _module(
        "homeassistant.components.light",
        **{name: name.lower() for name in (
            "ATTR_BRIGHTNESS", "ATTR_COLOR_TEMP_KELVIN", "ATTR_EFFECT", "ATTR_HS_COLOR",
            "ATTR_RGB_COLOR", "ATTR_TRANSITION", "ATTR_WHITE",
        )},
        ColorMode=MagicMock(), LightEntity=_LightEntity, LightEntityFeature=MagicMock(),
    )
    _module("homeassistant.config_entries", ConfigEntry=MagicMock)
    _module("homeassistant.core", ServiceCall=MagicMock, callback=lambda func: func)
    _module(
        "homeassistant.exceptions",
        HomeAssistantError=type("HomeAssistantError", (Exception,), {}),
    )
    exceptions = sys.modules["homeassistant.exceptions"]
    _module(
        "homeassistant.exceptions",
        ServiceValidationError=type("ServiceValidationError", (exceptions.HomeAssistantError,), {}),
    )
    _module("homeassistant.helpers")
    _module("homeassistant.helpers.device_registry", CONNECTION_BLUETOOTH="bluetooth", DeviceInfo=dict)
    _module("homeassistant.helpers.config_validation", **{name: MagicMock() for name in (
        "ensure_list", "byte", "boolean", "string",
    )})
    _module("homeassistant.helpers.entity_platform", AddEntitiesCallback=MagicMock(),
            async_get_current_platform=MagicMock())
    helpers = sys.modules["homeassistant.helpers"]
    for child in ("device_registry", "config_validation", "entity_platform"):
        if not hasattr(helpers, child):
            setattr(helpers, child, sys.modules[f"homeassistant.helpers.{child}"])
    from lednetwf_ble import light

    return light


@pytest.fixture
def light(paint_api):
    return _load_light()


def _entity(light, device):
    entity = light.LEDNetWFLight.__new__(light.LEDNetWFLight)
    entity._device = device
    entity.async_write_ha_state = MagicMock()
    return entity


def _call(text):
    return SimpleNamespace(data={"pattern": text})


def test_action_paints_the_whole_picture(light, paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    assert asyncio.run(device.paint_leds({150: BLUE}))
    entity = _entity(light, device)
    asyncio.run(light._async_set_paint_pattern(entity, _call("#FF0000*3, off, #0000FF")))
    assert device.paint_pixels == {1: RED, 2: RED, 3: RED, 5: BLUE}
    entity.async_write_ha_state.assert_called_once()


def test_action_with_an_empty_pattern_turns_everything_off(light, paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    assert asyncio.run(device.paint_leds({1: RED}))
    asyncio.run(light._async_set_paint_pattern(_entity(light, device), _call(None)))
    assert device.paint_pixels == {}


def test_action_rejects_a_bad_pattern(light, paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    with pytest.raises(light.ServiceValidationError, match=r"pattern: entry 2 \('nope'\)"):
        asyncio.run(light._async_set_paint_pattern(_entity(light, device), _call("#FF0000 nope")))
    device._send_command.assert_not_called()


def test_action_needs_a_light_that_can_paint(light):
    device = MagicMock(supports_paint=False)
    with pytest.raises(light.ServiceValidationError, match="set_paint_pattern"):
        asyncio.run(light._async_set_paint_pattern(_entity(light, device), _call("#FF0000")))


def test_action_reports_a_failed_send(light, paint_api, hass):
    device, _detach = _set_up(paint_api, hass)
    device.paint_leds = AsyncMock(return_value=False)
    with pytest.raises(light.HomeAssistantError, match="failed"):
        asyncio.run(light._async_set_paint_pattern(_entity(light, device), _call("#FF0000")))
    changes = device.paint_leds.call_args.args[0]
    assert changes[1] == RED and changes[2] is None and len(changes) == device.led_count
    assert device.paint_leds.call_args.kwargs == {"replace": True}
