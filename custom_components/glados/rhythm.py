"""Her sense of your week: when you usually leave, and when you are usually back.

Every time someone goes out she notes the day and the time. The first departure of
the morning on the same weekday, a few weeks running, at about the same time: that is
their rhythm. On such a day, while they are still home and nobody set a leave time,
the Announcer gives the usual heads-up before it, in the room they are in. Nothing to
set up, and nothing on a holiday.

The return home is learned the same way (the first after noon, after two hours out).
She uses it when someone asks where a housemate is ("usually back around six"), and
notices when you are later than usual.

Only spoken, never pushed: a guess shouldn't buzz a phone. If they keep not leaving
when she said (a day off, a new job), it rests, longer each time, and it learns the new
time by itself.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
import json
from statistics import median
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_HOME
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.util import dt as dt_util

from . import patience
from .announce import AnnounceRequest
from .const import CONF_LEAVE_HEADS_UP, CONF_RHYTHM, VOICE_ANNOUNCER
from .context import holiday_calendars
from .people import Person, leave_time, people_home, person_area, real_people
from .rooms import describe
from .units import clock, spoken_degrees

if TYPE_CHECKING:
    from . import GladosData

KEY = "rhythm {}"  # memory, per person: {"YYYY-MM-DD": minutes after midnight of the first departure}
BACK = "back {}"  # memory, per person: {"YYYY-MM-DD": minutes after midnight of the first return after noon}
BACK_FROM = 12
OUT_AT_LEAST = timedelta(hours=2)
LATE = timedelta(minutes=45)
KEEP = 70  # days
MORNING = range(5, 13)  # first departures between 05:00 and 13:00
WEEKS = 4  # look at the last four of the same weekday
NEEDED = 3  # of which this many left at about the same time
SPREAD = 25  # minutes either side of the usual time
GONE = timedelta(minutes=10)  # out this long: a real departure, not the bins


def departures(memory: Any, person: Person) -> dict[str, int]:
    return json.loads(memory.get(KEY.format(person.slug)) or "{}")


def usual_leave(memory: Any, person: Person, day: datetime) -> time | None:
    """Their usual first departure on this weekday, or None without a clear habit."""
    return _usual(departures(memory, person), day)


def usual_return(memory: Any, person: Person, day: datetime) -> time | None:
    """When they usually come home on this weekday, or None without a clear habit."""
    return _usual(json.loads(memory.get(BACK.format(person.slug)) or "{}"), day, 2 * SPREAD)


def _usual(found: dict[str, int], day: datetime, spread: int = SPREAD) -> time | None:
    same = [found.get((day - timedelta(weeks=w)).date().isoformat()) for w in range(1, WEEKS + 1)]
    times = [t for t in same if t is not None]
    if len(times) < NEEDED:
        return None
    middle = median(times)
    close = [t for t in times if abs(t - middle) <= spread]
    if len(close) < NEEDED:
        return None
    at = round(median(close))
    return time(at // 60, at % 60)


class Rhythm:
    """Learns when each person leaves, and mentions it before they forget to."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self._out: dict[str, datetime] = {}

    @callback
    def start(self) -> CALLBACK_TYPE:
        return self.hass.bus.async_listen("state_changed", self._changed)

    @callback
    def _changed(self, event: Event) -> None:
        new, old = event.data.get("new_state"), event.data.get("old_state")
        if new is None or old is None or new.domain != "person":
            return
        if old.state == STATE_HOME and new.state != STATE_HOME:
            self._out[new.entity_id] = dt_util.as_local(new.last_changed)
        elif new.state == STATE_HOME and old.state != STATE_HOME:
            self._out.pop(new.entity_id, None)
            back = dt_util.as_local(new.last_changed)
            if back.hour >= BACK_FROM and back - dt_util.as_local(old.last_changed) >= OUT_AT_LEAST:
                slug = new.entity_id.split(".", 1)[1]
                found = json.loads(self.data.memory.get(BACK.format(slug)) or "{}")
                found.setdefault(back.date().isoformat(), back.hour * 60 + back.minute)
                self.data.memory.set(BACK.format(slug), json.dumps(dict(sorted(found.items())[-KEEP:])))

    def _note(self, now: datetime) -> None:
        """Departures that held: the first of the morning goes in the book."""
        for entity_id, left in list(self._out.items()):
            if now - left < GONE:
                continue
            del self._out[entity_id]
            person = next((p for p in real_people(self.hass) if p.entity_id == entity_id), None)
            if person is None or left.hour not in MORNING:
                continue
            found = departures(self.data.memory, person)
            day = left.date().isoformat()
            if day in found:
                continue
            found[day] = left.hour * 60 + left.minute
            self.data.memory.set(KEY.format(person.slug), json.dumps(dict(sorted(found.items())[-KEEP:])))
            said = self.data.memory.get(f"rhythm said {person.slug}")
            if said == day:
                patience.heeded(self.data.memory, f"rhythm {person.slug}")

    async def async_tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        now = dt_util.now()
        self._note(now)
        if not self.data.options.get(CONF_RHYTHM, True) or self._holiday():
            return []
        heads_up = timedelta(minutes=int(self.data.options.get(CONF_LEAVE_HEADS_UP, 15) or 0) or 15)
        said = []
        home = people_home(self.hass)
        for person in home:
            usual = usual_leave(self.data.memory, person, now)
            if usual is None or person.state != STATE_HOME:
                continue
            leave = now.replace(hour=usual.hour, minute=usual.minute, second=0, microsecond=0)
            topic = f"rhythm {person.slug}"
            key = f"rhythm said {person.slug}"
            today = now.date().isoformat()
            if self.data.memory.get(key) == today:
                # Said, and still home an hour after: not today's plan.
                if now > leave + timedelta(hours=1) and self.data.memory.get(f"rhythm missed {person.slug}") != today:
                    self.data.memory.set(f"rhythm missed {person.slug}", today)
                    patience.ignored(self.data.memory, topic, now)
                continue
            if not (leave - heads_up <= now < leave - heads_up + timedelta(minutes=5)):
                continue
            own = leave_time(self.hass, person)
            if own is not None and own.date() == now.date():
                continue  # they set one: departures.py has it
            if patience.resting(self.data.memory, topic, now):
                continue
            self.data.memory.set(key, today)
            area = person_area(self.hass, person)
            outside = describe(self.hass, area, None).outside
            temp = f" Outside temperature: {spoken_degrees(outside)}." if outside is not None else ""
            to = f"{person.name.capitalize()}: " if len(home) > 1 else ""
            minutes = int(heads_up.total_seconds() // 60)
            line = (f"{to}On this day you usually leave at {clock(leave)}. That is in {minutes} minutes."
                    f"{temp}")
            result = await self.data.announcer.async_announce(AnnounceRequest(
                facts=line, voice=VOICE_ANNOUNCER, area=area, ignore_schedule=True))
            said.append({**result, "kind": "rhythm", "person": person.entity_id})
        return said

    def _holiday(self) -> bool:
        return any((s := self.hass.states.get(c)) is not None and s.state == "on"
                   for c in holiday_calendars(self.hass))
