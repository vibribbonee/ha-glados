"""Welcome light: coming home in the dark, a light is already on for you.

Any light labelled glados_welcome. When someone comes home after sunset (away at
least 10 minutes), the off ones go on dim and warm: those in the room they are
in when she knows it, otherwise all of them (usually the hall).

- A room with a presence or occupancy sensor waits for it (up to 10 minutes), so
  the bedroom strip comes on as you walk in, not while you're still at the door.
- A room where another light is already on is left alone, and so is a welcome
  light that is already on.
- Warm: a colour temperature where the light has one, else a warm orange.

Works on its own, with Welcome home off.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_WELCOME_LIGHT, LABEL_WELCOME
from .people import person_area, real_people
from .registry import area_of, label_entities

if TYPE_CHECKING:
    from . import GladosData

AWAY_AT_LEAST = timedelta(minutes=10)
WAIT_FOR_ROOM = timedelta(minutes=10)
WARM_KELVIN = 2700
WARM_RGB = (255, 147, 41)
_PRESENCE = ("presence", "occupancy", "motion")
_COLOUR = ("hs", "xy", "rgb", "rgbw", "rgbww")


def dark(hass: HomeAssistant, now: datetime) -> bool:
    """The sun is down; without a sun entity, between 18:00 and 07:00."""
    if (sun := hass.states.get("sun.sun")) is not None:
        return sun.state == "below_horizon"
    return now.hour >= 18 or now.hour < 7


class WelcomeLight:
    """Switches the welcome lights on for whoever comes home in the dark."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self.waiting: dict[str, tuple[datetime, str]] = {}  # light -> (until, person)

    async def async_tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        brightness = int(self.data.options.get(CONF_WELCOME_LIGHT) or 0)
        now = dt_util.now()
        memory = self.data.memory
        done = []
        for person in real_people(self.hass):
            key = f"light presence {person.entity_id}"
            state = "home" if person.home else "away"
            before = memory.get(key)
            if before == state:
                continue
            left = memory.stored_at(key)
            memory.set(key, state)
            if (not brightness or before != "away" or state != "home" or left is None
                    or now - left < AWAY_AT_LEAST or not dark(self.hass, now)):
                continue
            lights = [e for e in label_entities(self.hass, LABEL_WELCOME)
                      if e.startswith("light.") and self.hass.states.is_state(e, "off")]
            area = person_area(self.hass, person)
            here = [e for e in lights if area and area_of(self.hass, e) == area]
            for entity_id in here or lights:
                self.waiting[entity_id] = (now + WAIT_FOR_ROOM, person.entity_id)
        # Each waiting light goes on once someone is in its room (or straight away
        # where the room has no presence sensor).
        lit: dict[str, list[str]] = {}
        for entity_id, (until, who) in list(self.waiting.items()):
            room = area_of(self.hass, entity_id)
            if now > until or not self.hass.states.is_state(entity_id, "off") or (
                    room and self._other_light_on(room, entity_id)):
                del self.waiting[entity_id]
                continue
            sensors = self._presence(room)
            if sensors and not any(self.hass.states.is_state(e, "on") for e in sensors):
                continue  # not in the room yet
            del self.waiting[entity_id]
            await self._warm(entity_id, brightness)
            lit.setdefault(who, []).append(entity_id)
        done += [{"spoken": False, "welcome_light": ids, "person": who} for who, ids in lit.items()]
        return done

    def _presence(self, room: str | None) -> list[str]:
        if not room:
            return []
        return [s.entity_id for s in self.hass.states.async_all("binary_sensor")
                if s.attributes.get("device_class") in _PRESENCE and area_of(self.hass, s.entity_id) == room]

    def _other_light_on(self, room: str, entity_id: str) -> bool:
        return any(s.state == "on" and s.entity_id != entity_id and area_of(self.hass, s.entity_id) == room
                   for s in self.hass.states.async_all("light"))

    async def _warm(self, entity_id: str, brightness: int) -> None:
        modes = self.hass.states.get(entity_id).attributes.get("supported_color_modes") or []
        data: dict[str, Any] = {"entity_id": entity_id, "brightness_pct": brightness}
        if "color_temp" in modes:
            data["color_temp_kelvin"] = WARM_KELVIN
        elif any(m in modes for m in _COLOUR):
            data["rgb_color"] = list(WARM_RGB)
        await self.hass.services.async_call("light", "turn_on", data, blocking=True)
