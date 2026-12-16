"""Modules: features that read something a house may or may not have.

Each one is a folder in /config/glados_modules (local.py), installed from the
marketplace on her page (market.py) or written by hand. Each has its own on/off switch
on her device and, when it has any, its own settings on her page. A module is offered
only when what it reads is in the house. Modules use the same interface as outside
add-ons (addon.py).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
import logging

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.util.hass_dict import HassKey

from ..addon import Addon, async_register_addon

_LOGGER = logging.getLogger(__name__)

RETRY = timedelta(minutes=1)  # for a module whose sensors aren't there (yet)


@dataclass(frozen=True)
class Module:
    key: str
    name: str
    what: str  # one line for her panel: what it does
    available: Callable[[HomeAssistant], bool]
    addon: Callable[[HomeAssistant], Addon]


# Built-in modules: none. Every module is installed from the marketplace (or written in
# /config/glados_modules), so GLaDOS herself depends on nothing a house may not have.
MODULES: list[Callable[[], Module]] = []
MODULE_KEYS: tuple[str, ...] = ()
_LOCAL: HassKey[list[Module]] = HassKey("glados_local_module_list")


def all_modules(hass: HomeAssistant | None = None) -> list[Module]:
    """The built-in modules, and with hass, the ones loaded from /config/glados_modules."""
    return [make() for make in MODULES] + (list(hass.data.get(_LOCAL, [])) if hass else [])


def is_module(hass: HomeAssistant, key: str) -> bool:
    return key in MODULE_KEYS or any(m.key == key for m in hass.data.get(_LOCAL, []))


async def async_setup_modules(hass: HomeAssistant, options: dict | None = None) -> CALLBACK_TYPE:
    """Register every module whose integration is here, built in or local. Returns the
    undo for unload. A module that fails is left out (and listed as broken).

    After a restart the sensors a module reads can come later than she does, some only
    after hours: a module that has nothing to read yet is tried again once Home Assistant
    has started, and every minute after that."""
    from .local import ERRORS, async_load

    hass.data[_LOCAL] = await async_load(hass, set(MODULE_KEYS))
    from .moved import check
    check(hass, options or {})
    undo: list[CALLBACK_TYPE] = []
    waiting = all_modules(hass)

    @callback
    def start_available(_now: object = None) -> None:
        for module in list(waiting):
            try:
                if not module.available(hass):
                    continue
                waiting.remove(module)
                undo.append(async_register_addon(hass, module.addon(hass)))
            except Exception as err:  # noqa: BLE001 - a module never stops her
                if module in waiting:
                    waiting.remove(module)
                _LOGGER.exception("GLaDOS module %s failed to start", module.key)
                hass.data.setdefault(ERRORS, {})[module.key] = f"failed to start: {err}"

    start_available()
    if waiting:
        undo.append(async_at_started(hass, start_available))
        undo.append(async_track_time_interval(hass, start_available, RETRY))

    @callback
    def remove() -> None:
        for step in undo:
            step()

    return remove
