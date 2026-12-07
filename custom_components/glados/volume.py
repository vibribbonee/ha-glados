"""Her volume through the day: the voice satellites quieter at night.

Between "Night volume from" and "until", the speaker of every voice satellite
(the media player on the same device) goes down to the night volume, if it is
louder. In the morning each goes back to its own day volume, unless someone
changed it during the night. 0 %: never touched.
"""

from __future__ import annotations

from datetime import datetime, time
import json
import re
from typing import TYPE_CHECKING, Any

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_NIGHT_FROM, CONF_NIGHT_UNTIL, CONF_NIGHT_VOLUME, CONF_VOLUME_STEPS, DEFAULTS
from .dates import parse_time
from .registry import device_of

if TYPE_CHECKING:
    from . import GladosData

KEY = "night volume"
STEP_KEY = "volume step"
TOLERANCE = 0.03  # speakers round to their own steps
_STEP = re.compile(r"(\d{1,2})[:.](\d{2})\s*[=-]?\s*(\d{1,3})\s*%?")


def parse_steps(text: str) -> list[tuple[time, int]]:
    """'08:00 35, 11:00 60, 23:00 7' -> [(08:00, 35), (11:00, 60), (23:00, 7)], sorted."""
    steps = []
    for h, m, pct in _STEP.findall(text or ""):
        if int(h) < 24 and int(m) < 60 and int(pct) <= 100:
            steps.append((time(int(h), int(m)), int(pct)))
    return sorted(steps)


def current_step(steps: list[tuple[time, int]], now: time) -> tuple[time, int] | None:
    """The step in force now: the last one started, wrapping round midnight."""
    if not steps:
        return None
    started = [s for s in steps if s[0] <= now]
    return started[-1] if started else steps[-1]


def is_night(now: time, start: time, end: time) -> bool:
    return start <= now < end if start < end else now >= start or now < end


def satellite_speakers(hass: HomeAssistant) -> list[str]:
    """The media players on the same device as a voice satellite."""
    devices = {d for s in hass.states.async_all("assist_satellite") if (d := device_of(hass, s.entity_id))}
    return sorted(
        s.entity_id for s in hass.states.async_all("media_player")
        if device_of(hass, s.entity_id) in devices
        and int(s.attributes.get("supported_features") or 0) & MediaPlayerEntityFeature.VOLUME_SET)


class NightVolume:
    """Lowers the satellites at night and gives them their day volume back."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data

    async def async_tick(self, now: datetime | None = None) -> dict[str, Any] | None:
        options = self.data.options
        if steps := parse_steps(str(options.get(CONF_VOLUME_STEPS) or "")):
            return await self._steps(steps)
        level = float(options.get(CONF_NIGHT_VOLUME) or 0) / 100
        memory = self.data.memory
        lowered: dict[str, float] = json.loads(memory.get(KEY) or "{}")
        start = parse_time(options.get(CONF_NIGHT_FROM) or DEFAULTS[CONF_NIGHT_FROM])
        end = parse_time(options.get(CONF_NIGHT_UNTIL) or DEFAULTS[CONF_NIGHT_UNTIL])
        night = bool(level and start and end and is_night(dt_util.now().time(), start, end))
        if night:
            changed = False
            for player in satellite_speakers(self.hass):
                if player in lowered:
                    continue
                volume = self.hass.states.get(player).attributes.get("volume_level")
                if volume is None or float(volume) <= level + TOLERANCE:
                    continue
                lowered[player] = float(volume)
                changed = True
                await self._set(player, level)
            if changed:
                memory.set(KEY, json.dumps(lowered))
                return {"spoken": False, "night_volume": sorted(lowered)}
            return None
        if not lowered:
            return None
        memory.forget(KEY)
        night_level = level or None
        for player, day in lowered.items():
            state = self.hass.states.get(player)
            now_at = state.attributes.get("volume_level") if state else None
            if now_at is None:
                continue
            if night_level is not None and abs(float(now_at) - night_level) > TOLERANCE:
                continue  # someone changed it in the night: theirs
            await self._set(player, day)
        return {"spoken": False, "day_volume": sorted(lowered)}

    async def _steps(self, steps: list[tuple[time, int]]) -> dict[str, Any] | None:
        """Volume through the day: at each step every satellite speaker gets its volume.
        A change by hand in between is left alone until the next step."""
        step = current_step(steps, dt_util.now().time())
        label = f"{step[0].strftime('%H:%M')} {step[1]}"
        memory = self.data.memory
        if memory.get(STEP_KEY) == label:
            return None
        memory.set(STEP_KEY, label)
        players = satellite_speakers(self.hass)
        for player in players:
            await self._set(player, step[1] / 100)
        return {"spoken": False, "volume_step": label, "players": players}

    async def _set(self, player: str, volume: float) -> None:
        await self.hass.services.async_call(
            "media_player", "volume_set", {"entity_id": player, "volume_level": round(volume, 2)},
            blocking=True)
