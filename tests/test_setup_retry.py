"""Setup waits for an advert before building a product-0x00 light (audit after #168).

Without a stored advert the real product of an IOTBT light is unknown, and the
light entity would keep the wrong colour modes until a reload.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble.const import CONF_PRODUCT_ID
from test_ring_led_options import integration


def _entry(product_id: int) -> MagicMock:
    entry = MagicMock()
    entry.data = {
        integration.CONF_MAC: "08:65:F0:17:58:12",
        integration.CONF_NAME: "IOTBT812",
        CONF_PRODUCT_ID: product_id,
    }
    entry.options = {}
    return entry


def test_iotbt_without_advert_raises_not_ready(monkeypatch):
    monkeypatch.setattr(integration.CAPABILITIES, "async_load", AsyncMock())
    monkeypatch.setattr(integration, "async_last_service_info", lambda *a, **k: None)
    with pytest.raises(integration.ConfigEntryNotReady):
        asyncio.run(integration.async_setup_entry(MagicMock(), _entry(0x00)))
