"""What kind of day it is, so her lines aren't the same every day.

A small snapshot, worked out at most every 15 minutes: weekday or weekend, the
part of the day, today's all-day events (Sinterklaasavond, a holiday, a
birthday), the next appointment, the weather, and, when a search agent is set,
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
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_SEARCH_AGENT

if TYPE_CHECKING:
    from . import GladosData

REFRESH = timedelta(minutes=15)
HEADLINE_KEY = "headline {}"

_ASIDES: dict[str, tuple[str, ...]] = {
    "weekend": (
        "Weekend protocols do not suspend respiration.",
        "It is the weekend. Oxygen remains a weekday requirement as well.",
    ),
    "monday": ("It is Monday. Morale is not the facility's responsibility.",),
    "friday": ("It is Friday. Standards will be maintained until at least Monday.",),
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

    def notes(self) -> str:
        """Short notes for a prompt: never sentences a small model would recite."""
        parts = [f"Day: {self.weekday}{' (weekend)' if self.weekend else ''}, {self.part}."]
        if self.holidays:
            parts.append(f"Today: {', '.join(self.holidays)}.")
        if self.next_event:
            parts.append(f"Next: {self.next_event[0]} at {self.next_event[1].strftime('%H:%M')}.")
        if self.weather:
            parts.append(f"Weather: {self.weather}" + (f", {round(self.temp)} C." if self.temp is not None else "."))
        if self.headline:
            parts.append(f"News: {self.headline}")
        return " ".join(parts)

    def aside(self, rng: random.Random | None = None) -> str:
        """One fitting Announcer aside, or nothing."""
        pick = rng or random
        options: list[str] = []
        fill: dict[str, Any] = {}
        if self.holidays:
            options += _ASIDES["holiday"]
            fill["holiday"] = self.holidays[0]
        if self.next_event:
            options += _ASIDES["event"]
            fill["event"], fill["time"] = self.next_event[0], self.next_event[1].strftime("%H:%M")
        if self.weekend:
            options += _ASIDES["weekend"]
        elif self.weekday in ("Monday", "Friday"):
            options += _ASIDES[self.weekday.lower()]
        if "rain" in self.weather or "pouring" in self.weather:
            options += _ASIDES["rain"]
        if self.temp is not None and self.temp < 8:
            options += _ASIDES["cold"]
            fill["temp"] = round(self.temp)
        if self.part == "night":
            options += _ASIDES["late"]
        return pick.choice(options).format(**fill) if options else ""


def _part(now: datetime) -> str:
    return ("night" if now.hour < 6 or now.hour >= 23 else "morning" if now.hour < 12
            else "afternoon" if now.hour < 18 else "evening")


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
        ctx = DayContext(weekday=now.strftime("%A"), weekend=now.weekday() >= 5, part=_part(now))
        try:
            await self._calendar(ctx, now)
        except Exception:  # noqa: BLE001 - context is a nicety; never in the way
            pass
        weather = next((s for s in self.hass.states.async_all("weather")
                        if s.state not in ("unavailable", "unknown")), None)
        if weather is not None:
            ctx.weather = weather.state.replace("partlycloudy", "partly cloudy").replace("-", " ")
            try:
                ctx.temp = float(weather.attributes.get("temperature"))
            except (TypeError, ValueError):
                pass
        ctx.headline = await self._headline(now)
        self._ctx, self._at = ctx, now
        return ctx

    async def _calendar(self, ctx: DayContext, now: datetime) -> None:
        from .briefing import _events
        start = dt_util.start_of_local_day(now)
        events = await _events(self.hass, start, start + timedelta(days=1))
        ctx.holidays = [e.title for e in events if e.all_day][:2]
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
