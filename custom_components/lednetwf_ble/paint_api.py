"""Paint card support: serve the card, store the pictures, websocket commands.

The paint card (frontend/lednetwf-paint-card.js) shows the picture of a
segment-family lamp and sends changes over the websocket:

- lednetwf_ble/paint/subscribe {entity_id}: the picture now and after every
  change, as {supported, led_count, pixels: [[led, hue, sat, value], ...],
  pattern, motion: {name, reverse, density, speed}, motions,
  directional_motions, uses_density}. pattern is the picture as a pattern
  string (pattern.py), for the card's Copy pattern button.
- lednetwf_ble/paint/update {entity_id, pixels, pattern, replace, full, motion}:
  apply changes ([led, hue, sat, value], value 0 turns the LED off) or a
  pattern string (replaces the whole picture), and motion settings (any of
  name, reverse, density, speed), and send them.

The lamp cannot report its picture, so pictures and motion settings are
stored per light address and survive a restart.
"""
from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from . import paint, pattern
from .protocol import IOTBT_SEGMENT_PAINT_MAX_LEDS, SYMPHONY_PAINT_MAX_LEDS
from .const import DOMAIN
from .device import LEDNetWFDevice

_LOGGER = logging.getLogger(__name__)

CARD_FILE = Path(__file__).parent / "frontend" / "lednetwf-paint-card.js"
CARD_URL = f"/{DOMAIN}/lednetwf-paint-card.js"
STORAGE_KEY = f"{DOMAIN}.paint"
STORAGE_VERSION = 1
SAVE_DELAY_SECONDS = 10
DATA_PAINT = f"{DOMAIN}_paint"


class _PaintData:
    """The stored pictures: {address: {"pixels": [[led, hue, sat, value], ...], "motion": {...}}}.

    Also the paint card subscriptions, per light address. They are kept here
    and not on the device: reloading the config entry makes a new
    LEDNetWFDevice, and an open card must follow it.
    """

    def __init__(self, store: Store, pictures: dict[str, Any]) -> None:
        self.store = store
        self.pictures = pictures
        self.subscribers: dict[str, list[Callable[[LEDNetWFDevice], None]]] = {}
        self.card_registered = False
        # Addresses with a paint-card LED count query running (one at a time)
        self.querying: set[str] = set()

    @callback
    def forget(self, address: str) -> None:
        """Drop the stored picture of a deleted light."""
        if self.pictures.pop(address, None) is not None:
            self.store.async_delay_save(lambda: self.pictures, SAVE_DELAY_SECONDS)

    @callback
    def save(self, device: LEDNetWFDevice) -> None:
        self.pictures[device.address] = {
            "pixels": paint.pixels_to_list(device.paint_pixels),
            "motion": device.paint_motion.to_dict(),
        }
        self.store.async_delay_save(lambda: self.pictures, SAVE_DELAY_SECONDS)

    @callback
    def changed(self, device: LEDNetWFDevice) -> None:
        """The picture of device changed: store it and tell the open cards."""
        self.save(device)
        for subscriber in list(self.subscribers.get(device.address, ())):
            try:
                subscriber(device)
            except Exception:  # noqa: BLE001 - one card must not stop the others
                _LOGGER.exception("Error in paint card subscription")

    @callback
    def subscribe(
        self, address: str, subscriber: Callable[[LEDNetWFDevice], None]
    ) -> Callable[[], None]:
        """Call subscriber with the device after every picture change. Returns the remove function."""
        self.subscribers.setdefault(address, []).append(subscriber)

        @callback
        def remove() -> None:
            subscribers = self.subscribers.get(address, [])
            if subscriber in subscribers:
                subscribers.remove(subscriber)
            if not subscribers:
                self.subscribers.pop(address, None)

        return remove


async def async_setup_paint(hass: HomeAssistant) -> None:
    """Load the stored pictures, serve the card and register the commands."""
    store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    try:
        stored = await store.async_load()
    except Exception:  # noqa: BLE001 - the lights must load without stored pictures
        # For example a storage version from a later release after a
        # downgrade. HA already moves a corrupt file aside by itself.
        _LOGGER.exception("Could not load the stored paint pictures; starting empty")
        stored = None
    hass.data[DATA_PAINT] = _PaintData(store, stored if isinstance(stored, dict) else {})
    websocket_api.async_register_command(hass, ws_paint_subscribe)
    websocket_api.async_register_command(hass, ws_paint_update)
    # The card is served and loaded on dashboards only once a light that can
    # paint is set up (async_attach_device: segment lamps, FillLight, the
    # 0xA3 family), so installs without one never load it.


async def _async_register_card_once(hass: HomeAssistant, data: _PaintData) -> None:
    if data.card_registered:
        return
    data.card_registered = True
    try:
        await _async_register_card(hass)
    except Exception:  # noqa: BLE001 - the lights must work without the card
        _LOGGER.exception("Could not register the paint card")


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the card and load it on every dashboard (no manual resource needed)."""
    content = await hass.async_add_executor_job(CARD_FILE.read_bytes)
    version = hashlib.sha1(content, usedforsecurity=False).hexdigest()[:10]
    try:
        from homeassistant.components.http import StaticPathConfig
    except ImportError:  # Home Assistant before 2024.7
        hass.http.register_static_path(CARD_URL, str(CARD_FILE), cache_headers=False)
    else:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(CARD_FILE), False)]
        )
    # The query string changes with the file, so browsers fetch a new version.
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")


@callback
def async_attach_device(hass: HomeAssistant, device: LEDNetWFDevice) -> Callable[[], None]:
    """Give a device its stored picture and store its changes. Returns the detach function."""
    data: _PaintData | None = hass.data.get(DATA_PAINT)
    if data is None:
        return lambda: None
    if device.supports_paint and not data.card_registered:
        hass.async_create_task(_async_register_card_once(hass, data))
    stored = data.pictures.get(device.address)
    if isinstance(stored, dict):
        try:
            device.restore_paint(
                paint.pixels_from_list(stored.get("pixels") or []),
                paint.Motion.from_dict(stored.get("motion")),
            )
        except Exception:  # noqa: BLE001 - a bad stored picture must not stop the light loading
            _LOGGER.exception("%s: could not restore the stored paint picture", device.name)
    return device.add_paint_listener(lambda: data.changed(device))


@callback
def async_forget_device(hass: HomeAssistant, address: str) -> None:
    """Drop the stored picture of a deleted light."""
    data: _PaintData | None = hass.data.get(DATA_PAINT)
    if data is not None:
        data.forget(address)


ERR_NOT_READY = "not_ready"


def _device_for_entity(hass: HomeAssistant, entity_id: str) -> LEDNetWFDevice | None:
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None or entry.platform != DOMAIN or entry.config_entry_id is None:
        return None
    device = hass.data.get(DOMAIN, {}).get(entry.config_entry_id)
    return device if isinstance(device, LEDNetWFDevice) else None


@callback
def _send_lookup_error(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Explain why entity_id has no device: not ours, or set up later."""
    entity_id = msg["entity_id"]
    entry = er.async_get(hass).async_get(entity_id)
    if entry is not None and entry.platform == DOMAIN:
        # async_setup_entry waits for the first advert (ConfigEntryNotReady).
        # A lamp that holds a connection to another app does not advertise.
        connection.send_error(
            msg["id"], ERR_NOT_READY,
            f"{entity_id} is not set up yet: Home Assistant has not seen the light "
            "over Bluetooth. The light takes one connection at a time; close other "
            "apps that are connected to it.",
        )
    else:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, f"{entity_id} is not a LEDnetWF BLE light"
        )


@callback
def _allowed(
    connection: websocket_api.ActiveConnection, msg: dict[str, Any], policy: str
) -> bool:
    """Apply the user's entity permissions, as HA's own services do.

    Websocket commands bypass the permission check that service calls get, so
    without this a non-admin user limited to other entities could read or
    paint this light. Sends the error and returns False when not allowed.
    """
    if connection.user.permissions.check_entity(msg["entity_id"], policy):
        return True
    connection.send_error(
        msg["id"], websocket_api.ERR_UNAUTHORIZED,
        f"Not allowed to {'control' if policy == POLICY_CONTROL else 'read'} {msg['entity_id']}",
    )
    return False


def _picture(device: LEDNetWFDevice) -> dict[str, Any]:
    pixels = device.paint_pixels
    # The light's own motion list, where the device has one (light types with
    # other motions); else the segment lamp's.
    motions = getattr(device, "paint_motion_names", None)
    directional = getattr(device, "paint_directional_motions", None)
    uses_density = getattr(device, "paint_uses_density", True)
    return {
        "supported": device.supports_paint,
        "led_count": device.paint_led_count,
        "pixels": paint.pixels_to_list(pixels),
        "pattern": pattern.format_pattern(pixels, device.paint_led_count or max(pixels, default=0)),
        "motion": device.paint_motion.to_dict(),
        "motions": list(motions) if motions is not None else list(paint.MOTIONS),
        "directional_motions": sorted(
            directional if directional is not None else paint.DIRECTIONAL_MOTIONS
        ),
        "uses_density": bool(uses_density),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/paint/subscribe",
        vol.Required("entity_id"): str,
    }
)
@callback
def ws_paint_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the picture now and after every change.

    The subscription follows the light's address, so it keeps working when
    the config entry is reloaded and a new device object takes over.
    """
    if not _allowed(connection, msg, POLICY_READ):
        return
    device = _device_for_entity(hass, msg["entity_id"])
    data: _PaintData | None = hass.data.get(DATA_PAINT)
    if device is None or data is None:
        _send_lookup_error(hass, connection, msg)
        return

    @callback
    def forward(current: LEDNetWFDevice) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], _picture(current)))

    connection.subscriptions[msg["id"]] = data.subscribe(device.address, forward)
    connection.send_result(msg["id"])
    forward(device)

    if device.supports_paint and device.paint_led_count is None and device.address not in data.querying:
        # The card cannot draw the LEDs without the count: ask the light. One
        # query per light at a time, under command_lock: the device keeps a
        # single pending state reply, so overlapping queries time out.
        data.querying.add(device.address)

        async def _query() -> None:
            try:
                async with device.command_lock:
                    await device.async_ensure_paint_led_count()
            except Exception as err:  # noqa: BLE001 - logged, the card shows the wait
                _LOGGER.debug("%s: state query for the paint card failed: %s", device.name, err)
            finally:
                data.querying.discard(device.address)
            if msg["id"] in connection.subscriptions:
                # The entry may have been reloaded meanwhile
                forward(_device_for_entity(hass, msg["entity_id"]) or device)

        hass.async_create_task(_query())


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/paint/update",
        vol.Required("entity_id"): str,
        # At most one entry per LED the paint command can carry
        # (the largest any paint protocol carries; checked against the
        # light's own LED count in the handler)
        vol.Optional("pixels", default=[]): vol.All(
            [list], vol.Length(max=max(IOTBT_SEGMENT_PAINT_MAX_LEDS, SYMPHONY_PAINT_MAX_LEDS))
        ),
        # A pattern string (pattern.py) instead of pixels: replaces the picture
        # (room for the longest lamp with every LED a different colour)
        vol.Optional("pattern"): vol.All(str, vol.Length(max=pattern.MAX_PATTERN_LENGTH)),
        vol.Optional("replace", default=False): bool,
        vol.Optional("full", default=False): bool,
        vol.Optional("motion"): {
            # Checked by Motion.updated: the light's own motion list may differ
            vol.Optional("name"): str,
            vol.Optional("reverse"): bool,
            vol.Optional("density"): vol.All(int, vol.Range(min=1, max=100)),
            vol.Optional("speed"): vol.All(int, vol.Range(min=1, max=100)),
        },
    }
)
@websocket_api.async_response
async def ws_paint_update(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Apply changes from the card and send them to the light."""
    if not _allowed(connection, msg, POLICY_CONTROL):
        return
    device = _device_for_entity(hass, msg["entity_id"])
    if device is None:
        _send_lookup_error(hass, connection, msg)
        return
    if not device.supports_paint:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_SUPPORTED,
            f"{msg['entity_id']} does not support painting LEDs",
        )
        return
    if "pattern" in msg and msg["pixels"]:
        connection.send_error(
            msg["id"], websocket_api.ERR_INVALID_FORMAT, "Send pixels or a pattern, not both"
        )
        return
    try:
        async with device.command_lock:
            led_count = await device.async_ensure_paint_led_count()
            if not led_count:
                connection.send_error(
                    msg["id"], "led_count_unknown", "The LED count of the light is not known yet"
                )
                return
            replace = msg["replace"]
            try:
                if "pattern" in msg:
                    changes = pattern.parse_pattern(msg["pattern"], led_count)
                    replace = True
                else:
                    changes = paint.changes_from_list(msg["pixels"], led_count)
                motion = device.updated_paint_motion(msg["motion"]) if "motion" in msg else None
            except ValueError as err:
                connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))
                return
            ok = await device.paint_leds(
                changes, full=msg["full"], replace=replace, motion=motion
            )
    except Exception as err:  # noqa: BLE001 - reported to the card
        _LOGGER.debug("%s: paint update failed: %s", device.name, err)
        ok = False
    if ok:
        connection.send_result(msg["id"])
    else:
        connection.send_error(msg["id"], "send_failed", f"Could not send the picture to {device.name}")
