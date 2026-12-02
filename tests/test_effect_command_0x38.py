"""0x38 effect command: one builder, and the bytes each caller gets.

protocol.py used to define build_effect_command_0x38 twice; the second
definition replaced the first. These tests pin what the two callers in
build_effect_command send, which is what every 2.x release has sent.
"""
from __future__ import annotations

import ast
from pathlib import Path

from lednetwf_ble import protocol
from lednetwf_ble.protocol import EffectType

PROTOCOL_PY = Path(protocol.__file__)


def payload(packet: bytes) -> bytes:
    return bytes(packet[8:])


def test_no_function_is_defined_twice_in_protocol():
    tree = ast.parse(PROTOCOL_PY.read_text())
    names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    dupes = sorted({n for n in names if names.count(n) > 1})
    assert dupes == []


def test_simple_0x38_effect_matches_issue_99_capture():
    """Issue #99 (product 0x08): `38 25 1F 01` is effect 37, slowest, 1%."""
    packet = protocol.build_effect_command(
        EffectType.SIMPLE, 37, speed=0, brightness=1, uses_0x38_effects=True
    )
    assert payload(packet) == bytes.fromhex("38 25 1f 01 7d")


def test_symphony_fallback_bytes_are_unchanged():
    """0xD1 and unknown products: inverted speed, effect ID not clamped."""
    fast = protocol.build_effect_command(EffectType.SYMPHONY, 60, speed=100, brightness=50)
    slow = protocol.build_effect_command(EffectType.SYMPHONY, 60, speed=0, brightness=50)
    assert payload(fast)[:4] == bytes([0x38, 60, 1, 50])
    assert payload(slow)[:4] == bytes([0x38, 60, 31, 50])
