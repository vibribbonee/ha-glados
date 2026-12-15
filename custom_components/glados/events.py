"""Calendar events, announced before they start.

Home Assistant's calendars give an event's title, start, location and
description, but not the reminder times set in Google Calendar or elsewhere. So:

- every timed event gets a heads-up "Event heads-up" minutes before it starts
  (15 to begin with);
- an event's own reminder wins, written in its title or description: "remind
  30m", "remind 1h", "herinner 10 min", "⏰ 45". "no reminder" (or "geen
  herinnering") means none;
- several in one go: "remind 1h, 15m";
- an event with a location gets "Travel to events" minutes more (30), and is
  said as time to leave, unless its own reminder says otherwise;
- at bedtime, the "bedtime in an hour" nudge names tomorrow's appointments
  ("Tomorrow at bedtime", on to begin with); with it off, only events that ask
  ("remind night before").

Whose: an event on someone's own calendar (its name has their name in it) is
theirs, said in their room, or on their phone when they are away or she cannot
speak. Other calendars go to whoever is home. All-day events and deliveries are
left to the briefings. Each event is said once.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import re
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .announce import AnnounceRequest
from .briefing import delivery_calendars
from .dates import coming_day
from .const import CONF_EVENT_LEAD, CONF_EVENT_TRAVEL, CONF_TOMORROW_AT_BEDTIME, VOICE_ANNOUNCER
from .people import Person, names_of, people_home, person_area, phones, real_people

from .units import clock
if TYPE_CHECKING:
    from . import GladosData

FETCH_EVERY = timedelta(minutes=5)
LOOK_AHEAD = timedelta(hours=8)
CATCH_UP = timedelta(minutes=10)  # one missed during a restart is still said
_OWN = re.compile(
    r"(?:remind(?:er)?|herinner(?:ing)?|alert|⏰)\s*(?:me\s*)?(?:in\s*)?(\d+)\s*"
    r"(h|hr|hrs|hour|hours|uur|u|m|min|mins|minute|minutes|minuten)?\b",
    re.IGNORECASE)
_NONE = re.compile(r"no reminder|geen herinnering|don'?t remind", re.IGNORECASE)


@dataclass
class Event:
    calendar: str
    key: str
    title: str
    start: datetime
    location: str
    description: str


_NIGHT_BEFORE = re.compile(r"night before|evening before|at bedtime|avond (?:er)?voor|bij het slapen",
                           re.IGNORECASE)
_MORE = re.compile(r"[,/&+]|\band\b|\ben\b", re.IGNORECASE)
_AMOUNT = re.compile(r"(\d+)\s*(h|hr|hrs|hour|hours|uur|u|m|min|mins|minute|minutes|minuten)?\b", re.IGNORECASE)


def own_leads(text: str) -> list[timedelta] | None:
    """Every reminder written in an event: "remind 1h, 15m" is both; "no reminder" is none.

    None when the event says nothing, so the defaults apply.
    """
    if _NONE.search(text):
        return []
    match = _OWN.search(text)
    if not match:
        return None
    leads = []
    # "remind 1h, 15m and 5": the first amount, then any that follow it.
    rest = text[match.start(1):]
    for i, part in enumerate(_MORE.split(rest)):
        found = _AMOUNT.match(part.strip())
        if not found:
            if i:
                break
            continue
        amount, unit = int(found.group(1)), (found.group(2) or "m").lower()
        leads.append(timedelta(hours=amount) if unit.startswith(("h", "u")) else timedelta(minutes=amount))
    return [lead for lead in leads if lead > timedelta(0)]


def own_lead(text: str) -> timedelta | None:
    """The first reminder written in an event; zero for "no reminder"; None when none."""
    leads = own_leads(text)
    if leads is None:
        return None
    return leads[0] if leads else timedelta(0)


def night_before(text: str) -> bool:
    """The event asks to be mentioned at bedtime the night before."""
    return bool(_NIGHT_BEFORE.search(text))


def _owners(hass: HomeAssistant, calendar: str) -> list[Person]:
    state = hass.states.get(calendar)
    text = f"{calendar} {state.name if state else ''}".lower()
    return [p for p in real_people(hass)
            if any(re.search(rf"(^|[^a-z]){re.escape(n)}([^a-z]|$)", text)
                   for n in names_of(p))]


class Events:
    """Says calendar events before they start."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self._events: list[Event] = []
        self._fetched: datetime | None = None

    @property
    def lead(self) -> timedelta:
        return timedelta(minutes=int(self.data.options.get(CONF_EVENT_LEAD, 15) or 0))

    @property
    def travel(self) -> timedelta:
        return timedelta(minutes=int(self.data.options.get(CONF_EVENT_TRAVEL, 30) or 0))

    async def _fetch(self, now: datetime) -> None:
        skip = set(delivery_calendars(self.hass))
        calendars = [s.entity_id for s in self.hass.states.async_all("calendar")
                     if s.state not in ("unavailable", "unknown") and s.entity_id not in skip]
        self._fetched = now
        if not calendars:
            self._events = []
            return
        response = await self.hass.services.async_call(
            "calendar", "get_events",
            {"entity_id": calendars, "start_date_time": (now - CATCH_UP).isoformat(),
             "end_date_time": (now + LOOK_AHEAD).isoformat()},
            blocking=True, return_response=True)
        found = []
        for calendar, result in (response or {}).items():
            for e in result.get("events", []):
                start = str(e.get("start") or "")
                if "T" not in start:
                    continue  # all day: the briefings have it
                at = dt_util.parse_datetime(start)
                if at is None:
                    continue
                title = str(e.get("summary") or "").strip()
                found.append(Event(calendar, f"{e.get('uid') or title}|{start}", title,
                                   dt_util.as_local(at), str(e.get("location") or "").strip(),
                                   str(e.get("description") or "")))
        self._events = found

    async def async_tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        now = dt_util.now()
        if self._fetched is None or now - self._fetched >= FETCH_EVERY:
            await self._fetch(now)
        said = []
        for event in self._events:
            own = own_leads(f"{event.title} {event.description}")
            default = self.lead + (self.travel if event.location else timedelta())
            leads = own if own is not None else ([default] if self.lead > timedelta(0) else [])
            for lead in leads:
                key = f"event {event.key}|{int(lead.total_seconds() // 60)}"
                at = event.start - lead
                if (self.data.memory.get(key) or event.start <= now
                        or not (at <= now < at + CATCH_UP)):
                    continue
                self.data.memory.set(key, now.isoformat())
                said.append(await self._say(event, now))
        return said

    def _line(self, event: Event, now: datetime, to: str) -> str:
        minutes = max(1, round((event.start - now).total_seconds() / 60))
        when = clock(event.start)
        if event.location:
            return (f"{to}Notice. Time to leave for {event.title}, at {event.location}. "
                    f"It starts at {when}.")
        return f"{to}Notice. {event.title} starts in {minutes} minutes, at {when}."

    async def _say(self, event: Event, now: datetime) -> dict[str, Any]:
        owners = _owners(self.hass, event.calendar)
        home = people_home(self.hass)
        people = owners or home
        several = len(home) > 1
        result: dict[str, Any] = {"spoken": False, "reason": "nobody to tell"}
        told = []
        for person in people:
            to = f"{person.name.capitalize()}: " if several and owners else ""
            line = self._line(event, now, to)
            if person.home:
                result = await self.data.announcer.async_announce(AnnounceRequest(
                    facts=line, voice=VOICE_ANNOUNCER, area=person_area(self.hass, person),
                    ignore_schedule=True))
            if not result.get("spoken"):
                told += phones(self.hass, person)
        if told:
            await self.hass.services.async_call(
                "notify", "send_message",
                {"entity_id": sorted(set(told)), "title": event.title,
                 "message": self._line(event, now, "").removeprefix("Notice. ")},
                blocking=True)
        return {**result, "event": event.title}


async def tomorrow_line(hass: HomeAssistant, options: dict[str, Any], person: Person) -> str:
    """At bedtime: "Tomorrow: Doctor at 10:00, and Exam at 14:00."

    Their own calendars and the shared ones; with "Tomorrow at bedtime" off, only
    events that ask for it ("remind night before"). "no reminder" leaves one out.
    """
    everyone = bool(options.get(CONF_TOMORROW_AT_BEDTIME, True))
    day = coming_day()
    start = dt_util.start_of_local_day(day)
    skip = set(delivery_calendars(hass))
    calendars = [s.entity_id for s in hass.states.async_all("calendar")
                 if s.state not in ("unavailable", "unknown") and s.entity_id not in skip
                 and (not (owners := _owners(hass, s.entity_id)) or person in owners)]
    if not calendars:
        return ""
    response = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": calendars, "start_date_time": start.isoformat(),
         "end_date_time": (start + timedelta(days=1)).isoformat()},
        blocking=True, return_response=True)
    found = []
    for result in (response or {}).values():
        for e in result.get("events", []):
            begin = str(e.get("start") or "")
            text = f"{e.get('summary') or ''} {e.get('description') or ''}"
            if "T" not in begin or _NONE.search(text):
                continue
            if not (everyone or night_before(text)):
                continue
            at = dt_util.parse_datetime(begin)
            if at:
                found.append((dt_util.as_local(at), str(e.get("summary") or "").strip()))
    if not found:
        return ""
    items = [f"{title} at {clock(at)}" for at, title in sorted(found)[:3]]
    joined = items[0] if len(items) == 1 else ", ".join(items[:-1]) + ", and " + items[-1]
    return f"Tomorrow: {joined}."
