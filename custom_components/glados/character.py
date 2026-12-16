"""Her own initiative: comfort offers, habits, facility notices, the idle remark.

- Comfort: someone has settled in a room (10 minutes) that is too cold or too
  warm, and a heater or cooler for it is off. She asks out loud whether to switch
  it on and listens for yes or no, on a satellite that can listen. No heat while
  a window there is open. She remembers the answer: a no holds for the rest of
  the day, a yes for three hours, no answer for an hour.
- Habits: the same heater or cooler switched on three times within an hour gets
  one remark (at most every two hours), whatever the schedule, since someone
  just touched it. Awake in bed after noon for 90 minutes or more (a light on,
  something playing, a phone off the charger) gets a remark after noon,
  mid-afternoon and early evening; in bed with no sign of being awake is a nap,
  or being ill, and is left alone.
- Facility notices: rare and true, by the Announcer: a reminder to move after
  three hours in one room, a coat in the cold. At most one every three days,
  at a random moment. And once a night, an hour past someone's bedtime with the
  lights still on: testing hours have ended.
- The idle remark: once a day at a random moment, one unprompted remark about
  something real in the room, with one technique picked at random. This one is
  improvised on purpose, so it stays fresh.

All of it only during the speaking schedule (the late notice and the heater
aside), never while someone sleeps, on Do Not Disturb or during a video.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import random
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.util import dt as dt_util

from . import patience
from .announce import AnnounceRequest
from .bedtime import bedtime_for
from .briefing import phone_battery
from .prompts import character
from .const import (
    CONF_COLD_BELOW,
    CONF_COMFORT,
    CONF_IDLE,
    CONF_NOTICES,
    CONF_SCHEDULE,
    CONF_SETTLED,
    CONF_TALKATIVE,
    CONF_WARM_ABOVE,
    LABEL_GLADOS,
    LABEL_OWN_CHIME,
    VOICE_ANNOUNCER,
    VOICE_GLADOS,
)
from .mood import gentle
from .people import people_home, person_area, preferred_temperature
from .registry import area_of, label_entities
from .rooms import RoomContext, describe
from .setpieces import (
    fiddling_line,
    in_bed_line,
    COMFORT_NO_WORDS,
    COMFORT_YES_WORDS,
    late_notice,
    comfort_lines,
    notice_lines,
)
from .voice import async_say, strip_recited

from .units import clock, degrees
if TYPE_CHECKING:
    from . import GladosData

NOTICE_EVERY = timedelta(days=3)
FIDDLING_TIMES = 3  # switched on this often...
FIDDLING_WINDOW = timedelta(hours=1)  # ...within this...
FIDDLING_EVERY = timedelta(hours=2)  # ...gets a remark, at most this often
IN_BED_FROM, IN_BED_UNTIL = 12, 21  # in bed in the evening is just evening
IN_BED_AT_LEAST = timedelta(minutes=90)
# Odds per heartbeat (every 30 s): a notice lands on average after ~8 hours of
# chances, an idle remark after ~1.5 hours, so neither comes at a predictable time.
NOTICE_ODDS = 960
IDLE_ODDS = 180
IDLE_APART = {"rare": timedelta(days=3), "chatty": timedelta(hours=5)}
_HEAT_ON = ("on", "heat", "heat_cool", "auto")
_COOL_ON = ("on", "cool", "heat_cool", "auto", "dry")
TECHNIQUES = (
    "a fake Enrichment Center announcement in a cheerful corporate voice, about something "
    "real in this room right now",
    "an interesting scientific fact that is really an insult, about what they are doing or "
    "the time of day",
    "a note you are adding to their permanent file about their behaviour today",
    "a needling rhetorical question about how they are spending their time",
    "a short, almost sincere remark that you undercut immediately",
    "a petty callback to something in their permanent file",
)


def _names(hass: HomeAssistant, entity_ids: list[str]) -> str:
    names = [s.name for e in entity_ids if (s := hass.states.get(e))]
    return " and ".join(names) or "heater"


class Character:
    """What she does on her own initiative."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data

    @property
    def options(self) -> dict[str, Any]:
        return self.data.options

    def _quiet(self, ctx: RoomContext) -> bool:
        return ctx.sleeping or bool(ctx.quiet) or bool(ctx.watching) or not ctx.satellite

    async def async_tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        now = dt_util.now()
        said: list[dict[str, Any]] = []
        schedule = str(self.options.get(CONF_SCHEDULE) or "") or None
        rooms = [describe(self.hass, a.id, schedule) for a in ar.async_get(self.hass).async_list_areas()]
        if self.options.get(CONF_COMFORT, True):
            for ctx in rooms:
                if result := await self.async_comfort(ctx, now):
                    said.append(result)
        if self.options.get(CONF_NOTICES, True):
            # The late notice when it is due; otherwise, now and then, a daytime one.
            result = await self.async_late_notice(now)
            if result is None and random.randrange(NOTICE_ODDS) == 0:
                result = await self.async_notice(rooms, now)
            if result:
                said.append(result)
        if self.options.get(CONF_COMFORT, True):
            if result := await self.async_fiddling(rooms, now):
                said.append(result)
        if self.options.get(CONF_NOTICES, True):
            for ctx in rooms:
                if result := await self.async_in_bed(ctx, now):
                    said.append(result)
        if (self.options.get(CONF_IDLE, True) and character(self.options)[0] != "plain"
                and random.randrange(IDLE_ODDS) == 0):
            if result := await self.async_idle(rooms, now):
                said.append(result)
        return said

    # Comfort --------------------------------------------------------------------

    def _comfort_band(self, ctx: RoomContext) -> tuple[float, float]:
        """Too cold below, too warm above: the house's, or around what the room's people like."""
        liked = [t for p in people_home(self.hass) if p.name in ctx.people
                 and (t := preferred_temperature(self.hass, p)) is not None]
        if liked:
            middle = sum(liked) / len(liked)
            return middle - 1.5, middle + 2.5
        return float(self.options.get(CONF_COLD_BELOW, 16)), float(self.options.get(CONF_WARM_ABOVE, 25))

    def _recent_answer(self, key: str, kind: str, now: datetime) -> bool:
        raw = self.data.memory.get(key)
        at = self.data.memory.stored_at(key)
        if not raw or at is None or not raw.startswith(f"{kind}:"):
            return False
        answer = raw.split(":", 1)[1]
        age = now - at
        if answer == "no":
            return dt_util.as_local(at).date() == now.date()
        return age < (timedelta(hours=3) if answer == "yes" else timedelta(hours=1))

    async def async_comfort(self, ctx: RoomContext, now: datetime) -> dict[str, Any] | None:
        """Offer heat or cool in one room, and act on the answer."""
        t = ctx.temperature
        if t is None or not ctx.may_speak or self._quiet(ctx) or not ctx.ask_satellite:
            return None
        if ctx.occupied_minutes < float(self.options.get(CONF_SETTLED, 10)):
            return None
        heat_on = any(self.hass.states.is_state(e, s) for e in ctx.heaters for s in _HEAT_ON)
        cool_on = any(self.hass.states.is_state(e, s) for e in ctx.coolers for s in _COOL_ON)
        cold, warm = self._comfort_band(ctx)
        if t < cold and ctx.heaters and not heat_on \
                and not ctx.open_windows:
            kind, devices = "heat", ctx.heaters
        elif t > warm and ctx.coolers and not cool_on:
            kind, devices = "cool", ctx.coolers
        else:
            return None
        key = f"comfort {ctx.area}"
        topic = f"{kind} offer {ctx.area}"
        if self._recent_answer(key, kind, now) or patience.resting(self.data.memory, topic, now):
            return None
        device = _names(self.hass, devices)
        question, yes_line, no_line = comfort_lines(kind, degrees(t), ctx.area_name, device)
        speak = self.data.announcer.async_in_character
        question, yes_line, no_line = await speak(question), await speak(yes_line), await speak(no_line)
        own_chime = ctx.ask_satellite in label_entities(self.hass, LABEL_OWN_CHIME)
        beep = str(self.options.get("beep_in") or "")
        data: dict[str, Any] = {
            "entity_id": ctx.ask_satellite, "question": question,
            "preannounce": bool(beep) and not own_chime,
            "answers": [{"id": "yes", "sentences": COMFORT_YES_WORDS},
                        {"id": "no", "sentences": COMFORT_NO_WORDS}],
        }
        if data["preannounce"]:
            data["preannounce_media_id"] = beep
        try:
            reply = await self.hass.services.async_call(
                "assist_satellite", "ask_question", data, blocking=True, return_response=True)
        except Exception:
            reply = None
        answer = (reply or {}).get("id") or "none"
        if answer == "yes":
            climates = [e for e in devices if e.startswith("climate.")]
            others = [e for e in devices if not e.startswith("climate.")]
            if climates:
                await self.hass.services.async_call(
                    "climate", "set_hvac_mode", {"entity_id": climates, "hvac_mode": kind},
                    blocking=True)
            if others:
                await self.hass.services.async_call(
                    "homeassistant", "turn_on", {"entity_id": others}, blocking=True)
        if answer in ("yes", "no"):
            await self.hass.services.async_call(
                "assist_satellite", "announce",
                {"entity_id": ctx.ask_satellite, "message": yes_line if answer == "yes" else no_line,
                 "preannounce": False}, blocking=True)
        self.data.memory.set(key, f"{kind}:{answer}")
        # Three times no, or no answer, in a row: they like it like this.
        refused = 0 if answer == "yes" else int(self.data.memory.get(f"refused {topic}") or 0) + 1
        if refused >= 3:
            patience.ignored(self.data.memory, topic, now)
            refused = 0
        elif answer == "yes":
            patience.heeded(self.data.memory, topic)
        self.data.memory.set(f"refused {topic}", str(refused))
        return {"kind": kind, "answer": answer, "question": question, "area": ctx.area}

    # Habits ----------------------------------------------------------------------

    async def async_fiddling(self, rooms: list[RoomContext], now: datetime) -> dict[str, Any] | None:
        """The same heater or cooler switched on three times in an hour: one remark."""
        memory = self.data.memory
        seen: set[str] = set()
        for ctx in rooms:
            for entity_id in ctx.heaters + ctx.coolers:
                if entity_id in seen:
                    continue
                seen.add(entity_id)
                state = self.hass.states.get(entity_id)
                if state is None:
                    continue
                key = f"switched on {entity_id}"
                times = [t for t in json.loads(memory.get(key) or "[]")
                         if now - dt_util.parse_datetime(t) <= FIDDLING_WINDOW]
                on = state.state in (_HEAT_ON if entity_id in ctx.heaters else _COOL_ON)
                changed = state.last_changed.isoformat()
                # Only a person's doing counts: an automation or script switching it
                # (a thermostat, a warm-bed routine) is not fiddling.
                by_automation = bool(getattr(state.context, "parent_id", None))
                if on and changed not in times and not by_automation:
                    times.append(changed)
                    told = memory.age(f"fiddling {entity_id}")
                    if told is not None and told < FIDDLING_EVERY and not patience.resting(
                            memory, f"fiddling {entity_id}", now):
                        # Heard the remark, carried on: their blanket. Drop it, for days.
                        patience.ignored(memory, f"fiddling {entity_id}", now)
                memory.set(key, json.dumps(times))
                if len(times) < FIDDLING_TIMES or patience.resting(memory, f"fiddling {entity_id}", now):
                    continue
                if (age := memory.age(f"fiddling {entity_id}")) is not None and age < FIDDLING_EVERY:
                    continue
                area = area_of(self.hass, entity_id) or next(
                    (c.area for c in rooms if c.people and entity_id in c.heaters + c.coolers), None)
                memory.set(f"fiddling {entity_id}", now.isoformat())  # once, said or not
                line = fiddling_line(state.name, len(times))
                from .incidents import record
                line += record(memory, f"fiddling {entity_id}", now)
                # They just switched it on: awake and nearby, whatever the schedule.
                return await self.data.announcer.async_announce(AnnounceRequest(chatter=True, 
                    facts=line, voice=VOICE_GLADOS, area=area, glados_line=line,
                    ignore_schedule=True, awake=True, awake_in_bed=True))
        return None

    def _awake(self, ctx: RoomContext) -> bool:
        """In bed but plainly awake: a light on, something playing, a phone in hand."""
        if any(e.startswith("light.") and area_of(self.hass, e) == ctx.area
               and self.hass.states.is_state(e, "on")
               for e in label_entities(self.hass, LABEL_GLADOS)):
            return True
        if any(s.state == "playing" and area_of(self.hass, s.entity_id) == ctx.area
               for s in self.hass.states.async_all("media_player")):
            return True
        return any(
            phone_battery(self.hass, p, timedelta(minutes=5)) is not None
            for p in people_home(self.hass) if p.name in ctx.people
        )

    async def async_in_bed(self, ctx: RoomContext, now: datetime) -> dict[str, Any] | None:
        """Awake in bed through the afternoon: a remark after noon, mid-afternoon, evening."""
        if gentle(self.hass):
            return None  # ill, sad or a child: not something to remark on
        if not (ctx.in_bed and ctx.people and ctx.in_bed_since
                and IN_BED_FROM <= now.hour < IN_BED_UNTIL):
            return None
        hours = int((now - ctx.in_bed_since).total_seconds() // 3600)
        if now - ctx.in_bed_since < IN_BED_AT_LEAST or not self._awake(ctx):
            return None  # just lay down, or napping: leave them be
        stage = 0 if now.hour < 15 else 1 if now.hour < 18 else 2
        key = f"in bed {ctx.area}"
        said = self.data.memory.get(key) or ""
        today = now.date().isoformat()
        if said.startswith(today) and int(said.split(" ")[1]) >= stage:
            return None
        self.data.memory.set(key, f"{today} {stage}")
        line = in_bed_line(stage, max(hours, 1))
        return await self.data.announcer.async_announce(AnnounceRequest(chatter=True, 
            facts=line, voice=VOICE_GLADOS, area=ctx.area, glados_line=line,
            awake=True, awake_in_bed=True))

    # Facility notices --------------------------------------------------------------

    async def async_late_notice(self, now: datetime) -> dict[str, Any] | None:
        """Once a night, an hour past someone's bedtime, lights still on."""
        if (at := self.data.memory.stored_at("late notice")) and now - at < timedelta(hours=12):
            return None
        for person in people_home(self.hass):
            bt = bedtime_for(self.hass, self.options, person, now).bedtime
            if bt is None or not (bt + timedelta(hours=1) <= now < bt + timedelta(hours=5)):
                continue
            area = person_area(self.hass, person)
            ctx = describe(self.hass, area, None)
            lights_on = any(e.startswith("light.") and area_of(self.hass, e) == ctx.area
                            and self.hass.states.is_state(e, "on")
                            for e in label_entities(self.hass, LABEL_GLADOS))
            if not lights_on or ctx.in_bed or ctx.quiet or ctx.watching:
                continue
            result = await self.data.announcer.async_announce(AnnounceRequest(chatter=True, 
                facts=late_notice(), voice=VOICE_ANNOUNCER, area=ctx.area, ignore_schedule=True,
                awake=True))
            if result.get("spoken"):
                self.data.memory.set("late notice", now.isoformat())
                return result
        return None

    async def async_notice(self, rooms: list[RoomContext], now: datetime) -> dict[str, Any] | None:
        """A rare, true facility notice where someone is."""
        if (age := self.data.memory.age("facility notice")) is not None and age < NOTICE_EVERY:
            return None
        for ctx in rooms:
            if not ctx.people or not ctx.may_speak or self._quiet(ctx):
                continue
            lines = notice_lines(ctx.area_name, ctx.occupied_minutes // 60, ctx.outside,
                                 degrees(ctx.outside) if ctx.outside is not None else None)
            if not lines:
                continue
            result = await self.data.announcer.async_announce(AnnounceRequest(chatter=True, 
                facts=random.choice(lines), voice=VOICE_ANNOUNCER, area=ctx.area))
            if result.get("spoken"):
                self.data.memory.set("facility notice", now.isoformat())
                return result
        return None

    # The idle remark ------------------------------------------------------------------

    async def async_idle(self, rooms: list[RoomContext], now: datetime) -> dict[str, Any] | None:
        """Once a day: one unprompted remark to fill the silence."""
        talkative = str(self.options.get(CONF_TALKATIVE) or "normal")
        age = self.data.memory.age("idle remark")
        if (self.data.memory.stored_today("idle remark") and talkative != "chatty"
                or age is not None and age < IDLE_APART.get(talkative, timedelta(0))):
            return None
        for ctx in rooms:
            if not ctx.people or ctx.occupied_minutes < 20 or not ctx.may_speak or self._quiet(ctx):
                continue
            playing = next((s.attributes.get("media_title") for s in self.hass.states.async_all("media_player")
                            if s.state == "playing" and s.attributes.get("media_title")
                            and area_of(self.hass, s.entity_id) in (ctx.area, None)), "")
            notes = self.data.memory.notes()[:3]
            # Notes, not sentences: a small model recites sentences it is given.
            facts = (f"Notes. Time: {now.strftime('%A')} {clock(now)}. Room: {ctx.area_name}, "
                     f"occupied {ctx.occupied_minutes} min.")
            if ctx.temperature is not None:
                facts += f" Temperature: {degrees(ctx.temperature)} degrees."
            if playing:
                facts += f" Playing: {playing}."
            if notes:
                facts += " File: " + "; ".join(notes) + "."
            line = await async_say(
                self.hass, self.options, facts,
                task=("Nobody asked. One unprompted remark to fill the silence, using this "
                      f"technique: {random.choice(TECHNIQUES)}. One or two short sentences. "
                      "Never read the notes out; use at most one detail from them."),
                fallback="")
            line = strip_recited(line, facts)
            if not line:
                return None
            result = await self.data.announcer.async_announce(AnnounceRequest(chatter=True, 
                facts=line, voice=VOICE_GLADOS, area=ctx.area, glados_line=line))
            if result.get("spoken"):
                self.data.memory.set("idle remark", now.isoformat())
                return result
        return None
