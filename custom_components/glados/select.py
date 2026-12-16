"""Selects: per fire-risk device, what she does when it passes its limit; per person,
when they get pushes about the house ("Household notices <name>")."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .people import NOTICES_ALWAYS, NOTICES_MODES, NOTICES_UNIQUE, Person, real_people
from .safety import FIRE_MODE_UNIQUE, FIRE_MODES, FIRE_WARN_THEN_OFF, fire_risks


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([
        *(FireRiskMode(entry, hass, e) for e in fire_risks(hass)),
        *(HouseholdNotices(entry, p) for p in real_people(hass)),
    ])


class FireRiskMode(SelectEntity, RestoreEntity):
    """Warn, then switch off; warn only; or switch off straight away."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:fire-off"
    _attr_options = FIRE_MODES

    def __init__(self, entry: ConfigEntry, hass: HomeAssistant, entity_id: str) -> None:
        state = hass.states.get(entity_id)
        self._attr_unique_id = FIRE_MODE_UNIQUE.format(entity_id)
        self._attr_name = f"Fire risk {state.name if state else entity_id}"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}}
        self._attr_current_option = FIRE_WARN_THEN_OFF

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) and last.state in FIRE_MODES:
            self._attr_current_option = last.state

    async def async_select_option(self, option: str) -> None:
        self._attr_current_option = option
        self.async_write_ha_state()


class HouseholdNotices(SelectEntity, RestoreEntity):
    """Pushes about the house (plants, batteries, left open): always, when home or never."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:bell-cog"
    _attr_options = NOTICES_MODES

    def __init__(self, entry: ConfigEntry, person: Person) -> None:
        self._attr_unique_id = NOTICES_UNIQUE.format(person.entity_id)
        self._attr_name = f"Household notices {person.name}"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}}
        self._attr_current_option = NOTICES_ALWAYS

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) and last.state in NOTICES_MODES:
            self._attr_current_option = last.state

    async def async_select_option(self, option: str) -> None:
        self._attr_current_option = option
        self.async_write_ha_state()
