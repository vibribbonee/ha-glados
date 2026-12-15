"""Modules: features that read another integration, built into GLaDOS.

A module is an add-on that ships with her: one install, its settings in her own
Modules section, its own on/off switch on her device. Each is offered only when what
it reads is in the house (a railway integration for trains); a home without it never
loads it. Modules use the same interface as outside add-ons (addon.py), so moving one
in or out changes nothing for the rest of her.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from ..addon import Addon, async_register_addon

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Module:
    key: str
    name: str
    what: str  # one line for her panel: what it does
    available: Callable[[HomeAssistant], bool]
    addon: Callable[[HomeAssistant], Addon]


def _trains() -> Module:
    from . import trains

    def available(hass: HomeAssistant) -> bool:
        if hass.config_entries.async_entries("glados_trains"):
            return False  # the separate add-on is installed: it does this
        return bool(trains._settings(hass)[trains.CONF_SENSORS])

    def addon(hass: HomeAssistant) -> Addon:
        watch = trains.TrainWatch(hass, hass)
        return Addon(domain=trains.DOMAIN, name="Trains", tools=trains.addon_tools(hass),
                     prompt=lambda hass: trains.PROMPT, start=watch.start,
                     briefing=lambda hass, morning: trains.briefing_facts(hass, hass, morning))

    return Module("trains", "Trains", "Which train to catch, a heads-up and leave now, "
                  "replacement buses in the briefing.", available, addon)


def _parcels() -> Module:
    from . import parcels

    return Module("parcels", "Parcels", "What is on its way and what comes today, from your "
                  "parcel tracking integration.", lambda hass: bool(parcels.parcel_sensors(hass)),
                  parcels.addon)


MODULES: list[Callable[[], Module]] = [_trains, _parcels]
MODULE_KEYS = ("trains", "parcels")  # built in; their switches say "Module", not "Add-on"
_LOCAL: HassKey[list[Module]] = HassKey("glados_local_module_list")


def all_modules(hass: HomeAssistant | None = None) -> list[Module]:
    """The built-in modules, and with hass, the ones loaded from /config/glados_modules."""
    return [make() for make in MODULES] + (list(hass.data.get(_LOCAL, [])) if hass else [])


def is_module(hass: HomeAssistant, key: str) -> bool:
    return key in MODULE_KEYS or any(m.key == key for m in hass.data.get(_LOCAL, []))


async def async_setup_modules(hass: HomeAssistant) -> CALLBACK_TYPE:
    """Register every module whose integration is here, built in or local. Returns the
    undo for unload. A module that fails is left out (and listed as broken)."""
    from .local import ERRORS, async_load

    hass.data[_LOCAL] = await async_load(hass, set(MODULE_KEYS))
    undo = []
    for module in all_modules(hass):
        try:
            if module.available(hass):
                undo.append(async_register_addon(hass, module.addon(hass)))
        except Exception as err:  # noqa: BLE001 - a module never stops her
            _LOGGER.exception("GLaDOS module %s failed to start", module.key)
            hass.data.setdefault(ERRORS, {})[module.key] = f"failed to start: {err}"

    @callback
    def remove() -> None:
        for step in undo:
            step()

    return remove
