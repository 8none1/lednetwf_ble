"""Device class for LEDnetWF BLE devices.

Handles BLE connection, state management, and command sending.
"""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
import time
import warnings
from functools import partial
from typing import Any, Callable

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import establish_connection, BleakClientWithServiceCache

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback

from .const import (
    KEEPALIVE_RETRY_MIN,
    KEEPALIVE_RETRY_MAX,
    KEEPALIVE_RECONNECT_DELAY,
    CLEANUP_DISCONNECT_TIMEOUT,
    WRITE_CHARACTERISTIC_UUID,
    NOTIFY_CHARACTERISTIC_UUID,
    DEFAULT_DISCONNECT_DELAY,
    DEFAULT_EFFECT_SPEED,
    MIN_KELVIN,
    MAX_KELVIN,
    EffectType,
    get_device_capabilities,
    needs_capability_probing,
    get_effect_list,
    get_effect_id,
    convert_brightness_from_adv,
    convert_speed_from_adv,
    convert_speed_from_inverted_31,
    INVERTED_SPEED_PRODUCT_IDS,
    POWER_3B_FIELD_CONFIRMED_PRODUCT_IDS,
    COLOUR_0x31_9BYTE_FIELD_CONFIRMED_PRODUCT_IDS,
    SYMP_SCENE_FIRST_MODEL,
    SYMP_SCENE_EFFECT_COUNT,
    SOUND_REACTIVE_MARKER,
    CANDLE_MODE_MARKER,
    IOTBT_E0_PRODUCT_IDS,
    IOTBT_E0_MULTICOLOUR_EFFECTS,
    IOTBT_E0_READBACK_FX_MULTICOLOUR,
    IOTBT_E0_READBACK_FX_SOLID,
    IOTBT_E0_READBACK_MODES,
    IOTBT_E0_WARM_WHITE_PRODUCT_IDS,
    IOTBT_E0_PAINT_WHITE_PRODUCT_IDS,
    IOTBT_V3_PRODUCT_IDS,
    IOTBT_PRODUCT_IDS_AMBIGUOUS_IN_0x81,
    IOTBT_COLOR_ORDERS,
    IOTBT_SEGMENT_DEFAULT_COLOR_ORDER,
    IOTBT_SEGMENT_PRODUCT_IDS,
    IOTBT_SEGMENT_WHITE_PRODUCT_IDS,
    SYMPHONY_A1_PRODUCT_ID,
    SYMPHONY_A2_A9_PRODUCT_IDS,
    FILL_LIGHT_PRODUCT_ID,
    SYMPHONY_PAINT_PRODUCT_IDS,
    SYMPHONY_PAINT_FIXED_LED_COUNT,
    SYMPHONY_PAINT_TWINKLY_PRODUCT_ID,
    IOTBT_DEFAULT_EFFECT_COUNT,
    IOTBT_EFFECT_COUNT_BY_PRODUCT,
    IOTBT_NAMED_EFFECTS_BY_PRODUCT,
    IOTBT_NAMED_MUSIC_BY_PRODUCT,
    IOTBT_MIC_E010_DEFAULT_SENSITIVITY,
    IOTBT_DUAL_COLOR_PRODUCT_IDS,
    get_iotbt_effects,
)
from . import paint, protocol
from .capabilities import CAPABILITIES
from .commands import (
    build_command,
    build_from_template,
    build_effect_command as build_effect_command_datadriven,
    build_color_command as build_color_command_datadriven,
    get_best_function,
)

_LOGGER = logging.getLogger(__name__)

# Pause between the segments of one long frame (see _send_command_segmented)
SEGMENT_GAP_SECONDS = 0.02

# How long after the last command a state frame is treated as possibly stale.
# Replies seen on product 0xA3 and 0x1D arrive 100-200 ms after their command.
STATE_SETTLE_SECONDS = 0.5

# E0 01 family read-back (has_e0_readback). The notification straight after a
# colour command carries the colour from before that command [capture] (issue
# #114, segment family). HA is optimistic about its own commands, so a state
# frame arriving within this long of our last command is dropped whole. A frame
# with no recent command (IR remote, vendor app) applies, and so does the reply
# to an explicit state query (connect). Neither vendor app re-queries after a
# command.
OWN_COMMAND_REPLY_IGNORE_SECONDS = 2.0

# Largest believable point count in an E0 01 family state frame. The field is
# two bytes and a frame that is not one of these lights could read anything, so
# an absurd value is left alone rather than shown as the LED count.
MAX_IOTBT_E0_POINT_COUNT = 4096

# Advert state (power, colour, mode, effect, speed, brightness, LED count) is
# applied only when HA has no live connection to the light: while connected the
# vendor apps take state from notifications only and ignore adverts for that MAC
# (Dazzle Bright ZGHBDeviceHandler.java:165-185). After a disconnect the light
# keeps advertising the state from before our last commands for a while, so
# advert state is also ignored for this long after a disconnect (a maintainer
# choice; the apps have no time window, issue #166).
ADVERT_STATE_IGNORE_AFTER_DISCONNECT_SECONDS = 60.0
# A light still counts as available this long after a link ends. Home
# Assistant forgets a connected light's address after about 195 s without
# adverts, so after a long link the light would show unavailable until its
# next advert. An unplugged light goes unavailable when the time is up.
AVAILABLE_AFTER_DISCONNECT_SECONDS = 60.0
# Commands need a connection, so the disconnect window normally covers this as
# well. Kept as a second check in case a command is sent without a connection
# being recorded.
ADVERT_STATE_IGNORE_AFTER_COMMAND_SECONDS = 5.0
# The per-advert debug line is written at most once per this many seconds for
# identical raw bytes and decision (several proxies relay every advert).
ADVERT_LOG_REPEAT_SECONDS = 30.0
ADVERT_DECISION_APPLIED = "applied"


def _client_mtu(client: Any) -> int | None:
    """Return the client's ATT MTU, or None if it cannot be read.

    Used only for a debug log line, so this never raises. Bleak's BlueZ
    backend warns and returns 23 when it has not acquired the MTU, so the
    Python warning is suppressed here and the value is treated as a hint.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            mtu = getattr(client, "mtu_size", None)
    except Exception:  # noqa: BLE001 - any backend error just means "unknown"
        return None
    if isinstance(mtu, int) and not isinstance(mtu, bool) and mtu > 3:
        return mtu
    return None


def _missing_characteristics(client: BleakClient) -> list[str]:
    """Return the write and notify characteristic UUIDs absent from the client's service table."""
    return [
        uuid
        for uuid in (WRITE_CHARACTERISTIC_UUID, NOTIFY_CHARACTERISTIC_UUID)
        if client.services.get_characteristic(uuid) is None
    ]


class LEDNetWFDevice:
    """Represents a LEDnetWF BLE device."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        name: str,
        product_id: int | None = None,
        disconnect_delay: int = DEFAULT_DISCONNECT_DELAY,
        setup_mode: bool = False,
    ) -> None:
        """Initialize the device.

        Args:
            hass: Home Assistant instance
            address: BLE MAC address
            name: Device name
            product_id: Product ID from manufacturer data
            disconnect_delay: Seconds to wait before disconnecting
            setup_mode: If True, use single connection attempt (no retries)
                       for faster failure during device setup/testing
        """
        self._hass = hass
        self._address = address
        self._name = name
        self._product_id = product_id
        self._disconnect_delay = disconnect_delay
        # Default fade (seconds) for devices with native transitions; None keeps the
        # device's built-in behaviour (instant colour, 0.5 s soft on/off).
        self.default_transition: float | None = None
        # Options: show as available whatever Home Assistant hears (CONF_ALWAYS_AVAILABLE)
        self.always_available = False
        self._setup_mode = setup_mode

        # Connection state
        self._client: BleakClient | None = None
        self._ble_device: BLEDevice | None = None
        self._disconnect_timer: asyncio.TimerHandle | None = None
        self._seq: int = 0
        self._connect_lock = asyncio.Lock()
        # Serialises Home Assistant's turn_on/turn_off/set_zones calls. The UI can
        # send two calls back to back (white, then brightness). Without this the
        # second ran while the first was still connecting, before the first had
        # recorded its mode, and the brightness change was dropped (issue #155).
        self.command_lock = asyncio.Lock()
        # Held for each write, so a single-packet command (number entity,
        # keepalive query) cannot land between the segments of a long frame.
        self._write_lock = asyncio.Lock()
        # Keep-alive (disconnect_delay == 0): hold the link and reconnect when it drops
        self._keepalive_task: asyncio.Task | None = None
        self._link_lost = asyncio.Event()
        self._stopping = False

        # Device state
        self._is_on: bool | None = None
        self._brightness: int = 255  # 0-255
        self._rgb: tuple[int, int, int] | None = None
        # Ceiling lamps: which half is lit, read from the state frame
        self._ceiling_main_on: bool | None = None
        self._ceiling_secondary_on: bool | None = None
        self._color_temp_kelvin: int | None = None
        self._white_mode: bool = False  # fixed warm-white output (segment 170)
        self._effect: str | None = None
        self._effect_speed: int = DEFAULT_EFFECT_SPEED  # 0-100
        # Sound Reactive mic sensitivity, 0-100 raw on the wire. Kept apart
        # from _effect_speed so the two do not overwrite each other.
        self._mic_sensitivity: int | None = None

        # Background color state (for devices that support it - 0x56, 0x80)
        self._bg_rgb: tuple[int, int, int] | None = None
        self._bg_brightness: int = 255  # 0-255

        # LED settings (for addressable strips)
        self._led_count: int | None = None
        self._led_type: int | None = None
        self._color_order: int | None = None
        self._segments: int | None = None
        # IOTBT segment family: IC chip type id from EA 81 byte 16 (read only)
        self._ic_type_id: int | None = None
        self._direction: int | None = None  # 0 = forward, 1 = reverse
        # Music points/segments from the A2-A9 00/01 63 reply (bytes 8/9)
        self._music_led_count: int | None = None
        self._music_segments: int | None = None
        self._pending_led_settings_response: asyncio.Event | None = None

        # Firmware info (from manufacturer data or service data)
        self._fw_version: str | None = None
        self._ble_version: int | None = None
        self._led_version: int | None = None
        self._firmware_ver: int | None = None  # Combined firmware version (hi << 8 | lo)
        self._firmware_flag: int | None = None  # Feature flags from service data (bits 0-4)

        # IOTBT segment variant detection
        # Segment-based IOTBT devices use 0x5A00 service UUID and require different commands:
        # - Power: 0x3B (standard LEDnetWF, not 0x71 Telink)
        # - Color: 0xE1 0x03 (segment-based HSB, not 0xE2 hue)
        # - Effects: 0xE1 0x01 (palette-based, not 0xE0 0x02)
        # Auto-detected (from service-data flags2) segment flag. The public
        # is_iotbt_segment property applies any manual protocol override on top.
        self._is_iotbt_segment: bool = False
        self._iotbt_flags2: int | None = None
        # Last raw service data seen, kept only so the identity debug line can show it.
        self._last_service_data: bytes | None = None
        # True once the identity line has been written in the current debug session.
        self._identity_logged = False
        # The device's real product ID from advertisement bytes 8-9. IOTBT devices
        # have product_id 0x00 forced for capability lookup, so this is kept
        # separately and used only to pick the command family.
        self._advertised_product_id: int | None = None
        # Manual protocol override: None = auto, "telink" or "segment" force it.
        self._iotbt_protocol_override: str | None = None
        # Manual segment-family colour order from the options (None = auto).
        self._iotbt_color_order_override: str | None = None

        # Callbacks for state updates
        self._callbacks: list[Callable[[], None]] = []
        self._shown_available: bool | None = None  # availability at the entities' last render
        self._availability_timer: asyncio.TimerHandle | None = None

        # Paint picture (segment family, 0xE1 0x0D): LED number -> (hue, sat,
        # value). The lamp cannot report it, so it is kept here (and stored by
        # paint_api). _paint_active: the lamp is known to show the picture, so a
        # change needs only the colours it touches. Any other command, or a state
        # reply with another output mode, clears it and the next paint sends all.
        self._paint_pixels: dict[int, paint.Colour] = {}
        self._paint_motion = paint.Motion()
        self._paint_active: bool = False
        self._paint_listeners: list[Callable[[], None]] = []

        # An entry set up from an advert that carried no product ID probes for
        # its capabilities instead, and probing cannot always tell a colour
        # controller from a dimmer (issue #185: a product 0x08 RGB controller
        # came up brightness-only). The long LEDnetWF name carries the product
        # ID, so prefer it when it names a device we know. Entries already set
        # up this way are corrected here, without being re-added.
        if product_id is None:
            named_product_id = protocol.known_product_id_from_name(name)
            if named_product_id is not None:
                _LOGGER.info(
                    "[%s] No product ID in the config entry; using 0x%02X from the "
                    "device name instead of probing",
                    name, named_product_id,
                )
                product_id = named_product_id
                self._product_id = named_product_id

        # Cache capabilities
        self._capabilities = get_device_capabilities(product_id)

        # Log initial device setup
        _LOGGER.debug(
            "Device initialized: %s (%s), product_id=0x%02X, "
            "capabilities: has_rgb=%s, has_ww=%s, has_cw=%s, effect_type=%s, needs_probing=%s",
            self._name, self._address,
            product_id or 0,
            self._capabilities.get("has_rgb"),
            self._capabilities.get("has_ww"),
            self._capabilities.get("has_cw"),
            self._capabilities.get("effect_type"),
            self._capabilities.get("needs_probing"),
        )

        # Response waiting mechanism for probing
        self._pending_state_response: asyncio.Event | None = None
        self._last_state_response: dict | None = None

        # Stale-reply guard. Devices answer each command with a state frame
        # 100-200 ms later, so when commands are sent back to back the replies
        # describe a state the device has already left. Applying them undid the
        # optimistic state (wrong brightness on the next colour, a lost "Sound
        # Reactive" so its exit command was skipped). Frames that arrive within
        # STATE_SETTLE_SECONDS of the last command are held, and only the newest
        # is applied once commands stop.
        self._last_command_time: float = float("-inf")
        # Advert state rules (ADVERT_STATE_IGNORE_AFTER_DISCONNECT_SECONDS):
        # when the link last went down, the manufacturer data of the last
        # advert whose state was applied (an advert with the same bytes is
        # skipped, as the apps do), and when each advert debug line was last
        # written.
        self._last_disconnect_time: float = float("-inf")
        self._last_advert_state: bytes | None = None
        self._advert_log_times: dict[tuple, float] = {}
        self._held_state_frame: bytes | None = None
        self._held_state_timer: asyncio.TimerHandle | None = None

        # E0 01 family read-back: the debounced state query after commands,
        # and whether its reply is still due (it then counts as a reply to an
        # explicit query and bypasses both holds).

    @property
    def address(self) -> str:
        """Return the BLE address."""
        return self._address

    @property
    def name(self) -> str:
        """Return the device name."""
        return self._name

    @property
    def product_id(self) -> int | None:
        """Return the product ID."""
        return self._product_id

    @property
    def capabilities(self) -> dict:
        """Return device capabilities."""
        return self._capabilities

    @property
    def json_capabilities(self):
        """Return data-driven capabilities from JSON database.

        Returns:
            DeviceCapabilities object or None if device not in database
        """
        if self._product_id is None:
            return None
        return CAPABILITIES.get_device(self._product_id)

    def supports_datadriven_function(self, function_code: str) -> bool:
        """Check if device supports a data-driven function.

        Args:
            function_code: Function code from JSON (e.g., 'scene_data_v2')

        Returns:
            True if function is supported for this device and firmware version
        """
        if self._product_id is None:
            return False
        return CAPABILITIES.supports_function(
            self._product_id, function_code, self.device_version
        )

    @property
    def is_on(self) -> bool | None:
        """Return power state."""
        return self._is_on

    @property
    def available(self) -> bool:
        """Return True while the light is reachable: connected, or on air.

        A connected light stops advertising, so a held link counts on its own,
        and so does the first AVAILABLE_AFTER_DISCONNECT_SECONDS after the link
        ends. Otherwise Home Assistant's presence window decides. A known power state
        is no proof of reach: it only says the light answered once (issue #176).

        The always available option skips all of this: for lights whose adverts
        a sparse set of relays misses, so that commands still try to connect.
        """
        if self.always_available:
            return True
        if self._client is not None and self._client.is_connected:
            return True
        if time.monotonic() - self._last_disconnect_time < AVAILABLE_AFTER_DISCONNECT_SECONDS:
            return True
        try:
            return bool(
                bluetooth.async_address_present(self._hass, self._address, connectable=True)
            )
        except Exception:  # pragma: no cover - defensive, never block availability logic
            return False

    @property
    def brightness(self) -> int:
        """Return brightness (0-255)."""
        return self._brightness

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        """Return RGB color."""
        return self._rgb

    @property
    def color_temp_kelvin(self) -> int | None:
        """Return color temperature in Kelvin."""
        return self._color_temp_kelvin

    @property
    def min_color_temp_kelvin(self) -> int:
        """Return minimum color temperature."""
        return MIN_KELVIN

    @property
    def max_color_temp_kelvin(self) -> int:
        """Return maximum color temperature."""
        return MAX_KELVIN

    @property
    def effect(self) -> str | None:
        """Return current effect name."""
        return self._effect

    @property
    def effect_speed(self) -> int:
        """Return effect speed (0-100).

        While Sound Reactive or an IOTBT music mode is running the speed
        slider stands in for the mic sensitivity, so that is what is returned.
        """
        if self._effect == "Sound Reactive" and self._mic_sensitivity is not None:
            return self._mic_sensitivity
        music_default = self._iotbt_music_default_sensitivity(self._effect)
        if music_default is not None:
            return self._mic_sensitivity if self._mic_sensitivity else music_default
        return self._effect_speed

    @property
    def mic_sensitivity(self) -> int | None:
        """Return Sound Reactive mic sensitivity (0-100), None if not known."""
        return self._mic_sensitivity

    @property
    def effect_type(self) -> EffectType:
        """Return the effect type as proper enum (handles int conversion)."""
        # IOTBT segment-based variant uses different effect commands. An explicit
        # telink/segment protocol override wins over auto-detection, as it does
        # for colour (is_iotbt_segment); without this, a device auto-detected as
        # segment kept the segment effect list after being overridden to telink.
        # v3 devices (override or known v3 product) take the Telink 0xE0 0x02
        # effect path: the app's scene_data_v3 template is e002{preview}{model}
        # {speed}{bright}, byte-identical to build_iotbt_effect_command. Before
        # this, a v3 device whose flags2 bit was set kept sending segment 0xE1
        # 0x01 scenes, which it ignores (issue #137).
        # Reuse the family properties rather than re-deriving the decision, so
        # colour and effects cannot disagree again.
        if self.is_iotbt_e0:
            return EffectType.IOTBT_E0
        if self.is_iotbt_segment:
            return EffectType.IOTBT_SEGMENT

        val = self._capabilities.get("effect_type", EffectType.NONE)
        return EffectType(val) if isinstance(val, int) else val

    @property
    def effect_list(self) -> list[str]:
        """Return list of available effects."""
        if self.uses_symp_scene:
            # Old Symphony (0xA1): the settled effects, then the 300 built-in
            # effects the app numbers 100-399.
            from .const import SYMPHONY_SETTLED_EFFECTS
            return list(SYMPHONY_SETTLED_EFFECTS.values()) + [
                f"Effect {i}" for i in range(1, SYMP_SCENE_EFFECT_COUNT + 1)
            ]
        return get_effect_list(
            self.effect_type, self.has_bg_color, self.has_ic_config,
            self.has_builtin_mic, self.has_candle_mode,
            iotbt_effect_count=self.iotbt_effect_count,
            iotbt_e0_hidden_scenes=self.iotbt_e0_hidden_scenes,
            iotbt_music=self.iotbt_offers_music,
            iotbt_product_id=self._advertised_product_id,
        )

    @property
    def iotbt_effect_count(self) -> int:
        """Return the number of 0xE0 0x02 effects for an IOTBT device.

        Keyed on the advertised product ID (IOTBT devices resolve their
        capabilities as product 0x00, so the capability table cannot carry
        this). Defaults to 12 until the product is known.
        """
        return IOTBT_EFFECT_COUNT_BY_PRODUCT.get(
            self._advertised_product_id, IOTBT_DEFAULT_EFFECT_COUNT
        )

    @property
    def iotbt_offers_music(self) -> bool:
        """Return True if IOTBT music effects are offered (not on v3 devices)."""
        return not self.is_iotbt_v3

    @property
    def uses_iotbt_mic_e010(self) -> bool:
        """Return True if this device's music modes are E0 10 device-mic modes."""
        return (
            self.is_iotbt_dual_color
            and self._advertised_product_id in IOTBT_NAMED_MUSIC_BY_PRODUCT
        )

    @property
    def is_iotbt_dual_color(self) -> bool:
        """Return True for a curtain-light family product with no settable colour.

        Warm-white plus fixed-colour string lights (product 73). Brightness and
        the 0xE0 0x02 effects are the only controls; effect 1 is warm white.
        """
        return (
            self.is_iotbt
            and not (self.is_iotbt_segment or self.is_iotbt_e0 or self.is_iotbt_v3)
            and self._advertised_product_id in IOTBT_DUAL_COLOR_PRODUCT_IDS
        )

    @property
    def is_iotbt_curtain(self) -> bool:
        """Return True for the curtain-light family, the IOTBT default.

        Power 0x71, colour 0xE2 0x0B, effects 0xE0 0x02. Product 194 is the
        confirmed member and product 172 behaves the same (issue #181). Product
        73 is excluded: it is in this family but reports its state with mode
        0x70 (parse_iotbt_dual_color_state2).
        """
        return (
            self.is_iotbt
            and not (
                self.is_iotbt_segment
                or self.is_iotbt_e0
                or self.is_iotbt_v3
                or self.is_iotbt_dual_color
            )
        )

    @property
    def iotbt_e0_hidden_scenes(self) -> frozenset[int]:
        """Return the scene and music IDs this product is not offered (E0 01 family).

        Keyed on the advertised product ID, like iotbt_effect_count. The LED
        version only matters to the voiceControlPage products (87, 88, 100,
        195), where the app adds four scenes from version 2.
        """
        return protocol.iotbt_e0_hidden_scenes(
            self._advertised_product_id, self._led_version
        )

    @property
    def advertised_product_id(self) -> int | None:
        """Return the product ID from the advertisement (bytes 8-9), if seen.

        Before the first advert it is filled from a state reply instead
        (EA 81 bytes 3-4, or byte 1 of a 0x81 reply).
        """
        return self._advertised_product_id

    @property
    def has_segment_white(self) -> bool:
        """Return True if a segment IOTBT lamp has a fixed warm-white channel.

        Brightness-only white via 0xE0 0x01 0x00 0xB1 (issue #114, product 170).
        """
        return (
            self.is_iotbt_segment
            and self._advertised_product_id in IOTBT_SEGMENT_WHITE_PRODUCT_IDS
        )

    @property
    def has_e0_white(self) -> bool:
        """Return True if an E0 01 string light has a warm-white channel.

        Brightness-only white in the E0 01 00 C1 colour command (products with
        the app's temp_warm function: 88, 134).
        """
        return (
            self.is_iotbt_e0
            and self._advertised_product_id in IOTBT_E0_WARM_WHITE_PRODUCT_IDS
        )

    @property
    def white_mode(self) -> bool:
        """Return True if the fixed white channel is the active output."""
        return self._white_mode and not self._effect

    @property
    def has_rgb(self) -> bool:
        """Return True if device supports RGB."""
        if self.is_iotbt_dual_color:
            # IOTBT capabilities are product 0x00's, which has RGB; product 73
            # ignores every colour command (see IOTBT_DUAL_COLOR_PRODUCT_IDS).
            return False
        return bool(self._capabilities.get("has_rgb"))

    @property
    def has_fixed_white(self) -> bool:
        """Return True if the device has one fixed white channel (no colour temperature).

        Unified-protocol (uses_color_v2) products with a warm-white channel and no
        cool-white channel, e.g. product 39 Sunset Lamp (issue #121). The white
        command is 0x3B 0xB1 with temp 0% and carries brightness only.
        """
        return bool(
            self._capabilities.get("uses_color_v2")
            and self._capabilities.get("has_ww")
            and not self._capabilities.get("has_cw")
        )

    @property
    def has_color_temp(self) -> bool:
        """Return True if device supports color temperature."""
        if self.has_fixed_white:
            return False
        return bool(self._capabilities.get("has_ww") or self._capabilities.get("has_cw"))

    @property
    def has_dim(self) -> bool:
        """Return True if device is a dimmer-only device."""
        return bool(self._capabilities.get("has_dim"))

    def _dimmer_state_scale(self) -> int:
        """Return the top of the brightness field in a dimmer 0x81 reply.

        Products 23, 33 and 65 declare two state protocols in
        ble_devices.json, and the brightness field of a 14-byte reply is on
        a different scale in each:

        - wifibleBrightness, below LED version 4: 0-127. Captured on a 0x41
          at LED version 3, which answered a 30% command with 38 and a 40%
          command with 51 (issue #214).
        - wifibleLightStandardV2, LED version 4 and up: the percentage the
          device was sent. Captured on a 0x41 at LED version 4, which
          answered 77, 57 and 100 with 0x4D, 0x39 and 0x64 (issue #119),
          although it sent them in an EA 81 reply rather than this one.

        A product with no database entry, and a reply from a product on the
        newer protocol, both keep the 0-255 reading the integration has
        always used, because neither has been seen on the wire.
        """
        caps = self.json_capabilities
        if caps is None:
            return 255
        if caps.get_state_protocol(self.device_version) == "wifibleBrightness":
            return 127
        return 255

    @property
    def has_brightness_cmd(self) -> bool:
        """Return True if a brightness-only change can use the 0x3B command.

        These devices declare bright_value_v2 (0x3B 0x01) in ble_devices.json.
        The command rescales whatever colour the device currently holds, so it
        changes brightness without re-sending the colour or re-triggering the
        running effect. Dimmer-only devices always use it.

        It is ONLY for brightness-only changes. Do not pair it with a colour
        command: both are write-without-response and the 0x3B lands before the
        device has committed the colour, re-applying the old one (issue #99).
        Colour changes carry their own brightness in the scaled RGB.
        """
        return bool(
            self._capabilities.get("has_brightness_cmd")
            or self._capabilities.get("has_dim")
        )

    @property
    def has_effects(self) -> bool:
        """Return True if device supports effects."""
        return self.effect_type != EffectType.NONE

    @property
    def needs_probing(self) -> bool:
        """Return True if device needs capability probing."""
        return self._capabilities.get("needs_probing", False)

    @property
    def fw_version(self) -> str | None:
        """Return firmware version."""
        return self._fw_version

    @property
    def ble_version(self) -> int | None:
        """Return BLE protocol version from service data.

        Source: protocol_docs/17_device_configuration.md - Service Data Format
        """
        return self._ble_version

    @property
    def led_version(self) -> int | None:
        """Return LED/hardware version from service data.

        Source: protocol_docs/17_device_configuration.md - Service Data Format
        """
        return self._led_version

    @property
    def firmware_flag(self) -> int | None:
        """Return firmware feature flags (bits 0-4) from service data.

        Source: protocol_docs/17_device_configuration.md - Service Data Format
        Byte 15 contains feature flags that may indicate device capabilities.
        """
        return self._firmware_flag

    @property
    def firmware_ver(self) -> int | None:
        """Return combined firmware version (hi << 8 | lo) from service data."""
        return self._firmware_ver

    @property
    def device_version(self) -> int:
        """Return device version for data-driven capability lookup.

        The JSON data uses 'deviceMinVer' to say from which version a product
        has each function. The vendor app compares it with the LED version
        (advert identity byte 11, byte 10 of an 0x81 reply, byte 5 of an
        EA 81 reply), not the BLE version:

        - Binding stores BleSearchDevice.ledVersion as the device's "version"
          property (magichome2_device/.../bind/ble_bind_help.dart).
        - The function list drops every DataPoint whose deviceMinVer is above
          DeviceRespBean.version() (magichome2_home_data_provide/src/home/
          devices/business.dart, the removeWhere closure in getDps).

        The BLE version is used only until an LED version has been seen
        (it was the value used for this before 2.0.1-beta35).

        Returns:
            Device version number (defaults to 0 if unknown)
        """
        if self._led_version is not None:
            return self._led_version
        if self._ble_version is not None:
            return self._ble_version
        return 0

    @property
    def app_firmware_version(self) -> str | None:
        """Return firmware version string formatted like the LEDnetWF app.

        App format: "{product_id:02X}.{firmware_ver:04d}.{ble_version:02d},V{led_version}"
        Example: "62.0008.25.05,V3" for a device with:
            - product_id = 0x62 (98)
            - firmware_ver = 8 (combined hi+lo)
            - ble_version = 5
            - led_version = 3

        Source: ZGHBDevice.java firmware version display
        """
        product_id = self._product_id
        firmware_ver = self._firmware_ver
        ble_version = self._ble_version
        led_version = self._led_version

        # Need at least product_id and ble_version for a meaningful string
        if product_id is None or ble_version is None:
            return self._fw_version  # Fall back to raw version string

        # Build the app-style version string
        parts = [f"{product_id:02X}"]

        if firmware_ver is not None:
            parts.append(f"{firmware_ver:04d}")
        else:
            parts.append("0000")

        parts.append(f"{ble_version:02d}")

        version_str = ".".join(parts)

        if led_version is not None:
            version_str += f",V{led_version}"

        return version_str

    @property
    def led_count(self) -> int | None:
        """Return LED count per segment for addressable strips."""
        return self._led_count

    @property
    def segments(self) -> int | None:
        """Return number of segments for addressable strips."""
        return self._segments

    @property
    def paint_protocol(self) -> paint.PaintProtocol | None:
        """How this light is painted LED by LED, or None when it cannot be.

        - IOTBT segment family: 0xE1 0x0D, the vendor app's Smear page.
          Captured on product 170. The other segment products declare the same
          smear_hc3 function in the app database, so the family is offered it.
          Single-segment lamps only: the mask covers led_count (LEDs per
          segment), and no multi-segment lamp has been captured.
        - FillLight 0x1D: 0x59 whole-picture frame (ZENGGE Smear tab).
        - 0xA3, 0xA4, 0xA7, 0xA9: 0x59 static colourful frame (ZENGGE Java).
        """
        if self.is_iotbt_segment:
            return paint.SEGMENT_E1_0D if self._segments in (None, 1) else None
        if self.is_iotbt:
            return None
        if self._product_id == FILL_LIGHT_PRODUCT_ID:
            return paint.FILLLIGHT_59
        if self._product_id in SYMPHONY_PAINT_PRODUCT_IDS:
            if self._product_id == SYMPHONY_PAINT_TWINKLY_PRODUCT_ID:
                return paint.SYMPHONY_59_A9
            return paint.SYMPHONY_59
        return None

    @property
    def supports_paint(self) -> bool:
        """Per-LED painting: see paint_protocol."""
        return self.paint_protocol is not None

    @property
    def paint_motion_names(self) -> list[str]:
        """The motion names this light accepts, in menu order ([] if it cannot paint)."""
        protocol = self.paint_protocol
        return protocol.motion_names if protocol is not None else []

    @property
    def paint_directional_motions(self) -> frozenset[str]:
        """The motions the reverse setting changes on this light."""
        protocol = self.paint_protocol
        return protocol.directional if protocol is not None else frozenset()

    @property
    def paint_uses_density(self) -> bool:
        """True when this light's paint command has a density setting."""
        protocol = self.paint_protocol
        return protocol.uses_density if protocol is not None else False

    @property
    def paint_led_count(self) -> int | None:
        """LEDs the paint picture covers.

        Segment family and FillLight: led_count. 0xA3 family: every LED of
        every segment (the app's count, 0x81 bytes 11-12, is points x
        segments), and 150 on 0xA7, as the app sends.
        """
        protocol = self.paint_protocol
        if protocol is paint.SYMPHONY_59 or protocol is paint.SYMPHONY_59_A9:
            fixed = SYMPHONY_PAINT_FIXED_LED_COUNT.get(self._product_id)
            return fixed if fixed is not None else self.total_leds
        return self.led_count

    async def async_ensure_paint_led_count(self) -> int | None:
        """paint_led_count, asking the light once if it is not known yet."""
        protocol = self.paint_protocol
        if protocol is not None and self.paint_led_count is None:
            if protocol.whole_frame:
                # These lights report their LED count in the 63 reply
                await self.query_led_settings_and_wait(timeout=5.0)
            else:
                await self.query_state_and_wait(timeout=5.0)
        return self.paint_led_count

    def updated_paint_motion(self, settings: dict[str, Any]) -> paint.Motion:
        """paint_motion with settings changed, names checked against this light.

        Raises ValueError for a bad setting or a motion this light lacks.
        """
        return self._paint_motion.updated(settings, self.paint_protocol)

    @property
    def paint_pixels(self) -> dict[int, paint.Colour]:
        """The paint picture: LED number (1-based) -> (hue, saturation, value)."""
        return dict(self._paint_pixels)

    @property
    def paint_motion(self) -> paint.Motion:
        """How the lamp animates the paint picture."""
        return self._paint_motion

    def restore_paint(
        self, pixels: dict[int, paint.Colour], motion: paint.Motion | None = None
    ) -> None:
        """Load a stored picture. Sends nothing: the next paint sends it all."""
        self._paint_pixels = dict(pixels)
        if motion is not None:
            protocol = self.paint_protocol
            if protocol is not None and motion.name not in protocol.motions:
                # Stored for another kind of light: keep the rest, default motion
                motion = dataclasses.replace(motion, name=protocol.default_motion, reverse=False)
            self._paint_motion = motion
        self._paint_active = False

    def add_paint_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call listener after every picture change. Returns the remove function."""
        self._paint_listeners.append(listener)

        def remove() -> None:
            if listener in self._paint_listeners:
                self._paint_listeners.remove(listener)

        return remove

    @property
    def total_leds(self) -> int | None:
        """Return total LED count (led_count × segments)."""
        if self._led_count is not None and self._segments is not None:
            return self._led_count * self._segments
        return self._led_count

    @property
    def has_bg_color(self) -> bool:
        """Return True if device supports background color.

        Background color is supported on 0x56 and 0x80 devices for static effects.
        These devices use the 0x41 command format which includes both foreground
        and background RGB colors.
        """
        return bool(self._capabilities.get("has_bg_color"))

    @property
    def e0_zone_count(self) -> int:
        """LEDs to fill in an EC 13 static zone frame on an E0 01 string light.

        The vendor app sends one entry per LED the controller reports, with the
        palette repeated across all of them, and the LEDs past the last entry
        keep whatever they were showing: a 50-LED string sent 16 entries lit
        the other 34 white (issue #191). The count comes from the controller's
        own EA 81 reply, bytes 25-26, which _parse_device_state2_response
        stores in _led_count. IOTBT_E0_PAINT_ZONES is the fallback for a light
        that has not answered one yet.
        """
        from .const import IOTBT_E0_PAINT_ZONES, IOTBT_E0_SMEAR_MAX_ZONES

        count = self._led_count
        if isinstance(count, int) and count >= 1:
            # The entry count is one byte on the wire.
            return min(count, IOTBT_E0_SMEAR_MAX_ZONES)
        return IOTBT_E0_PAINT_ZONES

    @property
    def has_ceiling_channels(self) -> bool:
        """Return True if the lamp has two separately switchable channels.

        Product 61 ceiling lamps: a white centre panel (main) and an RGB ring
        (secondary), the two tabs the vendor app shows. See
        protocol.build_ceiling_lamp_power_command.
        """
        return bool(self._capabilities.get("has_ceiling_channels"))

    @property
    def ceiling_main_on(self) -> bool | None:
        """Return True if the ceiling lamp's white centre panel is lit.

        None until a state frame has been read, and on every other light.
        """
        return self._ceiling_main_on

    @property
    def ceiling_secondary_on(self) -> bool | None:
        """Return True if the ceiling lamp's RGB ring is lit."""
        return self._ceiling_secondary_on

    @property
    def has_ic_config(self) -> bool:
        """Return True if device supports IC configuration.

        True Symphony devices (0xA1-0xAD) have IC configuration capability.
        This distinguishes them from 0x56/0x80 devices which also use Symphony
        effect type but have different effect sets.
        """
        return bool(self._capabilities.get("has_ic_config"))

    @property
    def has_color_order(self) -> bool:
        """Return True if device supports color order configuration.

        SIMPLE devices like 0x33 (Ctrl_Mini_RGB) support color order via 0x62 command.
        Color order is stored in byte 4 upper nibble of state response.
        """
        return bool(self._capabilities.get("has_color_order"))

    @property
    def has_builtin_mic(self) -> bool:
        """Return True if device has built-in microphone for sound reactive mode.

        Devices with built-in mic (0x08, 0x48, 0xA2, 0xA3, etc.) support on-device audio processing.
        Sound reactive mode is enabled via 0x73 command.
        """
        return bool(self._capabilities.get("has_builtin_mic"))

    @property
    def has_candle_mode(self) -> bool:
        """Return True if device supports candle mode (0x39 command).

        Devices 0x54 and 0x5B support a special candle flicker effect.
        """
        return bool(self._capabilities.get("has_candle_mode"))

    # ----- The vendor app's per-product command choice (ble_devices.json) -----

    def _app_device(self):
        """Return the app database entry for this product, or None.

        IOTBT-named devices resolve to product 0x00, which has no entry, so
        none of the choices below apply to them.
        """
        if self._product_id is None:
            return None
        return CAPABILITIES.get_device(self._product_id)

    def _app_template_packet(
        self, function_code: str, params: dict[str, int], prefix: str | None = None
    ) -> bytearray | None:
        """Build a command from this product's own template (hexCmdForms).

        Returns None when the product has no template of its own for the
        function, or when the template does not start with prefix (hex, lower
        case). Shared templates are not used here: the callers want to know
        that the app gives this product a form of its own.
        """
        app_device = self._app_device()
        if app_device is None:
            return None
        template = app_device.hex_cmd_forms.get(function_code)
        if template is None:
            return None
        if prefix is not None and not template.cmd_form.lower().startswith(prefix):
            return None
        raw_cmd = build_from_template(template, params)
        return protocol.wrap_command(bytearray(raw_cmd), cmd_family=0x0B)

    @property
    def uses_switch_led_power(self) -> bool:
        """Return True if power is the app's `switch_led` (71 23/24 0F cks).

        The app's database gives every product `switch_led` from version 0 and
        `switch_led_v2` (the 0x3B power command) only to some products, each
        from a version of its own.

        - Products with no `switch_led_v2` at any version (0x44, 0x54, 0xA1,
          0xA2, 0xE1, 0xE2) get 0x71 whatever the version.
        - Products with `switch_led_v2` from some version get 0x71 only when
          an LED version has been seen and it is below that version. With no
          LED version seen (no identity advert and no state reply yet) the
          answer is 0x3B, which is what every release up to 2.0.1-beta34 sent
          these products. The BLE version is not used for this choice.

        Not used for products that are not in the database (they keep 0x3B)
        or for POWER_3B_FIELD_CONFIRMED_PRODUCT_IDS.
        """
        if self._product_id in POWER_3B_FIELD_CONFIRMED_PRODUCT_IDS:
            return False
        app_device = self._app_device()
        if app_device is None or "switch_led" not in app_device.functions:
            return False
        if "switch_led_v2" not in app_device.functions:
            return True
        if self._led_version is None:
            return False
        return not app_device.supports_function("switch_led_v2", self._led_version)

    @property
    def uses_colour_data(self) -> bool:
        """Return True if a non-SIMPLE product takes the app's legacy `colour_data`.

        True for a product that has `colour_data` with a template of its own
        and no `colour_data_v2` (the 0x3B A1 command) at this device's version.
        In the database that is product 0xA1 (31 R G B 00 00 0F cks) and
        product 0xA2 (46 R G B 00 00 cks). 0xA3 and later have colour_data_v2
        (0xA3 from version 0, 0xA4 and 0xA6 from 1) and no colour_data, so they
        keep 0x3B.
        """
        app_device = self._app_device()
        if app_device is None or "colour_data" not in app_device.hex_cmd_forms:
            return False
        return not app_device.supports_function("colour_data_v2", self.device_version)

    @property
    def uses_symp_scene(self) -> bool:
        """Return True for the old Symphony effect command (61 hi lo speed 0F).

        Product 0xA1 has `symp_scene` (effects 100-400) and no `symp_scene_v2`
        (the 0x42 command).
        """
        app_device = self._app_device()
        if app_device is None:
            return False
        return (
            "symp_scene" in app_device.functions
            and "symp_scene_v2" not in app_device.functions
        )

    def _power_packet(self, turn_on: bool, transition: float | None) -> bytearray:
        """Power command for a non-IOTBT device: 0x3B, or 0x71 where the app sends that."""
        if self.uses_switch_led_power:
            return protocol.build_power_command_0x71(turn_on)
        return protocol.build_power_command_0x3B(
            turn_on=turn_on, delay=self._v2_delay(transition, 0x32)
        )

    @property
    def uses_color_v2(self) -> bool:
        """Return True if colour and white go through the unified 0x3B commands (colour_data_v2).

        Flagged per product and only on BLE v5+ firmware, where the vendor app switches to
        the unified protocol; earlier firmware keeps the 0x31 colour command.
        """
        return bool(self._capabilities.get("uses_color_v2")) and (self._ble_version or 0) >= 5

    @property
    def supports_transition(self) -> bool:
        """Return True if the device fades natively (unified 0x3B delay field)."""
        return self.uses_color_v2

    def _v2_delay(self, transition: float | None, fallback: int) -> int:
        """Resolve a transition (seconds) to the 0x3B delay field, falling back to the default."""
        if transition is None:
            transition = self.default_transition
        if transition is None or not self.supports_transition:
            return fallback
        return protocol.transition_to_v2_delay(transition)

    @property
    def simple_effect_speed_inverted(self) -> bool:
        """Return True if SIMPLE effects carry speed as the inverted 1-31 byte.

        Mirrors the send path in set_effect(): scene_data_v3 (E0 02) carries
        speed 0-100, everything else (0x61, 0x38, scene_data, scene_data_v2)
        carries the inverted 1-31 byte. ble_devices.json declares speed
        min=1 max=31 for scene_data and scene_data_v2 on every product.
        The 0x81 state reply echoes the byte that was sent (issue #99).
        """
        if self.effect_type != EffectType.SIMPLE:
            return False
        if self._product_id in INVERTED_SPEED_PRODUCT_IDS:
            # Products already decoded as inverted keep that behaviour
            return True
        if self._product_id is None:
            return True  # set_effect() falls back to 0x61 / 0x38
        best = get_best_function(
            self._product_id,
            self.device_version,
            ["scene_data_v3", "scene_data_v2", "scene_data"],
        )
        return best != "scene_data_v3"

    @property
    def uses_0x38_effects(self) -> bool:
        """Return True if device uses 0x38 command format for effects with brightness.

        Devices 0x54 and 0x5B use 0x38 command format which includes brightness,
        unlike standard SIMPLE devices that use 0x61 format without brightness.
        """
        # Unified-protocol devices (uses_color_v2) ignore 0x61 effects and run 0x38 ones
        return bool(self._capabilities.get("uses_0x38_effects")) or self.uses_color_v2

    @property
    def mic_command_format(self) -> str:
        """Return the mic command format: 'simple' or 'symphony'.

        - 'simple': 5-byte command for devices 0x08, 0x48
        - 'symphony': 13-byte command for devices 0xA2, 0xA3, 0xA6, 0xA7, 0xA9

        Source: protocol_docs/18_sound_reactive_music_mode.md
        """
        return self._capabilities.get("mic_cmd_format", "simple")

    @property
    def is_iotbt(self) -> bool:
        """Return True if device is an IOTBT device (name "IOTBT*", product 0x00).

        IOTBT devices default to the command set this integration calls
        "telink", which is the vendor app's curtain-light set (curtainLightE2 +
        common2_0), not a Telink mesh protocol:
        - Power: 0x71 command (no checksum)
        - Color: 0xE2 command with hue-based color (not RGB)
        - Effect: 0xE0 0x02 command with 12 effects
        - State query: 0xEA 0x81 format (firmware >= 11)

        Source: protocol_docs/17_device_configuration.md - IOTBT Command Reference;
        naming note at const.IOTBT_PROTOCOL_AUTO.
        """
        # Check capabilities for is_iotbt flag (product_id=0x00 has is_iotbt=True)
        # Also check product_id directly for backwards compatibility
        return self._capabilities.get("is_iotbt", False) or self._product_id == 0x00

    @property
    def is_iotbt_segment(self) -> bool:
        """Return True if device is an IOTBT segment-based variant.

        Segment-based IOTBT devices (detected by 0x5A00 service UUID) use
        different commands than the default "telink" (vendor curtain-light) set:
        - Power: 0x3B command (standard LEDnetWF, NOT the curtain-light 0x71)
        - Color: 0xE1 0x03 command with segment-based HSB (NOT 0xE2)
        - Effect: 0xE1 0x01 command with palette (NOT 0xE0 0x02)
        - State query: Still uses 0xEA 0x81 format

        Source: User protocol capture (Dec 2025) - IOTBT65C device

        The 0x5A00 IOTBT family contains BOTH segment devices (0xE1 0x03 colour)
        and "telink" devices (0xE2 colour) that advertise almost identically, so the
        auto-detection (service-data flags2) can be wrong. A manual protocol
        override takes precedence when set.
        """
        # Only IOTBT devices: non-IOTBT products such as Symphony_Line (0xAA)
        # advertise the same product IDs as the IOTBT tables.
        if not self.is_iotbt:
            return False
        if self._iotbt_protocol_override == "segment":
            return True
        if self._iotbt_protocol_override in ("telink", "v3"):
            return False
        # E0 01 string lights advertise the flags2 bit too, but are not segment.
        if self._advertised_product_id in IOTBT_E0_PRODUCT_IDS:
            return False
        # A product ID known to need v3 is not a segment device, whatever the
        # flags2 heuristic thinks. Without this, a v3 product that happened to
        # have the flags2 bit set would be routed to segment commands, because
        # the segment branch is checked first in the colour dispatch.
        if self._advertised_product_id in IOTBT_V3_PRODUCT_IDS:
            return False
        # A product ID known to need segment commands is a segment device even
        # when flags2 bit 0x08 is clear (issue #114, product 170).
        if self._advertised_product_id in IOTBT_SEGMENT_PRODUCT_IDS:
            return True
        return self._is_iotbt_segment

    @property
    def is_iotbt_e0(self) -> bool:
        """Return True for the E0 01 string-light family (product 197, issue #126).

        Power E0 01 00 23/24, colour E0 01 00 C1 ..., scenes E1 21. Keyed on the
        advertised product ID; a manual telink/segment/v3 override wins.
        """
        if not self.is_iotbt:
            return False
        if self._iotbt_protocol_override in ("telink", "segment", "v3"):
            return False
        return self._advertised_product_id in IOTBT_E0_PRODUCT_IDS

    @property
    def has_e0_readback(self) -> bool:
        """Return True if this E0 01 product's EA 81 colour and mode are read.

        Only products whose byte 7 values are known from captures
        (IOTBT_E0_READBACK_MODES: 197, 253, 100). On these, the reply to our
        own command is dropped (OWN_COMMAND_REPLY_IGNORE_SECONDS).
        """
        return (
            self.is_iotbt_e0
            and self._advertised_product_id in IOTBT_E0_READBACK_MODES
        )

    @property
    def is_iotbt_v3(self) -> bool:
        """Return True if device is an IOTBT "v3" variant.

        A third 0x5A00-family variant, distinct from both Telink (0xE2
        colour) and segment (0xE1 0x03 colour). Does not respond to
        0xE2, 0x3B, or legacy 0x31 colour commands - only power (0x71)
        works on those. Confirmed via a real BLE traffic capture from
        the vendor app (Briturn) against a product_id=0x00 device.

        Source: User protocol capture - JM Zengge ZJ-BBLA-RGBWW device.

        Detection: the device's real product ID, read from advertisement
        bytes 8-9 (see protocol.parse_service_data). Products listed in
        IOTBT_V3_PRODUCT_IDS declare colour_data_v3 in the vendor app's
        own device database, so this is the vendor's classification
        rather than a heuristic on a neighbouring byte. The manual 'v3'
        override still works for devices not yet in that set.

        Note this is checked before is_iotbt_segment in the colour
        dispatch, and is_iotbt_segment returns False for a 'v3'
        override, so the two cannot both win.
        """
        if not self.is_iotbt:
            return False
        if self._iotbt_protocol_override == "v3":
            return True
        if self.is_iotbt_e0:
            return False
        # An explicit telink/segment override wins over auto-detection, same as
        # for is_iotbt_segment.
        if self._iotbt_protocol_override in ("telink", "segment"):
            return False
        return self._advertised_product_id in IOTBT_V3_PRODUCT_IDS

    @property
    def iotbt_protocol_override(self) -> str | None:
        """Return the manual IOTBT protocol override (None = auto)."""
        return self._iotbt_protocol_override

    @property
    def iotbt_color_order(self) -> str:
        """Strip data order used for segment-family commands (E1 03, E1 01, E1 05, E1 0D).

        The manual option wins; on auto it is the default for the lamp's
        (product ID, firmware version) in const.IOTBT_SEGMENT_DEFAULT_COLOR_ORDER,
        and RGB, meaning no change, for every other lamp.
        """
        if self._iotbt_color_order_override:
            return self._iotbt_color_order_override
        return IOTBT_SEGMENT_DEFAULT_COLOR_ORDER.get(
            (self._advertised_product_id, self._firmware_ver), "RGB"
        )

    def set_iotbt_color_order_override(self, override: str | None) -> None:
        """Set the manual colour order ('auto'/None or one of const.IOTBT_COLOR_ORDERS)."""
        self._iotbt_color_order_override = override if override in IOTBT_COLOR_ORDERS else None

    def set_iotbt_protocol_override(self, override: str | None) -> None:
        """Set the manual IOTBT protocol override ('auto'/None, 'telink', 'segment', 'v3')."""
        self._iotbt_protocol_override = override if override in ("telink", "segment", "v3") else None
        _LOGGER.info("[%s] IOTBT protocol override set to %s (effective segment=%s, v3=%s)",
                     self._name, self._iotbt_protocol_override or "auto",
                     self.is_iotbt_segment, self.is_iotbt_v3)
        # A running effect from the old family's list cannot be resent (speed and
        # brightness changes would be silently dropped), and white mode only
        # exists on segment-white products.
        if self._effect is not None and self._effect not in self.effect_list:
            self._effect = None
        if not (self.has_segment_white or self.has_e0_white):
            self._white_mode = False
        self._notify_callbacks()

    @property
    def color_order(self) -> int | None:
        """Return current color order (1=RGB, 2=GRB, 3=BRG)."""
        return self._color_order

    @property
    def bg_rgb_color(self) -> tuple[int, int, int] | None:
        """Return background RGB color."""
        return self._bg_rgb

    @property
    def bg_brightness(self) -> int:
        """Return background brightness (0-255)."""
        return self._bg_brightness

    @property
    def bg_effect_list(self) -> list[str]:
        """Return list of effects that support background color.

        For 0x56/0x80 devices: Static Effects 2-10
        For Symphony devices (has_ic_config): Settled Mode effects 2-10
        """
        if not self.has_bg_color:
            return []

        if self.effect_type == EffectType.SYMPHONY and self.has_ic_config:
            # True Symphony devices: Settled Mode effects 2-10 support FG+BG colors
            # Effect 1 ("Solid Color") does NOT support background color
            from .const import SYMPHONY_SETTLED_EFFECTS, SYMPHONY_SETTLED_BG_EFFECTS
            return [SYMPHONY_SETTLED_EFFECTS[i] for i in SYMPHONY_SETTLED_BG_EFFECTS
                    if i in SYMPHONY_SETTLED_EFFECTS]
        elif self.has_bg_color:
            # 0x56/0x80 devices: Static Effects 2-10
            return [f"Static Effect {i}" for i in range(2, 11)]
        return []

    def is_bg_color_available(self) -> bool:
        """Return True if background color can be set for current effect.

        For 0x56/0x80 devices: Static Effects 2-10
        For Symphony devices (has_ic_config): Settled Mode effects 2-10
        Not available for: solid color mode, other effects, or sound reactive.
        """
        if not self.has_bg_color:
            return False
        if self._effect is None:
            return False

        if self.effect_type == EffectType.SYMPHONY:
            # Symphony devices: check if current effect is in bg_color supported list
            return self._effect in self.bg_effect_list
        else:
            # 0x56/0x80 devices: check for Static Effect prefix
            return self._effect.startswith("Static Effect")

    def is_in_settled_effect(self) -> bool:
        """Return True if device is currently in a Settled Mode effect.

        Settled Mode effects (1-10) use 0x41 command with FG+BG colors.
        When in Settled Mode, color changes should update FG/BG via 0x41
        rather than exiting to solid color mode.

        Returns True for Symphony devices (has_ic_config) running:
        - "Solid Color" (effect 1)
        - "Static Effect 2-10" (effects 2-10)
        """
        if not self.has_ic_config:
            return False
        if self._effect is None:
            return False
        if self.effect_type != EffectType.SYMPHONY:
            return False

        from .const import SYMPHONY_SETTLED_EFFECTS
        return self._effect in SYMPHONY_SETTLED_EFFECTS.values()

    def register_callback(self, callback_fn: Callable[[], None]) -> None:
        """Register a callback for state updates."""
        self._callbacks.append(callback_fn)

    def unregister_callback(self, callback_fn: Callable[[], None]) -> None:
        """Unregister a callback."""
        if callback_fn in self._callbacks:
            self._callbacks.remove(callback_fn)

    def update_availability(self) -> None:
        """Re-render the entities when availability differs from what they last showed.

        Availability changes arrive without a state push: the unavailable
        tracking and the advert callback in __init__ call this, as do a new
        link and a dropped one. Without it the entities kept their last render
        after an unplug (issue #176).
        """
        available = self.available
        if available == self._shown_available:
            return

        _LOGGER.debug("[%s] Now %s", self._name, "reachable" if available else "unreachable")
        self._notify_callbacks()

    def _notify_callbacks(self) -> None:
        """Notify all registered callbacks."""
        # Every render shows availability, whichever path triggered it.
        self._shown_available = self.available
        for callback_fn in self._callbacks:
            try:
                callback_fn()
            except Exception as ex:
                _LOGGER.exception("Error in callback: %s", ex)

    async def _connect_client(self, ble_device: BLEDevice, max_attempts: int) -> BleakClient:
        """Connect, check the service table, start notifications, and return the client.

        The cached table can go stale (a light's GATT layout can change under
        the cache), and start_notify would then fail on every command until
        Home Assistant restarts.
        """
        connect = partial(
            establish_connection,
            BleakClientWithServiceCache,
            ble_device,
            self._name,
            disconnected_callback=self._on_disconnected,
            use_services_cache=True,
            ble_device_callback=lambda: self._ble_device,
            max_attempts=max_attempts,
        )

        client = await connect()
        cleared = False
        try:
            missing = _missing_characteristics(client)
            if missing:
                _LOGGER.debug(
                    "Service table of %s has no %s, clearing the cache and reconnecting",
                    self._name, ", ".join(missing),
                )
                cleared = await client.clear_cache()
                # A disconnect that fails ends the attempt: no second client over
                # a link that may still be up. The next command starts clean.
                await client.disconnect()
                # The retry asks for discovery rather than the cache, so recovery
                # does not rest on the clear having emptied every cache the
                # backend consults. One attempt: the first connect proved the
                # link, and a second round of retries would hold the connect
                # lock, and every command queued behind it, for minutes.
                client = await connect(use_services_cache=False, max_attempts=1)
                missing = _missing_characteristics(client)

            if missing:
                raise BleakError(
                    f"Characteristic {', '.join(missing)} not found "
                    + (
                        "after refreshing the service cache" if cleared
                        else "and the service cache could not be cleared"
                    )
                )

            await client.start_notify(NOTIFY_CHARACTERISTIC_UUID, self._on_notification)
        except BaseException as ex:
            # A link nobody holds locks the light out of its own app (one central
            # at a time), so every exit before the caller owns the client
            # disconnects first. Cancellation included: the setup timeout in
            # config_flow cancels a connect in progress. No error from the
            # cleanup may replace the one being raised, so Exception rather than
            # BleakError and the BlueZ backend's 10 s TimeoutError alone.
            # CancelledError is not an Exception, so a cancel still propagates.
            with contextlib.suppress(Exception):
                await asyncio.wait_for(client.disconnect(), CLEANUP_DISCONNECT_TIMEOUT)
            if isinstance(ex, TimeoutError):
                # An ESPHome proxy that does not answer raises TimeoutError, not
                # BleakError, and callers treat only a BleakError as a failed connect.
                raise BleakError(f"Timed out refreshing the connection: {ex}") from ex
            if isinstance(ex, Exception) and not isinstance(ex, BleakError):
                # Same reason: _send_command and the keep-alive loop turn a
                # BleakError into a logged failure, and anything else into a
                # traceback on the service call that asked for the light.
                raise BleakError(f"{type(ex).__name__} while connecting: {ex}") from ex
            raise

        return client

    async def _ensure_connected(self, quiet: bool = False) -> BleakClient:
        """Ensure we have an active BLE connection."""
        if self._disconnect_timer:
            self._disconnect_timer.cancel()
            self._disconnect_timer = None

        if self._client and self._client.is_connected:
            self._schedule_disconnect()
            return self._client

        async with self._connect_lock:
            # Check again after acquiring lock
            if self._client and self._client.is_connected:
                self._schedule_disconnect()
                return self._client

            _LOGGER.debug("Connecting to %s (%s)", self._name, self._address)

            try:
                # Get BLEDevice from address
                ble_device: BLEDevice | None = bluetooth.async_ble_device_from_address(
                    self._hass, self._address
                )
                if not ble_device:
                    raise BleakError(f"Device {self._address} not found")

                # Store for ble_device_callback
                self._ble_device = ble_device

                # In setup mode, use single attempt for fast failure
                # In normal mode, use default retries (3) for reliability
                max_attempts = 1 if self._setup_mode else 3

                self._client = await self._connect_client(ble_device, max_attempts)

                # Give BLE stack a moment to register the notification handler
                await asyncio.sleep(0.1)
                _LOGGER.debug("Connected and notifications started for %s", self._name)
                self.update_availability()

            except BleakError as ex:
                # The keep-alive loop retries forever, so it asks for quiet failures
                # and does its own (rate-limited) logging. Otherwise an unplugged
                # lamp would log an ERROR every retry, indefinitely.
                if quiet:
                    _LOGGER.debug("Failed to connect to %s: %s", self._name, ex)
                else:
                    _LOGGER.error("Failed to connect to %s: %s", self._name, ex)
                self._client = None
                raise

        self._schedule_disconnect()
        return self._client

    @property
    def keep_connected(self) -> bool:
        """Return True if the link should be held open (disconnect_delay of 0)."""
        return self._disconnect_delay == 0

    def set_disconnect_delay(self, delay: int) -> None:
        """Apply a new disconnect delay, starting or stopping the keep-alive."""
        self._disconnect_delay = delay
        if self.keep_connected:
            if self._disconnect_timer:
                self._disconnect_timer.cancel()
                self._disconnect_timer = None
            self.start_keepalive()
        else:
            if self._keepalive_task and not self._keepalive_task.done():
                self._keepalive_task.cancel()
            self._keepalive_task = None
            if self._client and self._client.is_connected:
                self._schedule_disconnect()

    def start_keepalive(self) -> None:
        """Start holding the connection open if configured to."""
        if not self.keep_connected or self._stopping:
            return
        if self._keepalive_task and not self._keepalive_task.done():
            return
        self._keepalive_task = self._hass.async_create_background_task(
            self._keepalive_loop(), f"lednetwf_ble keep-alive {self._address}"
        )

    async def _keepalive_loop(self) -> None:
        """Connect, then reconnect whenever the link drops, backing off on failure.

        Backoff matters on weak links: tight reconnect loops keep the adapter
        busy and starve other BLE devices on it.
        """
        backoff = KEEPALIVE_RETRY_MIN
        warned = False
        while self.keep_connected and not self._stopping:
            self._link_lost.clear()
            if not (self._client and self._client.is_connected):
                try:
                    await self._ensure_connected(quiet=True)
                except Exception as ex:  # noqa: BLE001 - BLE stack raises all sorts
                    # Warn once per outage; later retries stay at debug so a
                    # lamp that is switched off doesn't flood the log.
                    _LOGGER.log(
                        logging.DEBUG if warned else logging.WARNING,
                        "Keep-alive connect to %s failed (%s: %s), retrying in %ss"
                        " (further retries logged at debug)",
                        self._name, type(ex).__name__, ex, backoff,
                    )
                    warned = True
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, KEEPALIVE_RETRY_MAX)
                    continue
                backoff = KEEPALIVE_RETRY_MIN
                warned = False
                # Connected devices stop advertising, so refresh state over the link.
                # Guarded: an unexpected exception here must not end the loop, or
                # the link would never be re-established until a reload.
                try:
                    await self.query_state()
                except Exception as ex:  # noqa: BLE001
                    _LOGGER.debug(
                        "Keep-alive state query for %s failed (%s: %s)",
                        self._name, type(ex).__name__, ex,
                    )
            if self._client and self._client.is_connected:
                await self._link_lost.wait()
            await asyncio.sleep(KEEPALIVE_RECONNECT_DELAY)

    def _schedule_disconnect(self) -> None:
        """Schedule a disconnection after the delay (none when keeping connected)."""
        if self._disconnect_timer:
            self._disconnect_timer.cancel()
            self._disconnect_timer = None
        if self.keep_connected:
            return

        self._disconnect_timer = self._hass.loop.call_later(
            self._disconnect_delay,
            lambda: asyncio.create_task(self._disconnect()),
        )

    async def _disconnect(self) -> None:
        """Disconnect from the device."""
        client = self._client
        if client and client.is_connected:
            _LOGGER.debug("Disconnecting from %s", self._name)
            try:
                await client.stop_notify(NOTIFY_CHARACTERISTIC_UUID)
            except BleakError:
                pass
            try:
                await client.disconnect()
            except BleakError:
                pass
            self._last_disconnect_time = time.monotonic()
            self._schedule_availability_check()
        if self._client is client:
            # A reconnect that finished while this one was awaiting its
            # disconnect has stored a live client, which must not be dropped:
            # the next command would open a second link over the first.
            self._client = None

    @callback
    def _on_disconnected(self, client: BleakClient) -> None:
        """Handle disconnection."""
        if client is not self._client:
            # Only the client this device is holding reports a link worth
            # recording. A client replaced during a reconnect can report its
            # disconnection after the new one is stored, and clearing
            # self._client then would send the next command down a second link
            # while the first is still up. A client disconnected by the failed
            # connect cleanup is not held at all, and counting that as a drop
            # would keep an unreachable light available for the
            # after-disconnect time and ignore its adverts for as long.
            _LOGGER.debug("Ignoring disconnect from a client of %s that is not held", self._name)
            return
        _LOGGER.debug("Disconnected from %s", self._name)
        self._client = None
        self._last_disconnect_time = time.monotonic()
        self._link_lost.set()
        self.update_availability()
        self._schedule_availability_check()

    def _schedule_availability_check(self) -> None:
        """Check availability again once the after-disconnect time is up."""
        if self._availability_timer:
            self._availability_timer.cancel()
        self._availability_timer = self._hass.loop.call_later(
            AVAILABLE_AFTER_DISCONNECT_SECONDS + 1, self._availability_check_due
        )

    def _availability_check_due(self) -> None:
        self._availability_timer = None
        self.update_availability()

    def _on_notification(self, sender: int, data: bytearray) -> None:
        """Handle incoming notifications."""
        # Format as 0xNN for readability
        raw_hex = ' '.join(f'0x{b:02X}' for b in data)
        _LOGGER.debug("Notification from %s (raw %d bytes): %s",
                      self._name, len(data), raw_hex)

        # Unwrap transport layer
        payload = protocol.unwrap_response(bytes(data))
        if not payload:
            _LOGGER.debug("Could not unwrap notification (data too short?)")
            return

        # Check for JSON-wrapped response (starts with '{' = 0x7B)
        # Some devices wrap state responses in JSON: {"code":0,"payload":"hex_string"}
        if payload[0] == 0x7B:  # '{'
            payload = self._unwrap_json_payload(payload)
            if not payload:
                return

        # Format payload as 0xNN
        payload_hex = ' '.join(f'0x{b:02X}' for b in payload)
        _LOGGER.debug("Notification payload (%d bytes): %s", len(payload), payload_hex)

        # Parse based on first byte (or first two bytes for status+type responses)
        if (len(payload) >= 2 and payload[0] == 0xEA and payload[1] == 0x81) or payload[0] == 0x81:
            self._handle_state_frame(bytes(payload))
        elif payload[0] == 0x63:
            self._parse_led_settings_response(payload)
        elif (len(payload) >= 10 and payload[0] in (0x00, 0x01) and payload[1] == 0x63
                and self._product_id in SYMPHONY_A2_A9_PRODUCT_IDS):
            # A2-A9 LED settings reply: [0] 00 (RGB firmware) or 01 (RGBW
            # firmware), [1] 63, [2..3] points BE, [4..5] segments BE, [6] IC,
            # [7] order, [8] music points, [9] music segments. Parsed whole.
            self._parse_led_settings_response(payload)
        elif len(payload) >= 2 and payload[0] == 0x00 and payload[1] == 0x63:
            # LED settings response with leading status byte (0x00 = success)
            # Format: [0x00 status] [0x63 type] [data...]
            # Pass from byte 1 onwards so parser sees 0x63 as first byte
            _LOGGER.debug("LED settings response with status byte prefix")
            self._parse_led_settings_response(payload[1:])
        elif len(payload) >= 3 and payload[0] == 0xF0:
            # Command ACK response format: [0xF0] [command_echo] [status] [checksum]
            # 0xF0 = ACK marker, command_echo = the command that was sent,
            # status = 0x00 for success, checksum validates the response
            cmd_echo = payload[1]
            status = payload[2]
            status_str = "success" if status == 0x00 else f"error 0x{status:02X}"
            _LOGGER.debug(
                "Command ACK: cmd=0x%02X, status=%s",
                cmd_echo, status_str
            )
        else:
            _LOGGER.debug("Unknown notification type: 0x%02X", payload[0])

    def _unwrap_json_payload(self, payload: bytes) -> bytes | None:
        """Extract hex payload from JSON-wrapped notification.

        Some devices (especially older ones or during setup) wrap responses in JSON:
        {"code":0,"payload":"8133242B231DED00ED000A000F36"}

        The payload field contains the actual state response as a hex string.

        Source: Android UpperTransportLayer.java, Result.java
        """
        try:
            # Decode as UTF-8 and parse JSON
            json_str = payload.decode("utf-8", errors="ignore")
            _LOGGER.debug("JSON-wrapped notification: %s", json_str)

            import json
            data = json.loads(json_str)

            # Check for error code
            code = data.get("code", 0)
            if code != 0:
                _LOGGER.warning("JSON notification error code: %d", code)

            # Extract hex payload string
            hex_payload = data.get("payload", "")
            if not hex_payload:
                _LOGGER.debug("JSON notification has no payload")
                return None

            # Convert hex string to bytes
            return bytes.fromhex(hex_payload)

        except (json.JSONDecodeError, ValueError) as ex:
            # Fallback: try old format where payload is just quoted hex
            # e.g., some responses are just "8133242B..."
            _LOGGER.debug("JSON parse failed (%s), trying quoted hex extraction", ex)
            return self._extract_quoted_hex(payload)

    def _extract_quoted_hex(self, payload: bytes) -> bytes | None:
        """Extract hex from quoted string (old format fallback).

        Old devices might send: "8133242B231DED00ED000A000F36"
        This extracts the content between the last pair of quotes.

        Source: model_0x53.py notification_handler()
        """
        try:
            text = payload.decode("utf-8", errors="ignore")
            last_quote = text.rfind('"')
            if last_quote > 0:
                first_quote = text.rfind('"', 0, last_quote)
                if first_quote >= 0:
                    hex_str = text[first_quote + 1:last_quote]
                    # Validate it's all hex characters
                    if all(c in "0123456789abcdefABCDEF" for c in hex_str):
                        _LOGGER.debug("Extracted quoted hex: %s", hex_str)
                        return bytes.fromhex(hex_str)
            _LOGGER.debug("Could not extract quoted hex from: %s", text[:100])
            return None
        except (UnicodeDecodeError, ValueError) as ex:
            _LOGGER.debug("Quoted hex extraction failed: %s", ex)
            return None

    def _adopt_product_id_from_state(self, product_id: int, source: str) -> None:
        """Take the product ID from a state reply when no advert has given one.

        The app reads the product ID from EA 81 bytes 3-4
        (parserWifiBleV2DeviceInfoStateData) and from byte 1 of a real 0x81
        reply (parserWifiBleV1LightStandardState). The IOTBT family tables are
        keyed on the advertised product ID, so without this a device whose
        advert has not been seen yet (connected devices stop advertising)
        stays on the default Telink command set.

        Only fills an unset value. An advert-derived value is never replaced
        here, and a later advert replaces this one.
        """
        if self._advertised_product_id is not None or product_id == 0:
            return
        self._advertised_product_id = product_id
        _LOGGER.info(
            "[%s] Product ID 0x%02X (%d) taken from %s state reply (no advert seen yet)",
            self._name, product_id, product_id, source,
        )
        # Same rule as the advert path: a listed segment product is segment.
        # _is_iotbt_segment also drives effect_type.
        if (
            self.is_iotbt
            and product_id in IOTBT_SEGMENT_PRODUCT_IDS
            and not self._is_iotbt_segment
        ):
            self._is_iotbt_segment = True
            _LOGGER.info("[%s] IOTBT detected as segment from product ID", self._name)

    def _parse_device_state2_response(self, data: bytes, from_advert: bool = False) -> None:
        """Parse DeviceState2 format (0xEA 0x81 magic header).

        from_advert: the frame was built from an advert's V2 state
        (update_from_advertisement). The product ID and version in it came
        from the advert already, so neither is taken again, and the frame is
        not a reply to a state query: _last_state_response and a waiting query
        are left alone.

        Used by IOTBT devices with firmware >= 11. Different byte positions
        than standard 0x81 format.

        Source: protocol_docs/17_device_configuration.md
        Source: com/zengge/wifi/Device/DeviceState2.java
        Source: Dazzle Bright app, parserWifiBleV2DeviceInfoStateData and
            parserWifiBleV2ModeState (blutter asm)

        Format:
        - Bytes 0-1: 0xEA 0x81 (magic header)
        - Byte 2: Not read by the app (00 and 01 seen in captures)
        - Bytes 3-4: Product ID (big-endian). Not a mesh address: the mask in
          DeviceState2.java is 0xFFFF (jadx printed it as a MeshAddress
          constant), and product IDs above 0x7FFF exist.
        - Byte 5: Version (the app's ledVersion, service data byte 11)
        - Byte 6: Power (0x23 = ON, others = OFF)
        - Byte 7: Mode, byte 8: mode value, byte 9: speed (family-specific)
        - Bytes 10+: Colour type, hue/sat, value, CCT, then a per-family tail
        """
        if len(data) < 7:
            _LOGGER.debug("DeviceState2 response too short: %d bytes", len(data))
            return

        # Parse DeviceState2 format
        # Bytes 3-4 are the product ID. Fill it in if no advert has been seen,
        # before the family checks below, so this frame is read with the right
        # layout. No 0x7FFF mask: product IDs above 0x7FFF exist.
        product_id = (data[3] << 8) | data[4]
        if not from_advert:
            self._adopt_product_id_from_state(product_id, "EA 81")

        # Byte 5 is the app's ledVersion, the same value as service data byte 11
        version = data[5] & 0xFF
        if not from_advert:
            self._led_version = version
        is_on = data[6] == 0x23
        mode = data[7] & 0xFF if len(data) > 7 else 0

        _LOGGER.debug(
            "DeviceState2: product_id=0x%04X, version=0x%02X, mode=0x%02X, power=%s",
            product_id, version, mode, "ON" if is_on else "OFF"
        )

        self._is_on = is_on

        # Segment IOTBT devices report their LED configuration in this response.
        # Layout from the app's SymphonyDeviceInfo.formData (Dazzle Bright,
        # magichome2_control_page/src/bean/symphony_device_info.dart:1673-1924),
        # the parser behind the app's "Number of lights setting" page:
        #   payload[16]    = IC chip type id (not the segment count)
        #   payload[17:19] = LEDs per segment (big-endian)
        #   payload[23]    = segment count; the app uses 1 when the frame is
        #                    23 bytes or shorter
        #   payload[26]    = wiring type
        # Byte 16 used to be read as the segment count (issue #83, where the IC
        # id happened to be 1). Product 170 lamps report IC ids 5 and 52 there
        # (issues #114 and #160) while the app shows 1 segment.
        # Only on segment devices: on Telink IOTBT these bytes mean something else.
        if self.is_iotbt_segment and len(data) >= 19:
            self._ic_type_id = data[16] & 0xFF
            self._led_count = (data[17] << 8) | data[18]
            self._segments = (data[23] & 0xFF) if len(data) > 23 else 1
            _LOGGER.debug(
                "DeviceState2 LED config: segments=%d, leds_per_segment=%d, ic_type_id=%d",
                self._segments, self._led_count, self._ic_type_id,
            )

        # Segment IOTBT devices also report their output mode, colour, effect speed
        # and white-mode brightness here (layout in protocol.parse_iotbt_segment_state2).
        # The colour fields (bytes 11-13) lag by one command, so replies to our
        # own commands (within OWN_COMMAND_REPLY_IGNORE_SECONDS) are dropped whole
        # in _handle_state_frame; unsolicited updates and explicit query replies
        # apply static colour after undoing the strip's iotbt_color_order. The
        # scene byte is not mapped to an effect name because several scenes in
        # IOTBT_SEGMENT_EFFECTS share a scene byte.
        seg_state = protocol.parse_iotbt_segment_state2(data) if self.is_iotbt_segment else None
        if seg_state:
            _LOGGER.debug(
                "DeviceState2 segment state: static=%s, white=%s, scene_mode=%s, "
                "paint=%s, scene=0x%02X, speed=%d, hue=%d, sat=%d, val=%d, white_bri=%d",
                seg_state["is_static_colour"], seg_state["is_white_mode"],
                seg_state["is_scene_mode"], seg_state["is_paint_mode"],
                seg_state["scene"], seg_state["speed"],
                seg_state["hue"], seg_state["saturation"], seg_state["value"],
                seg_state["white_brightness"],
            )
            if not seg_state["is_paint_mode"]:
                # Something else (the vendor app, a remote) changed the output.
                self._paint_active = False
            if seg_state["is_white_mode"]:
                white_pct = min(100, seg_state["white_brightness"])
                self._brightness = round(white_pct * 255 / 100)
                if self.has_segment_white:
                    self._white_mode = True
                self._effect = None
            elif seg_state["is_static_colour"]:
                if self.has_segment_white:
                    self._white_mode = False
                self._effect = None
                self._color_temp_kelvin = None
                val = min(100, seg_state["value"])
                if val > 0:
                    wire_rgb = protocol.hsv_to_rgb(
                        seg_state["hue"] % 360,
                        min(100, seg_state["saturation"]),
                        100,
                    )
                    self._rgb = protocol.unorder_rgb_for_strip(
                        *wire_rgb, self.iotbt_color_order
                    )
                    self._brightness = round(val * 255 / 100)
            elif seg_state["is_scene_mode"]:
                if self.has_segment_white:
                    self._white_mode = False
                if 1 <= seg_state["speed"] <= 100:
                    self._effect_speed = seg_state["speed"]

        # Ceiling lamps (product 61) report both halves: byte 16 says which is
        # lit, bytes 11-13 the ring's colour and bytes 14-15 the centre panel's
        # colour temperature and brightness (issue #184). Without this the lamp
        # reported no colour at all, which also stopped a brightness-only
        # turn_on from being sent: there was nothing to apply it to.
        ceiling_state = (
            protocol.parse_ceiling_lamp_state2(data)
            if self.has_ceiling_channels else None
        )
        if ceiling_state:
            self._ceiling_main_on = ceiling_state["main_on"]
            self._ceiling_secondary_on = ceiling_state["secondary_on"]
            # Home Assistant has one colour mode, so pick the half whose
            # colour the lamp is showing. While the lamp is lit the channel
            # bits say which that is, and with both lit the ring wins because
            # it is the half carrying a colour, unless its value is 0 and so
            # it is showing nothing. With the lamp off neither bit is set and
            # byte 10 says which half it would light: the lamp keeps both
            # halves' settings while it is off, which is what gives a
            # brightness-only turn_on something to apply itself to.
            if ceiling_state["main_on"] or ceiling_state["secondary_on"]:
                show_ring = ceiling_state["secondary_on"] and (
                    ceiling_state["value"] > 0 or not ceiling_state["main_on"]
                )
            else:
                show_ring = (
                    ceiling_state["colour_type"] != protocol.CEILING_STATE_COLOUR_MAIN
                )
            # A scene running on the ring puts no brightness of its own in
            # the frame, so the frame's two brightness bytes both describe a
            # half that is not the one the scene is lighting. Leaving
            # _brightness alone keeps the brightness the effect command
            # carried, which is the brightness the lamp is actually running
            # the scene at (issue #184).
            ring_running_scene = (
                ceiling_state["secondary_on"] and ceiling_state["ring_scene"]
            )
            if show_ring:
                self._rgb = protocol.hsv_to_rgb(
                    ceiling_state["hue"], ceiling_state["saturation"], 100
                )
                self._color_temp_kelvin = None
                self._white_mode = False
                if ceiling_state["value"] and not ring_running_scene:
                    self._brightness = round(ceiling_state["value"] * 255 / 100)
            else:
                self._color_temp_kelvin = round(
                    MIN_KELVIN
                    + (MAX_KELVIN - MIN_KELVIN)
                    * min(100, ceiling_state["cct_percent"]) / 100
                )
                self._rgb = None
                if ceiling_state["white_brightness"] and not ring_running_scene:
                    self._brightness = round(
                        min(100, ceiling_state["white_brightness"]) * 255 / 100
                    )
            _LOGGER.debug(
                "[%s] Ceiling lamp read-back: channels=0x%02X (centre panel %s, "
                "ring %s), ring_mode=0x%02X, colour_type=0x%02X, hue=%d, sat=%d, "
                "val=%d, cct=%d%%, white_bri=%d%%",
                self._name, ceiling_state["channels"],
                "on" if ceiling_state["main_on"] else "off",
                "on" if ceiling_state["secondary_on"] else "off",
                ceiling_state["ring_mode"],
                ceiling_state["colour_type"], ceiling_state["hue"],
                ceiling_state["saturation"], ceiling_state["value"],
                ceiling_state["cct_percent"], ceiling_state["white_brightness"],
            )

        # Dual-colour lights (product 73) report mode 0x70 with the running
        # effect, its speed and its brightness (layout in
        # protocol.parse_iotbt_dual_color_state2).
        dual_state = (
            protocol.parse_iotbt_dual_color_state2(data)
            if self.is_iotbt_dual_color else None
        )
        if dual_state:
            name = self._effect_id_to_name(dual_state["effect_id"])
            if name:
                self._effect = name
            if 1 <= dual_state["speed"] <= 100:
                self._effect_speed = dual_state["speed"]
            if 1 <= dual_state["brightness"] <= 100:
                self._brightness = round(dual_state["brightness"] * 255 / 100)
            _LOGGER.debug(
                "DeviceState2 dual-colour state: effect=%d (%s), speed=%d, brightness=%d%%",
                dual_state["effect_id"], name, dual_state["speed"],
                dual_state["brightness"],
            )

        # Curtain-light family (products 172, 194 and the rest of the vendor
        # app's curtain launcher): byte 7 says what the light is showing, byte 8
        # the running E0 02 effect or music mode and byte 9 its speed (issue
        # #181). These lights broadcast all three, and until now only the power
        # byte was read, so an effect started from the vendor app or a remote
        # never reached Home Assistant. The colour and brightness bytes are zero
        # on product 172 whatever colour it shows, so no colour is read here.
        curtain_state = (
            protocol.parse_iotbt_curtain_state2(data)
            if self.is_iotbt_curtain else None
        )
        if curtain_state:
            name = None
            if curtain_state["is_static_colour"]:
                self._effect = None
            else:
                name = self._effect_id_to_name(curtain_state["effect_id"])
                if name:
                    self._effect = name
                if 1 <= curtain_state["speed"] <= 100:
                    self._effect_speed = curtain_state["speed"]
            _LOGGER.debug(
                "[%s] Curtain read-back: mode=0x%02X effect_id=0x%02X (%s) speed=%d, effect now %s",
                self._name, curtain_state["mode"], curtain_state["effect_id"],
                name or "unknown", curtain_state["speed"], self._effect,
            )

        # E0 01 family (products in IOTBT_E0_READBACK_MODES): colour, effect
        # and speed. Replies to our own commands never get here (see
        # _handle_state_frame and OWN_COMMAND_REPLY_IGNORE_SECONDS).
        if self.has_e0_readback:
            self._apply_iotbt_e0_state(data)

        # The same family reports how many LEDs the string has, and the fixture
        # shape the vendor app picks its scene list from (issue #126). Neither
        # is settable from Home Assistant; the count fills in the LED count
        # attribute, which was empty on these lights.
        if self.is_iotbt_e0:
            tail = protocol.parse_iotbt_e0_tail(data)
            if tail and 1 <= tail["point_count"] <= MAX_IOTBT_E0_POINT_COUNT:
                if tail["point_count"] != self._led_count:
                    _LOGGER.debug(
                        "[%s] E0 point count %d, fixture shape mask 0x%08X",
                        self._name, tail["point_count"], tail["shape_mask"],
                    )
                self._led_count = tail["point_count"]

        # NOTE (apart from the E0 01 read-back above, which decodes H/S/V):
        # DeviceState2 format (IOTBT devices) does NOT use standard RGB encoding
        # in bytes 7-9. IOTBT devices use hue-based color commands (0xE2) not RGB.
        # The values in bytes 7-9 are unreliable for color display.
        # DO NOT parse RGB from DeviceState2 - it would overwrite user's color selection
        # with incorrect values and cause the UI color picker to jump around.
        #
        # For proper IOTBT color support, we would need to:
        # 1. Send 0xE2 commands with hue-based colors instead of RGB
        # 2. Parse the hue response format from DeviceState2
        # Source: protocol_docs/17_device_configuration.md - IOTBT Command Reference
        if len(data) >= 10:
            # Just log the raw bytes for debugging, don't update state
            _LOGGER.debug(
                "DeviceState2 raw bytes 7-9: (0x%02X, 0x%02X, 0x%02X) - not parsed as RGB",
                data[7], data[8], data[9]
            )

        if from_advert:
            self._notify_callbacks()
            return

        # Store result for probing - DeviceState2 format provides limited info
        # but we need to populate _last_state_response for probe_capabilities() to work
        # Nothing reads the mode fields of this dict for EA 81 frames
        # (probe_capabilities only uses r/g/b/ww/cw); they are kept for
        # compatibility with the 0x81 result shape.
        self._last_state_response = {
            "is_on": is_on,
            "product_id": product_id,
            "version": version,
            "mode": mode,
            # Old name for bytes 3-4, kept in case anything still reads it
            "mesh_address": product_id,
            # IOTBT doesn't provide RGB values in a usable format
            # Set to 0 so probing doesn't think colors changed
            "r": 0,
            "g": 0,
            "b": 0,
            "ww": 0,
            "cw": 0,
            # Mode flags for compatibility with standard state response parsing
            "is_rgb_mode": False,
            "is_white_mode": False,
            # Byte 7 means different things per family (0x24 / 0x25 on segment
            # and E0 01, 0xA3 / 0x71 on product 100), so no effect flag is
            # derived here. This used to be computed from byte 5, the version.
            "is_effect_mode": False,
            "mode_type": mode,
            "sub_mode": 0,
        }

        # Signal waiting coroutine if any
        if self._pending_state_response:
            self._pending_state_response.set()

        self._notify_callbacks()

    def _apply_iotbt_e0_state(self, data: bytes) -> None:
        """Apply the mode, colour and speed of an E0 01 family EA 81 reply.

        Only frames with no recent command of ours (IR remote, vendor app)
        and replies to an explicit state query get here: _handle_state_frame
        drops the reply to our own command (OWN_COMMAND_REPLY_IGNORE_SECONDS).
        """
        state = protocol.parse_iotbt_e0_state2(data)
        if state is None:
            return
        static_mode, scene_mode = IOTBT_E0_READBACK_MODES[self._advertised_product_id]

        mode, fx = state["mode"], state["fx"]
        if self._iotbt_e0_music_running():
            # A music mode (EC 03 / E1 24) is running. What those report in bytes 7-8 has not been captured,
            # so the effect and colour are left as HA set them; otherwise a
            # state frame would clear a running music effect after it
            # started.
            _LOGGER.debug(
                "[%s] E0 read-back: mode=0x%02X fx=0x%02X not applied while %s runs",
                self._name, mode, fx, self._effect,
            )
            return
        if mode == static_mode and fx == IOTBT_E0_READBACK_FX_SOLID:
            if state["value"] == 0:
                _LOGGER.debug("[%s] E0 read-back: static colour with V 0, not applied", self._name)
                return
            self._rgb = protocol.hsv_to_rgb(state["hue"], state["saturation"], 100)
            self._brightness = round(state["value"] * 255 / 100)
            self._color_temp_kelvin = None
            self._effect = None
            _LOGGER.debug(
                "[%s] E0 read-back: static colour h=%d s=%d v=%d applied (rgb=%s)",
                self._name, state["hue"], state["saturation"], state["value"], self._rgb,
            )
        elif mode == static_mode and fx == IOTBT_E0_READBACK_FX_MULTICOLOUR:
            # Bytes 11-13 hold only the last palette colour, so no colour applies.
            if self._effect not in IOTBT_E0_MULTICOLOUR_EFFECTS.values():
                self._effect = None
            _LOGGER.debug(
                "[%s] E0 read-back: multi-colour static, effect now %s",
                self._name, self._effect,
            )
        elif mode == scene_mode:
            # The speed byte can exceed 100; the app's range is 1-100.
            self._effect_speed = max(1, min(100, state["speed"]))
            # Several scenes share an fx byte, so the name is never guessed:
            # the current effect stays if its template has this fx byte.
            if self._iotbt_e0_scene_fx(self._effect) != fx:
                self._effect = None
            _LOGGER.debug(
                "[%s] E0 read-back: scene fx=0x%02X speed=%d, effect now %s",
                self._name, fx, self._effect_speed, self._effect,
            )
        else:
            _LOGGER.debug(
                "[%s] E0 read-back: mode=0x%02X fx=0x%02X not read, state left alone",
                self._name, mode, fx,
            )

    def _iotbt_e0_music_running(self) -> bool:
        """Return True if the current effect is an E0 01 music mode (ID >= 0x100)."""
        if not self._effect or self._effect in IOTBT_E0_MULTICOLOUR_EFFECTS.values():
            return False
        effect_id = get_effect_id(
            self._effect, EffectType.IOTBT_E0,
            iotbt_e0_hidden_scenes=self.iotbt_e0_hidden_scenes,
        )
        return effect_id is not None and effect_id >= 0x100

    def _iotbt_e0_scene_fx(self, effect_name: str | None) -> int | None:
        """Return the fx byte (byte 4) of an E1 21 scene's template, or None."""
        if not effect_name:
            return None
        effect_id = get_effect_id(
            effect_name, EffectType.IOTBT_E0,
            iotbt_e0_hidden_scenes=self.iotbt_e0_hidden_scenes,
        )
        if effect_id is None:
            return None
        template = protocol.iotbt_e0_scene_table(self._advertised_product_id).get(effect_id)
        if template is None:
            return None
        return int(template[8:10], 16)

    def _handle_state_frame(self, payload: bytes) -> None:
        """Apply a state frame now, or hold it while commands are still going out.

        A reply to an explicit state query is always applied at once, because a
        caller is waiting on it.

        On the E0 01 read-back products and segment-family lights, a frame within
        OWN_COMMAND_REPLY_IGNORE_SECONDS of our last command is the light's
        reply to that command, which carries the state from before it (issue
        #114). HA keeps what it sent, so the frame is dropped whole. The
        curtain-light family is treated the same way now that its effect and
        speed are read (issue #181): whether its reply is stale has not been
        captured, and such a frame can only repeat what HA has just sent.
        """
        since = time.monotonic() - self._last_command_time
        if (
            (self.has_e0_readback or self.is_iotbt_curtain or self.is_iotbt_segment)
            and self._pending_state_response is None
            and since < OWN_COMMAND_REPLY_IGNORE_SECONDS
        ):
            _LOGGER.debug(
                "Dropping state frame from %s: %.0f ms after our last command "
                "(reply to our own command)",
                self._name, since * 1000,
            )
            return
        if (
            self._pending_state_response is None
            and since < STATE_SETTLE_SECONDS
        ):
            _LOGGER.debug(
                "Holding state frame from %s (%.0f ms after last command)",
                self._name, since * 1000,
            )
            self._held_state_frame = payload
            if self._held_state_timer is None:
                self._held_state_timer = self._hass.loop.call_later(
                    STATE_SETTLE_SECONDS - since, self._apply_held_state
                )
            return
        self._held_state_frame = None
        self._apply_state_frame(payload)

    def _apply_held_state(self) -> None:
        """Apply the newest held state frame once commands have stopped."""
        self._held_state_timer = None
        since = time.monotonic() - self._last_command_time
        if since < STATE_SETTLE_SECONDS:
            # Another command went out meanwhile; wait for it to settle too.
            self._held_state_timer = self._hass.loop.call_later(
                STATE_SETTLE_SECONDS - since, self._apply_held_state
            )
            return
        payload, self._held_state_frame = self._held_state_frame, None
        if payload is not None:
            _LOGGER.debug("Applying held state frame from %s", self._name)
            self._apply_state_frame(payload)

    def _apply_state_frame(self, payload: bytes) -> None:
        """Parse a 0x81 or 0xEA 0x81 state frame into device state."""
        if len(payload) >= 2 and payload[0] == 0xEA and payload[1] == 0x81:
            # DeviceState2 format (IOTBT devices with firmware >= 11)
            # Magic header 0xEA 0x81, different byte positions than standard 0x81
            self._parse_device_state2_response(payload)
        else:
            self._parse_state_response(payload)

    def _parse_state_response(self, data: bytes) -> None:
        """Parse 0x81 state response.

        Brightness handling per mode (from model_0x53.py):
        - RGB mode: derive from RGB via HSV conversion (V component)
        - White mode: from value1 (byte 5), scaled 0-100 → 0-255
        - Effect mode: from byte 6 (R position), scaled 0-100 → 0-255
        """
        if len(data) >= 14 and data[0] == 0x81:
            # Byte 1 of a real 0x81 reply is the product ID, 8 bits only. An
            # IOTBT device can have a 16-bit ID (the app's launchers list 257
            # to 641), and then this byte is its low byte: 595 (0x0253) reads
            # as 83, a segment product. Where the low byte of a known 16-bit
            # ID lands in a family table, wait for the advert or an EA 81
            # reply, which carry all 16 bits.
            if not (self.is_iotbt and data[1] in IOTBT_PRODUCT_IDS_AMBIGUOUS_IN_0x81):
                self._adopt_product_id_from_state(data[1], "0x81")
            # Byte 10 is the LED version (the app takes it from a real reply)
            self._led_version = data[10]

        result = protocol.parse_state_response(
            data,
            simple_effects=self.effect_type == EffectType.SIMPLE,
            unified_color=self.uses_color_v2,
        )
        if not result:
            return

        # Store for probing
        self._last_state_response = result

        # Signal waiting coroutine if any
        if self._pending_state_response:
            self._pending_state_response.set()

        self._is_on = result["is_on"]

        # Fixed-white devices: white mode follows the state frame
        if self.has_fixed_white:
            self._white_mode = bool(result.get("is_white_mode"))

        # Debug: trace which condition will match
        _LOGGER.debug(
            "State parse conditions: is_effect=%s, is_white=%s, is_rgb=%s, "
            "has_ic_config=%s, effect_type=%s (SIMPLE=%s), mode_type=0x%02X",
            result.get("is_effect_mode"), result.get("is_white_mode"), result.get("is_rgb_mode"),
            self.has_ic_config, self.effect_type, self.effect_type == EffectType.SIMPLE,
            result["mode_type"]
        )
        if self._product_id == 0xA1 and len(data) >= 5:
            # ZENGGE RGBSymphonyDeviceInfo i0() reads 0xA1's mode as 16 bits,
            # (byte 3 << 8) | byte 4, with 0x0061 for static colour. What a
            # running effect shows there is uncaptured, so parsing is left as
            # it is and this line records what a real device sends.
            _LOGGER.debug(
                "0xA1 state mode bytes: byte3=0x%02X byte4=0x%02X (u16=0x%04X); "
                "derived mode_type=0x%02X sub_mode=0x%02X effect_mode=%s "
                "rgb_mode=%s white_mode=%s; raw=%s",
                data[3], data[4], (data[3] << 8) | data[4],
                result["mode_type"], result["sub_mode"],
                result.get("is_effect_mode"), result.get("is_rgb_mode"),
                result.get("is_white_mode"), bytes(data).hex(" "),
            )

        # Handle different modes
        if result.get("is_effect_mode"):
            # Effect mode (mode_type=0x25) - this is Function Mode for Symphony devices
            # For has_ic_config devices, effect_id 1-100 are Function Mode effects
            # NOT Settled Mode effects (which report mode_type=0x61)
            if self.uses_symp_scene:
                # Product 0xA1 runs effects by 16-bit model number (100-399,
                # `61 <hi> <lo> <speed> 0F`). The one state byte here cannot
                # name one of 300 effects, and the 1-100 table of the 0x42
                # products does not apply. Keep the effect that was set.
                pass
            elif self.has_ic_config:
                # Function Mode effects: use SYMPHONY_EFFECTS directly (bypass _effect_id_to_name)
                from .const import SYMPHONY_EFFECTS
                self._effect = SYMPHONY_EFFECTS.get(result["effect_id"])
            else:
                self._effect = self._effect_id_to_name(result["effect_id"])
            self._color_temp_kelvin = None

            if result.get("is_simple_effect_mode"):
                # SIMPLE devices report the effect ID in mode_type, and the
                # rest of the response means something different to the
                # Symphony layout. Confirmed against a device capture (#99):
                #   value1 (byte 5) = effect speed, inverted 1-31
                #   r/g/b (bytes 6-8) = the colour the effect is showing right
                #       now, which changes constantly. NOT brightness or speed.
                # Brightness is not reported while an effect is running, so it
                # is deliberately left at whatever we last set.
                # Decode with the scale the effect command uses for this
                # product and firmware, so a read-back never moves the speed.
                if self.simple_effect_speed_inverted:
                    self._effect_speed = convert_speed_from_inverted_31(
                        result["value1"]
                    )
                else:
                    self._effect_speed = convert_speed_from_adv(
                        result["value1"], self._product_id
                    )
                _LOGGER.debug(
                    "SIMPLE effect mode: effect_id=%d (0x%02X) -> %s, "
                    "sub_mode=0x%02X, raw_speed=%d -> %d%%, live_rgb=(%d,%d,%d) "
                    "(brightness left unchanged at %d)",
                    result["effect_id"], result["mode_type"], self._effect,
                    result["sub_mode"], result["value1"], self._effect_speed,
                    result["r"], result["g"], result["b"], self._brightness
                )
            elif self.effect_type == EffectType.SYMPHONY and self.has_ic_config:
                # True Symphony devices (0xA1-0xAD) effect mode:
                # - Brightness in byte 6 (R position), 1-100 scale
                # - Speed in byte 5 (value1), stored as speed_byte × 3
                # - speed_byte is 1-31 (1=slow, 31=fast)
                brightness_pct = result["r"] if result["r"] > 0 else 100
                self._brightness = int(brightness_pct * 255 / 100)
                raw_value1 = result["value1"]
                if raw_value1 > 0 and not self.uses_symp_scene:
                    # The 0x42 products echo the speed they were sent: byte 5 is
                    # the same 1-100 percent as the 42 <id> <speed> <bright>
                    # command. Seen on 0xA3, 2 Dec 2026: sent 0x32, 0x5A, 0x0A
                    # and the replies carried 0x32, 0x5A, 0x0A. The old
                    # "speed_byte x 3" decode turned 90 into 96 and 10 into 6.
                    self._effect_speed = max(1, min(100, raw_value1))
                elif raw_value1 > 0:
                    # 0xA1 (61 effects): scale unconfirmed, keep the old decode.
                    # value1 = speed_byte x 3, speed_byte is 1-31 (1=slow, 31=fast)
                    speed_byte = raw_value1 // 3
                    # Clamp to valid range 1-31
                    speed_byte = max(1, min(31, speed_byte))
                    self._effect_speed = int((speed_byte - 1) * 100 / 30)
                else:
                    self._effect_speed = 50
            else:
                # ADDRESSABLE_0x53 and others:
                # - Brightness from byte 6 (R position), 0-100 scale
                # - Speed from byte 7 (G position), 0-100 scale
                self._brightness = int(result["r"] * 255 / 100) if result["r"] <= 100 else result["r"]
                self._effect_speed = result["g"] if result["g"] <= 100 else int(result["g"] * 100 / 255)

            _LOGGER.debug("Effect mode: effect_id=%s, brightness=%d, speed=%d (value1=%d, r=%d, g=%d)",
                          result["effect_id"], self._brightness, self._effect_speed,
                          result["value1"], result["r"], result["g"])

        elif self._product_id in (0x09, 0x1C) and result["mode_type"] == 0x61:
            # CCT lamps 9 (Ctrl_Ceiling_CCT) and 28 (TableLamp_CCT), state
            # protocol wifibleLightStandardV1_1. Byte 11 is brightness 0-100%
            # and byte 9 the cool share 0-100% (0 = warm), whatever byte 4
            # holds. ZENGGE StandardCCTDeviceInfo reads them with no mode test
            # (fields filled in COMM/Protocol/b.java c()); Dazzle Bright
            # DeviceLampsV2 brightness/cct read them when byte 3 is 0x61.
            self._effect = None
            self._rgb = None
            bright_pct = min(100, result["cw"])
            cool_pct = min(100, result["ww"])
            self._brightness = round(bright_pct * 255 / 100)
            self._color_temp_kelvin = int(
                MIN_KELVIN + cool_pct * (MAX_KELVIN - MIN_KELVIN) / 100
            )
            _LOGGER.debug(
                "CCT lamp 0x%02X: brightness=%d (byte 11=%d%%), color_temp=%dK "
                "(byte 9=%d%%)",
                self._product_id, self._brightness, bright_pct,
                self._color_temp_kelvin, cool_pct,
            )

        elif (
            rgbcw_white := protocol.decode_rgbcw_bulb_white(
                self._product_id, result["mode_type"], result["ww"], result["cw"]
            )
        ) is not None:
            # RGBCW bulbs (0x35, 0x0E, 0x1E, 0x29, 0x3B), issue #106: white
            # when the mode byte is 0x61/0x62/0x63/0xA1/0xA2 and WW (byte 9)
            # or CW (byte 11) is above zero, whatever byte 4 holds. ZENGGE
            # RGBCWBulbDeviceInfo; frames with WW = CW = 0 fall through to RGB.
            self._effect = None
            self._rgb = None
            self._brightness, self._color_temp_kelvin = rgbcw_white
            _LOGGER.debug(
                "RGBCW bulb white (0x%02X/0x%02X): WW=%d CW=%d -> brightness=%d, %dK",
                result["mode_type"], result["sub_mode"], result["ww"], result["cw"],
                self._brightness, self._color_temp_kelvin,
            )

        elif result.get("is_white_mode"):
            # White/CCT mode - brightness from value1 (byte 5), scaled 0-100 → 0-255
            self._effect = None
            self._rgb = None
            self._brightness = int(result["value1"] * 255 / 100)
            # Color temp from byte 9 (ww position), 0-100%
            # Per protocol: 0% = 2700K (warm), 100% = 6500K (cool)
            temp_pct = result["ww"]
            if self.has_fixed_white:
                # One white channel: the temperature byte carries no information
                self._color_temp_kelvin = None
            else:
                self._color_temp_kelvin = int(MIN_KELVIN + temp_pct * (MAX_KELVIN - MIN_KELVIN) / 100)
            _LOGGER.debug("White mode: brightness=%d (value1=%d), color_temp=%dK (pct=%d)",
                          self._brightness, result["value1"], self._color_temp_kelvin, temp_pct)

        elif (self._capabilities.get("has_dim") and
              result["mode_type"] == 0x61):
            # Dimmer-only device (Ctrl_Dim, Bulb_Dim, Magnetic_Dim): the
            # brightness is the R slot, the {brightness} field of the
            # products' responseHexDescribes form in ble_devices.json.
            #
            # Below LED version 4 these products declare the
            # wifibleBrightness state protocol, and the field is then 0-127,
            # which is the percentage the device was sent times 1.27:
            # 30% reads back as 38 and 40% as 51 (issue #214, product 0x41
            # at LED version 3). From version 4 they declare
            # wifibleLightStandardV2 and echo the percentage unchanged, but
            # a device on that protocol answers with an EA 81 reply parsed
            # elsewhere, so the scale of a 14-byte reply from one has never
            # been seen; such a reply keeps the old 0-255 reading.
            #
            # The vendor app reads this byte as 0-255 whatever the product
            # and version (parserWifiBleLightDIMState, Dazzle Bright
            # default_state_prootocol_parser.dart:7548), which matches
            # neither capture. See ai_instructions/DISCOVERIES.md.
            r = result["r"]
            scale = self._dimmer_state_scale()
            if scale != 255 and r > 0:
                self._brightness = min(255, max(1, round(r * 255 / scale)))
            else:
                self._brightness = max(r, 1) if r > 0 else 0
            self._rgb = None
            self._color_temp_kelvin = None
            self._effect = None
            _LOGGER.debug("Dimmer mode (0x61): R=%d (0-%d) -> brightness=%d",
                          r, scale, self._brightness)

        elif (self.effect_type == EffectType.SIMPLE and
              result["mode_type"] == 0x61):
            # SIMPLE devices: mode_type=0x61 is RGB mode regardless of sub_mode
            # sub_mode often echoes power state (0x23=ON, 0x24=OFF) rather than mode info
            # Must check BEFORE is_rgb_mode since SIMPLE sub_modes don't match standard RGB sub_modes
            self._color_temp_kelvin = None
            # Don't clear effect for SIMPLE devices - they report 0x61 even when running effects

            # Extract color order from upper nibble if device supports it
            if self.has_color_order and "color_order_nibble" in result:
                color_order = result["color_order_nibble"]
                if 1 <= color_order <= 3:  # Valid range: 1=RGB, 2=GRB, 3=BRG
                    self._color_order = color_order

            r, g, b = result["r"], result["g"], result["b"]
            h, s, v = protocol.rgb_to_hsv(r, g, b)
            brightness_raw = round(v * 255 / 100)
            if brightness_raw == 0 and (r > 0 or g > 0 or b > 0):
                brightness_raw = 1
            # The device stores the brightness-scaled RGB (a 1% green reports
            # back as (0,3,0)), so deriving brightness from it via HSV is
            # correct even when brightness was set with the 0x3B command.
            self._brightness = brightness_raw

            if v > 0 or (r > 0 or g > 0 or b > 0):
                max_rgb = max(r, g, b)
                if max_rgb > 0:
                    scale = 255 / max_rgb
                    pure_r = min(255, int(round(r * scale)))
                    pure_g = min(255, int(round(g * scale)))
                    pure_b = min(255, int(round(b * scale)))
                    self._rgb = (pure_r, pure_g, pure_b)
                else:
                    self._rgb = (r, g, b)
            else:
                self._rgb = (r, g, b)

            _LOGGER.debug("SIMPLE RGB mode (0x61/0x%02X): device_rgb=(%d,%d,%d), pure_rgb=%s, brightness=%d (derived=%d), color_order=%s",
                          result["sub_mode"], r, g, b, self._rgb, self._brightness, brightness_raw, self._color_order)

        elif (self.effect_type == EffectType.SIMPLE and
              result["mode_type"] == 0x03):
            # SIMPLE devices: mode_type=0x03 is initialization/standby state
            # Device reports this on power-on before any color has been set
            # Treat as RGB mode with current RGB values (usually black)
            self._color_temp_kelvin = None
            r, g, b = result["r"], result["g"], result["b"]
            h, s, v = protocol.rgb_to_hsv(r, g, b)
            brightness_raw = round(v * 255 / 100)
            if brightness_raw == 0 and (r > 0 or g > 0 or b > 0):
                brightness_raw = 1
            # Keep existing brightness if RGB is black (device just powered on)
            if r == 0 and g == 0 and b == 0:
                if self._brightness is None or self._brightness == 0:
                    self._brightness = 255  # Default to full brightness
            else:
                self._brightness = brightness_raw

            if v > 0 or (r > 0 or g > 0 or b > 0):
                max_rgb = max(r, g, b)
                if max_rgb > 0:
                    scale = 255 / max_rgb
                    pure_r = min(255, int(round(r * scale)))
                    pure_g = min(255, int(round(g * scale)))
                    pure_b = min(255, int(round(b * scale)))
                    self._rgb = (pure_r, pure_g, pure_b)
                else:
                    self._rgb = (r, g, b)
            else:
                # Keep existing color if device reports black (just powered on)
                if self._rgb is None:
                    self._rgb = (r, g, b)

            _LOGGER.debug("SIMPLE init mode (0x03/0x%02X): device_rgb=(%d,%d,%d), pure_rgb=%s, brightness=%d",
                          result["sub_mode"], r, g, b, self._rgb, self._brightness)

        elif result.get("is_rgb_mode"):
            # RGB mode - brightness derived from RGB via HSV conversion
            self._effect = None
            self._color_temp_kelvin = None
            r, g, b = result["r"], result["g"], result["b"]
            # Device returns RGB pre-scaled by brightness. Extract H, S, V
            # then reconstruct "pure" color at full brightness for the color picker.
            h, s, v = protocol.rgb_to_hsv(r, g, b)
            # v is 0-100, convert to 0-255 for brightness
            # Use round() and ensure non-zero RGB gives at least brightness 1
            # to prevent 0% brightness issues when device is at very low brightness
            brightness_raw = round(v * 255 / 100)
            if brightness_raw == 0 and (r > 0 or g > 0 or b > 0):
                brightness_raw = 1  # Ensure non-zero RGB has at least brightness 1
            self._brightness = brightness_raw
            # Reconstruct pure RGB at V=100 (full brightness) for color picker
            if v > 0 or (r > 0 or g > 0 or b > 0):
                # Even if v rounds to 0, we can compute pure color from raw RGB
                max_rgb = max(r, g, b)
                if max_rgb > 0:
                    scale = 255 / max_rgb
                    pure_r = min(255, int(round(r * scale)))
                    pure_g = min(255, int(round(g * scale)))
                    pure_b = min(255, int(round(b * scale)))
                    self._rgb = (pure_r, pure_g, pure_b)
                else:
                    self._rgb = (r, g, b)
            else:
                # If all RGB are 0, keep as-is
                self._rgb = (r, g, b)
            _LOGGER.debug("RGB mode: device_rgb=(%d,%d,%d), pure_rgb=%s, brightness=%d (from HSV h=%d, s=%d, v=%d)",
                          r, g, b, self._rgb, self._brightness, h, s, v)

        elif (self.has_ic_config and
              result["mode_type"] == 0x61 and
              1 <= result["sub_mode"] <= 10):
            # Settled Mode effect for Symphony devices (has_ic_config)
            # mode_type=0x61 with sub_mode=1-10 indicates Settled effect
            # RGB contains the foreground color
            from .const import SYMPHONY_SETTLED_EFFECTS
            effect_id = result["sub_mode"]
            self._effect = SYMPHONY_SETTLED_EFFECTS.get(effect_id)
            self._color_temp_kelvin = None

            r, g, b = result["r"], result["g"], result["b"]
            # Derive brightness from RGB via HSV
            h, s, v = protocol.rgb_to_hsv(r, g, b)
            brightness_raw = round(v * 255 / 100)
            if brightness_raw == 0 and (r > 0 or g > 0 or b > 0):
                brightness_raw = 1
            self._brightness = brightness_raw

            # Reconstruct pure RGB for color picker
            if v > 0 or (r > 0 or g > 0 or b > 0):
                max_rgb = max(r, g, b)
                if max_rgb > 0:
                    scale = 255 / max_rgb
                    pure_r = min(255, int(round(r * scale)))
                    pure_g = min(255, int(round(g * scale)))
                    pure_b = min(255, int(round(b * scale)))
                    self._rgb = (pure_r, pure_g, pure_b)
                else:
                    self._rgb = (r, g, b)
            else:
                self._rgb = (r, g, b)

            # Speed from value1 (if available)
            if result["value1"] > 0:
                self._effect_speed = min(100, result["value1"])

            _LOGGER.debug("Settled effect mode: effect=%s (id=%d), fg_rgb=%s, pure_rgb=%s, brightness=%d, speed=%d",
                          self._effect, effect_id, (r, g, b), self._rgb, self._brightness, self._effect_speed)

        elif result["mode_type"] in (0x5D, 0x62) and self.has_builtin_mic:
            # Sound reactive mode (built-in microphone)
            # Device is listening to ambient audio and controlling LEDs autonomously
            # Mode 0x5D (93) is used by SIMPLE devices (e.g., product 0x08 Ctrl_Mini_RGB_Mic)
            # Mode 0x62 (98) is used by Symphony devices with built-in mic
            self._effect = "Sound Reactive"
            self._color_temp_kelvin = None
            _LOGGER.debug("Sound reactive mode detected (mode_type=0x%02X)", result["mode_type"])

        elif 37 <= result["mode_type"] <= 56 and self.effect_type == EffectType.SIMPLE:
            # SIMPLE effect mode - mode_type IS the effect ID (37-56)
            # State response for SIMPLE devices running effects like "White strobe flash" (55)
            # will have mode_type = 0x37 (55 decimal)
            effect_id = result["mode_type"]
            self._effect = self._effect_id_to_name(effect_id)
            self._color_temp_kelvin = None

            # For SIMPLE effects, speed is in value1 (byte 5), NOT sub_mode (byte 4)
            # sub_mode echoes power state (0x23) and is unreliable for speed
            # value1 contains speed in protocol format (1-31, where 1=fastest, 31=slowest)
            raw_speed = result["value1"]
            if 1 <= raw_speed <= 31:
                # Convert 1-31 to 0-100 (1=fastest=100%, 31=slowest=0%)
                self._effect_speed = int((31 - raw_speed) * 100 / 30)
            elif raw_speed <= 100:
                self._effect_speed = raw_speed

            # SIMPLE effects (0x61 command) don't report brightness in state response
            # Keep the commanded brightness value (don't overwrite from response)

            _LOGGER.debug("SIMPLE effect mode: effect=%s (id=%d), speed=%d, brightness=%d",
                          self._effect, effect_id, self._effect_speed, self._brightness)

        else:
            # Unknown mode - use raw values with same HSV reconstruction
            # For SIMPLE devices, DON'T clear effect state from unknown mode responses.
            # SIMPLE devices report mode_type=0x61 even when running effects, so we
            # can't reliably detect effect mode from state response. Keep the commanded
            # effect state instead of clearing it.
            if self.effect_type != EffectType.SIMPLE:
                self._effect = None

            r, g, b = result["r"], result["g"], result["b"]
            # Device returns RGB pre-scaled by brightness. Extract H, S, V
            h, s, v = protocol.rgb_to_hsv(r, g, b)

            # For SIMPLE devices, DON'T update brightness from state response.
            # SIMPLE devices report scaled RGB values (RGB * brightness), so deriving
            # brightness from HSV creates a feedback loop where brightness gradually
            # decreases due to small variations in device-reported values.
            # Keep the user's commanded brightness instead.
            if self.effect_type != EffectType.SIMPLE:
                self._brightness = int(v * 255 / 100) if v > 0 else 255

            # Reconstruct pure RGB at V=100 for color picker
            if v > 0:
                pure_r, pure_g, pure_b = protocol.hsv_to_rgb(h, s, 100)
                self._rgb = (pure_r, pure_g, pure_b)
            else:
                self._rgb = (r, g, b)
            _LOGGER.debug("Unknown mode (0x%02X/0x%02X): device_rgb=(%d,%d,%d), pure_rgb=%s, brightness=%d (SIMPLE=%s, effect=%s)",
                          result["mode_type"], result["sub_mode"], r, g, b, self._rgb, self._brightness,
                          self.effect_type == EffectType.SIMPLE, self._effect)

        _LOGGER.debug("Parsed state: on=%s, rgb=%s, cct=%s, effect=%s, brightness=%s",
                      self._is_on, self._rgb, self._color_temp_kelvin, self._effect, self._brightness)

        self._notify_callbacks()

    def _parse_led_settings_response(self, data: bytes) -> None:
        """Parse an LED settings reply (0x63, or 00/01 63 on A2-A9)."""
        # Ring / FillLight (ADDRESSABLE_0x53) devices use a different 0x63 layout.
        if self.effect_type == EffectType.ADDRESSABLE_0x53:
            result = protocol.parse_ring_led_settings_response(data)
            # The ring write (62 00 cnt) and the options form carry one byte,
            # so cap a 16-bit count here; otherwise the stored value would sit
            # above the form maximum and block every options save.
            if result and result.get("led_count", 0) > 255:
                _LOGGER.debug("Ring LED count %d above 255, capped", result["led_count"])
                result["led_count"] = 255
        elif data[0] != 0x63:
            # 00/01 63 reply, only routed here for A2-A9
            result = protocol.parse_led_settings_response_a3(data)
            if result:
                self._music_led_count = result["music_led_count"]
                self._music_segments = result["music_segments"]
                _LOGGER.debug(
                    "A2-A9 LED settings reply %s: rgbw_firmware=%s, music=%d/%d",
                    data.hex(), result["has_rgbw"],
                    result["music_led_count"], result["music_segments"],
                )
        elif self._product_id == SYMPHONY_A1_PRODUCT_ID:
            result = protocol.parse_led_settings_response_a1(data)
        else:
            result = protocol.parse_led_settings_response(data)
        if not result:
            return

        self._led_count = result["led_count"]
        self._led_type = result["ic_type"]
        self._color_order = result["color_order"]
        self._segments = result.get("segments")
        self._direction = result.get("direction")

        _LOGGER.debug(
            "Parsed LED settings: count=%s, segments=%s, type=%s, order=%s, direction=%s",
            self._led_count, self._segments, self._led_type, self._color_order, self._direction
        )

        # Signal waiting coroutine if any
        if self._pending_led_settings_response:
            self._pending_led_settings_response.set()

    def _effect_id_to_name(self, effect_id: int) -> str | None:
        """Convert effect ID to name.

        Must be consistent with get_effect_list() and get_effect_id() in const.py.
        """
        eff_type = self.effect_type

        if eff_type == EffectType.SIMPLE:
            from .const import SIMPLE_EFFECTS
            return SIMPLE_EFFECTS.get(effect_id)
        elif eff_type == EffectType.SYMPHONY:
            if self.has_ic_config:
                # True Symphony devices (0xA1-0xAD):
                # - Settled Mode effects (1-10) via 0x41 command
                # - Function Mode effects (1-100) via 0x42 command
                # For IDs 1-10, check Settled effects first, then Function Mode
                from .const import SYMPHONY_SETTLED_EFFECTS, SYMPHONY_EFFECTS
                if effect_id <= 10:
                    name = SYMPHONY_SETTLED_EFFECTS.get(effect_id)
                    if name:
                        return name
                # Fall through to Function Mode for IDs 1-100
                return SYMPHONY_EFFECTS.get(effect_id)
            elif self.has_bg_color:
                # 0x56/0x80 devices: Static effects or strip effects
                from .const import STATIC_EFFECTS_WITH_BG, STRIP_EFFECTS
                if effect_id <= 10:
                    return STATIC_EFFECTS_WITH_BG.get(effect_id)
                elif effect_id <= 99:
                    return STRIP_EFFECTS.get(effect_id)
                elif effect_id == 255:
                    return "Cycle Modes"
                # Sound reactive would be decoded differently, but we store raw ID
                return f"Effect {effect_id}"
            else:
                # Fallback: use Scene Effects (named effects 1-44)
                from .const import SYMPHONY_SCENE_EFFECTS
                if effect_id <= 44:
                    return SYMPHONY_SCENE_EFFECTS.get(effect_id)
                elif effect_id >= 100:
                    return f"Build Effect {effect_id - 99}"
        elif eff_type == EffectType.ADDRESSABLE_0x53:
            from .const import ADDRESSABLE_0x53_EFFECTS
            return ADDRESSABLE_0x53_EFFECTS.get(effect_id)
        elif eff_type == EffectType.IOTBT:
            # IOTBT devices: regular effects (1-12, more on some products)
            # and music effects (0x100+)
            from .const import get_iotbt_music_effects
            iotbt_effects = get_iotbt_effects(
                self.iotbt_effect_count, self._advertised_product_id
            )
            if effect_id in iotbt_effects:
                return iotbt_effects[effect_id]
            return get_iotbt_music_effects(self._advertised_product_id).get(effect_id)
        elif eff_type == EffectType.IOTBT_E0:
            from .const import (
                IOTBT_E0_EFFECTS, IOTBT_E0_MUSIC_EFFECTS, IOTBT_E0_MUSIC_V2_EFFECTS,
            )
            if effect_id in IOTBT_E0_MUSIC_EFFECTS:
                return IOTBT_E0_MUSIC_EFFECTS[effect_id]
            if effect_id in IOTBT_E0_MUSIC_V2_EFFECTS:
                return IOTBT_E0_MUSIC_V2_EFFECTS[effect_id]
            if effect_id in IOTBT_E0_MULTICOLOUR_EFFECTS:
                return IOTBT_E0_MULTICOLOUR_EFFECTS[effect_id]
            return IOTBT_E0_EFFECTS.get(effect_id)
        elif eff_type == EffectType.IOTBT_SEGMENT:
            # IOTBT segment variant: scenes (1-255) and music modes (0x100+)
            from .const import IOTBT_SEGMENT_EFFECTS, IOTBT_SEGMENT_MUSIC_EFFECTS
            if effect_id in IOTBT_SEGMENT_EFFECTS:
                return IOTBT_SEGMENT_EFFECTS[effect_id]
            return IOTBT_SEGMENT_MUSIC_EFFECTS.get(effect_id)
        return None

    def _log_identity_once(self) -> None:
        """Write one debug line saying what this device is and how it is routed.

        A connected device stops advertising, and users usually switch debug logging
        on after setup, so the advertisement parse lines are rarely in a bug-report
        log. This repeats the facts from the last advertisement before the first
        command of each debug session. The flag is cleared whenever debug logging is
        off, so switching it on again writes the line again.
        """
        if not _LOGGER.isEnabledFor(logging.DEBUG):
            self._identity_logged = False
            return
        if self._identity_logged:
            return
        self._identity_logged = True

        def hx(value: int | None) -> str:
            return "unknown" if value is None else f"0x{value:02X}"

        sd = self._last_service_data
        _LOGGER.debug(
            "Device identity for %s: product_id=%s, advertised_product_id=%s, "
            "flags2=%s, ble_version=%s, led_version=%s, firmware=%s, "
            "iotbt_protocol=%s, effect_type=%s, service_data=%s",
            self._name,
            hx(self._product_id),
            hx(self._advertised_product_id),
            hx(self._iotbt_flags2),
            self._ble_version,
            self._led_version,
            self._firmware_ver,
            self._iotbt_protocol_override or "auto",
            self.effect_type.name,
            " ".join(f"{b:02X}" for b in sd) if sd else "none seen",
        )

    async def _send_command(
        self, packet: bytearray, with_response: bool = False, is_query: bool = False
    ) -> bool:
        """Send a command packet to the device.

        Args:
            packet: Command packet to send
            with_response: If True, wait for BLE acknowledgement (slower).
                          Default False for faster writes like the old integration.
            is_query: True for state queries, which change nothing on the
                device and so do not start the stale-reply hold.
        """
        try:
            client = await self._ensure_connected()

            # Update sequence number in packet
            self._seq = (self._seq + 1) % 256
            packet[1] = self._seq

            self._log_identity_once()

            # Format as 0xNN for debugging
            pkt_hex = ' '.join(f'0x{b:02X}' for b in packet)
            _LOGGER.debug("Sending to %s: %s", self._name, pkt_hex)

            # Writes are never split into smaller packets (the apps split at
            # min(MTU - 4, 255/512) - 8). Log when one is longer than a single
            # ATT write can carry, so a long frame that the device ignores
            # (E1 03 segments, EC 13 zones) shows up in debug logs. Log only.
            # _send_command_segmented is the opt-in split path.
            mtu = _client_mtu(client)
            if mtu is not None and len(packet) > mtu - 3:
                _LOGGER.debug(
                    "Write to %s is %d bytes, longer than MTU %d - 3 = %d; "
                    "sent unsplit (the MTU may be a backend default if the "
                    "link has not reported one)",
                    self._name, len(packet), mtu, mtu - 3,
                )

            if not is_query:
                self._last_command_time = time.monotonic()
                # Any command can take the lamp out of paint mode; paint_leds
                # sets this again once its own commands are through.
                self._paint_active = False
            async with self._write_lock:
                await client.write_gatt_char(
                    WRITE_CHARACTERISTIC_UUID,
                    packet,
                    response=with_response,
                )
            return True

        except BleakError as ex:
            _LOGGER.error("Failed to send command to %s: %s", self._name, ex)
            return False

    async def _send_command_segmented(
        self,
        raw_payload: bytes,
        cmd_family: int = 0x0B,
        with_response: bool = False,
    ) -> bool:
        """Send a raw payload split into the apps' transport segments.

        Opt-in path for frames longer than one write (whole-strip paint
        frames). Takes the payload without a transport header. A payload that
        fits one packet goes out exactly as wrap_command + _send_command would
        send it. See protocol.segment_command for the format.

        As in ZGHBWriteUtils.write: one sequence number for the whole frame,
        packets written in order, each write awaited before the next, no gap,
        and the write type the caller asks for (the apps take it from the
        command template's waitGattResponse, default write-without-response).
        The packet size follows the link MTU, see protocol.segment_size_for_mtu.
        Always the v0 header, like wrap_command.
        """
        try:
            client = await self._ensure_connected()

            self._seq = (self._seq + 1) % 256
            mtu = _client_mtu(client)
            max_segment = protocol.segment_size_for_mtu(mtu)
            packets = protocol.segment_command(
                raw_payload, cmd_family=cmd_family, seq=self._seq, max_segment=max_segment
            )

            self._log_identity_once()
            _LOGGER.debug(
                "Sending to %s: %d-byte payload in %d packet(s) of up to %d bytes "
                "(MTU %s)",
                self._name, len(raw_payload), len(packets), max_segment, mtu,
            )

            self._last_command_time = time.monotonic()
            # As in _send_command: any command can take the lamp out of paint
            # mode; the paint code sets this again once its frame is through.
            self._paint_active = False
            async with self._write_lock:
                for index, packet in enumerate(packets):
                    if index:
                        # Write-without-response only queues the packet on
                        # BlueZ and ESPHome proxies (Android's callback paces
                        # the app), so leave the light time between segments.
                        await asyncio.sleep(SEGMENT_GAP_SECONDS)
                    _LOGGER.debug(
                        "Sending to %s: %s", self._name, " ".join(f"0x{b:02X}" for b in packet)
                    )
                    await client.write_gatt_char(
                        WRITE_CHARACTERISTIC_UUID,
                        packet,
                        response=with_response,
                    )
            return True

        except BleakError as ex:
            _LOGGER.error("Failed to send command to %s: %s", self._name, ex)
            return False

    # ----- Public command methods -----

    async def turn_on(self, transition: float | None = None) -> bool:
        """Turn on the device, fading over transition seconds where supported."""
        if self.is_iotbt_e0:
            packet = protocol.build_iotbt_e0_power_command(turn_on=True)
        elif self.is_iotbt_segment:
            # IOTBT segment-based variant uses standard 0x3B power command
            packet = protocol.build_power_command_0x3B(turn_on=True)
        elif self.is_iotbt:
            # Standard IOTBT devices use 0x71 power command format
            packet = protocol.build_iotbt_power_command(turn_on=True)
        else:
            packet = self._power_packet(True, transition)
        if await self._send_command(packet):
            self._is_on = True
            self._notify_callbacks()
            return True
        return False

    async def turn_off(self, transition: float | None = None) -> bool:
        """Turn off the device, fading over transition seconds where supported."""
        if self.is_iotbt_e0:
            packet = protocol.build_iotbt_e0_power_command(turn_on=False)
        elif self.is_iotbt_segment:
            # IOTBT segment-based variant uses standard 0x3B power command
            packet = protocol.build_power_command_0x3B(turn_on=False)
        elif self.is_iotbt:
            # Standard IOTBT devices use 0x71 power command format
            packet = protocol.build_iotbt_power_command(turn_on=False)
        else:
            packet = self._power_packet(False, transition)
        if await self._send_command(packet):
            self._is_on = False
            self._notify_callbacks()
            return True
        return False

    async def set_channel_power(
        self, main: str = "unchanged", secondary: str = "unchanged"
    ) -> bool:
        """Switch the two halves of a ceiling lamp (lednetwf_ble.set_channel_power).

        main is the white centre panel, secondary the RGB ring. Each is "on",
        "off" or "unchanged". The lamp reports the two as separate power bits,
        so turning one off leaves the other alone.

        This does not change what the light entity's own on/off does, and the
        lamp sends no state the integration reads back for the two channels,
        so the entity's state still follows the lamp as a whole.
        """
        if not self.has_ceiling_channels:
            _LOGGER.warning(
                "%s: separate channel power is only supported on ceiling lamps "
                "with a main and a secondary light",
                self._name,
            )
            return False
        if main not in protocol.CEILING_CHANNEL_BYTES:
            _LOGGER.warning("%s: unknown channel state %r for main", self._name, main)
            return False
        if secondary not in protocol.CEILING_CHANNEL_BYTES:
            _LOGGER.warning(
                "%s: unknown channel state %r for secondary", self._name, secondary
            )
            return False
        if main == "unchanged" and secondary == "unchanged":
            _LOGGER.warning(
                "%s: set_channel_power asked for no change to either channel",
                self._name,
            )
            return False

        packet = protocol.build_ceiling_lamp_power_command(main, secondary)
        if not await self._send_command(packet):
            return False
        if main != "unchanged":
            self._ceiling_main_on = main == "on"
        if secondary != "unchanged":
            self._ceiling_secondary_on = secondary == "on"
        # The lamp is on while either channel is on. Nothing here can tell
        # whether the channel left unchanged was already off, so only an "on"
        # is certain, and turning both off is certain the other way. The lamp's
        # next state frame settles it either way.
        if "on" in (main, secondary):
            self._is_on = True
        elif main == "off" and secondary == "off":
            self._is_on = False
        self._notify_callbacks()
        return True

    async def set_zones(
        self,
        colors: list[tuple[int, ...]],
        effect: str = "static",
        speed: int = 75,
        brightness: int = 255,
    ) -> bool:
        """Give each zone its own colour (E0 01 and segment families; lednetwf_ble.set_zones).

        On the E0 01 family, colors[0] goes to zone 1, each colour is (r, g, b)
        or (r, g, b, w) 0-255, effect is a key of IOTBT_E0_ZONE_EFFECTS
        ("static" sends EC 13 fixed, the others EC 13 animations), speed 1-100
        (animations only), brightness 0-255.

        On IOTBT segment lights, only effect="static" is supported (E1 03 carries
        up to 20 colour entries without animations); speed is ignored, a shorter
        list repeats across 20 entries, and each colour follows iotbt_color_order.
        """
        from .const import IOTBT_E0_ZONE_EFFECTS

        if not (self.is_iotbt_e0 or self.is_iotbt_segment):
            _LOGGER.warning(
                "%s: zone colours are only supported on E0 01 and segment-family lights",
                self._name,
            )
            return False
        if not colors:
            _LOGGER.warning("%s: set_zones requires at least one colour", self._name)
            return False
        if self.is_iotbt_segment:
            if effect != "static":
                _LOGGER.warning(
                    "%s: segment-family lights only support effect='static' in set_zones (got %r)",
                    self._name, effect,
                )
                return False
            clamped_brightness = max(0, min(255, brightness))
            brightness_pct = (
                max(1, round(clamped_brightness * 100 / 255))
                if clamped_brightness > 0
                else 0
            )
            packet = protocol.build_iotbt_segment_zones_command(
                colors,
                brightness=brightness_pct,
                color_order=self.iotbt_color_order,
            )
            if await self._send_command(packet):
                self._is_on = True
                self._effect = None
                self._white_mode = False
                self._color_temp_kelvin = None
                self._brightness = clamped_brightness
                r, g, b = colors[0][:3]
                self._rgb = (r, g, b)
                self._notify_callbacks()
                return True
            return False
        if effect not in IOTBT_E0_ZONE_EFFECTS:
            _LOGGER.warning("%s: unknown zone effect %r", self._name, effect)
            return False
        brightness_pct = round(max(0, min(255, brightness)) * 100 / 255)
        mode = IOTBT_E0_ZONE_EFFECTS[effect]
        # The app fills every zone for all eight effects, animations included:
        # one EC 13 builder serves them all and takes the effect as an argument
        # (issue #191). Zones past the last entry keep what they were showing.
        colors = protocol.fill_zone_colours(colors, self.e0_zone_count)
        if mode is None:
            payload = protocol.build_iotbt_e0_fixed_payload(
                colors, brightness_pct, self.e0_zone_count
            )
        else:
            payload = protocol.build_iotbt_e0_smear_payload(
                colors, mode, speed, brightness_pct
            )
        # One packet when it fits (byte for byte what wrap_command would send),
        # split the app's way otherwise: a string with many LEDs needs more than
        # one write (issue #191).
        if await self._send_command_segmented(payload, cmd_family=0x0A):
            self._is_on = True
            self._effect = None
            self._notify_callbacks()
            return True
        return False

    async def paint_leds(
        self,
        changes: dict[int, paint.Colour | None],
        *,
        full: bool = False,
        replace: bool = False,
        motion: paint.Motion | None = None,
    ) -> bool:
        """Paint LEDs one by one (see paint_protocol for the lights that can).

        Used by lednetwf_ble.paint_leds, set_paint_motion and the paint card.
        changes maps an LED number (1-based) to (hue 0-359, saturation 0-100,
        value 1-100), or to None to turn the LED off. replace=True makes
        changes the whole picture: every LED it leaves out goes off. full=True
        sends the whole picture even when the lamp is known to show it.
        motion replaces the motion settings, which every command carries; its
        name must be one of this light's motions.

        Segment family (0xE1 0x0D): one command per colour, each carrying
        every LED of that colour, as the vendor app does. The whole picture
        goes out when the lamp may be showing something else (see
        _paint_active); a motion change alone sends one command
        (paint.motion_command). FillLight and 0xA3 family (0x59): one frame
        with every LED's colour, every time. The picture is updated before
        sending; after a failed send the next call sends all of it.
        """
        paint_protocol = self.paint_protocol
        if paint_protocol is None:
            _LOGGER.warning(
                "%s: painting LEDs is not supported on this light", self._name
            )
            return False
        if motion is not None and motion.name not in paint_protocol.motions:
            _LOGGER.warning(
                "%s: paint motion %r is not one of %s",
                self._name, motion.name, ", ".join(paint_protocol.motions),
            )
            return False
        if paint_protocol is paint.SEGMENT_E1_0D:
            max_leds = protocol.IOTBT_SEGMENT_PAINT_MAX_LEDS
        elif paint_protocol is paint.FILLLIGHT_59:
            max_leds = protocol.FILLLIGHT_PAINT_MAX_LEDS
        else:
            max_leds = protocol.SYMPHONY_PAINT_MAX_LEDS
        led_count = await self.async_ensure_paint_led_count()
        if not led_count or led_count > max_leds:
            _LOGGER.warning(
                "%s: cannot paint, LED count %s is unknown or above %d",
                self._name, led_count, max_leds,
            )
            return False
        if replace:
            changes = {led: changes.get(led) for led in range(1, led_count + 1)}
        changes = {led: colour for led, colour in changes.items() if 1 <= led <= led_count}
        pixels, effective = paint.apply_changes(self._paint_pixels, changes)
        # A stored picture can be longer than the lamp after an LED count change.
        self._paint_pixels = {led: c for led, c in pixels.items() if led <= led_count}
        motion_changed = motion is not None and motion != self._paint_motion
        if motion_changed:
            self._paint_motion = motion
        if effective or motion_changed:
            self._notify_paint_listeners()

        if not self._paint_pixels and not effective and not motion_changed and not replace:
            # Nothing to show: a full resend of an empty picture would turn
            # every LED off on a lamp that is showing a colour or an effect.
            return True
        if paint_protocol.whole_frame:
            return await self._send_paint_frame(
                paint_protocol, led_count,
                send=bool(effective) or motion_changed or full or not self._paint_active,
            )
        plan = paint.plan_commands(
            self._paint_pixels, effective, led_count, full=full or not self._paint_active
        )
        if not plan and motion_changed:
            plan = [paint.motion_command(self._paint_pixels, led_count)]
        if plan:
            # Cleared until every command is through, so a failed send makes
            # the next call send the whole picture.
            self._paint_active = False
        for index, (colour, leds) in enumerate(plan):
            if self._stopping:
                # Unloading (reload or HA stop): a new device object may be
                # taking over the lamp's single connection.
                return False
            if index:
                await asyncio.sleep(paint.COMMAND_GAP_SECONDS)
            packet = protocol.build_iotbt_segment_paint_command(
                leds, led_count, *colour, **self._paint_motion.command_args(),
                color_order=self.iotbt_color_order,
            )
            if not await self._send_command(packet):
                return False
        self._paint_active = True
        if plan:
            self._is_on = True
            self._effect = None
            self._notify_callbacks()
        return True

    async def _send_paint_frame(
        self, paint_protocol: paint.PaintProtocol, led_count: int, send: bool
    ) -> bool:
        """Send the whole picture as one 0x59 frame (FillLight, 0xA3 family).

        LEDs 1 to led_count, LED 1 first; LEDs outside the picture are sent
        as 00 00 00. send=False: the lamp is known to show the picture and
        nothing changed, so nothing goes out.
        """
        if not send:
            return True
        if self._stopping:
            # Unloading (reload or HA stop): a new device object may be
            # taking over the lamp's single connection.
            return False
        motion = self._paint_motion
        if motion.name not in paint_protocol.motions:
            motion = paint.Motion(paint_protocol.default_motion, speed=motion.speed)
            self._paint_motion = motion
        colours = paint.frame_colours(self._paint_pixels, led_count)
        if paint_protocol is paint.FILLLIGHT_59:
            payload = protocol.build_filllight_paint_command(
                colours, **motion.frame_args(paint_protocol)
            )
        else:
            payload = protocol.build_symphony_static_colourful_command(
                colours, **motion.frame_args(paint_protocol)
            )
        # Cleared until the frame is through, so a failed send makes the next
        # call send again.
        self._paint_active = False
        # One packet when it fits (byte for byte wrap_command), split otherwise
        if not await self._send_command_segmented(payload, cmd_family=0x0B):
            return False
        self._paint_active = True
        self._is_on = True
        self._effect = None
        self._notify_callbacks()
        return True

    def _notify_paint_listeners(self) -> None:
        for listener in list(self._paint_listeners):
            try:
                listener()
            except Exception:  # noqa: BLE001 - one listener must not stop the others
                _LOGGER.exception("Error in paint listener")

    async def set_rgb_color(
        self, rgb: tuple[int, int, int], brightness: int = 255, transition: float | None = None
    ) -> bool:
        """Set RGB color.

        Args:
            rgb: Tuple of (R, G, B) values 0-255
            brightness: Brightness 0-255
            transition: Fade time in seconds (native-transition devices only;
                None uses default_transition)

        For devices in Settled Mode effects (Symphony has_ic_config), changing color
        updates the foreground color via 0x41 command while staying in the effect.
        To exit effect mode, select a non-Settled effect from the effects list.
        """
        if not self.has_rgb:
            _LOGGER.warning("Device %s does not support RGB", self._name)
            return False

        # Exit sound reactive mode before setting color
        if self._effect == "Sound Reactive" and self.has_builtin_mic:
            await self.set_sound_reactive(enable=False)

        # Check if we're in a Settled Mode effect
        # If so, update FG color via 0x41 command with the current effect_id
        if self.is_in_settled_effect():
            # Get the actual effect_id from the current effect name
            from .const import SYMPHONY_SETTLED_EFFECTS
            effect_id = None
            for eid, name in SYMPHONY_SETTLED_EFFECTS.items():
                if name == self._effect:
                    effect_id = eid
                    break

            if effect_id is None:
                effect_id = 1  # Fallback to Solid Color

            # Scale FG color by brightness
            scale = brightness / 255.0
            fg_rgb = (
                int(rgb[0] * scale),
                int(rgb[1] * scale),
                int(rgb[2] * scale),
            )

            # Get current BG color (scaled by bg_brightness)
            if self._bg_rgb:
                bg_scale = self._bg_brightness / 255.0
                bg_rgb = (
                    int(self._bg_rgb[0] * bg_scale),
                    int(self._bg_rgb[1] * bg_scale),
                    int(self._bg_rgb[2] * bg_scale),
                )
            else:
                bg_rgb = (0, 0, 0)

            packet = protocol.build_static_effect_command_0x41(
                effect_id, fg_rgb, bg_rgb, self._effect_speed
            )

            _LOGGER.debug(
                "Updating FG color in Settled effect %s (id=%d): fg=%s, bg=%s, speed=%d",
                self._effect, effect_id, fg_rgb, bg_rgb, self._effect_speed
            )

            if await self._send_command(packet):
                self._rgb = rgb
                self._brightness = brightness
                # Keep self._effect - stay in current effect mode
                self._color_temp_kelvin = None
                self._notify_callbacks()
                return True
            return False

        # Standard color command (exits effect mode)
        eff_type = self.effect_type
        if self.is_iotbt_e0:
            brightness_pct = max(1, round(brightness * 100 / 255)) if brightness > 0 else 0
            packet = protocol.build_iotbt_e0_color_command(
                rgb[0], rgb[1], rgb[2], brightness_pct
            )
        elif self.is_iotbt_segment:
            # IOTBT segment-based variant uses 0xE1 0x03 command with segment HSB data
            # Source: User protocol capture (Dec 2025) - IOTBT65C device
            brightness_pct = max(1, round(brightness * 100 / 255)) if brightness > 0 else 0
            packet = protocol.build_iotbt_segment_color_command(
                rgb[0], rgb[1], rgb[2], brightness_pct,
                color_order=self.iotbt_color_order,
            )
            _LOGGER.debug(
                "IOTBT segment device: RGB=(%d,%d,%d), brightness=%d%%, order=%s -> segment HSB",
                rgb[0], rgb[1], rgb[2], brightness_pct, self.iotbt_color_order
            )
        elif self.is_iotbt_v3:
            # IOTBT "v3" variant uses 0xE0 0x01 command with packed hue+sat
            # (same encoding as build_color_command_0x3B, different envelope).
            # Source: User protocol capture - JM Zengge ZJ-BBLA-RGBWW device.
            brightness_pct = max(1, round(brightness * 100 / 255)) if brightness > 0 else 0
            packet = protocol.build_iotbt_v3_color_command(
                rgb[0], rgb[1], rgb[2], brightness_pct
            )
            _LOGGER.debug(
                "IOTBT v3 device: RGB=(%d,%d,%d), brightness=%d%% -> packed hue+sat (0xE0 0x01)",
                rgb[0], rgb[1], rgb[2], brightness_pct
            )
        elif self.is_iotbt:
            # Default (curtain-light) family: E2 0B with a packed 7-bit hue,
            # 4-bit saturation, 5-bit value word (protocol.iotbt_pack_hsv)
            brightness_pct = max(1, round(brightness * 100 / 255)) if brightness > 0 else 0
            packet = protocol.build_iotbt_color_command(
                rgb[0], rgb[1], rgb[2], brightness_pct
            )
            _LOGGER.debug(
                "IOTBT device: RGB=(%d,%d,%d), brightness=%d%% -> E2 0B packed HSV",
                rgb[0], rgb[1], rgb[2], brightness_pct
            )
        elif self.uses_color_v2:
            # Unified 0x3B colour command: brightness travels in its own byte and the
            # device stores the scaled colour. Bytes 7-9 are the fade time, not RGB.
            brightness_pct = max(1, round(brightness * 100 / 255)) if brightness > 0 else 0
            packet = protocol.build_color_command_v2(
                rgb[0], rgb[1], rgb[2], brightness_pct, delay=self._v2_delay(transition, 0)
            )
            _LOGGER.debug(
                "colour_data_v2 command: RGB=(%d,%d,%d), brightness=%d%%",
                rgb[0], rgb[1], rgb[2], brightness_pct
            )
        elif eff_type == EffectType.SIMPLE:
            # SIMPLE devices use 0x31 command format (9-byte direct RGB)
            # Brightness is applied directly to RGB values (no separate brightness field)
            # Scale RGB by brightness factor
            scale = brightness / 255.0
            scaled_r = int(rgb[0] * scale)
            scaled_g = int(rgb[1] * scale)
            scaled_b = int(rgb[2] * scale)

            _LOGGER.debug(
                "0x31 color command: RGB=(%d,%d,%d), brightness=%d -> scaled RGB=(%d,%d,%d)",
                rgb[0], rgb[1], rgb[2], brightness, scaled_r, scaled_g, scaled_b
            )

            # The app gives some products a colour_data form of their own:
            # RGB-only products `31 R G B 00 00 0F cks` and RGBW products
            # `31 R G B 00 F0 0F cks` (8 bytes), RGBCW `31 R G B 00 00 F0 0F
            # cks` (9 bytes, the same as the builder below).
            packet = None
            if self._product_id not in COLOUR_0x31_9BYTE_FIELD_CONFIRMED_PRODUCT_IDS:
                packet = self._app_template_packet(
                    "colour_data",
                    {"r": scaled_r, "g": scaled_g, "b": scaled_b},
                    prefix="31",
                )
            if packet is None:
                packet = protocol.build_color_command_0x31(scaled_r, scaled_g, scaled_b)
        elif self.uses_colour_data:
            # Products 0xA1 (31 R G B 00 00 0F) and 0xA2 (46 R G B 00 00): no
            # brightness field, so the colour is scaled, as on SIMPLE devices.
            scale = brightness / 255.0
            scaled = {
                "r": int(rgb[0] * scale), "g": int(rgb[1] * scale), "b": int(rgb[2] * scale)
            }
            packet = self._app_template_packet("colour_data", scaled)
            _LOGGER.debug(
                "colour_data command: RGB=(%d,%d,%d), brightness=%d -> scaled %s",
                rgb[0], rgb[1], rgb[2], brightness, scaled
            )
        else:
            # Symphony and Addressable devices use 0x3B command format (HSV-based)
            # Convert brightness to 0-100 for protocol
            # Use max(1, ...) to prevent 0% brightness from turning off the light
            # when user has very low but non-zero brightness (e.g., 2 out of 255)
            brightness_pct = max(1, round(brightness * 100 / 255)) if brightness > 0 else 0

            packet = protocol.build_color_command_0x3B(
                rgb[0], rgb[1], rgb[2], brightness_pct
            )

        # NOTE: do not follow this up with a 0x3B brightness command. These are
        # write-without-response, so the second write lands ~1ms later, before
        # the device has committed the colour. 0x3B re-applies the *previously*
        # stored colour at the new brightness and cancels the colour change.
        # Observed in issue #99: repeated "set blue" on a green light only
        # nudged blue 0 -> 16 -> 28 and never arrived. Brightness belongs in
        # the scaled RGB above, which is what the device stores anyway.
        if await self._send_command(packet):
            self._rgb = rgb
            self._brightness = brightness
            self._effect = None  # Clear effect when setting color
            self._color_temp_kelvin = None
            self._white_mode = False
            self._notify_callbacks()
            return True
        return False

    async def set_white(self, brightness: int = 255) -> bool:
        """Switch a segment lamp to its fixed warm-white channel.

        Args:
            brightness: Brightness 0-255 (sent as 0-100 percent)
        """
        if not (self.has_segment_white or self.has_fixed_white or self.has_e0_white):
            _LOGGER.warning("Device %s has no fixed white channel", self._name)
            return False
        brightness_pct = max(1, round(brightness * 100 / 255)) if brightness > 0 else 0
        if self.has_e0_white and self._advertised_product_id in IOTBT_E0_PAINT_WHITE_PRODUCT_IDS:
            # Every zone on the warm-white channel via the static zone command
            # (EC 13 fixed): pure warm white, where the colour command mixes in blue.
            packet = protocol.build_iotbt_e0_fixed_command(
                [(0, 0, 0, 255)], brightness_pct, self.e0_zone_count
            )
        elif self.has_e0_white:
            # E0 01 string lights with a warm-white channel: the colour command
            # with V 0 and the level in cctV.
            packet = protocol.build_iotbt_e0_white_command(brightness_pct)
            _LOGGER.debug("IOTBT E0 01 warm white: %d/255 -> %d%%", brightness, brightness_pct)
        elif self.has_segment_white:
            packet = protocol.build_iotbt_segment_white_command(brightness_pct)
            _LOGGER.debug("IOTBT segment white: %d/255 -> %d%%", brightness, brightness_pct)
        elif self.uses_color_v2:
            # Same frame the lamp acked as white mode in issue #75/#121:
            # 0x3B 0xB1 with temp 0% and brightness only.
            packet = protocol.build_cct_command_0x3B(
                0, brightness_pct, delay=self._v2_delay(None, 0)
            )
            _LOGGER.debug("Fixed white (0x3B 0xB1): %d/255 -> %d%%", brightness, brightness_pct)
        else:
            # BLE < 5 firmware keeps the 0x31 colour command; warm white only
            ww, cw = protocol.kelvin_to_ww_cw(MIN_KELVIN, brightness)
            packet = protocol.build_color_command_0x31(0, 0, 0, ww, cw)
            _LOGGER.debug("Fixed white (0x31): WW=%d, CW=%d", ww, cw)
        if await self._send_command(packet):
            self._brightness = brightness
            self._white_mode = True
            self._effect = None
            self._rgb = None
            self._color_temp_kelvin = None
            self._notify_callbacks()
            return True
        return False

    async def set_color_temp(
        self, kelvin: int, brightness: int = 255, transition: float | None = None
    ) -> bool:
        """Set color temperature.

        Args:
            kelvin: Color temperature in Kelvin (2700-6500)
            brightness: Brightness 0-255
            transition: Fade time in seconds (native-transition devices only;
                None uses default_transition)
        """
        if not self.has_color_temp:
            _LOGGER.warning("Device %s does not support color temperature", self._name)
            return False

        # Exit sound reactive mode before setting color temp
        if self._effect == "Sound Reactive" and self.has_builtin_mic:
            await self.set_sound_reactive(enable=False)

        eff_type = self.effect_type
        kelvin = max(MIN_KELVIN, min(MAX_KELVIN, kelvin))

        if eff_type == EffectType.SIMPLE and not self.uses_color_v2:
            # SIMPLE devices use 0x31 command format with WW/CW channels
            # Convert kelvin to WW/CW values (brightness is applied to channel values)
            ww, cw = protocol.kelvin_to_ww_cw(kelvin, brightness)
            _LOGGER.debug(
                "SIMPLE device CCT: kelvin=%d, brightness=%d -> WW=%d, CW=%d",
                kelvin, brightness, ww, cw
            )
            packet = None
            if not self._capabilities.get("has_cw"):
                # One white channel: the app's warm_value is 8 bytes,
                # `31 00 00 00 <level> 0F 0F cks` (products 0x06, 0x44, 0x48,
                # 0x54). The 9-byte form carries a cool byte these do not have.
                level = max(0, min(255, brightness))
                packet = self._app_template_packet(
                    "warm_value", {"value": level}, prefix="31"
                )
                if packet is None:
                    # One white channel and no warm_value template (0x04,
                    # 0x20, 0x26). The kelvin split would put the level on a
                    # cool byte these products lack, so 6500 K turned the
                    # light off. Send the whole level on the warm byte.
                    # ZENGGE also puts the level on the warm byte for 0x04
                    # (8-byte `31 00 00 00 W 00 0F cks`, COMM/Protocol/g0.java);
                    # the 9-byte form is kept here, as for colour on these
                    # products.
                    packet = protocol.build_color_command_0x31(0, 0, 0, level, 0)
                    _LOGGER.debug(
                        "Single white channel, no warm_value template: WW=%d, CW=0",
                        level,
                    )
            if packet is None:
                packet = protocol.build_color_command_0x31(0, 0, 0, ww, cw)
        else:
            # Symphony and Addressable devices use 0x3B B1 command format
            # (temperature percentage + brightness percentage)
            # Per working old code: 0% = warm/2700K, 100% = cool/6500K
            temp_pct = int((kelvin - MIN_KELVIN) * 100 / (MAX_KELVIN - MIN_KELVIN))
            if (
                self.uses_color_v2
                and self._capabilities.get("has_ww")
                and not self._capabilities.get("has_cw")
            ):
                # Unified-protocol devices with a single white channel answer at 0%
                # only; higher values would drive a cool channel they don't have
                temp_pct = 0
            # Use max(1, ...) to prevent 0% brightness from turning off the light
            brightness_pct = max(1, round(brightness * 100 / 255)) if brightness > 0 else 0

            # Every product gets 0x3B B1 here, CCT lamps 9, 28 and 55 included.
            # Their database rows carry a `temp_value_v2` template of their own
            # (35 B1 <cct> <bright> 00 00 00 01), but the app's CCT pages do not
            # use it: device_cct and device_cct_lamp send white through
            # _onSendCCTCommand -> buildCCTHEXCommand (3B B1) with no product or
            # version test, and no Dart builder emits opcode 0x35. The template
            # is only read by the timer, device-test and SIG-mesh providers.
            packet = protocol.build_cct_command_0x3B(
                temp_pct, brightness_pct, delay=self._v2_delay(transition, 0)
            )
            _LOGGER.debug("Setting CCT: kelvin=%d, temp_pct=%d%% (0=warm, 100=cool), brightness_pct=%d%%",
                          kelvin, temp_pct, brightness_pct)

        if await self._send_command(packet):
            self._color_temp_kelvin = kelvin
            self._brightness = brightness
            self._effect = None
            self._rgb = None
            self._notify_callbacks()
            return True
        return False

    async def set_brightness(
        self, brightness: int = 255, transition: float | None = None
    ) -> bool:
        """Set brightness using the standalone brightness command.

        Uses the 0x3B 0x01 standalone brightness command (bright_value_v2) to
        control single-channel dimmers (Ctrl_Dim, Bulb_Dim, Magnetic_Dim) and
        any other device that declares bright_value_v2 in ble_devices.json.

        On devices that support it this keeps brightness orthogonal to the
        current mode, so changing brightness does not have to re-send the
        colour or re-trigger the running effect.

        Source: ble_dp_cmd.json bright_value_v2, protocol_docs/05_basic_commands.md

        Args:
            brightness: Brightness 0-255 (converted to 0-100 percent for protocol)
            transition: Fade time in seconds (native-transition devices only;
                None uses default_transition)
        """
        if not self.has_brightness_cmd:
            _LOGGER.warning(
                "Device %s does not support the standalone brightness command",
                self._name
            )
            return False

        brightness_pct = max(1, round(brightness * 100 / 255)) if brightness > 0 else 0
        _LOGGER.debug("Standalone brightness: %d/255 -> %d%%", brightness, brightness_pct)
        packet = protocol.build_brightness_command_0x3B(
            brightness_pct, delay=self._v2_delay(transition, 0)
        )

        if await self._send_command(packet):
            self._brightness = brightness
            if self.has_dim:
                # Dimmer-only device: there is no colour or effect to preserve
                self._rgb = None
                self._color_temp_kelvin = None
                self._effect = None
            self._notify_callbacks()
            return True
        return False

    async def set_dual_color_brightness(self, brightness: int) -> bool:
        """Set brightness on a dual-colour IOTBT light with no effect running.

        These lights have no colour or white command, so the brightness goes
        out as effect 1 (plain warm white): E0 02 00 01 <speed> <brightness>.
        """
        if not self.is_iotbt_dual_color:
            return False
        return await self.set_effect(
            get_iotbt_effects(
                self.iotbt_effect_count, self._advertised_product_id
            )[1],
            brightness=brightness,
        )

    async def set_effect(
        self, effect_name: str, speed: int | None = None, brightness: int | None = None
    ) -> bool:
        """Set an effect by name.

        Args:
            effect_name: Effect name from effect_list
            speed: Effect speed 0-100 (or None to use current)
            brightness: Brightness 0-255 (or None to use current)
        """
        if not self.has_effects:
            _LOGGER.warning("Device %s does not support effects", self._name)
            return False

        eff_type = self.effect_type
        effect_id = get_effect_id(
            effect_name, eff_type, self.has_bg_color, self.has_ic_config,
            self.has_builtin_mic, self.has_candle_mode,
            iotbt_effect_count=self.iotbt_effect_count,
            iotbt_e0_hidden_scenes=self.iotbt_e0_hidden_scenes,
            iotbt_music=self.iotbt_offers_music,
            iotbt_product_id=self._advertised_product_id,
        )
        # Old Symphony (0xA1): "Effect n" is the app's effect number 99 + n,
        # n up to 300. Kept apart from effect_id, where values from 0x100 up
        # mean a settled effect.
        symp_scene_model = None
        if self.uses_symp_scene and effect_name.startswith("Effect "):
            try:
                number = int(effect_name[len("Effect "):])
            except ValueError:
                number = 0
            if 1 <= number <= SYMP_SCENE_EFFECT_COUNT:
                symp_scene_model = SYMP_SCENE_FIRST_MODEL + number - 1
                effect_id = number
        if effect_id is None:
            _LOGGER.warning("Unknown effect: %s", effect_name)
            return False

        # Handle sound reactive mode specially (uses different command)
        if effect_id == SOUND_REACTIVE_MARKER:
            # Speed parameter is used as sensitivity for sound reactive mode.
            # None lets set_sound_reactive() use the last known sensitivity.
            return await self.set_sound_reactive(enable=True, sensitivity=speed)

        # Handle candle mode specially (uses 0x39 command)
        if effect_id == CANDLE_MODE_MARKER:
            return await self._set_candle_mode(speed, brightness)

        # Exit sound reactive mode before switching to another effect
        if self._effect == "Sound Reactive" and self.has_builtin_mic:
            await self.set_sound_reactive(enable=False)

        # IOTBT music modes (E1 05, EC 03, E1 24): the value sent in the speed
        # argument is the mic sensitivity, which both apps keep apart from the
        # effect speed. It comes from, and is stored in, _mic_sensitivity, so a
        # scene's speed does not become the sensitivity and back again.
        music_default_sensitivity = protocol.iotbt_music_default_sensitivity(
            eff_type, effect_id
        )
        if music_default_sensitivity is not None and self.uses_iotbt_mic_e010:
            music_default_sensitivity = IOTBT_MIC_E010_DEFAULT_SENSITIVITY

        # Device-mic music (E0 10): leaving music for an effect turns the mic off
        # first, as the app does when music is stopped (effect.dart:1267).
        if (
            self.uses_iotbt_mic_e010
            and music_default_sensitivity is None
            and self._iotbt_music_default_sensitivity(self._effect) is not None
        ):
            await self._send_command(
                protocol.build_iotbt_mic_e010_command(
                    0, self._mic_sensitivity or IOTBT_MIC_E010_DEFAULT_SENSITIVITY,
                    mic_on=False,
                )
            )

        if speed is None and music_default_sensitivity is not None:
            speed = (
                self._mic_sensitivity
                if self._mic_sensitivity
                else music_default_sensitivity
            )
        elif speed is None:
            # E0 01 and segment families: a scene that is being selected starts
            # at the speed its own preset carries, as it does in the vendor app,
            # not at whatever the slider was left on. Re-sending the scene that
            # is already running (same name) keeps the slider's speed, and so
            # does any call that passes a speed (the Effect Speed entity, a
            # brightness change).
            preset_speed = None
            if eff_type == EffectType.IOTBT_E0 and effect_name != self._effect:
                preset_speed = protocol.iotbt_e0_scene_speed(
                    effect_id, self._advertised_product_id
                )
            elif eff_type == EffectType.IOTBT_SEGMENT and effect_name != self._effect:
                preset_speed = protocol.iotbt_segment_scene_speed(effect_id)
            if preset_speed is not None:
                speed = max(1, min(100, preset_speed))
            else:
                # The stored speed, including 0: the slowest setting is a
                # real choice and must survive re-selecting the effect or a
                # scene apply. The builders clamp to each command's range.
                speed = self._effect_speed

        if brightness is None:
            brightness = self._brightness

        # Ensure we have a valid brightness (0 = power off for some devices!)
        if brightness <= 0:
            brightness = 255  # Default to full brightness

        # Convert brightness from 0-255 to 0-100 for protocol
        brightness_pct = max(1, round(brightness * 100 / 255))

        # Get FG and BG colors for static effects
        fg_rgb = None
        bg_rgb = None
        if self.has_bg_color:
            # Get foreground color (scaled by brightness)
            if self._rgb:
                scale = brightness / 255.0
                fg_rgb = (
                    int(self._rgb[0] * scale),
                    int(self._rgb[1] * scale),
                    int(self._rgb[2] * scale),
                )
            else:
                fg_rgb = (255, 255, 255)  # Default white

            # Get background color (scaled by bg_brightness)
            if self._bg_rgb:
                scale = self._bg_brightness / 255.0
                bg_rgb = (
                    int(self._bg_rgb[0] * scale),
                    int(self._bg_rgb[1] * scale),
                    int(self._bg_rgb[2] * scale),
                )
            else:
                # No background color set yet - default to black
                # Sync bg_brightness with foreground so when user first picks
                # a BG color, it will match the foreground brightness
                self._bg_brightness = brightness
                bg_rgb = (0, 0, 0)

        # Note: speed is already 0-100, protocol expects 0-100 for most devices
        # For SIMPLE effects, try data-driven approach first (supports brightness in v2/v3)
        packet = None
        if eff_type == protocol.EffectType.SIMPLE:
            # Try data-driven command which uses scene_data_v2/v3 when firmware supports it
            packet = self._build_effect_command_datadriven(effect_id, speed, brightness_pct)
            if packet:
                _LOGGER.debug(
                    "Using data-driven effect command for SIMPLE device (firmware v%d)",
                    self.device_version
                )

        # Old Symphony (0xA1): `61 <model_hi> <model_lo> <speed> 0F`. Settled
        # effects keep the 0x41 command below.
        if symp_scene_model is not None:
            packet = protocol.build_effect_command_0x61_symphony(symp_scene_model, speed)

        # Fall back to protocol-based command if data-driven didn't work
        if packet is None:
            packet = protocol.build_effect_command(
                eff_type, effect_id, speed, brightness_pct,
                has_bg_color=self.has_bg_color,
                has_ic_config=self.has_ic_config,
                fg_rgb=fg_rgb,
                bg_rgb=bg_rgb,
                uses_0x38_effects=self.uses_0x38_effects,
                iotbt_effect_count=self.iotbt_effect_count,
                iotbt_e0_product_id=self._advertised_product_id,
                iotbt_named_effect=(
                    self._advertised_product_id in IOTBT_NAMED_EFFECTS_BY_PRODUCT
                ),
                iotbt_mic_e010=self.uses_iotbt_mic_e010,
                iotbt_color_order=self.iotbt_color_order,
            )
        if packet is None:
            return False

        _LOGGER.debug(
            "Setting effect: %s (id=%d), speed=%d, brightness=%d%% (effect_type=%s)",
            effect_name, effect_id, speed, brightness_pct, eff_type.name
        )

        if await self._send_command(packet):
            self._effect = effect_name
            if music_default_sensitivity is not None:
                # The music builders send at least 1, so store what was sent;
                # a stored 0 would read as "unset" and fall back to the default.
                self._mic_sensitivity = max(1, min(100, speed))
            else:
                self._effect_speed = speed
            self._brightness = brightness
            self._notify_callbacks()
            return True
        return False

    def _iotbt_music_default_sensitivity(self, effect_name: str | None) -> int | None:
        """Default mic sensitivity if effect_name is an IOTBT music mode, else None.

        Only the IOTBT families (E1 05, EC 03, E1 24) answer anything but None.
        """
        eff_type = self.effect_type
        if not effect_name or eff_type not in (
            EffectType.IOTBT, EffectType.IOTBT_SEGMENT, EffectType.IOTBT_E0
        ):
            return None
        effect_id = get_effect_id(
            effect_name, eff_type, self.has_bg_color, self.has_ic_config,
            self.has_builtin_mic, self.has_candle_mode,
            iotbt_effect_count=self.iotbt_effect_count,
            iotbt_e0_hidden_scenes=self.iotbt_e0_hidden_scenes,
            iotbt_music=self.iotbt_offers_music,
            iotbt_product_id=self._advertised_product_id,
        )
        if effect_id is None:
            return None
        default = protocol.iotbt_music_default_sensitivity(eff_type, effect_id)
        if default is not None and self.uses_iotbt_mic_e010:
            return IOTBT_MIC_E010_DEFAULT_SENSITIVITY
        return default

    async def set_effect_speed(self, speed: int) -> bool:
        """Set effect speed (0-100).

        If an effect is active, re-sends the effect with new speed. While
        Sound Reactive or an IOTBT music mode runs, the value is the mic
        sensitivity instead and the stored effect speed is left alone.
        """
        speed = max(0, min(100, speed))

        if self._effect == "Sound Reactive" and self.has_builtin_mic:
            # The slider is the mic sensitivity in this mode; the stored
            # effect speed is kept for the next real effect.
            return await self.set_effect(self._effect, speed)

        if self._iotbt_music_default_sensitivity(self._effect) is not None:
            # Same for the IOTBT music modes: set_effect stores the value as
            # the mic sensitivity.
            return await self.set_effect(self._effect, speed)

        self._effect_speed = speed

        # If an effect is currently active, update it with new speed
        if self._effect:
            return await self.set_effect(self._effect, self._effect_speed)

        return True

    async def set_bg_color(
        self, rgb: tuple[int, int, int], brightness: int = 255
    ) -> bool:
        """Set background color for static effects.

        Only works on devices that support background color (0x56, 0x80, Symphony)
        and only when running a static effect (2-10).

        Args:
            rgb: Background RGB color tuple (0-255)
            brightness: Background brightness (0-255)
        """
        if not self.has_bg_color:
            _LOGGER.warning("Device %s does not support background color", self._name)
            return False

        if not self.is_bg_color_available():
            _LOGGER.warning(
                "Background color only available for static effects. Current: %s",
                self._effect,
            )
            return False

        # Get the actual effect_id from the current effect name
        effect_id = None
        if self.is_in_settled_effect():
            from .const import SYMPHONY_SETTLED_EFFECTS
            for eid, name in SYMPHONY_SETTLED_EFFECTS.items():
                if name == self._effect:
                    effect_id = eid
                    break
        if effect_id is None:
            # Fallback: try to extract from effect name like "Static Effect 3"
            if self._effect and self._effect.startswith("Static Effect "):
                try:
                    effect_id = int(self._effect.split()[-1])
                except ValueError:
                    effect_id = 2  # Default to Static Effect 2
            else:
                effect_id = 2  # Default

        # Scale BG RGB by brightness
        scale = brightness / 255.0
        scaled_r = int(rgb[0] * scale)
        scaled_g = int(rgb[1] * scale)
        scaled_b = int(rgb[2] * scale)
        bg_rgb = (scaled_r, scaled_g, scaled_b)

        # Get current foreground color (also scaled)
        fg_scale = self._brightness / 255.0 if self._brightness else 1.0
        if self._rgb:
            fg_rgb = (
                int(self._rgb[0] * fg_scale),
                int(self._rgb[1] * fg_scale),
                int(self._rgb[2] * fg_scale),
            )
        else:
            fg_rgb = (255, 255, 255)  # Default white

        packet = protocol.build_static_effect_command_0x41(
            effect_id, fg_rgb, bg_rgb, self._effect_speed
        )

        _LOGGER.debug(
            "Setting background color in effect %s (id=%d): BG=(%d,%d,%d), "
            "brightness=%d, scaled=(%d,%d,%d), fg=(%d,%d,%d)",
            self._effect, effect_id,
            rgb[0], rgb[1], rgb[2], brightness,
            scaled_r, scaled_g, scaled_b,
            fg_rgb[0], fg_rgb[1], fg_rgb[2],
        )

        if await self._send_command(packet):
            self._bg_rgb = rgb
            self._bg_brightness = brightness
            self._notify_callbacks()
            return True
        return False

    async def query_state(self) -> bool:
        """Query current device state."""
        if self.is_iotbt:
            # IOTBT devices use 0xEA 0x81 query format (firmware >= 11)
            packet = protocol.build_iotbt_state_query()
        else:
            packet = protocol.build_state_query()
        return await self._send_command(packet, is_query=True)

    async def query_state_and_wait(self, timeout: float = 3.0) -> dict | None:
        """Query device state and wait for response.

        This sends a state query and waits for the response. The notification
        handler will update all internal state (is_on, brightness, rgb, effect,
        color_order, etc.) when the response is received.

        Args:
            timeout: Maximum seconds to wait for response

        Returns:
            Parsed state response dict, or None if timeout/error
        """
        return await self._query_state_and_wait(timeout)

    async def query_led_settings(self) -> bool:
        """Query LED settings (for addressable strips)."""
        app_device = self._app_device()
        if app_device is not None and "get_symp_config" in app_device.hex_cmd_forms:
            # Old Symphony (0xA1): the app's query is `63 12 23 36`, no checksum
            packet = protocol.build_led_settings_query_a1()
        elif self._product_id == FILL_LIGHT_PRODUCT_ID:
            # FillLight (0x1D): ZENGGE sends the 4-byte form 63 12 21 96
            packet = protocol.build_fill_light_led_settings_query()
        else:
            packet = protocol.build_led_settings_query()
        return await self._send_command(packet)

    async def query_led_settings_and_wait(self, timeout: float = 3.0) -> dict | None:
        """Query LED settings and wait for response.

        Args:
            timeout: Maximum seconds to wait for response

        Returns:
            Dict with led_count, ic_type, color_order, segments, direction
            or None if timeout/error
        """
        self._pending_led_settings_response = asyncio.Event()

        try:
            if not await self.query_led_settings():
                return None

            try:
                await asyncio.wait_for(
                    self._pending_led_settings_response.wait(),
                    timeout=timeout
                )
            except asyncio.TimeoutError:
                _LOGGER.warning("Timeout waiting for LED settings response")
                return None

            # Return the captured settings
            if self._led_count is not None:
                return {
                    "led_count": self._led_count,
                    "ic_type": self._led_type,
                    "color_order": self._color_order,
                    "segments": self._segments,
                    "direction": self._direction,
                }
            return None
        finally:
            self._pending_led_settings_response = None

    async def set_led_settings(
        self,
        led_count: int,
        led_type: int,
        color_order: int,
        segments: int = 1,
    ) -> bool:
        """Set LED settings for addressable strips.

        Args:
            led_count: LEDs per segment
            led_type: IC type (see LedType enum)
            color_order: RGB ordering (see ColorOrder enum)
            segments: Number of segments (for IC config devices)

        For devices with has_ic_config (Symphony A3+), uses the A3 format
        which includes segment support. IOTBT segment devices use their own
        0xE1 0x08 length command (led_type/color_order are not configurable on
        those). Other devices use the original format.
        """
        if self.is_iotbt_segment:
            # IOTBT segment lamps: the 0xE1 0x08 command is only a live preview; the
            # device persists the value on a separate 0xE0 0x14 "commit" (the app's
            # Save). Send preview then commit. The device may restart to apply the
            # new length, dropping the BLE connection briefly - that's expected and
            # the integration will reconnect on next use. Confirmed against the
            # issue #83 capture and working on the device.
            preview = protocol.build_iotbt_segment_led_settings_command(led_count, segments)
            commit = protocol.build_iotbt_segment_led_commit_command(led_count, segments)
            ok = await self._send_command(preview)
            if ok:
                await asyncio.sleep(0.3)
                ok = await self._send_command(commit)
            if ok:
                self._led_count = led_count
                self._segments = segments
            return ok
        elif self.effect_type == EffectType.ADDRESSABLE_0x53:
            # Ring / FillLight devices: short 0x62 ring command (count + chip + order,
            # single segment). chip_type uses the ring-specific RingLedType numbering.
            packet = protocol.build_ring_led_settings_command(
                led_count, led_type, color_order
            )
        elif self.has_ic_config and self._product_id in SYMPHONY_A2_A9_PRODUCT_IDS:
            # A2-A9: the app writes music points/segments = points/segments when
            # they fit its limits, and otherwise keeps the device's own music
            # layout (reply bytes 8/9). Never read back: ask the device first.
            music = self._symphony_music_layout(led_count, segments)
            if music is None:
                await self.query_led_settings_and_wait(timeout=3.0)
                music = self._symphony_music_layout(led_count, segments)
            if music is None:
                # The app's own fallback when the device reports no layout
                music = (30, 10)
            packet = protocol.build_led_settings_command_a3(
                led_count, segments, led_type, color_order, music[0], music[1]
            )
        elif self.has_ic_config:
            # A3+ format with segment support
            packet = protocol.build_led_settings_command_a3(
                led_count, segments, led_type, color_order
            )
        else:
            # Original format without segments
            packet = protocol.build_led_settings_command(led_count, led_type, color_order)

        if await self._send_command(packet):
            self._led_count = led_count
            self._led_type = led_type
            self._color_order = color_order
            self._segments = segments
            return True
        return False

    def _symphony_music_layout(
        self, led_count: int, segments: int
    ) -> tuple[int, int] | None:
        """Return the music (points, segments) to write with an A2-A9 0x62.

        Source: ZENGGE SymphonySettingForA3.java:190-203 V0() and
        NewSymphonyActivity.java:255-266 N0(): music = points/segments when
        points <= 150, segments <= 64 and points * segments <= 960, otherwise
        the device's music layout from the last reply. None when that is not
        known (never read, or the device reported 0).
        """
        if led_count <= 150 and segments <= 64 and led_count * segments <= 960:
            return led_count, segments
        if self._music_led_count and self._music_segments:
            return self._music_led_count, self._music_segments
        return None

    async def set_color_order(self, color_order: int) -> bool:
        """Set color order for SIMPLE devices (0x33, etc.).

        Args:
            color_order: 1=RGB, 2=GRB, 3=BRG

        Returns:
            True if command was sent successfully
        """
        if not self.has_color_order:
            _LOGGER.warning("Device %s does not support color order configuration", self._name)
            return False

        packet = protocol.build_color_order_command_simple(color_order)

        if await self._send_command(packet):
            self._color_order = color_order
            _LOGGER.debug("Set color order to %d for %s", color_order, self._name)
            return True
        return False

    def _build_effect_command_datadriven(
        self, effect_id: int, speed: int, brightness_pct: int
    ) -> bytes | None:
        """Build effect command using data-driven approach.

        This uses the JSON configuration from the app to build the correct
        command format based on product ID and firmware version.

        Only returns a command if a newer format (scene_data_v2/v3) with
        brightness support is available. Returns None for legacy scene_data
        to allow fallback to protocol-based command.

        Args:
            effect_id: Effect ID (37-56 for SIMPLE effects)
            speed: Speed 0-100
            brightness_pct: Brightness 0-100 percent

        Returns:
            Command bytes wrapped for BLE transport, or None if not available
        """
        if self._product_id is None:
            return None

        # Try to build using data-driven command builder
        try:
            raw_cmd = build_effect_command_datadriven(
                self._product_id,
                self.device_version,
                effect_id,
                speed,
                brightness_pct,
            )
        except Exception as ex:
            # Legacy scene_data has no template - fall back to protocol approach
            _LOGGER.debug(
                "Data-driven effect command not available for product 0x%02X v%d: %s",
                self._product_id, self.device_version, ex
            )
            return None

        if raw_cmd:
            _LOGGER.debug(
                "Data-driven effect command for product 0x%02X, version %d: %s",
                self._product_id,
                self.device_version,
                raw_cmd.hex() if isinstance(raw_cmd, bytes) else raw_cmd,
            )
            # Wrap for BLE transport
            return protocol.wrap_command(raw_cmd, cmd_family=0x0b)

        return None

    def _build_color_command_datadriven(
        self, r: int, g: int, b: int
    ) -> bytes | None:
        """Build color command using data-driven approach.

        Args:
            r, g, b: RGB values 0-255

        Returns:
            Command bytes wrapped for BLE transport, or None if not available
        """
        if self._product_id is None:
            return None

        raw_cmd = build_color_command_datadriven(
            self._product_id,
            self.device_version,
            r, g, b,
        )

        if raw_cmd:
            _LOGGER.debug(
                "Data-driven color command for product 0x%02X: %s",
                self._product_id,
                raw_cmd.hex() if isinstance(raw_cmd, bytes) else raw_cmd,
            )
            # Wrap for BLE transport
            return protocol.wrap_command(raw_cmd, cmd_family=0x0b)

        return None

    async def _set_candle_mode(
        self, speed: int | None = None, brightness: int | None = None
    ) -> bool:
        """Set candle flicker effect mode (0x39 command).

        Used by the has_candle_mode products (0x08, 0x3C, 0x54, 0x5B). The
        issue #24 capture behind the command is from a product 0x08 device.

        Args:
            speed: Flicker speed 0-100 (or None to use the stored speed)
            brightness: Brightness 0-255 (or None to use current)

        Returns:
            True if command was sent successfully
        """
        if not self.has_candle_mode:
            _LOGGER.warning("Device %s does not support candle mode", self._name)
            return False

        # Use the stored speed, including 0 (the slowest setting, which
        # build_candle_command sends as the inverted byte 0x1F)
        if speed is None:
            speed = self._effect_speed

        # Use current or default brightness
        if brightness is None:
            brightness = self._brightness if self._brightness > 0 else 255

        # Get current RGB color or use warm candle color
        if self._rgb:
            r, g, b = self._rgb
        else:
            # Default to warm candle color (orange-yellow)
            r, g, b = 255, 147, 41

        # Convert brightness from 0-255 to 0-100 for protocol
        brightness_pct = max(1, round(brightness * 100 / 255))

        packet = protocol.build_candle_command(r, g, b, speed, brightness_pct)

        _LOGGER.debug(
            "Setting candle mode for %s: rgb=(%d,%d,%d), speed=%d, brightness=%d%%",
            self._name, r, g, b, speed, brightness_pct
        )

        if await self._send_command(packet):
            self._effect = "Candle Mode"
            self._effect_speed = speed
            self._brightness = brightness
            self._notify_callbacks()
            return True
        return False

    async def set_sound_reactive(self, enable: bool, sensitivity: int = None) -> bool:
        """Enable or disable sound reactive mode for devices with built-in microphone.

        When enabled, the device listens to ambient sound and adjusts LED colors
        autonomously based on audio input from its built-in microphone.

        Args:
            enable: True to enable sound reactive mode, False to disable
            sensitivity: Microphone sensitivity 1-100 (None = last known sensitivity, or 50)

        Returns:
            True if command was sent successfully
        """
        if not self.has_builtin_mic:
            _LOGGER.warning("Device %s does not have built-in microphone", self._name)
            return False

        # Use provided sensitivity, or the last known one, or default to 50
        if sensitivity is None:
            sensitivity = self._mic_sensitivity if self._mic_sensitivity else 50
        sensitivity = max(1, min(100, sensitivity))

        # Build the appropriate command based on device type
        if self.mic_command_format == "symphony":
            # Symphony devices (0xA2, 0xA3, 0xA6, 0xA7, 0xA9) use 13-byte command
            # with effect selection, colors, and sensitivity
            # Get current colors or use defaults
            fg_rgb = self._rgb if self._rgb else (255, 0, 0)  # Default red
            bg_rgb = self._bg_rgb if self._bg_rgb else (0, 0, 255)  # Default blue
            # Convert brightness from 0-255 to 0-100
            brightness_pct = max(1, round(self._brightness * 100 / 255)) if self._brightness > 0 else 100

            packet = protocol.build_sound_reactive_symphony(
                enable=enable,
                effect_id=1,  # Default to effect 1
                fg_rgb=fg_rgb,
                bg_rgb=bg_rgb,
                sensitivity=sensitivity,
                brightness=brightness_pct,
            )
            _LOGGER.debug(
                "%s sound reactive mode (symphony) for %s: fg=%s, bg=%s, sensitivity=%d%%, brightness=%d%%",
                "Enabling" if enable else "Disabling", self._name,
                fg_rgb, bg_rgb, sensitivity, brightness_pct
            )
        else:
            # Simple devices (0x08, 0x48) use 5-byte command with sensitivity
            packet = protocol.build_sound_reactive_simple(enable, sensitivity)
            _LOGGER.debug(
                "%s sound reactive mode (simple) for %s: sensitivity=%d%%",
                "Enabling" if enable else "Disabling", self._name, sensitivity
            )

        if await self._send_command(packet):
            if enable:
                self._effect = "Sound Reactive"
                self._mic_sensitivity = sensitivity
            else:
                self._effect = None
            self._notify_callbacks()
            return True
        return False

    def update_from_advertisement(
        self,
        manu_data: dict[int, bytes],
        service_data: dict[str, bytes] | None = None,
        source: str | None = None,
        rssi: int | None = None,
        raw: bytes | None = None,
    ) -> bool:
        """Update state from manufacturer and service advertisement data.

        Parses manufacturer data (state_data bytes 14-24) which includes:
        - Power state (byte 14)
        - Color mode (byte 15-16): RGB, CCT, or Effect
        - RGB color (bytes 18-20 when in RGB mode)
        - Brightness/CCT (bytes 17, 21 when in CCT mode)
        - Effect ID/speed (bytes 16, 18-19 when in effect mode)

        Also parses service data (16 or 29 bytes) which includes:
        - BLE protocol version (byte 3)
        - Firmware version (bytes 12 + 14)
        - LED/hardware version (byte 13)
        - Firmware feature flags (byte 15, bits 0-4)

        Source: protocol_docs/17_device_configuration.md - Service Data Format

        Identity (product ID, versions, flags2) is always taken. State is taken
        only when _advert_state_decision allows it: no live connection, at least
        ADVERT_STATE_IGNORE_AFTER_DISCONNECT_SECONDS after a disconnect and
        ADVERT_STATE_IGNORE_AFTER_COMMAND_SECONDS after our last command, and
        manufacturer data that differs from the last advert applied
        (protocol_docs/02_manufacturer_data.md, issue #166). source, rssi and
        raw are only for the debug line.

        Returns True if state was updated.
        """
        # Parse service data first if available (provides device info)
        if service_data:
            _LOGGER.debug(
                "[%s] Service data UUIDs available: %s",
                self._name, list(service_data.keys())
            )

            sd_bytes = protocol.get_service_data_from_advertisement(service_data)
            if sd_bytes:
                _LOGGER.debug(
                    "[%s] Raw service data (%d bytes): %s",
                    self._name, len(sd_bytes),
                    ' '.join(f'{b:02X}' for b in sd_bytes[:20])  # First 20 bytes
                )
                self._last_service_data = bytes(sd_bytes)
                sd_result = protocol.parse_service_data(sd_bytes)
                if sd_result:
                    # Update device info from service data
                    if sd_result.get("ble_version") is not None:
                        self._ble_version = sd_result["ble_version"]
                    if sd_result.get("led_version") is not None:
                        self._led_version = sd_result["led_version"]
                    if sd_result.get("firmware_ver") is not None:
                        self._firmware_ver = sd_result["firmware_ver"]
                    if sd_result.get("firmware_flag") is not None:
                        self._firmware_flag = sd_result["firmware_flag"]
                    if sd_result.get("firmware_ver_str"):
                        self._fw_version = sd_result["firmware_ver_str"]
                    # Auto-detect Telink vs segment within the 0x5A00 IOTBT family from
                    # the stable flags2 byte (status 0x56 also indicates segment). The
                    # manual override, applied in the is_iotbt_segment property, wins.
                    if sd_result.get("flags2") is not None:
                        self._iotbt_flags2 = sd_result["flags2"]
                    adv_pid = sd_result.get("advertised_product_id")
                    if adv_pid is not None and adv_pid != self._advertised_product_id:
                        self._advertised_product_id = adv_pid
                        # Logged at info because it is the single most useful field
                        # to have in a bug report for these devices, and it is the
                        # one we spent months guessing at from neighbouring bytes.
                        _LOGGER.info(
                            "[%s] Advertised product ID: 0x%02X (%d). Capabilities "
                            "still resolved as product 0x00 for IOTBT devices.",
                            self._name, adv_pid, adv_pid,
                        )
                    if self.is_iotbt:
                        # A listed product ID wins over the flags2 heuristic, so a
                        # later advert cannot flip a known segment product back to
                        # Telink. _is_iotbt_segment also drives effect_type, which
                        # is why the product check is applied here as well as in
                        # the is_iotbt_segment property.
                        seg = (
                            self._advertised_product_id in IOTBT_SEGMENT_PRODUCT_IDS
                            or protocol.is_iotbt_segment_from_flags2(sd_result.get("flags2"))
                            or sd_result.get("sta") == 0x56
                        )
                        if seg != self._is_iotbt_segment:
                            self._is_iotbt_segment = seg
                            _LOGGER.info(
                                "[%s] IOTBT auto-detected as %s (flags2=0x%02X, sta=0x%02X)",
                                self._name, "segment" if seg else "telink",
                                sd_result.get("flags2") or 0, sd_result.get("sta") or 0,
                            )
                    _LOGGER.debug(
                        "[%s] Service data: ble_v=%s, led_v=%s, fw_ver=%s, fw_flag=%s",
                        self._name,
                        self._ble_version,
                        self._led_version,
                        self._firmware_ver,
                        self._firmware_flag,
                    )

        # Fallback for IOTBT devices that advertise ONLY manufacturer data (no
        # service data, so no flags2 to decide from). A 0x5A** company ID (and not
        # the Telink 0x1102) then indicates the segment variant. Only used when
        # flags2 has never been seen; once service-data flags2 is known it is
        # authoritative (handled above) and this must not override it - otherwise a
        # Telink device (flags2 says telink) would be wrongly flipped to segment.
        if self.is_iotbt and self._iotbt_flags2 is None and not self._is_iotbt_segment:
            if protocol.is_iotbt_segment_from_manu_data(manu_data):
                self._is_iotbt_segment = True
                _LOGGER.info(
                    "[%s] IOTBT segment variant assumed (ZengGe company ID in "
                    "manufacturer data, no service-data flags2 seen).",
                    self._name
                )

        result = protocol.parse_manufacturer_data(
            manu_data,
            self._name,
            simple_effects=self.effect_type == EffectType.SIMPLE,
            unified_color=self.uses_color_v2,
            has_service_data=bool(service_data),
        ) if manu_data else None

        changed = False

        # ----- Identity from manufacturer data (always applied) -----
        if result:
            # IOTBT device advertising Format B manufacturer data and no service
            # data: the product ID comes from manufacturer bytes 8-9 instead. Set
            # only for IOTBT names (parse_manufacturer_data reports it only there).
            # Service data, when seen, sets the same field above.
            mf_pid = result.get("advertised_product_id")
            if self.is_iotbt and mf_pid is not None and mf_pid != self._advertised_product_id:
                self._advertised_product_id = mf_pid
                _LOGGER.info(
                    "[%s] Advertised product ID: 0x%02X (%d), from manufacturer "
                    "data (no service data). Capabilities still resolved as "
                    "product 0x00 for IOTBT devices.",
                    self._name, mf_pid, mf_pid,
                )
                # Same rule as the service-data path: a listed segment product is
                # segment. _is_iotbt_segment also drives effect_type.
                if mf_pid in IOTBT_SEGMENT_PRODUCT_IDS and not self._is_iotbt_segment:
                    self._is_iotbt_segment = True

            # Firmware version and BLE version from manufacturer data
            if result.get("fw_version"):
                self._fw_version = result["fw_version"]
            # Also extract BLE version from manufacturer data if not already set from service data
            # BLE version is byte 1 of manufacturer data and indicates firmware capabilities
            if result.get("ble_version") is not None and self._ble_version is None:
                self._ble_version = result["ble_version"]
                _LOGGER.debug(
                    "[%s] BLE version from manufacturer data: %d",
                    self._name, self._ble_version
                )
            # LED version (byte 11 of identity-carrying manufacturer data). With
            # service data present the manufacturer data is state only and the
            # service data has already supplied the value.
            if result.get("led_version") is not None and not service_data:
                self._led_version = result["led_version"]
            # Firmware number and flags, likewise only when the manufacturer data
            # carries identity. Lights that send no service data (0x1D, 0xA3) had
            # no firmware number at all, so the device page showed 0000.
            if not service_data:
                if result.get("firmware_ver") is not None:
                    self._firmware_ver = result["firmware_ver"]
                if result.get("firmware_flag") is not None:
                    self._firmware_flag = result["firmware_flag"]

        # BLE v6+ state-only manufacturer data: the apps build an EA 81 frame
        # from it and parse it like a notification (protocol.advert_v2_state).
        v2_frame = None
        v2_state = protocol.advert_v2_state(manu_data, bool(service_data), self._ble_version)
        if v2_state is not None:
            v2_frame = protocol.build_advert_state_frame(
                v2_state,
                self._advertised_product_id or self._product_id or 0,
                self._led_version or 0,
            )

        has_state = v2_frame is not None or bool(
            result and (result.get("power_state") is not None or result.get("color_mode"))
        )
        state_key = self._advert_state_key(manu_data)
        decision = self._advert_state_decision(has_state, state_key)
        self._log_advert(
            decision, manu_data, service_data, result, v2_frame, source, rssi, raw,
        )
        if decision != ADVERT_DECISION_APPLIED:
            return False
        self._last_advert_state = state_key

        # ----- State from manufacturer data (only when the rules above allow) -----
        if result:
            changed = self._apply_advert_result(result)

        if v2_frame is not None:
            # Called directly, not through _handle_state_frame: the own-command
            # drop and the settle hold are for notifications, and this is not a
            # reply to a state query. Notifies the callbacks itself.
            self._parse_device_state2_response(v2_frame, from_advert=True)
            changed = True
        elif changed:
            self._notify_callbacks()

        return changed

    @property
    def has_live_connection(self) -> bool:
        """Return True while HA is connected to the light or connecting to it."""
        if self._client is not None and self._client.is_connected:
            return True
        return self._connect_lock.locked()

    @staticmethod
    def _advert_state_key(manu_data: dict[int, bytes] | None) -> bytes | None:
        """Return the bytes that identify an advert's state (its manufacturer data).

        The status byte and the state bytes are both in the manufacturer data,
        and the rest of it (MAC, product ID, versions) does not change, so the
        whole of it stands in for the app's (status, state) comparison
        (BleDeviceManagerServer.java:226, 1359-1364).
        """
        if not manu_data:
            return None
        return b"".join(
            cid.to_bytes(2, "big") + bytes(data) for cid, data in sorted(manu_data.items())
        )

    def _advert_state_decision(self, has_state: bool, state_key: bytes | None) -> str:
        """Decide whether an advert's state may be applied.

        Returns ADVERT_DECISION_APPLIED or a "skipped (...)" reason. Identity
        fields (product ID, versions, flags2) are applied whatever this says.
        """
        if not has_state or state_key is None:
            return "skipped (no state in packet)"
        if self.has_live_connection:
            return "skipped (connected)"
        now = time.monotonic()
        since_disconnect = now - self._last_disconnect_time
        if since_disconnect < ADVERT_STATE_IGNORE_AFTER_DISCONNECT_SECONDS:
            return f"skipped ({since_disconnect:.0f} s after disconnect)"
        since_command = now - self._last_command_time
        if since_command < ADVERT_STATE_IGNORE_AFTER_COMMAND_SECONDS:
            return f"skipped ({since_command:.0f} s after our last command)"
        if state_key == self._last_advert_state:
            return "skipped (same as last)"
        return ADVERT_DECISION_APPLIED

    def _log_advert(
        self,
        decision: str,
        manu_data: dict[int, bytes] | None,
        service_data: dict[str, bytes] | None,
        result: dict | None,
        v2_frame: bytes | None,
        source: str | None,
        rssi: int | None,
        raw: bytes | None,
    ) -> None:
        """Write one debug line per advert: raw data, decoded state, decision.

        For "turn on debug, change the light with the remote, send the log".
        Identical raw bytes with the same decision are logged at most once per
        ADVERT_LOG_REPEAT_SECONDS, since several proxies relay every advert.
        """
        if not _LOGGER.isEnabledFor(logging.DEBUG):
            return
        manu_hex = {f"0x{k:04X}": bytes(v).hex() for k, v in (manu_data or {}).items()}
        svc_hex = {k: bytes(v).hex() for k, v in (service_data or {}).items()}
        now = time.monotonic()
        key = (bytes(raw) if raw else repr((manu_hex, svc_hex)), decision)
        last = self._advert_log_times.get(key)
        if last is not None and now - last < ADVERT_LOG_REPEAT_SECONDS:
            return
        self._advert_log_times = {
            k: t for k, t in self._advert_log_times.items()
            if now - t < ADVERT_LOG_REPEAT_SECONDS
        }
        self._advert_log_times[key] = now

        fields = protocol.advert_v2_fields(v2_frame) if v2_frame is not None else None
        if fields is not None:
            decoded = (
                f"power=0x{fields['power']:02X} mode=0x{fields['mode']:02X} "
                f"fx=0x{fields['fx']:02X} speed={fields['speed']} "
                f"hue={fields['hue']} sat={fields['saturation']} V={fields['value']} "
                f"cct={fields['cct']} cctV={fields['cct_value']}"
            )
        elif result:
            decoded = (
                f"power={result.get('power_state')} mode={result.get('color_mode')} "
                f"fx={result.get('effect_id')} speed={result.get('effect_speed')} "
                f"rgb={result.get('rgb')} V%={result.get('brightness_percent')} "
                f"cct%={result.get('color_temp_percent')} ({result.get('format', 'format_b')})"
            )
        else:
            decoded = "none"
        _LOGGER.debug(
            "[%s] Advert via %s (rssi %s): ble_v=%s manu=%s svc=%s raw=%s state: %s -> %s",
            self._name, source, rssi, self._ble_version, manu_hex, svc_hex,
            bytes(raw).hex() if raw else None, decoded, decision,
        )

    def _apply_advert_result(self, result: dict) -> bool:
        """Apply the state fields parse_manufacturer_data read from an advert.

        Returns True if anything changed. Does not notify the callbacks.
        """
        changed = False

        # Power state
        if result.get("power_state") is not None:
            if self._is_on != result["power_state"]:
                self._is_on = result["power_state"]
                changed = True

        # Color mode and associated values
        color_mode = result.get("color_mode")

        # Fixed-white devices: the advert's mode decides white vs colour/effect
        if self.has_fixed_white and color_mode in ("rgb", "cct", "effect"):
            new_white = color_mode == "cct"
            if self._white_mode != new_white:
                self._white_mode = new_white
                changed = True

        if color_mode == "rgb":
            # RGB mode - update RGB color
            rgb = result.get("rgb")
            if rgb:
                # Device returns RGB pre-scaled by brightness. Extract H, S, V
                # then reconstruct "pure" color at full brightness for the color picker.
                r, g, b = rgb
                h, s, v = protocol.rgb_to_hsv(r, g, b)
                # v is 0-100, convert to 0-255 for brightness
                new_brightness = int(v * 255 / 100)
                # Reconstruct pure RGB at V=100 (full brightness) for color picker
                if v > 0:
                    pure_r, pure_g, pure_b = protocol.hsv_to_rgb(h, s, 100)
                    pure_rgb = (pure_r, pure_g, pure_b)
                else:
                    pure_rgb = rgb

                # The device is showing a solid colour, so any effect we think
                # is running has ended. Clear it even when the colour itself
                # has not changed, otherwise a stale effect keeps the colour
                # picker hidden and makes brightness re-trigger the effect.
                if self._effect is not None:
                    self._effect = None
                    changed = True

                if pure_rgb != self._rgb or new_brightness != self._brightness:
                    self._rgb = pure_rgb
                    self._brightness = new_brightness
                    self._color_temp_kelvin = None  # Clear CCT when in RGB mode
                    changed = True
                    _LOGGER.debug("Advertisement updated RGB: device_rgb=(%d,%d,%d), pure_rgb=%s, brightness=%d (HSV v=%d)",
                                  r, g, b, self._rgb, self._brightness, v)

        elif color_mode == "cct":
            # CCT/White mode - update color temperature
            temp_pct = result.get("color_temp_percent")
            bright_pct = result.get("brightness_percent")
            white_kelvin = result.get("white_kelvin")
            white_brightness = result.get("white_brightness")

            if white_kelvin is not None and white_brightness is not None:
                # RGBCW bulb (issue #106): already in kelvin and 0-255, the
                # same values the 0x81 reply gives, so the two never disagree
                if self._color_temp_kelvin != white_kelvin:
                    self._color_temp_kelvin = white_kelvin
                    changed = True
                if self._brightness != white_brightness:
                    self._brightness = white_brightness
                    changed = True
                # Clear a stale colour or effect even when the values match
                if self._rgb is not None or self._effect is not None:
                    changed = True
                temp_pct = bright_pct = None

            if temp_pct is not None and not self.has_fixed_white:
                # Convert percent to Kelvin
                # Per working old code: 0% = warm/2700K, 100% = cool/6500K
                new_kelvin = int(MIN_KELVIN + temp_pct * (MAX_KELVIN - MIN_KELVIN) / 100)
                if self._color_temp_kelvin != new_kelvin:
                    self._color_temp_kelvin = new_kelvin
                    changed = True

            if bright_pct is not None:
                # Use product_id-based conversion for proper value scaling
                new_brightness = convert_brightness_from_adv(bright_pct, self._product_id)
                if self._brightness != new_brightness:
                    self._brightness = new_brightness
                    changed = True

            if changed:
                self._rgb = None  # Clear RGB when in CCT mode
                self._effect = None  # Clear effect when in CCT mode
                _LOGGER.debug("Advertisement updated CCT: %dK, brightness: %d",
                              self._color_temp_kelvin, self._brightness)

        elif color_mode == "effect":
            # Effect mode - update effect and speed
            effect_id = result.get("effect_id")
            effect_speed = result.get("effect_speed")
            bright_pct = result.get("brightness_percent")

            if effect_id is not None:
                if self.effect_type == EffectType.SYMPHONY and self.has_ic_config:
                    # Mode 0x25 is Function Mode (the 0x42 effects). Settled
                    # (static) effects come as mode 0x61 and are handled by the
                    # "settled" branch below. _effect_id_to_name tries the
                    # settled names first for ids 1-10, so an advert for
                    # "Effect 5" read as "Static Effect 5", and the next colour
                    # change went out as a 0x41 static-effect recolour (seen on
                    # 0xA3, 2 Dec 2026). Same lookup as the 0x81 reply path.
                    from .const import SYMPHONY_EFFECTS
                    effect_name = SYMPHONY_EFFECTS.get(effect_id)
                else:
                    effect_name = self._effect_id_to_name(effect_id)
                if effect_name and self._effect != effect_name:
                    self._effect = effect_name
                    changed = True
                elif effect_name is None:
                    # Unknown effect ID - log but don't clear effect state
                    _LOGGER.debug("Unknown effect ID %d for effect_type %s",
                                  effect_id, self.effect_type.name)

            if effect_speed is not None:
                # SIMPLE products echo the byte the effect command sent, so
                # decode with the same scale as the send path and the 0x81
                # reply: the inverted 1-31 byte unless the firmware takes
                # scene_data_v3 (E0 02, 0-100). convert_speed_from_adv() only
                # inverts for INVERTED_SPEED_PRODUCT_IDS, which read 80% on a
                # 0x06 at LED v2 (byte 0x07) back as 7%.
                if self.simple_effect_speed_inverted:
                    new_speed = convert_speed_from_inverted_31(effect_speed)
                else:
                    # Everything else: product_id-based scaling (inverted for
                    # INVERTED_SPEED_PRODUCT_IDS, otherwise 0-100)
                    new_speed = convert_speed_from_adv(effect_speed, self._product_id)
                if self._effect_speed != new_speed:
                    self._effect_speed = new_speed
                    changed = True

            if bright_pct is not None:
                # Use product_id-based conversion for proper value scaling
                new_brightness = convert_brightness_from_adv(bright_pct, self._product_id)
                if self._brightness != new_brightness:
                    self._brightness = new_brightness
                    changed = True

            if changed:
                _LOGGER.debug("Advertisement updated effect: %s, speed: %d, brightness: %d",
                              self._effect, self._effect_speed, self._brightness)

        elif color_mode == "settled":
            # Settled Mode effect (Symphony devices has_ic_config)
            # This is mode_type=0x61 with sub_mode=1-10
            effect_id = result.get("effect_id")
            effect_speed = result.get("effect_speed")
            rgb = result.get("rgb")

            if effect_id is not None:
                from .const import SYMPHONY_SETTLED_EFFECTS
                effect_name = SYMPHONY_SETTLED_EFFECTS.get(effect_id)
                if effect_name and self._effect != effect_name:
                    self._effect = effect_name
                    changed = True

            if effect_speed is not None:
                new_speed = convert_speed_from_adv(effect_speed, self._product_id)
                if self._effect_speed != new_speed:
                    self._effect_speed = new_speed
                    changed = True

            if rgb:
                # Extract RGB and brightness via HSV
                r, g, b = rgb
                h, s, v = protocol.rgb_to_hsv(r, g, b)
                brightness = round(v * 255 / 100)
                if brightness == 0 and (r > 0 or g > 0 or b > 0):
                    brightness = 1

                # Reconstruct pure RGB at full brightness
                max_rgb = max(r, g, b)
                if max_rgb > 0:
                    scale = 255 / max_rgb
                    pure_r = min(255, int(round(r * scale)))
                    pure_g = min(255, int(round(g * scale)))
                    pure_b = min(255, int(round(b * scale)))
                    pure_rgb = (pure_r, pure_g, pure_b)
                else:
                    pure_rgb = (r, g, b)

                if self._rgb != pure_rgb:
                    self._rgb = pure_rgb
                    changed = True
                if self._brightness != brightness:
                    self._brightness = brightness
                    changed = True

            if changed:
                _LOGGER.debug(
                    "Advertisement updated Settled effect: %s, rgb=%s, speed=%d, brightness=%d",
                    self._effect, self._rgb, self._effect_speed, self._brightness
                )

        elif color_mode == "sound_reactive" and self.has_builtin_mic:
            # Sound reactive mode (built-in microphone). Only on products with
            # a mic, as on the 0x81 reply path and in the effect list (audit
            # item music-07); elsewhere the mode byte means something else.
            # Byte 17 is SENSITIVITY - shown on the speed slider while this mode runs
            # RGB from bytes 18-20 is real-time color (changes with sound)
            effect_speed = result.get("effect_speed")  # Sensitivity as 0-100%
            rgb = result.get("rgb")

            # Set effect to Sound Reactive
            if self._effect != "Sound Reactive":
                self._effect = "Sound Reactive"
                changed = True

            # Sensitivity is a raw 0-100 value (the app sends and reads it with
            # no rescale). It must not go through convert_speed_from_adv(): on
            # 0x08 / 0x3C that applies the inverted 1-31 effect-speed decode and
            # turns anything above 30 into 1%.
            if effect_speed is not None:
                new_sensitivity = max(0, min(100, effect_speed))
                if self._mic_sensitivity != new_sensitivity:
                    self._mic_sensitivity = new_sensitivity
                    changed = True

            if changed:
                _LOGGER.debug("Advertisement updated sound reactive: sensitivity=%s%%",
                              self._mic_sensitivity)

        return changed

    async def _query_state_and_wait(self, timeout: float = 3.0) -> dict | None:
        """Send state query and wait for response.

        Args:
            timeout: Maximum seconds to wait for response

        Returns:
            Parsed state response dict, or None if timeout/error
        """
        self._pending_state_response = asyncio.Event()
        self._last_state_response = None

        try:
            if self.is_iotbt:
                # IOTBT devices use 0xEA 0x81 query format (firmware >= 11)
                packet = protocol.build_iotbt_state_query()
            else:
                packet = protocol.build_state_query()
            if not await self._send_command(packet, is_query=True):
                return None

            # Wait for response
            try:
                await asyncio.wait_for(
                    self._pending_state_response.wait(),
                    timeout=timeout
                )
                return self._last_state_response
            except asyncio.TimeoutError:
                _LOGGER.debug("State query timeout for %s", self._name)
                return None
        finally:
            self._pending_state_response = None

    async def probe_capabilities(self) -> dict:
        """Probe device capabilities by testing each channel.

        For unknown devices or stub classes, actively probe to detect
        which channels (RGB, WW, CW) are supported.

        Source: protocol_docs/04_device_identification_capabilities.md
        "State-Based Capability Detection" section

        Returns:
            Dict with detected capabilities (has_rgb, has_ww, has_cw)
        """
        _LOGGER.info("Probing capabilities for %s (product_id=0x%02X)",
                     self._name, self._product_id or 0)

        # Start with unknown capabilities, but PRESERVE effect_type if already known
        # from product_id lookup (don't overwrite ADDRESSABLE_0x53 with SYMPHONY!)
        # By NOT including effect_type in detected, the update() won't overwrite it.
        detected = {
            "has_rgb": False,
            "has_ww": False,
            "has_cw": False,
        }

        try:
            # Step 1: Query initial state to get baseline
            initial_state = await self._query_state_and_wait()
            if not initial_state:
                _LOGGER.warning("No state response during probe - device may not support state queries")
                # Fall back to defaults for unknown device
                detected["has_rgb"] = True
                detected["has_ww"] = True
                detected["has_cw"] = True
                self._capabilities.update(detected)
                return detected

            # Save original values to restore
            original_r = initial_state.get("r", 0)
            original_g = initial_state.get("g", 0)
            original_b = initial_state.get("b", 0)
            original_ww = initial_state.get("ww", 0)
            original_cw = initial_state.get("cw", 0)

            # Step 2: Test RGB by setting red to 0x32 (50)
            _LOGGER.debug("Testing RGB capability...")
            test_cmd = protocol.build_color_command_0x31(0x32, 0, 0, 0, 0)
            if await self._send_command(test_cmd):
                await asyncio.sleep(0.3)  # Give device time to apply
                state = await self._query_state_and_wait()
                if state and state.get("r", 0) >= 0x30:  # Allow some tolerance
                    detected["has_rgb"] = True
                    _LOGGER.debug("RGB capability detected")

            # Step 3: Test WW by setting to 0x32
            _LOGGER.debug("Testing WW capability...")
            test_cmd = protocol.build_color_command_0x31(0, 0, 0, 0x32, 0)
            if await self._send_command(test_cmd):
                await asyncio.sleep(0.3)
                state = await self._query_state_and_wait()
                if state and state.get("ww", 0) >= 0x30:
                    detected["has_ww"] = True
                    _LOGGER.debug("WW capability detected")

            # Step 4: Test CW by setting to 0x32
            _LOGGER.debug("Testing CW capability...")
            test_cmd = protocol.build_color_command_0x31(0, 0, 0, 0, 0x32)
            if await self._send_command(test_cmd):
                await asyncio.sleep(0.3)
                state = await self._query_state_and_wait()
                if state and state.get("cw", 0) >= 0x30:
                    detected["has_cw"] = True
                    _LOGGER.debug("CW capability detected")

            # Step 5: Restore original state, with the same 0x31 family the
            # tests above used (the white case already does). The device
            # answered those 0x31 frames, so it is known to take them, which is
            # not true of 3B A1. 0x31 also puts back the exact channel levels
            # read from the state reply, where 3B A1 at V=100 would not.
            _LOGGER.debug("Restoring original state...")
            if detected["has_rgb"] and (original_r or original_g or original_b):
                restore_cmd = protocol.build_color_command_0x31(
                    original_r, original_g, original_b, original_ww, original_cw
                )
                await self._send_command(restore_cmd)
            elif detected["has_ww"] or detected["has_cw"]:
                restore_cmd = protocol.build_white_command(original_ww, original_cw)
                await self._send_command(restore_cmd)

            _LOGGER.info("Probing complete for %s: RGB=%s, WW=%s, CW=%s",
                         self._name, detected["has_rgb"], detected["has_ww"], detected["has_cw"])

        except Exception as ex:
            _LOGGER.error("Error during capability probing: %s", ex)
            # Fall back to defaults
            detected["has_rgb"] = True
            detected["has_ww"] = True
            detected["has_cw"] = True

        # Update cached capabilities
        self._capabilities.update(detected)
        self._capabilities["needs_probing"] = False
        self._capabilities["probed"] = True

        # Log final capabilities summary
        _LOGGER.info(
            "Final capabilities for %s: has_rgb=%s, has_ww=%s, has_cw=%s, "
            "effect_type=%s, probed=%s",
            self._name,
            self._capabilities.get("has_rgb"),
            self._capabilities.get("has_ww"),
            self._capabilities.get("has_cw"),
            self._capabilities.get("effect_type"),
            self._capabilities.get("probed"),
        )

        return detected

    async def stop(self) -> None:
        """Stop the device and clean up."""
        self._stopping = True
        if self._keepalive_task and not self._keepalive_task.done():
            self._keepalive_task.cancel()
        self._keepalive_task = None
        if self._disconnect_timer:
            self._disconnect_timer.cancel()
            self._disconnect_timer = None

        await self._disconnect()
        if self._availability_timer:
            self._availability_timer.cancel()
            self._availability_timer = None
        self._callbacks.clear()
