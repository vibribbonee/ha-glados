"""Per-person bedtime, last call and last night's sleep, as sensors for dashboards.

The sleep sensor is a duration in hours with long-term statistics, so a graph
of your nights goes back further than the recorder's ten days."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from .bedtime import bedtime_for
from .const import DOMAIN
from .people import Person, _person, real_people
from .sleep import nights, spoken, week

UPDATE_EVERY = timedelta(minutes=1)
SLEEP_EVERY = timedelta(minutes=5)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """A bedtime and a last-call sensor for every person."""
    async_add_entities(
        [LastAnnouncementSensor(entry)]
        + [BedtimeSensor(entry, person, kind)
           for person in real_people(hass) for kind in ("bedtime", "last_call")]
        + [SleepSensor(entry, person) for person in real_people(hass)]
    )


class SleepSensor(SensorEntity):
    """Last night's sleep for one person, with the week as attributes."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_suggested_display_precision = 1
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:sleep"

    def __init__(self, entry: ConfigEntry, person: Person) -> None:
        self._entry = entry
        self._person = person.entity_id
        self._attr_unique_id = f"{entry.entry_id}_sleep_{person.entity_id}"
        self._attr_name = f"Sleep {person.name}"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}}

    async def async_added_to_hass(self) -> None:
        self._refresh()
        self.async_on_remove(async_track_time_interval(self.hass, self._refresh, SLEEP_EVERY))

    @callback
    def _refresh(self, now: datetime | None = None) -> None:
        memory = self._entry.runtime_data.memory
        found = nights(memory, self._person)
        if not found:
            self._attr_native_value = None
            self._attr_extra_state_attributes = {}
            self.async_write_ha_state()
            return
        down, up = found[-1]
        summary = week(memory, self._person)
        self._attr_native_value = round((up - down).total_seconds() / 3600, 2)
        self._attr_extra_state_attributes = {
            "went_down": down.isoformat(),
            "got_up": up.isoformat(),
            "spoken": spoken(up - down),
            "week_average": round(summary["asleep"].total_seconds() / 3600, 2) if summary else None,
            "nights": [{"night": d.date().isoformat(), "went_down": d.strftime("%H:%M"),
                        "got_up": u.strftime("%H:%M"), "hours": round((u - d).total_seconds() / 3600, 2)}
                       for d, u in found],
        }
        self.async_write_ha_state()


class LastAnnouncementSensor(SensorEntity):
    """What she last said unprompted; why she last stayed quiet is an attribute."""

    _attr_has_entity_name = True
    _attr_translation_key = "last_announcement"
    _attr_icon = "mdi:bullhorn-outline"
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_last_announcement"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}}

    async def async_added_to_hass(self) -> None:
        listeners = self._entry.runtime_data.announcer.listeners
        listeners.append(self._changed)
        self.async_on_remove(lambda: listeners.remove(self._changed))
        self._changed()

    @callback
    def _changed(self) -> None:
        history = list(self._entry.runtime_data.announcer.history)[:10]
        said = next((h for h in history if h["spoken"]), None)
        quiet = history[0] if history and not history[0]["spoken"] else None
        if said is not None:
            self._attr_native_value = (said["speech"] or "")[:250]
        elif quiet is not None:
            self._attr_native_value = f"Quiet: {quiet['reason']}"[:250]
        else:
            self._attr_native_value = None
        self._attr_extra_state_attributes = {
            **(said or {}), "quiet_now": quiet["reason"] if quiet else "", "history": history}
        self.async_write_ha_state()


class BedtimeSensor(SensorEntity):
    """When this person should be asleep, or their last call."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, person: Person, kind: str) -> None:
        self._entry = entry
        self._person = person.entity_id
        self._kind = kind
        self._attr_unique_id = f"{entry.entry_id}_{kind}_{person.entity_id}"
        self._attr_name = f"{'Bedtime' if kind == 'bedtime' else 'Last call'} {person.name}"
        self._attr_icon = "mdi:bed-clock" if kind == "bedtime" else "mdi:alarm-light"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}}

    async def async_added_to_hass(self) -> None:
        self._refresh()
        self.async_on_remove(
            async_track_time_interval(self.hass, self._refresh, UPDATE_EVERY)
        )

    @callback
    def _refresh(self, now: datetime | None = None) -> None:
        state = self.hass.states.get(self._person)
        if state is None:
            return
        person = _person(state, self.hass)
        bt = bedtime_for(self.hass, {**self._entry.options}, person)
        value: datetime | None = bt.bedtime if self._kind == "bedtime" else bt.last_call
        self._attr_native_value = value
        self._attr_extra_state_attributes = {
            "alarm": bt.alarm.isoformat() if bt.alarm else None,
            "target": bt.target.isoformat() if bt.target and self._kind == "bedtime" else None,
        }
        self.async_write_ha_state()
