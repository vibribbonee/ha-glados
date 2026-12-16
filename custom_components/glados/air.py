"""Air and window warnings, room by room.

Every minute each room is checked:

- CO2 gets worse (fine, stale, critical): warn once, in that room; while it stays
  bad, remind after the reminder time, if one is set;
- CO2 is fresh again (well below stale): forget it, and when it is cold outside
  and a window is open there, say it can be closed;
- a window open in the cold for 20 minutes, in a room someone is in and where
  the air is fine: say so, once per opening;
- the same in a room nobody is in, or a window with no room: say so where
  people are, once per opening.

Nothing is said when the polite rules say no (someone in bed, before an alarm, a
dark bedroom, Do Not Disturb, a video). What could not be said is tried again
the next minute.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_ON
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, State, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .announce import AnnounceRequest
from .const import (
    CONF_CO2_ALERTS,
    CONF_CO2_REMINDER,
    CONF_CO2_REPEATS,
    CONF_COLD_OUTSIDE,
    CONF_BED_WARM_ABOVE,
    CONF_BED_WARMER_OFF,
    CONF_HEAT_LEAK_OFF,
    CONF_SCHEDULE,
    DEFAULTS,
    VOICE_ANNOUNCER,
    VOICE_GLADOS,
)
from .people import people_home
from .registry import area_name, area_of
from .rooms import RoomContext, describe
from .setpieces import (
    airing_line,
    heat_leak_line,
    heat_off_line,
    CO2_STALE,
    STYLE_GLADOS,
    STYLE_OFF,
    co2_announcement,
    co2_glados_alone,
    co2_level,
    window_lines,
)

from .airing import advise, minutes_for
from .units import degrees, spoken_degrees
if TYPE_CHECKING:
    from . import GladosData

CHECK_EVERY = timedelta(minutes=1)
FRESH_BELOW = CO2_STALE - 150  # hysteresis: back to fine only well below stale
WINDOW_AFTER, WINDOW_AT_LEAST = timedelta(minutes=20), timedelta(minutes=10)
SHORT_BELOW = 12.0  # Celsius outside: say how long is enough
_RANK = {"fine": 0, "stale": 1, "critical": 2}


_HEAT_ON = ("on", "heat", "heat_cool", "auto")
_COOL_ON = ("on", "cool", "heat_cool", "auto", "dry")


def _running(hass: HomeAssistant, entity_id: str, states: tuple[str, ...]) -> bool:
    state = hass.states.get(entity_id)
    if state is None:
        return False
    if state.domain == "climate":
        action = str(state.attributes.get("hvac_action") or "")
        return state.state in states and action not in ("idle", "off")
    return state.state in states


PAUSED_HEAT = "heat paused {}"


async def _switch(hass: HomeAssistant, entity_ids: list[str], mode: str | None) -> None:
    """Off (mode None), or back to a climate mode or simply on."""
    for entity_id in entity_ids:
        if entity_id.startswith("climate."):
            await hass.services.async_call("climate", "set_hvac_mode", {
                "entity_id": entity_id, "hvac_mode": mode or "off"}, blocking=True)
        else:
            await hass.services.async_call("homeassistant", "turn_on" if mode else "turn_off",
                                           {"entity_id": entity_id}, blocking=True)


def _short(name: str) -> str:
    """'Bedroom window contact sensor' reads as 'Bedroom window'."""
    for tail in (" contact sensor", " contact", " sensor", " plug", " switch"):
        if name.lower().endswith(tail):
            return name[: -len(tail)]
    return name.lower() if name.isupper() else name


def _request(style: str, announcer: str | None, glados: str, area: str | None,
             satellite: str | None = None) -> AnnounceRequest:
    if style == STYLE_GLADOS or announcer is None:
        return AnnounceRequest(facts=glados, voice=VOICE_GLADOS, area=area,
                               glados_line=glados, satellite=satellite)
    return AnnounceRequest(facts=announcer, voice=VOICE_ANNOUNCER, area=area,
                           glados_line=glados, satellite=satellite)


def co2_request(
    style: str, area: str | None, room: str, ppm: float, reminder: bool = False,
    satellite: str | None = None,
) -> AnnounceRequest:
    """The CO2 announcement for this room and reading, in the chosen style."""
    if style == STYLE_GLADOS:
        return _request(style, None, co2_glados_alone(room, ppm, reminder=reminder), area,
                        satellite)
    announcer, glados = co2_announcement(room, ppm, reminder=reminder)
    return _request(style, announcer, glados, area, satellite)


def _open_since(state: State) -> datetime:
    return state.last_changed


SETTLE = timedelta(minutes=3)


class AirWatch:
    """Checks the rooms' air and windows, and warns."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data

    @callback
    def start(self) -> CALLBACK_TYPE:
        """Start checking; returns the stop callback."""
        return async_track_time_interval(self.hass, self.async_tick, CHECK_EVERY)

    @property
    def style(self) -> str:
        return str(self.data.options.get(CONF_CO2_ALERTS) or STYLE_OFF)

    @property
    def max_reminders(self) -> int:
        return int(self.data.options.get(CONF_CO2_REPEATS, DEFAULTS[CONF_CO2_REPEATS]))

    @property
    def cold_below(self) -> float:
        return float(self.data.options.get(CONF_COLD_OUTSIDE, DEFAULTS[CONF_COLD_OUTSIDE]))

    async def async_tick(self, now: datetime | None = None) -> None:
        options = self.data.options
        heat_off = int(options.get(CONF_HEAT_LEAK_OFF) or 0)
        if self.style == STYLE_OFF:
            # The switch-off works on its own, with every warning off.
            for area in ar.async_get(self.hass).async_list_areas():
                if heat_off or self.data.memory.get(PAUSED_HEAT.format(area.id)):
                    await self.async_heat_off(describe(self.hass, area.id), heat_off)
            return
        reminder = timedelta(minutes=int(options.get(CONF_CO2_REMINDER) or 0))
        schedule = str(options.get(CONF_SCHEDULE) or "") or None
        rooms: dict[str, RoomContext] = {}
        for area in ar.async_get(self.hass).async_list_areas():
            ctx = describe(self.hass, area.id, schedule)
            rooms[area.id] = ctx
            if ctx.co2 is not None:
                await self.async_check_room(area.id, area.name, ctx.co2, ctx.occupied,
                                            self.style, reminder, ctx)
            await self.async_check_windows_here(ctx)
            await self.async_check_heat_leak(ctx)
            await self.async_check_bed_warmer(ctx)
            if heat_off or self.data.memory.get(PAUSED_HEAT.format(area.id)):
                await self.async_heat_off(ctx, heat_off)
        await self.async_check_loose_windows(rooms)

    # CO2 ------------------------------------------------------------------

    async def async_check_room(
        self, area: str, room: str, ppm: float, occupied: bool, style: str,
        reminder: timedelta, ctx: RoomContext | None = None,
    ) -> dict[str, Any] | None:
        """Warn, remind or forget for one room. Returns the announcement, if any."""
        memory = self.data.memory
        key = f"air {area}"
        before = memory.get(key) or "fine"
        level = co2_level(ppm)
        if level == "fine":
            if before != "fine" and ppm < FRESH_BELOW:
                memory.set(key, "fine")
                memory.forget(f"air reminders {area}")
                memory.forget(f"air dismissed {area}")
                if ctx is not None and occupied:
                    return await self._fresh_again(ctx, style)
            return None
        if not occupied:
            return None
        if ctx is not None and ctx.open_windows:
            return None  # a window is already open: the air is being seen to, nothing to nag about
        count_key, dismissed_key = f"air reminders {area}", f"air dismissed {area}"
        if _RANK[level] > _RANK.get(before, 0):
            is_reminder = False  # worse than before: always said, dismissed or not
        elif (reminder and (age := memory.age(key)) is not None and age >= reminder
              and not memory.get(dismissed_key)
              and int(memory.get(count_key) or 0) < self.max_reminders):
            is_reminder = True
        else:
            return None
        if (settle := memory.age(f"settle {area}")) is not None and settle < SETTLE:
            return None  # just said good morning here: the air can wait a few minutes
        advice = advise(self.hass, ctx.outside if ctx else None, ctx.temperature if ctx else None)
        out = spoken_degrees(ctx.outside) if ctx is not None and ctx.outside is not None else ""
        if advice.why_not in ("smog", "storm"):
            if is_reminder:
                return None  # nothing they can do about it now
            line = airing_line(advice.why_not, advice.minutes, out, room, ppm)
            req = AnnounceRequest(facts=line, voice=VOICE_ANNOUNCER, area=area)
        else:
            req = co2_request(style, area, room, ppm, reminder=is_reminder)
            if out and (advice.why_not == "heat" or ctx.outside < SHORT_BELOW) and not is_reminder:
                # In the cold, minutes do it: say how many, so it is not left open.
                tip = airing_line("heat" if advice.why_not else "short", advice.minutes, out)
                req.facts = type(req.facts)(f"{req.facts} {tip}")
                if req.voice == VOICE_GLADOS:
                    req.glados_line = req.facts
        req.chatter = is_reminder  # the first warning matters; a repeat can wait for the sleeper
        result = await self.data.announcer.async_announce(req)
        if result.get("spoken"):
            memory.set(key, level)
            memory.set(count_key, str(int(memory.get(count_key) or 0) + 1) if is_reminder else "0")
        return result


    async def _fresh_again(self, ctx: RoomContext, style: str) -> dict[str, Any] | None:
        """After a CO2 warning: in the cold, the open window can be closed."""
        if not self._cold(ctx.outside) or not ctx.open_windows:
            return None
        announcer, glados = window_lines(
            "fresh", style, room=area_name(self.hass, ctx.area), out=degrees(ctx.outside or 0)
        )
        result = await self.data.announcer.async_announce(
            _request(style, announcer, glados, ctx.area)
        )
        if result.get("spoken"):
            for entity_id in ctx.windows:
                self._mark(entity_id)
        return result

    # Windows ----------------------------------------------------------------

    def _cold(self, outside: float | None) -> bool:
        return outside is not None and outside < self.cold_below

    def _long_open(self, entity_id: str) -> State | None:
        """The window's state when it has been open long enough and not yet mentioned."""
        state = self.hass.states.get(entity_id)
        if state is None or state.state != STATE_ON:
            return None
        # Twice the time it takes to air the room: ten minutes in a frost, twenty at eight degrees.
        outside = describe(self.hass, None).outside
        patient = min(WINDOW_AFTER, max(WINDOW_AT_LEAST, 2 * timedelta(minutes=minutes_for(outside))))
        if dt_util.utcnow() - _open_since(state) < patient:
            return None
        if self.data.memory.get(f"window {entity_id}") == _open_since(state).isoformat():
            return None
        return state

    def _mark(self, entity_id: str) -> None:
        state = self.hass.states.get(entity_id)
        if state is not None and state.state == STATE_ON:
            self.data.memory.set(f"window {entity_id}", _open_since(state).isoformat())

    def _minutes(self, state: State) -> int:
        return int((dt_util.utcnow() - _open_since(state)).total_seconds() // 60)

    async def async_check_windows_here(self, ctx: RoomContext) -> dict[str, Any] | None:
        """A window open in the cold, in a room someone is in, with the air fine."""
        if not ctx.occupied or not self._cold(ctx.outside):
            return None
        if ctx.co2 is not None and ctx.co2 >= CO2_STALE:
            return None  # the window is doing its job
        if (self.data.memory.get(f"air {ctx.area}") or "fine") != "fine":
            # Still airing out after a CO2 warning: "fresh again, close the window"
            # comes when it is done, so nothing about the window until then.
            return None
        for entity_id in ctx.windows:
            if (state := self._long_open(entity_id)) is None:
                continue
            announcer, glados = window_lines(
                "open", self.style, window=state.name, room=area_name(self.hass, ctx.area),
                minutes=self._minutes(state), out=degrees(ctx.outside or 0),
            )
            result = await self.data.announcer.async_announce(
                _request(self.style, announcer, glados, ctx.area)
            )
            if result.get("spoken"):
                self._mark(entity_id)
            return result
        return None

    async def async_check_heat_leak(self, ctx: RoomContext) -> dict[str, Any] | None:
        """A heater or cooler running in a room with a window open: one remark.

        Said once per occurrence (the same devices on with the same windows open),
        when either is the newer: switching the heater on with the window open, or
        opening the window with the heater on. The room's own devices, or ones with no
        room when it has none of its own.
        """
        key = f"leak {ctx.area}"
        # The room's own, or devices with no room when it has none (as for comfort).
        heat = [e for e in ctx.heaters if _running(self.hass, e, _HEAT_ON)]
        cool = [e for e in ctx.coolers if _running(self.hass, e, _COOL_ON)]
        kind, running = ("heat", heat) if heat else ("cool", cool)
        # Once per window opening: a heater cycling on and off (a thermostat, a
        # blanket's own timer) while the window stays open is the same situation.
        opened = [st.last_changed.isoformat() for w in ctx.open_windows
                  if (st := self.hass.states.get(w)) is not None]
        signature = "|".join(sorted(ctx.open_windows) + sorted(opened)) if running and ctx.open_windows else ""
        memory = self.data.memory
        before = memory.get(key) or ""
        if signature == before:
            return None
        if not signature and ctx.open_windows:
            return None  # the heater cycled off, the window is still open: same opening
        memory.set(key, signature)  # once per occurrence, said or not
        if not signature or not ctx.occupied:
            return None
        device = self.hass.states.get(running[0])
        line = heat_leak_line(kind, _short(device.name if device else "heater"),
                              _short(ctx.open_windows[0]),
                              degrees(ctx.outside) if ctx.outside is not None else None)
        # Someone just did this, so they are awake and nearby: the speaking
        # schedule does not apply, the sleep and quiet rules do.
        return await self.data.announcer.async_announce(AnnounceRequest(
            facts=line, voice=VOICE_GLADOS, area=ctx.area, glados_line=line,
            ignore_schedule=True))

    async def async_check_bed_warmer(self, ctx: RoomContext) -> dict[str, Any] | None:
        """A bed warmer switched on in a warm room: said once, and switched off if wanted.

        Once per switch-on. The room's air conditioning, if it has one, is mentioned:
        on a hot night that is what helps. Never anything switched on.
        """
        options = self.data.options
        warm = float(options.get(CONF_BED_WARM_ABOVE, DEFAULTS[CONF_BED_WARM_ABOVE]))
        if ctx.temperature is None or ctx.temperature < warm:
            return None
        for entity_id in ctx.bed_warmers:
            state = self.hass.states.get(entity_id)
            if state is None or not _running(self.hass, entity_id, _HEAT_ON):
                continue
            key = f"bed warmer {entity_id}"
            if self.data.memory.get(key) == state.last_changed.isoformat():
                continue
            self.data.memory.set(key, state.last_changed.isoformat())
            off = bool(options.get(CONF_BED_WARMER_OFF, DEFAULTS[CONF_BED_WARMER_OFF]))
            if off:
                await _switch(self.hass, [entity_id], None)
            name = _short(state.name)
            cooler = next((self.hass.states.get(e) for e in ctx.coolers
                           if not _running(self.hass, e, _COOL_ON)), None)
            line = (f"The {name} is on, and it is already {degrees(ctx.temperature)} in here. "
                    + ("I switched it off. " if off else "")
                    + (f"The {_short(cooler.name)} would do more for you tonight." if cooler is not None
                       else ("" if off else "You may not need it tonight.")))
            if not ctx.occupied:
                return {"spoken": False, "switched_off": [entity_id] if off else []}
            return await self.data.announcer.async_announce(AnnounceRequest(
                facts=line.strip(), voice=VOICE_GLADOS, area=ctx.area, glados_line=line.strip()))
        return None

    async def async_heat_off(self, ctx: RoomContext, after_minutes: int) -> dict[str, Any] | None:
        """A window open this long with the heating or cooling on: switch it off.

        What it was is kept, and put back when every window in the room is shut,
        unless someone has changed it since. 0 minutes: never switched off.
        """
        memory = self.data.memory
        key = PAUSED_HEAT.format(ctx.area)
        paused: dict[str, str] = json.loads(memory.get(key) or "{}")
        open_ = [self.hass.states.get(w) for w in ctx.windows
                 if self.hass.states.is_state(w, STATE_ON)]
        if not open_:
            if paused:
                memory.forget(key)
                await self._restore(paused)
            return None
        if not after_minutes:
            return None
        since = min(s.last_changed for s in open_ if s is not None)
        if dt_util.now() - since < timedelta(minutes=after_minutes):
            return None
        running = [e for e in ctx.heaters if _running(self.hass, e, _HEAT_ON)]
        running += [e for e in ctx.coolers if e not in running and _running(self.hass, e, _COOL_ON)]
        running = [e for e in running if e not in paused]
        if not running:
            return None
        for e in running:
            paused[e] = self.hass.states.get(e).state
        memory.set(key, json.dumps(paused))
        await _switch(self.hass, running, None)
        names = " and ".join(_short(self.hass.states.get(e).name) for e in running)
        line = heat_off_line(names, _short(open_[0].name), after_minutes)
        if not ctx.occupied:
            return {"spoken": False, "switched_off": running}
        result = await self.data.announcer.async_announce(AnnounceRequest(
            facts=line, voice=VOICE_GLADOS, area=ctx.area, glados_line=line,
            ignore_schedule=True))
        return {**result, "switched_off": running}

    async def _restore(self, paused: dict[str, str]) -> None:
        """Back to what it was, for what nobody touched while the window was open."""
        back = {e: was for e, was in paused.items()
                if (s := self.hass.states.get(e)) is not None and s.state == "off"}
        for entity_id, was in back.items():
            await _switch(self.hass, [entity_id], was)

    async def async_check_loose_windows(
        self, rooms: dict[str, RoomContext]
    ) -> dict[str, Any] | None:
        """A window open in the cold where nobody is: tell whoever is home."""
        if not people_home(self.hass):
            return None
        outside = next((c.outside for c in rooms.values() if c.outside is not None), None)
        if outside is None:
            outside = describe(self.hass, None).outside
        if not self._cold(outside):
            return None
        for state in self.hass.states.async_all("binary_sensor"):
            if state.attributes.get("device_class") != "window":
                continue
            area = area_of(self.hass, state.entity_id)
            if area and rooms.get(area) and rooms[area].occupied:
                continue  # handled in the room itself
            if self._long_open(state.entity_id) is None:
                continue
            announcer, glados = window_lines(
                "empty", self.style, window=state.name,
                room=area_name(self.hass, area) if area else "",
                minutes=self._minutes(state), out=degrees(outside or 0),
            )
            result = await self.data.announcer.async_announce(
                _request(self.style, announcer, glados, None)
            )
            if result.get("spoken"):
                self._mark(state.entity_id)
            return result
        return None


def dismiss_air(memory, area: str) -> None:
    """'I know, I'm keeping the window closed': no reminders until the air is fresh again."""
    memory.set(f"air dismissed {area}", "yes")
