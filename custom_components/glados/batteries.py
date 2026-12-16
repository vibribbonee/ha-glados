"""Batteries that run out: said twice at most, then never again until replaced.

A sensor with a flat battery fails silently: the window that is never open, the leak
nobody hears about. So a low one gets a push, together with any others, in the daytime:
once when it is low (15 percent, or the sensor says low), and once more when it is
nearly flat (5 percent). After that it is the household's choice.

Only batteries someone has to replace. Phones, watches, laptops and anything else that
gets charged look after themselves (bedtime has its own line for those). And a sensor
that was above half again has a new battery, so it starts over.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import re
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import CONF_BATTERIES, LABEL_IGNORE
from .people import household_people, phones, real_people, tracker_devices
from .registry import area_name, area_of, device_entities, label_entities

if TYPE_CHECKING:
    from . import GladosData

LOW, FLAT, REPLACED = 15.0, 5.0, 50.0
EVERY = timedelta(hours=1)
DAY_FROM, DAY_UNTIL = 10, 20
TOLD = "battery {}"
_CHARGED = re.compile(r"charger|charging|battery_state|plugged", re.I)
_CHARGEABLE = re.compile(r"phone|tablet|ipad|watch|laptop|macbook|vacuum|robot|mower|bike|scooter|car\b|toothbrush"
                         r"|headset|earbuds|powerwall|inverter|solar|ups\b|home battery|storage", re.I)
_PHONES = ("mobile_app",)


def replaceable(hass: HomeAssistant, state: State) -> bool:
    """A battery somebody has to replace: not a phone's, nor one that gets charged."""
    entry = er.async_get(hass).async_get(state.entity_id)
    if state.entity_id in label_entities(hass, LABEL_IGNORE):
        return False
    if entry and entry.platform in _PHONES or _CHARGEABLE.search(state.name or ""):
        return False
    if entry and entry.device_id:
        if any(entry.device_id in tracker_devices(hass, p) for p in real_people(hass)):
            return False
        if any(_CHARGED.search(e) for e in device_entities(hass, entry.device_id)):
            return False
    return True


def level_of(state: State) -> float | None:
    """Percent; a low-battery sensor counts as low or fine."""
    if state.domain == "binary_sensor":
        return {"on": LOW, "off": 100.0}.get(state.state)
    try:
        value = float(state.state)
    except ValueError:
        return None
    return value if state.attributes.get("unit_of_measurement") == "%" and 0 <= value <= 100 else None


def low_batteries(hass: HomeAssistant, below: float = LOW) -> list[tuple[State, float]]:
    """Every battery to replace that is this low, the emptiest first; one per device."""
    found: dict[str, tuple[State, float]] = {}
    registry = er.async_get(hass)
    for state in hass.states.async_all(("sensor", "binary_sensor")):
        if state.attributes.get("device_class") != "battery":
            continue
        level = level_of(state)
        if level is None or level > below or not replaceable(hass, state):
            continue
        entry = registry.async_get(state.entity_id)
        device = (entry.device_id if entry else None) or state.entity_id
        if device not in found or level < found[device][1]:
            found[device] = (state, level)
    return sorted(found.values(), key=lambda f: f[1])


def battery_name(hass: HomeAssistant, state: State) -> str:
    """'Bathroom leak sensor', with the room when the name doesn't say it."""
    name = re.sub(r"\s*(battery( level| low)?|batterij)\s*$", "", state.name, flags=re.I).strip() or state.name
    area = area_of(hass, state.entity_id)
    room = area_name(hass, area) if area else ""
    return name if not room or room.lower() in name.lower() else f"{name} ({room})"


class Batteries:
    """Tells the phones, twice at most per battery."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self._checked = dt_util.now()

    async def async_tick(self, now: datetime | None = None) -> dict[str, Any] | None:
        now = dt_util.now()
        if not self.data.options.get(CONF_BATTERIES, True) or now - self._checked < EVERY:
            return None
        self._checked = now
        memory = self.data.memory
        for state in self.hass.states.async_all(("sensor", "binary_sensor")):
            if (state.attributes.get("device_class") == "battery" and memory.get(TOLD.format(state.entity_id))
                    and (level_of(state) or 0) >= REPLACED):
                memory.forget(TOLD.format(state.entity_id))
        if not DAY_FROM <= now.hour < DAY_UNTIL:
            return None
        new = []
        for state, level in low_batteries(self.hass):
            told = memory.get(TOLD.format(state.entity_id))
            stage = "flat" if level <= FLAT else "low"
            if told is None or (told == "low" and stage == "flat"):
                new.append((state, level, stage))
        targets = sorted({p for person in household_people(self.hass) for p in phones(self.hass, person)})
        if not new or not targets:
            return None
        names = [battery_name(self.hass, s) + (f", {round(level)} percent" if s.domain == "sensor" else "")
                 for s, level, _ in new]
        message = "Time for a new battery: " + "; ".join(names) + "."
        await self.hass.services.async_call(
            "notify", "send_message",
            {"entity_id": targets, "title": "Low battery", "message": message}, blocking=True)
        for state, _, stage in new:
            memory.set(TOLD.format(state.entity_id), stage)
        return {"spoken": False, "pushed": True, "speech": message}
