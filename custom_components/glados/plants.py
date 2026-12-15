"""Thirsty plants.

She likes plants. They are quiet, they grow when treated correctly, and they never ask
her anything. So she notices when one is dry: a soil moisture sensor below its minimum,
or a Plant integration entity that reports a moisture problem.

Said in the plant's room when someone is there in the daytime, once a day, and twice at
most per dry spell. Nobody in that room by the evening of the second day: a push. Watered
(well above the minimum again), it starts over.
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from .announce import AnnounceRequest
from .const import CONF_PLANTS, LABEL_IGNORE, VOICE_GLADOS
from .people import people_home, phones, real_people
from .registry import area_name, area_of, label_entities
from .rooms import describe
from .setpieces import plant_line

if TYPE_CHECKING:
    from . import GladosData

DRY, WET = 20.0, 35.0  # percent soil moisture, when the plant says nothing itself
DAY_FROM, DAY_UNTIL = 9, 21
PUSH_AT = 19
TOLD = "plant {}"  # "<first dry date> <times told>"
_PLANT_NAME = re.compile(r"plant|soil|flora|flower|bloem|plant|pflanz|plante|planta|pianta|blom|kasvi|ro[sś]lin|"
                         r"monstera|ficus|cactus|basil|herb|kruid|orchid|fern|palm", re.I)


def _number(state: State | None) -> float | None:
    try:
        return float(state.state) if state is not None else None
    except ValueError:
        return None


def plant_name(state: State) -> str:
    """'Monstera soil moisture' reads as 'Monstera'."""
    name = re.sub(r"\s*(soil\s*)?(moisture|humidity|vocht(igheid)?|feuchtigkeit)\s*$", "", state.name, flags=re.I)
    return name.strip() or "plant"


def thirsty(hass: HomeAssistant) -> list[tuple[State, bool]]:
    """(the plant's state, is it dry) for every plant she can see."""
    ignored = label_entities(hass, LABEL_IGNORE)
    found = []
    for state in hass.states.async_all("plant"):
        if state.entity_id in ignored:
            continue
        problem = str(state.attributes.get("problem") or "").lower()
        found.append((state, "moisture low" in problem or "moisture_low" in problem))
    for state in hass.states.async_all("sensor"):
        if (state.attributes.get("device_class") != "moisture" or state.entity_id in ignored
                or not _PLANT_NAME.search(f"{state.entity_id} {state.name}")
                or (value := _number(state)) is None):
            continue
        found.append((state, value < DRY))
    return found


class Plants:
    """Notices the plants, now and then, on their behalf."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data

    async def async_tick(self, now: datetime | None = None) -> dict[str, Any] | None:
        if not self.data.options.get(CONF_PLANTS, True):
            return None
        now = dt_util.now()
        memory = self.data.memory
        for state, dry in thirsty(self.hass):
            key = TOLD.format(state.entity_id)
            value = _number(state)
            if not dry:
                if memory.get(key) and (state.domain == "plant" or (value or 0) >= WET):
                    memory.forget(key)  # watered
                continue
            since, _, told = (memory.get(key) or f"{now.date().isoformat()} 0").partition(" ")
            told_n = int(told or 0)
            if memory.get(key) is None:
                memory.set(key, f"{since} 0")
            if told_n >= 2 or memory.stored_today(f"plant said {state.entity_id}") \
                    or not DAY_FROM <= now.hour < DAY_UNTIL or not people_home(self.hass):
                continue
            area = area_of(self.hass, state.entity_id)
            ctx = describe(self.hass, area) if area else None
            if ctx is not None and ctx.occupied and ctx.satellite:
                line = plant_line(plant_name(state), area_name(self.hass, area), told_n)
                result = await self.data.announcer.async_announce(AnnounceRequest(
                    facts=line, voice=VOICE_GLADOS, area=area, glados_line=line, chatter=True))
                if result.get("spoken"):
                    memory.set(key, f"{since} {told_n + 1}")
                    memory.set(f"plant said {state.entity_id}", now.isoformat())
                return result
            if now.hour >= PUSH_AT and since < now.date().isoformat():
                targets = sorted({p for person in real_people(self.hass) for p in phones(self.hass, person)})
                room = f" in the {area_name(self.hass, area)}" if area else ""
                message = f"The {plant_name(state)}{room} needs water."
                if targets:
                    await self.hass.services.async_call(
                        "notify", "send_message",
                        {"entity_id": targets, "title": "Thirsty plant", "message": message}, blocking=True)
                memory.set(key, f"{since} 2")
                return {"spoken": False, "pushed": True, "speech": message}
        return None
