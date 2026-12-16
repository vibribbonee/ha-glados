"""Lower the music while a voice satellite listens or speaks.

When a satellite in a room starts listening, thinking or answering (you talking
to it, or GLaDOS announcing), every speaker playing in that room is lowered to
the "Lower music to" level. When all satellites in the room are idle again,
each one goes back to its own volume, unless someone changed it meanwhile.

Found by area: any room, any satellite, any speaker. Left alone: the
satellite's own speaker, speaker groups, muted speakers, players that cannot set
their volume, and anything already quieter than the level.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_filtered, TrackStates

from .const import CONF_DUCK
from .audio import sends_sound_elsewhere
from .registry import area_of, device_of

if TYPE_CHECKING:
    from . import GladosData

_LOGGER = logging.getLogger(__name__)

BUSY = ("listening", "processing", "responding")
PLAYING = ("playing", "buffering")
GIVE_BACK_AFTER = timedelta(seconds=1)  # a short gap between hearing you and answering
NEVER_LONGER = timedelta(minutes=2)  # a satellite stuck "busy" does not keep the music down
TOLERANCE = 0.03  # speakers round to their own volume steps (a soundbar, a Cast group)


class Ducking:
    """Lowers and restores the speakers of a room around its satellites."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self.lowered: dict[str, dict[str, float]] = {}  # area -> {player: volume before}
        self._timers: dict[str, CALLBACK_TYPE] = {}

    @property
    def level(self) -> float:
        return float(self.data.options.get(CONF_DUCK, 10) or 0) / 100

    @callback
    def start(self) -> CALLBACK_TYPE:
        tracker = async_track_state_change_filtered(
            self.hass, TrackStates(False, set(), {"assist_satellite"}), self._changed)

        @callback
        def stop() -> None:
            tracker.async_remove()
            for cancel in self._timers.values():
                cancel()

        return stop

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        if self.level <= 0:
            return
        new, old = event.data["new_state"], event.data["old_state"]
        if new is None:
            return
        area = area_of(self.hass, new.entity_id)
        if not area:
            return
        if new.state in BUSY and (old is None or old.state not in BUSY):
            self.hass.async_create_task(self.async_lower(area, new.entity_id))
        elif new.state not in BUSY and not self._busy(area):
            self._later(area, GIVE_BACK_AFTER)

    def _busy(self, area: str) -> bool:
        return any(s.state in BUSY and area_of(self.hass, s.entity_id) == area
                   for s in self.hass.states.async_all("assist_satellite"))

    def _later(self, area: str, delay: timedelta) -> None:
        if cancel := self._timers.pop(area, None):
            cancel()

        @callback
        def _due(_now) -> None:
            self._timers.pop(area, None)
            if delay == GIVE_BACK_AFTER and self._busy(area):
                return  # it answered straight after listening: keep it down
            self.hass.async_create_task(self.async_restore(area))

        self._timers[area] = async_call_later(self.hass, delay, _due)

    def players(self, area: str, satellite: str) -> list[str]:
        """The speakers to lower in this room, one per device."""
        own = device_of(self.hass, satellite)
        chosen: dict[str, str] = {}
        for state in self.hass.states.async_all("media_player"):
            if area_of(self.hass, state.entity_id) != area or state.state not in PLAYING:
                continue
            attrs = state.attributes
            if not int(attrs.get("supported_features") or 0) & MediaPlayerEntityFeature.VOLUME_SET:
                continue
            if sends_sound_elsewhere(state) or attrs.get("assumed_state"):
                continue  # a TV playing through a soundbar: its volume is not what you hear
            members = attrs.get("group_members") or attrs.get("entity_id") or []
            if isinstance(members, (list, tuple)) and len([m for m in members if m != state.entity_id]):
                continue  # a group: its members are lowered themselves
            volume = attrs.get("volume_level")
            if attrs.get("is_volume_muted") or not isinstance(volume, (int, float)):
                continue
            if volume <= self.level + TOLERANCE:
                continue
            device = device_of(self.hass, state.entity_id)
            if device and device == own:
                continue  # the satellite's own speaker: it is the one talking
            chosen.setdefault(device or state.entity_id, state.entity_id)
        return sorted(chosen.values())

    async def async_lower(self, area: str, satellite: str) -> list[str]:
        if cancel := self._timers.pop(area, None):
            cancel()
        before = self.lowered.setdefault(area, {})
        new = [p for p in self.players(area, satellite) if p not in before]
        for player in new:
            before[player] = float(self.hass.states.get(player).attributes["volume_level"])
        if new:
            await self.hass.services.async_call(
                "media_player", "volume_set", {"entity_id": new, "volume_level": self.level},
                blocking=True)
        async def too_long(_now: datetime) -> None:
            await self.async_restore(area)

        self._timers[area] = async_call_later(self.hass, NEVER_LONGER, too_long)
        return new

    async def async_restore(self, area: str) -> list[str]:
        if cancel := self._timers.pop(area, None):
            cancel()
        restored = []
        for player, volume in self.lowered.pop(area, {}).items():
            state = self.hass.states.get(player)
            level = state.attributes.get("volume_level") if state else None
            if (isinstance(level, (int, float)) and abs(level - self.level) > TOLERANCE
                    and abs(level - volume) > TOLERANCE):
                # Neither the lowered level nor the old one (a device that never reports
                # its new volume, such as a TV over ARC, still shows the old): someone
                # set it themselves meanwhile, theirs.
                continue
            if state is None or state.state in ("unavailable", "unknown"):
                continue
            try:
                await self.hass.services.async_call(
                    "media_player", "volume_set", {"entity_id": player, "volume_level": volume},
                    blocking=True)
                restored.append(player)
            except Exception:  # noqa: BLE001  (one speaker failing never keeps the others down)
                _LOGGER.warning("Could not give %s its volume back", player)
        return restored

    def as_dict(self) -> dict[str, Any]:
        return {"level": self.level, "lowered": self.lowered}
