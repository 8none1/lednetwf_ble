"""A config entry made by 1.x raises a Repairs notice.

1.x saved {mac, name, delay, model}, where "model" is the first manufacturer
data byte, not a product ID, so the entry cannot be migrated.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from lednetwf_ble.const import CONF_MODEL, CONF_PRODUCT_ID
from test_ring_led_options import integration


def _entry(data: dict) -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "abc123"
    entry.data = {
        integration.CONF_MAC: "08:65:F0:AA:BB:CC",
        integration.CONF_NAME: "LEDnetWF02001D",
        **data,
    }
    entry.options = {}
    return entry


@pytest.fixture
def issues(monkeypatch):
    create = MagicMock()
    monkeypatch.setattr(integration.ir, "async_create_issue", create)
    return create


def test_1x_entry_detected():
    assert integration._is_legacy_1x_entry(_entry({CONF_MODEL: 0x53, "delay": 120}))


@pytest.mark.parametrize("data", [
    {CONF_PRODUCT_ID: 0x33},
    {CONF_PRODUCT_ID: None},
    {CONF_PRODUCT_ID: 0x00, CONF_MODEL: 0x53},
])
def test_2x_and_3x_entries_not_detected(data):
    assert not integration._is_legacy_1x_entry(_entry(data))


def test_1x_entry_raises_issue(issues):
    integration._report_legacy_1x_entry(MagicMock(), _entry({CONF_MODEL: 0x53}), "Desk")
    issues.assert_called_once()
    args, kwargs = issues.call_args
    assert args[2] == "legacy_1x_entry_abc123"
    assert kwargs["translation_key"] == "legacy_1x_entry"
    assert kwargs["translation_placeholders"] == {"name": "Desk"}
    assert kwargs["is_fixable"] is False


def test_current_entry_raises_no_issue(issues):
    integration._report_legacy_1x_entry(MagicMock(), _entry({CONF_PRODUCT_ID: 0x33}), "Desk")
    issues.assert_not_called()


def test_issue_deleted_with_entry(monkeypatch):
    delete = MagicMock()
    monkeypatch.setattr(integration.ir, "async_delete_issue", delete)
    asyncio.run(integration.async_remove_entry(MagicMock(), _entry({CONF_MODEL: 0x53})))
    delete.assert_called_once()
    assert delete.call_args.args[2] == "legacy_1x_entry_abc123"


def test_issue_translated_in_every_language():
    import json
    from pathlib import Path
    base = Path(integration.__file__).parent
    for path in [base / "strings.json", *(base / "translations" / f"{lang}.json" for lang in ("en", "de", "es", "fr", "pt"))]:
        issue = json.loads(path.read_text())["issues"]["legacy_1x_entry"]
        assert "{name}" in issue["title"], path.name
        assert issue["description"], path.name
