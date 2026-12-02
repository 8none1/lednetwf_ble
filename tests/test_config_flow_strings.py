"""Setup-flow strings: every step with strings has a step method, in every language.

The setup flow used to carry an `options` step (LED settings) that nothing
called; the entry is created straight after the confirm step and LED settings
are reached through Configure. These tests stop a step's strings outliving
its code, and keep the translations in line with strings.json.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parent.parent / "custom_components" / "lednetwf_ble"
STRINGS = json.loads((PKG / "strings.json").read_text())
TRANSLATIONS = sorted((PKG / "translations").glob("*.json"))


def step_methods(class_name: str) -> set[str]:
    tree = ast.parse((PKG / "config_flow.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {
                n.name.removeprefix("async_step_")
                for n in node.body
                if isinstance(n, ast.AsyncFunctionDef) and n.name.startswith("async_step_")
            }
    raise AssertionError(f"{class_name} not found")


def test_every_setup_step_with_strings_has_a_method():
    # `bluetooth` is a discovery entry point and shows no form of its own.
    assert set(STRINGS["config"]["step"]) == step_methods("LEDNetWFConfigFlow") - {"bluetooth"}


def test_every_options_step_with_strings_has_a_method():
    assert set(STRINGS["options"]["step"]) == step_methods("OptionsFlowHandler")


@pytest.mark.parametrize("path", TRANSLATIONS, ids=lambda p: p.name)
def test_translations_have_the_same_steps(path):
    data = json.loads(path.read_text())
    assert set(data["config"]["step"]) == set(STRINGS["config"]["step"])
    assert set(data["options"]["step"]) == set(STRINGS["options"]["step"])
