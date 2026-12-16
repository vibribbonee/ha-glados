"""Aware of the house: who is out, who never went out, the first frost, the hundredth day.

She runs the place, so she notices it. Every remark here is a true thing about this
house right now, not a joke that would fit any house:

- people: you are home while someone else is at work; someone has been out all day;
  everyone is back; everyone sits in one room, or each in their own; nobody has been
  out on a fine day; the house stood empty for hours;
- the year: the first frost, the first warm day, the first snow, the night the clocks
  change;
- weekly test results: on Sunday evening, each person's sleep and how often she spoke;
- her own anniversaries: 10 October and 19 April, the days the world first met her
  and met her again;
- time together: a run of good nights, her first month, her hundredth day, and on the
  first of the month a short report on the last one.

How often is the "How talkative" setting: rarely (about two a week), normal (one a
day) or chatty (up to three a day). The same kind of remark stays away for days. What
only counts on one day (the clocks, the report) does not use up the allowance.

Limits, on purpose: where someone is, is only ever "out", or work, school or the gym
when their phone's zone says so, never an address or another place name; sleep is only
mentioned to someone alone in the room; nothing is said on a day of mourning or after
"go easy on me"; and the quiet rules of every other remark hold.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import json
import random
import re
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.util import dt as dt_util

from .announce import AnnounceRequest
from .const import (
    CONF_HOUSEHOLD,
    CONF_SCHEDULE,
    CONF_TALK_BACK,
    CONF_TALKATIVE,
    CONF_WEEKLY_REPORT,
    VOICE_ANNOUNCER,
    VOICE_GLADOS,
)
from .mood import easy_until, is_mourning
from .people import Person, people_home, person_area, real_people
from .prompts import character
from .rooms import RoomContext, describe, is_bedroom
from .setpieces import FRESH, HOME_ANNOUNCER, HOME_LINES, Own, and_list
from .sleep import nights
from .units import degrees
from .voice import async_say

if TYPE_CHECKING:
    from . import GladosData

DAYS_KEY = "house days"  # one small record per day
TODAY_KEY = "house today"
FIRST_KEY = "house first day"
LAST_KEY = "house remark"
KEEP_DAYS = 62
SAVE_EVERY = timedelta(minutes=15)  # the disk is often an SD card

# Per talkativeness: at most this many a day, this long apart, the same kind after.
PACE = {
    "rare": (1, timedelta(days=3), timedelta(days=14)),
    "normal": (1, timedelta(hours=4), timedelta(days=5)),
    "chatty": (3, timedelta(hours=3), timedelta(days=2)),
}
ODDS = 60  # per heartbeat, so it comes at no predictable moment (about half an hour)
VARY = 0.4  # this often her own words about the same fact, instead of the written line
SETTLED = 20  # minutes in the room
SEASON = timedelta(days=60)  # "the first frost" means none for this long
MILESTONES = (7, 30, 100, 200, 300, 365, 500, 730, 1000, 1095, 1461, 1826)
GOOD_NIGHT = 7  # hours

# Only what is useful, for a home that chose no character.
USEFUL = ("frost", "snow", "clock_forward", "clock_back")
ONE_DAY = ("clock_forward", "clock_back", "milestone", "month", "first_test", "second_test")
# Her own anniversaries: the days the world first saw her testing, and saw her again.
HER_DAYS = {(10, 10): ("first_test", 2007), (4, 19): ("second_test", 2011)}

_PLACES = (
    (re.compile(r"school|college|universit|campus|schule|[eé]cole|escuela|scuola|klas", re.I), "school"),
    (re.compile(r"\bwork|office|kantoor|werk|arbeit|b[uü]ro|travail|bureau|trabajo|oficina|lavoro|ufficio", re.I),
     "work"),
    (re.compile(r"\bgym|sport|fitness", re.I), "the gym"),
)
_FINE_SKY = {"sunny": "sunny", "partlycloudy": "dry", "cloudy": "dry", "clear-night": "clear"}


def place_of(person: Person) -> str:
    """Where they are, only in words anyone may hear: work, school, the gym, or ''."""
    if person.home or person.away:
        return ""
    return next((word for pattern, word in _PLACES if pattern.search(person.state)), "")


def _out(person: Person) -> bool:
    return not person.home and person.state not in ("unknown", "unavailable", "")


@dataclass
class Fact:
    """Something true right now, and where to say it."""

    key: str
    fields: dict[str, Any] = field(default_factory=dict)
    area: str | None = None
    bed: bool = False


def clock_change(now: datetime) -> str:
    """'clock_forward' or 'clock_back' when the clocks change tonight, else ''."""
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    later = datetime.combine(noon.date() + timedelta(days=1), noon.time(), tzinfo=noon.tzinfo)
    today, tomorrow = noon.utcoffset(), later.utcoffset()
    if today is None or tomorrow is None or today == tomorrow:
        return ""
    return "clock_forward" if tomorrow > today else "clock_back"


def streak(memory: Any, person: str, now: datetime) -> int:
    """How many nights in a row, up to the last one, of a good night's sleep."""
    log = nights(memory, person, now, days=30)
    count, day = 0, None
    for down, up in reversed(log):
        if up - down < timedelta(hours=GOOD_NIGHT) or (day and (day - up.date()).days != 1):
            break
        if day is None and (now.date() - up.date()).days > 1:
            break
        count, day = count + 1, up.date()
    return count


class Household:
    """Keeps a small diary of the house, and remarks on it now and then."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self._today: dict[str, Any] | None = None
        self._last: datetime | None = None
        self._saved: datetime | None = None
        self._counted = (0, 0)

    # The diary -------------------------------------------------------------------

    def days(self) -> list[dict[str, Any]]:
        """The finished days, oldest first."""
        return json.loads(self.data.memory.get(DAYS_KEY) or "[]")

    def today(self, now: datetime | None = None) -> dict[str, Any]:
        """Today so far: minutes the house was empty, and who has been out."""
        now = now or dt_util.now()
        date_ = now.date().isoformat()
        if self._today is None:
            self._today = json.loads(self.data.memory.get(TODAY_KEY) or "{}")
        if self._today.get("date") != date_:
            if self._today.get("date"):
                self.data.memory.set(DAYS_KEY, json.dumps([*self.days(), self._today][-KEEP_DAYS:]))
            self._today = {"date": date_, "from": now.strftime("%H:%M"), "empty": 0.0, "out": [],
                           "spoke": 0, "held": 0}
            self._saved = None
        return self._today

    def _note(self, now: datetime) -> None:
        """One heartbeat's worth of the diary."""
        memory = self.data.memory
        if memory.get(FIRST_KEY) is None:
            memory.set(FIRST_KEY, now.date().isoformat())
        today = self.today(now)
        people = real_people(self.hass)
        changed = False
        for person in people:
            if _out(person) and person.entity_id not in today["out"]:
                today["out"].append(person.entity_id)
                changed = True
        # A gap (a restart) is not counted: nobody knows who was home.
        if people and not any(p.home for p in people) and all(_out(p) for p in people) \
                and self._last is not None and now - self._last < timedelta(minutes=5):
            today["empty"] = round(today["empty"] + (now - self._last).total_seconds() / 60, 1)
        counts = (self.data.announcer.spoke, self.data.announcer.held)
        today["spoke"] += counts[0] - self._counted[0]
        today["held"] += counts[1] - self._counted[1]
        self._counted, self._last = counts, now
        if changed or self._saved is None or now - self._saved >= SAVE_EVERY:
            memory.set(TODAY_KEY, json.dumps(today))
            self._saved = now

    # What is true right now --------------------------------------------------------

    def facts(self, now: datetime) -> Iterator[Fact]:
        """Everything worth remarking on at this moment."""
        people = real_people(self.hass)
        home, out = [p for p in people if p.home], [p for p in people if _out(p)]
        if not home:
            return
        today = self.today(now)
        whole_day = today["from"] < "09:00"
        yield from self._year(now)
        alone = home[0] if len(home) == 1 else None
        names = and_list([p.name.capitalize() for p in out[:3]]) if 0 < len(out) <= 3 else ""
        verb = {"names": names, "are": "is" if len(out) == 1 else "are",
                "have": "has" if len(out) == 1 else "have"}
        if alone and names:
            places = {place_of(p) for p in out}
            place = places.pop() if len(places) == 1 else ""
            if place and 9 <= now.hour < 18:
                yield Fact("at_work", {**verb, "place": place}, person_area(self.hass, alone))
            elif 10 <= now.hour < 22:
                yield Fact("alone", verb, person_area(self.hass, alone))
        if names and len(out) == 1 and 17 <= now.hour < 23:
            state = self.hass.states.get(out[0].entity_id)
            since = self.data.memory.stored_at(f"presence {out[0].entity_id}")
            gone = now - (since or state.last_changed)
            if timedelta(hours=9) <= gone < timedelta(hours=20):
                yield Fact("out_long", {**verb, "hours": int(gone.total_seconds() // 3600)})
        if 17 <= now.hour < 22 and whole_day:
            sky = next((_FINE_SKY[s.state] for s in self.hass.states.async_all("weather")
                        if s.state in _FINE_SKY), "")
            if not today["out"] and len(home) == len(people) and sky:
                yield Fact("nobody_out", {"sky": sky})
            if today["empty"] >= 6 * 60:
                yield Fact("empty_day", {"hours": int(today["empty"] // 60)})
            if len(people) >= 2 and len(home) == len(people) and len(today["out"]) == len(people):
                yield Fact("full")
        if len(home) >= 2 and 12 <= now.hour < 23:
            rooms = [person_area(self.hass, p) for p in home]
            if all(rooms) and len(home) == len(people):
                if len(set(rooms)) == 1 and not is_bedroom(self.hass, rooms[0]):
                    entry = ar.async_get(self.hass).async_get_area(rooms[0])
                    yield Fact("same_room", {"room": entry.name if entry else "same room"}, rooms[0])
                elif len(home) >= 3 and len(set(rooms)) == len(home):
                    yield Fact("spread", {"count": len(home), "rooms": len(set(rooms))})
        if 8 <= now.hour < 14:
            for person in home:
                run = streak(self.data.memory, person.entity_id, now)
                area = person_area(self.hass, person)
                # How someone sleeps is theirs: only to them, alone in the room.
                if run >= 5 and area and [p.name for p in home if person_area(self.hass, p) == area] == [person.name]:
                    yield Fact("streak", {"nights": run, "hours": GOOD_NIGHT}, area)

    def _year(self, now: datetime) -> Iterator[Fact]:
        """The weather's firsts, the clocks, and the days she has been here."""
        memory = self.data.memory
        outside = describe(self.hass, None).outside
        snow = any(s.state.startswith("snowy") for s in self.hass.states.async_all("weather"))
        if outside is not None:
            for key, seen in (("frost", outside <= 0), ("warm", outside >= 20), ("snow", snow)):
                if seen and (before := memory.get(f"season {key}")) is not None:
                    if now.date() - date.fromisoformat(before) >= SEASON:
                        yield Fact(key, {"out": degrees(outside)})
        if 17 <= now.hour < 23 and (change := clock_change(now)):
            yield Fact(change)
        first = memory.get(FIRST_KEY)
        if first and 10 <= now.hour < 22:
            age = (now.date() - date.fromisoformat(first)).days
            if age in MILESTONES or (age > 1826 and age % 365 == 0):
                yield Fact("milestone", {"days": age})
        if 10 <= now.hour < 22 and (day := HER_DAYS.get((now.month, now.day))):
            yield Fact(day[0], {"years": now.year - day[1]})

    def _seasons_seen(self, now: datetime) -> None:
        """Note today's frost, warmth and snow, so the next first is a real first.

        New in this house: what is happening now is simply the season, not a first."""
        memory = self.data.memory
        outside = describe(self.hass, None).outside
        if outside is None:
            return
        snow = any(s.state.startswith("snowy") for s in self.hass.states.async_all("weather"))
        for key, seen in (("frost", outside <= 0), ("warm", outside >= 20), ("snow", snow)):
            name = f"season {key}"
            if memory.get(name) is None or (seen and memory.get(name) != now.date().isoformat()):
                before = memory.get(name)
                if before is not None and now.date() - date.fromisoformat(before) >= SEASON \
                        and not memory.stored_today(f"house said {key}") and now.hour < 21:
                    continue  # still to be said today
                memory.set(name, now.date().isoformat())

    def month(self, now: datetime) -> tuple[str, str] | None:
        """(the Announcer's report on last month, her remark), on the first of the month."""
        if now.day != 1 or not 10 <= now.hour < 21:
            return None
        last = now.date() - timedelta(days=1)
        days = [d for d in self.days() if d["date"].startswith(last.strftime("%Y-%m"))]
        if len(days) < 14:
            return None  # too little to call it a month
        empty = round(sum(d["empty"] for d in days) / 60)
        most = max(days, key=lambda d: d["empty"])
        busiest = ""
        if most["empty"] >= 4 * 60:
            at = date.fromisoformat(most["date"])
            busiest = f" The quietest day was {at.strftime('%A')} the {_ordinal(at.day)}."
        spoke, held = sum(d["spoke"] for d in days), sum(d["held"] for d in days)
        fields = {"month": last.strftime("%B"), "empty": empty, "busiest": busiest,
                  "spoke": spoke, "held": held}
        return (FRESH.choice(HOME_ANNOUNCER["month"]).format(**fields),
                FRESH.choice(HOME_LINES["month"]).format(**fields))

    def week(self, now: datetime) -> tuple[str, str] | None:
        """(the Announcer's weekly test results, her remark), on Sunday evening: each
        person's sleep, and how often she spoke and held back."""
        if now.weekday() != 6 or not 18 <= now.hour < 21:
            return None
        from .sleep import spoken, week as sleep_week
        days = [d for d in self.days() if now.date() - date.fromisoformat(d["date"]) < timedelta(days=7)]
        if len(days) < 5:
            return None
        sleep = []
        for person in real_people(self.hass):
            if summary := sleep_week(self.data.memory, person.entity_id, now):
                sleep.append(f"{person.name.capitalize()}: {spoken(summary['asleep'])} a night")
        sleep_line = f" Sleep: {'; '.join(sleep)}." if sleep else ""
        fields = {"sleep": sleep_line, "spoke": sum(d["spoke"] for d in days),
                  "held": sum(d["held"] for d in days)}
        return (FRESH.choice(HOME_ANNOUNCER["week"]).format(**fields),
                FRESH.choice(HOME_LINES["week"]).format(**fields))

    # Saying it ----------------------------------------------------------------------

    def _may(self, now: datetime) -> bool:
        most, apart, _ = PACE.get(str(self.data.options.get(CONF_TALKATIVE) or "normal"), PACE["normal"])
        raw = json.loads(self.data.memory.get(LAST_KEY) or "[]")
        said = [dt_util.parse_datetime(t) for t in raw]
        if said and now - said[-1] < apart:
            return False
        return sum(dt_util.as_local(t).date() == now.date() for t in said) < most

    async def async_tick(self, now: datetime | None = None) -> dict[str, Any] | None:
        now = dt_util.now()
        self._note(now)
        kind = character(self.data.options)[0]
        memory = self.data.memory
        if (not self.data.options.get(CONF_HOUSEHOLD, True) or not people_home(self.hass)
                or easy_until(memory) or await self._mourning()):
            self._seasons_seen(now)
            return None
        if (self.data.options.get(CONF_WEEKLY_REPORT, True) and kind != "plain"
                and not memory.stored_today("house said week") and (report := self.week(now))):
            result = await self.data.announcer.async_announce(AnnounceRequest(
                facts=report[0], voice=VOICE_ANNOUNCER, glados_line=report[1], chatter=True))
            if result.get("spoken"):
                memory.set("house said week", now.date().isoformat())
            return result
        if kind != "plain" and not memory.stored_today("house said month") and (report := self.month(now)):
            result = await self.data.announcer.async_announce(AnnounceRequest(
                facts=report[0], voice=VOICE_ANNOUNCER, glados_line=report[1], chatter=True))
            if result.get("spoken"):
                memory.set("house said month", now.date().isoformat())
            return result
        again = PACE.get(str(self.data.options.get(CONF_TALKATIVE) or "normal"), PACE["normal"])[2]
        found = [f for f in self.facts(now)
                 if (kind != "plain" or f.key in USEFUL)
                 and (memory.age(f"house said {f.key}") or timedelta.max)
                 > (timedelta(hours=20) if f.key in ONE_DAY else again)]
        special = [f for f in found if f.key in ONE_DAY or f.key in USEFUL]
        self._seasons_seen(now)
        if special:
            found = special  # it is only true today
        elif not found or not self._may(now) or random.randrange(ODDS) != 0:
            return None
        return await self._say(random.choice(found), now, bool(special))

    async def _mourning(self) -> bool:
        day = self.data.announcer.day
        if day is None:
            return False
        ctx = await day.async_get()
        return ctx.mourning or any(is_mourning(t) for t in ctx.today)

    def _room(self, area: str | None) -> RoomContext | None:
        """The room to say it in: that one, else where someone has settled."""
        schedule = str(self.data.options.get(CONF_SCHEDULE) or "") or None
        areas = [area] if area else [a.id for a in ar.async_get(self.hass).async_list_areas()]
        for found in areas:
            ctx = describe(self.hass, found, schedule)
            if (ctx.people and ctx.occupied_minutes >= SETTLED and ctx.may_speak and ctx.satellite
                    and not (ctx.sleeping or ctx.quiet or ctx.watching)):
                return ctx
        return None

    async def _say(self, fact: Fact, now: datetime, special: bool) -> dict[str, Any] | None:
        if (ctx := self._room(fact.area)) is None:
            return None
        line = FRESH.choice(HOME_LINES[fact.key]).format(**fact.fields)
        options = self.data.options
        if character(options)[0] != "plain" and not special and random.random() < VARY:
            line = Own(await async_say(
                self.hass, options, line,
                task="Nobody asked. Say this in your own words, as one dry remark to the person in the "
                     "room. Keep the names, places and numbers exactly. At most two short sentences.",
                fallback=line))
        notice = FRESH.choice(HOME_ANNOUNCER[fact.key]).format(**fact.fields) \
            if fact.key in HOME_ANNOUNCER else ""
        # The weather's firsts are facility events: the Announcer gives notice, she remarks.
        result = await self.data.announcer.async_announce(AnnounceRequest(
            facts=notice or line, voice=VOICE_ANNOUNCER if notice else VOICE_GLADOS, area=ctx.area,
            glados_line=line, chatter=True, listen=bool(options.get(CONF_TALK_BACK)) and not special))
        if result.get("spoken"):
            memory = self.data.memory
            memory.set(f"house said {fact.key}", now.isoformat())
            if not special:
                raw = json.loads(memory.get(LAST_KEY) or "[]")
                memory.set(LAST_KEY, json.dumps([*raw, now.isoformat()][-5:]))
        return {**result, "kind": fact.key}


def _ordinal(day: int) -> str:
    words = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
             "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split()
    if day <= 20:
        return words[day - 1]
    if day == 30:
        return "thirtieth"
    return ("thirty-first" if day == 31 else f"twenty-{words[day - 21]}")
