"""Quiet mode, and one switch per installed add-on.

A switch whose core or add-on is gone (removed, renamed, a former built-in) is
removed once Home Assistant has started, so nothing lingers as unavailable.

Quiet mode: no unprompted speech while it is on. Alarms still ring.

Switched on by hand it stays on until switched off; by voice ("be quiet for an
hour") it ends by itself, and the switch goes off again.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .modules import is_module
from .addon import _ADDER, Addon, _registry, addon_enabled, async_set_addon_enabled, registered_addons
from .const import DOMAIN

FOREVER = datetime(2100, 1, 1, tzinfo=dt_util.UTC)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([QuietMode(entry)])
    made: set[str] = set()

    @callback
    def add_switch(addon: Addon) -> None:
        if addon.domain not in made:
            made.add(addon.domain)
            async_add_entities([AddonSwitch(entry, addon, is_module(hass, addon.domain))])

    for addon in registered_addons(hass, include_off=True):
        add_switch(addon)
    hass.data[_ADDER] = add_switch

    @callback
    def forget_adder() -> None:
        hass.data.pop(_ADDER, None)

    entry.async_on_unload(forget_adder)

    @callback
    def drop_gone(_event: Event | None = None) -> None:
        _drop_gone_switches(hass, entry)

    if hass.state is CoreState.running:
        drop_gone()
    else:  # add-on integrations register while Home Assistant starts
        entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, drop_gone))


def _drop_gone_switches(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the switches of cores and add-ons that are no longer there."""
    present = {a.domain for a in registered_addons(hass, include_off=True)}
    prefix = f"{entry.entry_id}_addon_"
    reg = er.async_get(hass)
    for item in er.async_entries_for_config_entry(reg, entry.entry_id):
        unique = item.unique_id or ""
        if item.domain == "switch" and unique.startswith(prefix) and unique[len(prefix):] not in present:
            reg.async_remove(item.entity_id)


class QuietMode(SwitchEntity):
    """On: she keeps her remarks, warnings and reminders to herself (phones still get them)."""

    _attr_has_entity_name = True
    _attr_translation_key = "quiet_mode"
    _attr_icon = "mdi:volume-off"
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_quiet_mode"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}}

    @property
    def _announcer(self):
        return self._entry.runtime_data.announcer

    async def async_added_to_hass(self) -> None:
        listeners = self._announcer.listeners
        listeners.append(self._changed)
        self.async_on_remove(lambda: listeners.remove(self._changed))

    @callback
    def _changed(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self._announcer.quiet_until() is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        until = self._announcer.quiet_until()
        return {"until": until.isoformat() if until and until < FOREVER else None}

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._announcer.set_quiet(FOREVER)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._announcer.set_quiet(None)


class AddonSwitch(SwitchEntity):
    """An installed add-on, on or off. Off: its tools, lines and job are left out."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:puzzle"
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, addon: Addon, module: bool = False) -> None:
        self._domain = addon.domain
        self._attr_unique_id = f"{entry.entry_id}_addon_{addon.domain}"
        self._attr_name = f"{'Module' if module else 'Add-on'} {addon.name}"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}}

    @property
    def available(self) -> bool:
        return self._domain in _registry(self.hass)  # uninstalled or not loaded: unavailable

    @property
    def is_on(self) -> bool:
        return addon_enabled(self.hass, self._domain)

    async def async_turn_on(self, **kwargs: Any) -> None:
        async_set_addon_enabled(self.hass, self._domain, True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        async_set_addon_enabled(self.hass, self._domain, False)
        self.async_write_ha_state()
