"""Issue #185: a light set up without a product ID takes one from its name.

A BLE v7 advert that carries service data puts the state array in the
manufacturer data, so the product ID has to come from the service data. When
an advert carries no readable service data there is no product ID in it at
all, and before this the config entry was created without one: capability
probing then guessed, and a product 0x08 Ctrl_Mini_RGB_Mic came up as a
brightness-only light with no colour picker.

The long LEDnetWF name carries the product ID too ("LEDnetWF" + 2 generation
chars + 4 hex product ID + 6 hex MAC), so it is used when it names a device
the capability table knows.
"""
from __future__ import annotations

from unittest.mock import MagicMock

from lednetwf_ble.device import LEDNetWFDevice
from lednetwf_ble.protocol import known_product_id_from_name

# The reporter's light: product 0x08, MAC E4:98:BB:2E:AB:82.
REPORTER_NAME = "LEDnetWF0200082EAB82"


def make_device(name: str, product_id: int | None):
    return LEDNetWFDevice(MagicMock(), "E4:98:BB:2E:AB:82", name, product_id=product_id)


# ----- the helper -----


def test_known_product_id_from_name_reads_the_reporters_light():
    assert known_product_id_from_name(REPORTER_NAME) == 0x08


def test_known_product_id_from_name_rejects_an_unknown_product():
    # 0xEE has no entry in the capability table, so the caller probes rather
    # than acting on what may be a misparse.
    assert known_product_id_from_name("LEDnetWF0200EE2EAB82") is None


def test_known_product_id_from_name_keeps_iotbt():
    assert known_product_id_from_name("IOTBT812") == 0x00


def test_known_product_id_from_name_handles_a_short_name():
    assert known_product_id_from_name("LEDnetWF02") is None
    assert known_product_id_from_name("") is None
    assert known_product_id_from_name(None) is None


# ----- the device -----


def test_entry_without_a_product_id_uses_the_name():
    d = make_device(REPORTER_NAME, None)
    assert d.product_id == 0x08
    assert d.has_rgb is True
    assert d._capabilities["name"] == "Ctrl_Mini_RGB_Mic"


def test_entry_without_a_product_id_still_probes_an_unknown_name():
    d = make_device("LEDnetWF0200EE2EAB82", None)
    assert d.product_id is None
    assert d._capabilities.get("needs_probing") is True


def test_a_product_id_in_the_entry_is_not_overridden():
    # The name says 0x08; the entry says 0x35. The entry wins, because its ID
    # came from manufacturer or service data, which beats a name parse.
    d = make_device(REPORTER_NAME, 0x35)
    assert d.product_id == 0x35


def test_iotbt_entry_is_unchanged():
    d = make_device("IOTBT812", 0x00)
    assert d.product_id == 0x00
    assert d.is_iotbt is True


# ----- issue #209: a NUL-padded name -----

# The reporter's dimmer: product 0x41, MAC E4:98:BB:60:5C:F7, advertised with
# the name padded to 26 characters with NULs. Without the padding stripped the
# name was 26 characters long, so the product ID in it was missed and the light
# was set up by probing, which left it with on/off only and no brightness.
PADDED_DIMMER_NAME = "LEDnetWF020041605CF7" + "\x00" * 6


def test_known_product_id_from_name_strips_nul_padding():
    assert known_product_id_from_name(PADDED_DIMMER_NAME) == 0x41


def test_known_product_id_from_name_strips_trailing_space():
    assert known_product_id_from_name(REPORTER_NAME + "  ") == 0x08


def test_known_product_id_from_name_handles_padding_only():
    assert known_product_id_from_name("\x00\x00") is None


def test_padded_name_entry_without_a_product_id_becomes_a_dimmer():
    d = LEDNetWFDevice(
        MagicMock(), "E4:98:BB:60:5C:F7", PADDED_DIMMER_NAME, product_id=None
    )
    assert d.product_id == 0x41
    assert d.has_dim is True
    assert d.has_brightness_cmd is True
    assert d._capabilities["name"] == "Ctrl_Dim"
