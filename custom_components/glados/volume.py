"""Her volume through the day: the voice satellites quieter at night.

Between "Night volume from" and "until", the speaker of every voice satellite
(the media player on the same device) goes down to the night volume, if it is
louder. In the morning each goes back to its own day volume, unless someone
changed it during the night. 0 %: never touched.
"""

from __future__ import annotations

from datetime import datetime, time
import json
from typing import TYPE_CHECKING, Any

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_NIGHT_FROM, CONF_NIGHT_UNTIL, CONF_NIGHT_VOLUME, DEFAULTS
from .dates import parse_time
from .registry import device_of

if TYPE_CHECKING:
    from . import GladosData

KEY = "night volume"
TOLERANCE = 0.005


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

    async def _set(self, player: str, volume: float) -> None:
        await self.hass.services.async_call(
            "media_player", "volume_set", {"entity_id": player, "volume_level": round(volume, 2)},
            blocking=True)
