"""What kind of day it is, so her lines aren't the same every day.

A small snapshot, worked out at most every 15 minutes: weekday or weekend, the
part of the day, the holiday today (from a holiday calendar), other all-day
events, the next appointment, the weather, and, when a search agent is set,
one world headline, fetched once a day.

Used two ways:
- an aside the Announcer may add to a routine notice ("Weekend protocols do not
  suspend respiration."), at most every other time;
- the context her own remarks are written with, so a remark can be about the
  day instead of the same line again.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import random
import re
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import CONF_SEARCH_AGENT

from .mood import SOLEMN_KEY, is_mourning, is_solemn
from .units import clock, degrees, first_workday, is_weekend, last_workday, weather_celsius
if TYPE_CHECKING:
    from . import GladosData

REFRESH = timedelta(minutes=15)
HEADLINE_KEY = "headline {}"

_ASIDES: dict[str, tuple[str, ...]] = {
    "weekend": (
        "Weekend protocols do not suspend respiration.",
        "It is the weekend. Oxygen remains a weekday requirement as well.",
    ),
    "first": ("It is {day}. Morale is not the facility's responsibility.",),
    "last": ("It is {day}. Standards will be maintained, also over the weekend.",),
    "holiday": (
        "Festivities do not suspend air quality standards. Enjoy {holiday}.",
        "Today is {holiday}. Celebration is permitted. Ventilation is mandatory.",
    ),
    "rain": ("Precipitation outside is not a reason for stagnation inside.",),
    "cold": ("It is {temp} degrees outside. A brief opening will suffice.",),
    "late": ("The hour is late. Air quality does not sleep.",),
    "event": ("Your {event} is at {time}. Please arrive with functioning lungs.",),
}


@dataclass
class DayContext:
    weekday: str = ""
    weekend: bool = False
    part: str = ""  # morning, afternoon, evening, night
    holidays: list[str] = field(default_factory=list)
    next_event: tuple[str, datetime] | None = None
    weather: str = ""
    temp: float | None = None
    headline: str = ""
    today: list[str] = field(default_factory=list)  # other all-day events
    week: str = ""  # first or last working day
    mourning: bool = False  # a funeral, a memorial: no jokes today

    def notes(self) -> str:
        """Short notes for a prompt: never sentences a small model would recite."""
        parts = [f"Day: {self.weekday}{' (weekend)' if self.weekend else ''}, {self.part}."]
        if self.holidays:
            parts.append(f"Holiday today: {', '.join(self.holidays)}.")
        if self.today:
            parts.append(f"Today: {', '.join(self.today)}.")
        if self.next_event:
            parts.append(f"Next: {self.next_event[0]} at {clock(self.next_event[1])}.")
        if self.weather:
            parts.append(f"Weather: {self.weather}" + (f", {degrees(self.temp)} degrees." if self.temp is not None else "."))
        if self.headline:
            parts.append(f"News: {self.headline}")
        return " ".join(parts)

    def aside(self, rng: random.Random | None = None) -> str:
        """One fitting Announcer aside, or nothing."""
        pick = rng or random
        options: list[str] = []
        fill: dict[str, Any] = {"day": self.weekday}
        if self.mourning:
            return ""  # not a day for asides
        if self.holidays:
            options += _ASIDES["holiday"]
            fill["holiday"] = self.holidays[0]
        if self.next_event and not is_solemn(self.next_event[0]):
            options += _ASIDES["event"]
            fill["event"], fill["time"] = self.next_event[0], clock(self.next_event[1])
        if self.weekend:
            options += _ASIDES["weekend"]
        elif self.week:
            options += _ASIDES[self.week]
        if "rain" in self.weather or "pouring" in self.weather:
            options += _ASIDES["rain"]
        if self.temp is not None and self.temp < 8:
            options += _ASIDES["cold"]
            fill["temp"] = degrees(self.temp)
        if self.part == "night":
            options += _ASIDES["late"]
        return pick.choice(options).format(**fill) if options else ""


def _part(now: datetime) -> str:
    return ("night" if now.hour < 6 or now.hour >= 23 else "morning" if now.hour < 12
            else "afternoon" if now.hour < 18 else "evening")


_HOLIDAY_NAME = re.compile(
    r"holiday|feestdag|feiertag|jours? f[eé]ri|festiv|feriado|helgdag|helligdag|pyh[aä]|[sś]wi[eę]t", re.I)


def holiday_calendars(hass: HomeAssistant) -> list[str]:
    """Calendars of public holidays: Home Assistant's Holiday integration, or named like it."""
    registry = er.async_get(hass)
    return [s.entity_id for s in hass.states.async_all("calendar")
            if s.state not in ("unavailable", "unknown")
            and (_HOLIDAY_NAME.search(f"{s.entity_id} {s.name}")
                 or ((entry := registry.async_get(s.entity_id)) and entry.platform == "holiday"))]


class DayWatch:
    """Keeps the day's context fresh enough, cheaply."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self._ctx: DayContext | None = None
        self._at: datetime | None = None

    async def async_get(self) -> DayContext:
        now = dt_util.now()
        if self._ctx is not None and self._at is not None and now - self._at < REFRESH:
            return self._ctx
        ctx = DayContext(weekday=now.strftime("%A"), weekend=is_weekend(now), part=_part(now),
                         week="first" if first_workday(now) else "last" if last_workday(now) else "")
        try:
            await self._calendar(ctx, now)
        except Exception:  # noqa: BLE001 - context is a nicety; never in the way
            pass
        weather = next((s for s in self.hass.states.async_all("weather")
                        if s.state not in ("unavailable", "unknown")), None)
        if weather is not None:
            ctx.weather = weather.state.replace("partlycloudy", "partly cloudy").replace("-", " ")
            ctx.temp = weather_celsius(weather)
        ctx.headline = await self._headline(now)
        self._ctx, self._at = ctx, now
        return ctx

    async def _calendar(self, ctx: DayContext, now: datetime) -> None:
        from .briefing import _events
        start = dt_util.start_of_local_day(now)
        end = start + timedelta(days=1)
        events = await _events(self.hass, start, end)
        ctx.mourning = any(is_mourning(e.title) for e in events)
        if ctx.mourning:
            self.data.memory.set(SOLEMN_KEY.format(now.date().isoformat()), "yes")  # gentler today
        # Only a holiday calendar's all-day events are a holiday to wish someone; a
        # shared calendar's can be the bins, a deadline or bad news.
        if calendars := holiday_calendars(self.hass):
            ctx.holidays = [e.title for e in await _events(self.hass, start, end, calendars)
                            if e.all_day and not is_solemn(e.title)][:2]
        ctx.today = [e.title for e in events if e.all_day and e.title not in ctx.holidays][:2]
        upcoming = [e for e in events if not e.all_day and e.start > now]
        if upcoming:
            ctx.next_event = (upcoming[0].title, upcoming[0].start)

    async def _headline(self, now: datetime) -> str:
        """One world headline a day, through the search agent; nothing without one."""
        agent = str(self.data.options.get(CONF_SEARCH_AGENT) or "")
        if not agent:
            return ""
        memory = self.data.memory
        key = HEADLINE_KEY.format(now.date().isoformat())
        if (known := memory.get(key)) is not None:
            return known
        memory.set(key, "")  # once a day, even if it fails
        try:
            from .tools_more import _ask_search, _found_nothing, split_answer
            answer = await _ask_search(
                self.hass, agent, "the single most important world news headline today, "
                "in one short sentence", None)
            line = "" if _found_nothing(answer) else split_answer(answer)["answer"][:200]
        except Exception:  # noqa: BLE001
            line = ""
        memory.set(key, line)
        return line
