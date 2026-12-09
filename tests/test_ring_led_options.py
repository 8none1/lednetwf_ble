"""Ring / FillLight (0x53, 0x1D): options save must not write default LED settings.

The ring branch of async_options_updated compared the options against device
values that were never filled in at runtime, so any options save (for example a
new disconnect delay) wrote 62 00 3C 01 02 A1: 60 LEDs, WS2812B, GRB.
"""
from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from unittest.mock import AsyncMock, MagicMock

import pytest

from conftest import PKG_DIR, PKG_NAME
from lednetwf_ble.const import (
    CONF_COLOR_ORDER,
    CONF_DISCONNECT_DELAY,
    CONF_LED_COUNT,
    CONF_LED_TYPE,
    DOMAIN,
)
from lednetwf_ble.device import LEDNetWFDevice


def _load_integration_init():
    """Import the package __init__.py with the extra Home Assistant names stubbed."""
    name = f"{PKG_NAME}.integration_init"
    if name in sys.modules:
        return sys.modules[name]
    for mod_name, attrs in (
        ("homeassistant.components.bluetooth", (
            "BluetoothCallbackMatcher", "BluetoothChange", "BluetoothScanningMode",
            "BluetoothServiceInfoBleak", "async_last_service_info",
            "async_register_callback", "async_track_unavailable",
        )),
        ("homeassistant.config_entries", ("ConfigEntry",)),
        ("homeassistant.const", (
            "CONF_MAC", "CONF_NAME", "EVENT_HOMEASSISTANT_STOP", "Platform",
        )),
        ("homeassistant.core", ("Event",)),
        ("homeassistant.exceptions", ("ConfigEntryNotReady",)),
        ("homeassistant.helpers.issue_registry", (
            "IssueSeverity", "async_create_issue", "async_delete_issue",
        )),
        ("homeassistant.helpers.config_validation", ("config_entry_only_config_schema",)),
        ("homeassistant.helpers.typing", ("ConfigType",)),
    ):
        mod = sys.modules.get(mod_name)
        if mod is None:
            mod = types.ModuleType(mod_name)
            sys.modules[mod_name] = mod
        for attr in attrs:
            if not hasattr(mod, attr):
                # Exceptions must be real classes to be raised
                value = type(attr, (Exception,), {}) if attr.endswith("NotReady") else MagicMock()
                setattr(mod, attr, value)
    # "from homeassistant.helpers import issue_registry" looks on the package
    helpers = sys.modules.setdefault(
        "homeassistant.helpers", types.ModuleType("homeassistant.helpers")
    )
    helpers.issue_registry = sys.modules["homeassistant.helpers.issue_registry"]
    helpers.config_validation = sys.modules["homeassistant.helpers.config_validation"]
    # paint_api is Home Assistant glue (websocket, frontend, storage); not tested here.
    # Loaded from __init__.py, this module is a package of its own name, so its
    # "from . import paint_api" looks for <name>.paint_api. A real module
    # object: the import system treats a MagicMock as half-loaded.
    paint_api = types.ModuleType(f"{name}.paint_api")
    paint_api.async_setup_paint = AsyncMock()
    paint_api.async_attach_device = MagicMock(return_value=lambda: None)
    paint_api.async_forget_device = MagicMock()
    sys.modules.setdefault(paint_api.__name__, paint_api)
    spec = importlib.util.spec_from_file_location(name, PKG_DIR / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


integration = _load_integration_init()

# What the options form submits when the user leaves the LED fields alone
DEFAULT_OPTIONS = {
    CONF_DISCONNECT_DELAY: 30,
    CONF_LED_COUNT: 60,
    CONF_LED_TYPE: 1,      # RingLedType.WS2812B
    CONF_COLOR_ORDER: 2,   # ColorOrder.GRB
}


def make_ring(product_id: int) -> LEDNetWFDevice:
    d = LEDNetWFDevice(MagicMock(), "AA:BB:CC:DD:EE:FF", "LEDnetWF02", product_id=product_id)
    d.set_led_settings = AsyncMock(return_value=True)
    return d


def save_options(device: LEDNetWFDevice, options: dict) -> None:
    entry = MagicMock()
    entry.entry_id = "ring"
    entry.options = options
    entry.data = {"product_id": device.product_id}
    hass = MagicMock()
    hass.data = {DOMAIN: {"ring": device}}
    asyncio.run(integration.async_options_updated(hass, entry))


@pytest.mark.parametrize("product_id", [0x53, 0x1D])
def test_unknown_device_settings_are_not_overwritten(product_id):
    # Device never reported its LED settings and nothing was seeded.
    d = make_ring(product_id)
    assert d._led_count is None
    save_options(d, dict(DEFAULT_OPTIONS))
    d.set_led_settings.assert_not_called()


@pytest.mark.parametrize("product_id", [0x53, 0x1D])
def test_unrelated_save_after_setup_writes_nothing(product_id):
    d = make_ring(product_id)
    integration._seed_ring_led_settings(d, {CONF_DISCONNECT_DELAY: 30})
    save_options(d, {**DEFAULT_OPTIONS, CONF_DISCONNECT_DELAY: 120})
    d.set_led_settings.assert_not_called()


@pytest.mark.parametrize("product_id", [0x53, 0x1D])
def test_changed_led_count_is_still_written(product_id):
    d = make_ring(product_id)
    integration._seed_ring_led_settings(d, dict(DEFAULT_OPTIONS))
    save_options(d, {**DEFAULT_OPTIONS, CONF_LED_COUNT: 24})
    d.set_led_settings.assert_awaited_once_with(24, 1, 2, 1)


def test_ring_command_bytes_unchanged():
    from lednetwf_ble import protocol

    packet = protocol.build_ring_led_settings_command(60, 1, 2)
    assert bytes(packet[-6:]).hex() == "62003c0102a1"
