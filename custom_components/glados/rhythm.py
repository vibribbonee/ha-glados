"""Her sense of your week: when you usually leave, and when you are usually back.

Every time someone goes out she notes the day and the time. The first departure of
the morning on the same weekday, a few weeks running, at about the same time: that is
their rhythm. On such a day, while they are still home and nobody set a leave time,
the Announcer gives the usual heads-up before it, in the room they are in. Nothing to
set up, and nothing on a holiday.

The return home is learned the same way (the first after noon, after two hours out).
She uses it when someone asks where a housemate is ("usually back around six"), and
notices when you are later than usual.

On a cold day, 45 minutes before someone is usually back to a cold house (or to their
own cold room while others are home), their phone gets one question: warm it up? Only
the button switches the heating on; she never does it by herself.

Leave reminders are only spoken, never pushed: a guess shouldn't buzz a phone. If they keep not leaving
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
from .const import CONF_LEAVE_HEADS_UP, CONF_RHYTHM, CONF_WARM_UP, VOICE_ANNOUNCER
from .context import holiday_calendars
from .ownership import own_room
from .people import (Person, app_phones, leave_time, people_home, person_area, preferred_temperature,
                     real_people)
from .registry import area_of
from .rooms import describe
from .units import clock, from_celsius, spoken_degrees, to_celsius

if TYPE_CHECKING:
    from . import GladosData

KEY = "rhythm {}"  # memory, per person: {"YYYY-MM-DD": minutes after midnight of the first departure}
BACK = "back {}"  # memory, per person: {"YYYY-MM-DD": minutes after midnight of the first return after noon}
BACK_FROM = 12
OUT_AT_LEAST = timedelta(hours=2)
LATE = timedelta(minutes=45)
WARM_BEFORE = timedelta(minutes=45)
WARM_KEY = "warm offer {}"  # memory, per person: {"tag", "climates", "target", "until"}
WARM_ACTION = "glados-warm-{}"
DEFAULT_WARM = 20.0  # Celsius, without a preferred temperature on their profile
COLDER_BY = 1.5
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
        stops = [self.hass.bus.async_listen("state_changed", self._changed),
                 self.hass.bus.async_listen("mobile_app_notification_action", self._button)]

        @callback
        def stop() -> None:
            for step in stops:
                step()

        return stop

    # Warm before they are back ---------------------------------------------------------

    def _cold(self, person: Person) -> tuple[list[str], float] | None:
        """The heating to offer for this person, and the target, when it is cold."""
        want = preferred_temperature(self.hass, person) or DEFAULT_WARM
        others_home = bool(people_home(self.hass))
        room = own_room(self.hass, self.data.memory, person)
        if others_home and room is None:
            return None  # the house is lived in; their room is unknown
        climates = [s for s in self.hass.states.async_all("climate")
                    if "heat" in (s.attributes.get("hvac_modes") or ["heat"])
                    and (room is None or area_of(self.hass, s.entity_id) == room)]
        if not climates:
            return None
        if room is not None and (t := describe(self.hass, room, None).temperature) is not None:
            temps = [t]
        else:
            temps = [to_celsius(s.attributes.get("current_temperature"), self.hass.config.units.temperature_unit)
                     for s in climates]
            temps = [t for t in temps if t is not None]
        if not temps or min(temps) > want - COLDER_BY:
            return None
        off = [s.entity_id for s in climates if s.state == "off"
               or (to_celsius(s.attributes.get("temperature"), self.hass.config.units.temperature_unit) or 0) < want - 1]
        return (off, want) if off else None

    async def _offer_warmth(self, person: Person, now: datetime) -> dict[str, Any] | None:
        if person.home or not self.data.options.get(CONF_WARM_UP, True):
            return None
        back = usual_return(self.data.memory, person, now)
        if back is None:
            return None
        at = now.replace(hour=back.hour, minute=back.minute, second=0, microsecond=0)
        key = WARM_KEY.format(person.slug)
        raw = self.data.memory.get(key)
        if raw:
            offer = json.loads(raw)
            if not offer.get("pressed") and now > dt_util.parse_datetime(offer["until"]) \
                    and not offer.get("noted"):
                patience.ignored(self.data.memory, f"warm {person.slug}", now)
                self.data.memory.set(key, json.dumps({**offer, "noted": True}))
            if offer["tag"].endswith(now.date().isoformat()):
                return None
        if not (at - WARM_BEFORE <= now < at - WARM_BEFORE + timedelta(minutes=5)):
            return None
        if patience.resting(self.data.memory, f"warm {person.slug}", now):
            return None
        cold = self._cold(person)
        services = app_phones(self.hass, person)
        if cold is None or not services:
            return None
        climates, want = cold
        tag = WARM_ACTION.format(f"{person.slug}-{now.date().isoformat()}")
        self.data.memory.set(key, json.dumps({"tag": tag, "climates": climates, "target": want,
                                              "until": at.isoformat()}))
        names = ", ".join(self.hass.states.get(c).name for c in climates)
        message = (f"You're usually home around {clock(at)}. It is cold in there. Shall I warm it up? "
                   f"({names})")
        for service in services:
            await self.hass.services.async_call("notify", service, {
                "title": "Warm the house?", "message": message,
                "data": {"tag": tag, "actions": [{"action": tag, "title": "Warm it up"}]}}, blocking=True)
        return {"spoken": False, "pushed": True, "speech": message}

    async def _button(self, event: Event) -> None:
        action = str(event.data.get("action") or "")
        if not action.startswith(WARM_ACTION.format("")):
            return
        for person in real_people(self.hass):
            key = WARM_KEY.format(person.slug)
            offer = json.loads(self.data.memory.get(key) or "null")
            if not offer or offer["tag"] != action or offer.get("pressed"):
                continue
            self.data.memory.set(key, json.dumps({**offer, "pressed": True}))
            patience.heeded(self.data.memory, f"warm {person.slug}")
            target = from_celsius(offer["target"])
            for climate in offer["climates"]:
                await self.hass.services.async_call(
                    "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "heat"}, blocking=True)
                await self.hass.services.async_call(
                    "climate", "set_temperature", {"entity_id": climate, "temperature": round(target, 1)},
                    blocking=True)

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
        if self._holiday():
            return []
        said: list[dict[str, Any]] = []
        for person in real_people(self.hass):
            if offered := await self._offer_warmth(person, now):
                said.append(offered)
        heads_up = timedelta(minutes=int(self.data.options.get(CONF_LEAVE_HEADS_UP, 15) or 0) or 15)
        home = people_home(self.hass)
        for person in home if self.data.options.get(CONF_RHYTHM, True) else []:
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
