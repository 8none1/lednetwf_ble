"""A Function Mode (0x25) advert on a Symphony controller names a 0x42 effect, not a static one."""
from unittest.mock import MagicMock

from lednetwf_ble import device as device_mod
from lednetwf_ble.device import LEDNetWFDevice


def _advert(monkeypatch, **fields):
    monkeypatch.setattr(device_mod.protocol, "parse_manufacturer_data", lambda *a, **k: fields)


def test_function_mode_advert_is_not_a_static_effect(monkeypatch):
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:62:D9:AB", "LEDnetWF0200A362D9AB", product_id=0xA3)
    _advert(monkeypatch, power_state=True, color_mode="effect", effect_id=5)
    d.update_from_advertisement({0x5A00: b"x"})
    assert d.effect == "Effect 5"
    assert not d.is_in_settled_effect()


def test_settled_advert_still_names_static_effect(monkeypatch):
    d = LEDNetWFDevice(MagicMock(), "08:65:F0:62:D9:AB", "LEDnetWF0200A362D9AB", product_id=0xA3)
    _advert(monkeypatch, power_state=True, color_mode="settled", effect_id=5, rgb=(0, 0, 128))
    d.update_from_advertisement({0x5A00: b"x"})
    assert d.effect == "Static Effect 5"
