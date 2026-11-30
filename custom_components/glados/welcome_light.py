"""Welcome light: coming home in the dark, a light is already on for you.

Any light labelled glados_welcome. When someone comes home after sunset (away at
least 10 minutes), the off ones go on dim and warm: those in the room they are
in when she knows it, otherwise all of them (usually the hall). Lights already
on are left alone. Works on its own, with Welcome home off.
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
WARM_KELVIN = 2700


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
            if not (lights := here or lights):
                continue
            for entity_id in lights:
                modes = self.hass.states.get(entity_id).attributes.get("supported_color_modes") or []
                data: dict[str, Any] = {"entity_id": entity_id, "brightness_pct": brightness}
                if "color_temp" in modes:
                    data["color_temp_kelvin"] = WARM_KELVIN
                await self.hass.services.async_call("light", "turn_on", data, blocking=True)
            done.append({"spoken": False, "welcome_light": lights, "person": person.entity_id})
        return done
