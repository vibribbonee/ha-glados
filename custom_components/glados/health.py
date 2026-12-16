"""Device health: what quietly stopped working, as a push.

- Offline: a safety sensor (smoke, gas, carbon monoxide, leak), a bed sensor or a
  voice satellite that has been unavailable for a while gets one push, together
  with any others; nothing more until it has been back.
- Keeps dropping off: one of those going offline five times in a day is
  mentioned once a week.
- Stuck: a room's temperature, humidity or CO2 sensor that has read exactly the
  same for a week is probably dead, however fine its value looks.

Only pushes, and only in the daytime: a silent smoke alarm matters, but not at
four in the morning. Everything is found by device class and area.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import re
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from .const import BED_CLASSES, BED_PATTERN, CONF_DEVICE_HEALTH, CONF_OFFLINE_MINUTES, DEFAULTS
from .people import household_people, phones
from .registry import area_name, area_of, bed_sensor
from .rooms import is_room_sensor

if TYPE_CHECKING:
    from . import GladosData

_BED = re.compile(BED_PATTERN)
# Set by someone, not measured: these are meant to stay the same.
_SET = re.compile(r"target|set_?point|set_temp|desired|minimum|maximum|\bmin\b|\bmax\b|_min$|_max$", re.I)
SAFETY_CLASSES = ("smoke", "carbon_monoxide", "gas", "moisture", "safety")
DAY_FROM, DAY_UNTIL = 9, 21
EVERY = timedelta(minutes=5)  # often enough, and light
OFFLINE = "offline "  # memory, per entity: {"since": iso time, "told": true once pushed}
DROPS = "drops "  # per entity: the times it went offline in the last day
DROPS_TOLD = "drops told "
DROPS_MANY, DROPS_WITHIN, DROPS_AGAIN = 5, timedelta(days=1), timedelta(days=7)
VALUE = "value "  # per sensor: its value, stored when it last changed
STUCK_AFTER = timedelta(days=7)


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class DeviceHealth:
    """Notices devices that went quiet, and tells the occupants' phones."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        # Right after a start, devices are still connecting: that is not offline.
        self._checked: datetime = dt_util.now()

    def _watched(self) -> list[State]:
        found = [s for s in self.hass.states.async_all("binary_sensor")
                 if s.attributes.get("device_class") in SAFETY_CLASSES
                 or (s.attributes.get("device_class") in BED_CLASSES and bed_sensor(self.hass, s.entity_id))]
        return sorted([*found, *self.hass.states.async_all("assist_satellite")],
                      key=lambda s: s.entity_id)

    def _name(self, state: State) -> str:
        """Its name, with the room when the name doesn't say it."""
        area = area_of(self.hass, state.entity_id)
        room = area_name(self.hass, area) if area else ""
        return state.name if not room or room.lower() in state.name.lower() else f"{state.name} ({room})"

    async def async_tick(self, now: datetime | None = None) -> dict[str, Any] | None:
        options = self.data.options
        if not options.get(CONF_DEVICE_HEALTH, True):
            return None
        now = dt_util.now()
        if now - self._checked < EVERY:
            return None
        self._checked = now
        lines: list[str] = []
        told: list[tuple[str, str]] = []  # memory written only once the push went out
        daytime = DAY_FROM <= now.hour < DAY_UNTIL
        self._offline(now, lines, told)
        self._stuck(now, lines, told)
        if not lines or not daytime:
            return None
        targets = sorted({p for person in household_people(self.hass) for p in phones(self.hass, person)})
        if not targets:
            return None
        message = " ".join(lines)
        await self.hass.services.async_call(
            "notify", "send_message",
            {"entity_id": targets, "title": "Something stopped working", "message": message},
            blocking=True)
        for key, value in told:
            self.data.memory.set(key, value)
        return {"spoken": False, "pushed": True, "speech": message}

    def _offline(self, now: datetime, lines: list[str], told: list[tuple[str, str]]) -> None:
        memory = self.data.memory
        limit = timedelta(minutes=int(
            self.data.options.get(CONF_OFFLINE_MINUTES) or DEFAULTS[CONF_OFFLINE_MINUTES]))
        gone, flaky = [], []
        for state in self._watched():
            entity_id = state.entity_id
            key = OFFLINE + entity_id
            raw = memory.get(key)
            if state.state != "unavailable":
                if raw:
                    memory.forget(key)
                continue
            if not raw:
                memory.set(key, json.dumps({"since": now.isoformat()}))
                drops = [t for t in json.loads(memory.get(DROPS + entity_id) or "[]")
                         if now - dt_util.parse_datetime(t) < DROPS_WITHIN] + [now.isoformat()]
                memory.set(DROPS + entity_id, json.dumps(drops))
            elif not (info := json.loads(raw)).get("told") and (
                    now - dt_util.parse_datetime(info["since"]) >= limit):
                gone.append(self._name(state))
                told.append((key, json.dumps({**info, "told": True})))
            many = json.loads(memory.get(DROPS + entity_id) or "[]")
            last = memory.age(DROPS_TOLD + entity_id)
            if len(many) >= DROPS_MANY and (last is None or last >= DROPS_AGAIN):
                flaky.append(self._name(state))
                told.append((DROPS_TOLD + entity_id, "yes"))
        if gone:
            lines.append(f"Offline: {_and(gone)}. I can't use what isn't there. Check the power "
                         "and the Wi-Fi.")
        if flaky:
            lines.append(f"Keeps dropping off the network: {_and(flaky)}.")

    def _stuck(self, now: datetime, lines: list[str], told: list[tuple[str, str]]) -> None:
        memory = self.data.memory
        stuck = []
        for state in self.hass.states.async_all("sensor"):
            if not is_room_sensor(self.hass, state) or _SET.search(state.entity_id):
                continue
            key = VALUE + state.entity_id
            if memory.get(key) not in (state.state, f"{state.state} told"):
                memory.set(key, state.state)
            elif memory.get(key) == state.state and memory.age(key) >= STUCK_AFTER:
                stuck.append(f"{self._name(state)}, at {state.state}")
                told.append((key, f"{state.state} told"))
        if stuck:
            lines.append(f"Not changed in a week, so probably dead: {_and(stuck)}.")
