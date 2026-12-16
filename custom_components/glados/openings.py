"""Doors that should not stay open, and locks at night.

- The fridge or freezer: open for three minutes is forgotten, not browsing. Said where
  people are, once more after ten, and then to the phones. That is all.
- An outside door: five minutes. The garage: twenty, sooner in the evening.
- Rain coming in: a window open when it starts to rain, once per shower.
- Cooler inside than out: on a hot day an open window only lets the heat in; once a day.
- At bedtime: an outside door unlocked or open, the garage open. Added to the bedtime
  line, so it costs no extra announcement.

Inside doors are nobody's business. Which is which comes from the sensor's kind and its
name, in several languages; the label "GLaDOS door" makes any door count as an outside
door, and "GLaDOS ignore" makes her leave any sensor alone.

At most twice per opening. A door that is left open on purpose, day after day, is a
choice: then she rests the subject (patience.py). Not for the fridge.
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from . import patience
from .airing import hotter_out
from .announce import AnnounceRequest
from .const import CONF_OPENINGS, LABEL_DOOR, LABEL_IGNORE, VOICE_ANNOUNCER, VOICE_GLADOS
from .people import people_home, person_area, phones
from .registry import area_name, area_of, label_entities
from .rooms import describe
from .setpieces import opening_lines
from .units import degrees

if TYPE_CHECKING:
    from . import GladosData

COLD = re.compile(r"fridge|freezer|refrigerat|koelkast|vriezer|diepvries|k[uü]hlschrank|gefrier|r[eé]frig|frigo"
                  r"|cong[eé]l|nevera|frigor|geladeira|kylsk[aå]p|frys|kj[oø]leskap|j[aä][aä]kaappi", re.I)
OUTSIDE = re.compile(r"\b(front|back|rear|entrance|entry|main|street|patio|garden|balcony|terrace|porch|outside"
                     r"|exterior|gate)\b|voordeur|achterdeur|tuindeur|balkon|poort|haust[uü]r|wohnungst[uü]r"
                     r"|eingang|terrass|porte d'entr|entr[eé]e|puerta principal|entrada|ingresso|ytterd[oö]rr", re.I)
GARAGE = re.compile(r"garage|carport", re.I)

DOOR_CLASSES = ("door", "opening", "garage_door")
# kind: (first after, again after) in minutes
AFTER = {"fridge": (3, 10), "door": (5, 20), "garage": (20, 90)}
PHONE_AFTER = 15  # a fridge nobody has closed by now: the phones
RAINY = ("rainy", "pouring", "lightning-rainy", "hail", "snowy-rainy")


def kind_of(hass: HomeAssistant, state: State) -> str:
    """fridge, door, garage, or '' for an inside door and anything else."""
    if state.entity_id in label_entities(hass, LABEL_IGNORE):
        return ""
    name = f"{state.entity_id} {state.name}".replace("_", " ")
    cls = state.attributes.get("device_class")
    if state.domain == "cover":
        return "garage" if cls in ("garage", "gate") else ""
    if cls not in DOOR_CLASSES:
        return ""
    if COLD.search(name):
        return "fridge"
    if cls == "garage_door" or GARAGE.search(name):
        return "garage"
    if state.entity_id in label_entities(hass, LABEL_DOOR) or OUTSIDE.search(name):
        return "door"
    return ""


def open_doors(hass: HomeAssistant) -> list[tuple[str, State]]:
    """(kind, state) of every fridge, outside door and garage that is open now."""
    return [(kind, s) for s in hass.states.async_all(("binary_sensor", "cover"))
            if s.state in ("on", "open") and (kind := kind_of(hass, s))]


def short(name: str) -> str:
    """'Fridge door contact sensor' reads as 'fridge door'."""
    name = re.sub(r"\s+(contact|opening|sensor|state|status|door contact)\b", "", name, flags=re.I).strip()
    return name or "door"


def unlocked(hass: HomeAssistant) -> list[str]:
    return [short(s.name) for s in hass.states.async_all("lock")
            if s.state in ("unlocked", "open") and s.entity_id not in label_entities(hass, LABEL_IGNORE)]


def night_check(hass: HomeAssistant) -> str:
    """For the bedtime line: what is still open or unlocked to the outside. '' is all shut."""
    open_ = [short(s.name) for _, s in open_doors(hass)]
    loose = [n for n in unlocked(hass) if n not in open_]
    lines = []
    if open_:
        lines.append(f"Still open: {' and '.join(sorted(open_))}.")
    if loose:
        lines.append(f"Not locked: {' and '.join(sorted(loose))}.")
    return " ".join(lines)


class Openings:
    """Watches the doors, and windows in the rain and the heat."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self._raining: bool | None = None

    async def async_tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        if not self.data.options.get(CONF_OPENINGS, True):
            return []
        now = dt_util.now()
        said = [r for kind, state in open_doors(self.hass)
                if (r := await self._door(kind, state, now)) is not None]
        if (result := await self._rain(now)) is not None:
            said.append(result)
        if (result := await self._heat(now)) is not None:
            said.append(result)
        return said

    def _minutes(self, state: State, now: datetime) -> int:
        return int((now - state.last_changed).total_seconds() // 60)

    async def _door(self, kind: str, state: State, now: datetime) -> dict[str, Any] | None:
        memory, minutes = self.data.memory, self._minutes(state, now)
        first, again = AFTER[kind]
        if kind == "garage" and (now.hour >= 21 or now.hour < 6):
            first = 5
        if minutes < first:
            return None
        key, opened = f"door {state.entity_id}", state.last_changed.isoformat()
        raw = (memory.get(key) or "").rsplit(" ", 1)
        count = int(raw[1]) if len(raw) == 2 and raw[0] == opened else 0
        topic = f"door {state.entity_id}"
        if count >= 2:
            if kind == "fridge" and count == 2 and minutes >= PHONE_AFTER:
                memory.set(key, f"{opened} 3")
                return await self._push(state, minutes)
            return None
        if count == 1 and minutes < again:
            return None
        if kind != "fridge" and patience.resting(memory, topic, now):
            return None
        if not people_home(self.hass):
            if kind == "fridge" or count:
                return None  # the left-something-on push covers the rest
            memory.set(key, f"{opened} 2")
            return await self._push(state, minutes)
        announcer, glados = opening_lines(kind, short(state.name), minutes)
        result = await self.data.announcer.async_announce(AnnounceRequest(
            facts=announcer, voice=VOICE_ANNOUNCER, glados_line=glados if count == 0 else "",
            area=self._where(state), ignore_schedule=kind == "fridge"))
        if result.get("spoken"):
            memory.set(key, f"{opened} {count + 1}")
            if count == 1 and kind != "fridge":
                patience.ignored(memory, topic, now)  # told twice and left open: on purpose
        elif kind == "fridge" and minutes >= PHONE_AFTER:
            memory.set(key, f"{opened} 3")  # it could not be said (a film, someone asleep)
            return await self._push(state, minutes)
        return result

    def _where(self, state: State) -> str | None:
        """Near the door when somebody is there, else where people are."""
        here = area_of(self.hass, state.entity_id)
        if here and describe(self.hass, here).occupied:
            return here
        return next((a for p in people_home(self.hass) if (a := person_area(self.hass, p))), None)

    async def _push(self, state: State, minutes: int) -> dict[str, Any] | None:
        from .people import household_people
        people = household_people(self.hass)
        targets = sorted({p for person in ([p for p in people if p.home] or people)
                          for p in phones(self.hass, person)})
        message = f"The {short(state.name)} has been open for {minutes} minutes."
        if targets:
            await self.hass.services.async_call(
                "notify", "send_message",
                {"entity_id": targets, "title": "Left open", "message": message}, blocking=True)
        return {"spoken": False, "pushed": bool(targets), "speech": message}

    def _open_windows(self) -> list[State]:
        return [s for s in self.hass.states.async_all("binary_sensor")
                if s.state == "on" and s.attributes.get("device_class") == "window"
                and s.entity_id not in label_entities(self.hass, LABEL_IGNORE)]

    async def _rain(self, now: datetime) -> dict[str, Any] | None:
        """It starts to rain with a window open."""
        weather = [s.state for s in self.hass.states.async_all("weather")
                   if s.state not in ("unavailable", "unknown")]
        raining = any(s in RAINY for s in weather)
        before, self._raining = self._raining, raining if weather else self._raining
        if not raining:
            self.data.memory.forget("rain told")
            return None
        if before is None and self.data.memory.get("rain told") is None:
            self.data.memory.set("rain told", "already raining")  # at the start: no news
        windows = self._open_windows()
        if self.data.memory.get("rain told") or not windows or not people_home(self.hass):
            return None
        names = [short(s.name) for s in windows[:3]]
        _, line = opening_lines("rain", " and ".join(names), 0)
        result = await self.data.announcer.async_announce(AnnounceRequest(
            facts=line, voice=VOICE_GLADOS, glados_line=line))
        if result.get("spoken"):
            self.data.memory.set("rain told", now.isoformat())
        return result

    async def _heat(self, now: datetime) -> dict[str, Any] | None:
        """A hot day: the open window now warms the room. Once a day."""
        if self.data.memory.stored_today("heat told"):
            return None
        for state in self._open_windows():
            area = area_of(self.hass, state.entity_id)
            if not area or self._minutes(state, now) < 10:
                continue
            ctx = describe(self.hass, area)
            if not ctx.occupied or not hotter_out(ctx.outside, ctx.temperature):
                continue
            _, line = opening_lines("heat", area_name(self.hass, area), 0,
                                    out=degrees(ctx.outside), inside=degrees(ctx.temperature))
            result = await self.data.announcer.async_announce(AnnounceRequest(
                facts=line, voice=VOICE_GLADOS, area=area, glados_line=line))
            if result.get("spoken"):
                self.data.memory.set("heat told", now.isoformat())
            return result
        return None
