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

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback

from ..addon import Addon, async_register_addon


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
MODULE_KEYS = ("trains", "parcels")  # their switches say "Module", not "Add-on"


def all_modules() -> list[Module]:
    return [make() for make in MODULES]


@callback
def async_setup_modules(hass: HomeAssistant) -> CALLBACK_TYPE:
    """Register every module whose integration is here. Returns the undo for unload."""
    undo = [async_register_addon(hass, m.addon(hass)) for m in all_modules() if m.available(hass)]

    @callback
    def remove() -> None:
        for step in undo:
            step()

    return remove
