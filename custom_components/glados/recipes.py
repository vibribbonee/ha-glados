"""Recipes: little rules anyone makes on her page, without code.

When something happens (an entity changes, goes above or below a number, a tag is
scanned, a time of day), and only if (someone is home, between two times), she says
something (in a room, where people are, or everywhere), sends a push, and runs
scripts, scenes or devices. "Ask first" makes the run a button on the phone instead:
nothing is switched on unasked.

What she says goes through the Announcer like everything else, so the quiet rules
hold: nobody is woken by a recipe. A recipe is plain data (a dict), so it can be shared
as text and pasted into another house.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import re
import secrets
from typing import Any

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.util import dt as dt_util

from .announce import AnnounceRequest
from .const import VOICE_ANNOUNCER, VOICE_GLADOS

KEY = "recipes"  # memory: a JSON list of recipes
ACTION = "GLADOS_RECIPE_{}"  # the phone button that runs an "ask first" recipe
RUNS_ON = {"script", "scene", "automation", "switch", "light", "fan", "input_boolean",
           "media_player", "climate", "button", "input_button", "vacuum", "cover"}  # never a lock

# The form on her page: Home Assistant's own pickers.
FIELDS: list[dict[str, Any]] = [
    {"name": "name", "required": True, "selector": {"text": {}}, "label": "Name",
     "help": "What it is, for you: \"Dryer done\"."},
    {"name": "trigger", "required": True, "default": "entity",
     "selector": {"select": {"options": [
         {"value": "entity", "label": "Something changes"},
         {"value": "time", "label": "A time of day"}], "mode": "list"}},
     "label": "When", "help": "A tag scanned is something changing: pick the tag."},
    {"name": "entity", "selector": {"entity": {}}, "label": "What changes",
     "help": "Any entity: a sensor, a switch, a door, a tag, a person."},
    {"name": "to", "selector": {"text": {}}, "label": "Becomes",
     "help": "on, off, home, open, … Empty: any change (a tag scanned, a button pressed)."},
    {"name": "above", "selector": {"number": {"mode": "box", "step": "any"}}, "label": "Goes above",
     "help": "For numbers: when it rises past this."},
    {"name": "below", "selector": {"number": {"mode": "box", "step": "any"}}, "label": "Drops below",
     "help": "For numbers: when it falls past this. The dryer's power below 5 W: it is done."},
    {"name": "for_minutes", "default": 0,
     "selector": {"number": {"min": 0, "max": 1440, "mode": "box", "unit_of_measurement": "min"}},
     "label": "For at least", "help": "It has to stay like that this long first."},
    {"name": "at", "selector": {"time": {}}, "label": "At", "help": "For a time of day."},
    {"name": "someone_home", "default": True, "selector": {"boolean": {}}, "label": "Only when someone is home",
     "help": ""},
    {"name": "after", "selector": {"time": {}}, "label": "Only after", "help": ""},
    {"name": "before", "selector": {"time": {}}, "label": "Only before", "help": ""},
    {"name": "say", "selector": {"text": {"multiline": True}}, "label": "She says",
     "help": "In plain words. With her own character on, she may add a remark."},
    {"name": "voice", "default": VOICE_GLADOS,
     "selector": {"select": {"options": [{"value": VOICE_GLADOS, "label": "GLaDOS"},
                                         {"value": VOICE_ANNOUNCER, "label": "The Announcer"}]}},
     "label": "Voice", "help": ""},
    {"name": "area", "selector": {"area": {}}, "label": "In this room",
     "help": "Empty: where people are."},
    {"name": "everywhere", "default": False, "selector": {"boolean": {}}, "label": "Everywhere",
     "help": "Every room someone is in."},
    {"name": "important", "default": False, "selector": {"boolean": {}}, "label": "Important",
     "help": "Also during a film, outside speaking hours and while things in \"Fewer remarks while\" are on. Never past sleep or Do Not Disturb."},
    {"name": "push", "default": False, "selector": {"boolean": {}}, "label": "Push to phones",
     "help": "To everyone at home (everyone, when nobody is). Also when nobody heard her."},
    {"name": "run", "default": [], "selector": {"entity": {"multiple": True, "domain": sorted(RUNS_ON)}},
     "label": "Then run", "help": "Scripts, scenes, automations, or devices to switch on."},
    {"name": "ask", "default": False, "selector": {"boolean": {}}, "label": "Ask first",
     "help": "A push with a button instead of running it right away."},
]
NAMES = {f["name"] for f in FIELDS}


def load(memory: Any) -> list[dict[str, Any]]:
    try:
        found = json.loads(memory.get(KEY) or "[]")
    except ValueError:
        return []
    return [r for r in found if isinstance(r, dict) and r.get("id")]


def clean(recipe: dict[str, Any]) -> dict[str, Any]:
    """Only the known fields; a new one gets an id. Raises ValueError when it can't work."""
    kept = {k: v for k, v in recipe.items() if k in NAMES and v not in (None, "")}
    kept["id"] = str(recipe.get("id") or secrets.token_hex(4))
    kept["on"] = bool(recipe.get("on", True))
    if not str(kept.get("name") or "").strip():
        raise ValueError("A recipe needs a name.")
    if kept.get("trigger", "entity") == "entity" and not kept.get("entity"):
        raise ValueError("Pick what changes.")
    if kept.get("trigger") == "time" and not kept.get("at"):
        raise ValueError("Pick a time.")
    if not (kept.get("say") or kept.get("push") or kept.get("run")):
        raise ValueError("Give it something to do: say something, push, or run something.")
    kept["run"] = [e for e in kept.get("run") or [] if isinstance(e, str) and e.split(".")[0] in RUNS_ON]
    return kept


def save(memory: Any, recipes: list[dict[str, Any]]) -> None:
    memory.set(KEY, json.dumps(recipes))


def shared(recipe: dict[str, Any]) -> str:
    """A recipe as text to paste into another house (no id, so it gets its own there)."""
    return json.dumps({k: v for k, v in recipe.items() if k not in ("id", "on")}, ensure_ascii=False)


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def matches(recipe: dict[str, Any], state: State | None) -> bool:
    """Is the entity now as the recipe wants it?"""
    if state is None or state.state in ("unavailable", "unknown"):
        return False
    to = str(recipe.get("to") or "").strip().lower()
    if to and state.state.lower() != to:
        return False
    above, below = _number(recipe.get("above")), _number(recipe.get("below"))
    if above is not None or below is not None:
        value = _number(state.state)
        if value is None or (above is not None and value <= above) or (below is not None and value >= below):
            return False
    return True


def _clock(value: Any) -> tuple[int, int] | None:
    found = re.match(r"^(\d{1,2}):(\d{2})", str(value or ""))
    return (int(found[1]), int(found[2])) if found else None


def allowed(hass: HomeAssistant, recipe: dict[str, Any], now: datetime) -> bool:
    from .people import people_home
    if recipe.get("someone_home", True) and not people_home(hass):
        return False
    minutes = now.hour * 60 + now.minute
    after, before = _clock(recipe.get("after")), _clock(recipe.get("before"))
    start = after[0] * 60 + after[1] if after else None
    end = before[0] * 60 + before[1] if before else None
    if start is not None and end is not None and start > end:  # over midnight: 22:00 to 07:00
        return minutes >= start or minutes < end
    return (start is None or minutes >= start) and (end is None or minutes < end)


class Recipes:
    """Watches what the recipes watch, and does what they say."""

    def __init__(self, hass: HomeAssistant, data: Any) -> None:
        self.hass = hass
        self.data = data
        self._stops: list[CALLBACK_TYPE] = []
        self._waiting: dict[str, CALLBACK_TYPE] = {}
        self.ran: list[dict[str, Any]] = []  # for the page and tests: what fired, newest last

    def start(self) -> CALLBACK_TYPE:
        self.reload()
        stop_buttons = self.hass.bus.async_listen("mobile_app_notification_action", self._button)

        def stop() -> None:
            stop_buttons()
            self._stop()
        return stop

    def _stop(self) -> None:
        for stop in self._stops + list(self._waiting.values()):
            stop()
        self._stops, self._waiting = [], {}

    @callback
    def reload(self) -> None:
        """Watch what the saved recipes watch (after a save on her page)."""
        self._stop()
        for recipe in load(self.data.memory):
            if not recipe.get("on", True):
                continue
            if recipe.get("trigger") == "time":
                if clock := _clock(recipe.get("at")):
                    self._stops.append(async_track_time_change(
                        self.hass, self._at(recipe), hour=clock[0], minute=clock[1], second=0))
            elif entity := recipe.get("entity"):
                self._stops.append(async_track_state_change_event(self.hass, [entity], self._changed(recipe)))

    def _at(self, recipe: dict[str, Any]):
        async def fire(now: datetime) -> None:
            await self.fire(recipe)
        return fire

    def _changed(self, recipe: dict[str, Any]):
        async def changed(event: Event) -> None:
            old, new = event.data.get("old_state"), event.data.get("new_state")
            key = recipe["id"]
            if not matches(recipe, new):
                if stop := self._waiting.pop(key, None):
                    stop()  # it changed back before the time was up
                return
            plain = not (recipe.get("to") or recipe.get("above") is not None or recipe.get("below") is not None)
            if plain:
                if old is not None and new is not None and old.state == new.state and not new.domain == "tag":
                    return  # only an attribute moved: no change for "any change"
            elif matches(recipe, old):
                return  # it was already so: no crossing
            minutes = float(recipe.get("for_minutes") or 0)
            if not minutes:
                await self.fire(recipe)
                return
            if key in self._waiting:
                return

            async def still(_now: datetime) -> None:
                self._waiting.pop(key, None)
                if matches(recipe, self.hass.states.get(recipe["entity"])):
                    await self.fire(recipe)
            self._waiting[key] = async_call_later(self.hass, timedelta(minutes=minutes), still)
        return changed

    async def fire(self, recipe: dict[str, Any]) -> dict[str, Any]:
        """Do what the recipe says, if it may now."""
        from .addon import async_announce
        now = dt_util.now()
        if not allowed(self.hass, recipe, now):
            return {"ran": False, "why": "not now"}
        result: dict[str, Any] = {"ran": True, "name": recipe.get("name")}
        spoken = False
        if say := str(recipe.get("say") or "").strip():
            heard = await async_announce(self.hass, AnnounceRequest(
                facts=say, voice=str(recipe.get("voice") or VOICE_GLADOS),
                area=recipe.get("area") or None, anywhere=not recipe.get("area"),
                glados_line=say if recipe.get("voice", VOICE_GLADOS) == VOICE_GLADOS else "",
                important=bool(recipe.get("important"))))
            spoken = bool(heard.get("spoken"))
            result["spoken"] = spoken
        run = [e for e in recipe.get("run") or [] if self.hass.states.get(e) is not None]
        if run and recipe.get("ask"):
            await self._push(say or f"{recipe['name']}?", recipe, button=True)
            result["asked"] = run
        elif run:
            await run_entities(self.hass, run)
            result["switched"] = run
        if recipe.get("push") and (say or not run) and not (recipe.get("ask") and run):
            await self._push(say or str(recipe.get("name")), recipe)
            result["pushed"] = True
        elif say and not spoken and not run:
            result["unheard"] = True
        self.ran = [*self.ran[-19:], {**result, "at": now.isoformat()}]
        return result

    async def _push(self, message: str, recipe: dict[str, Any], button: bool = False) -> None:
        from .people import people_home, phones, real_people
        who = people_home(self.hass) or real_people(self.hass)
        targets = sorted({p for person in who for p in phones(self.hass, person)})
        if not targets:
            return
        data: dict[str, Any] = {"entity_id": targets, "title": str(recipe.get("name") or "GLaDOS"),
                                "message": message}
        if not button:
            await self.hass.services.async_call("notify", "send_message", data, blocking=True)
            return
        # Buttons need the mobile app's own notify service, one per phone.
        for target in targets:
            service = target.split(".", 1)[1]
            if not self.hass.services.has_service("notify", service):
                continue
            await self.hass.services.async_call("notify", service, {
                "title": data["title"], "message": message,
                "data": {"tag": f"glados-recipe-{recipe['id']}",
                         "actions": [{"action": ACTION.format(recipe["id"]), "title": "Do it"}]}},
                blocking=True)

    async def _button(self, event: Event) -> None:
        action = str(event.data.get("action") or "")
        for recipe in load(self.data.memory):
            if action == ACTION.format(recipe["id"]):
                await run_entities(self.hass, [e for e in recipe.get("run") or []
                                               if self.hass.states.get(e) is not None])


async def run_entities(hass: HomeAssistant, entities: list[str]) -> None:
    """Run scripts and automations, set scenes, press buttons, switch the rest on."""
    for entity_id in entities:
        domain = entity_id.split(".")[0]
        if domain == "automation":
            service = ("automation", "trigger")
        elif domain in ("button", "input_button"):
            service = (domain, "press")
        elif domain == "vacuum":
            service = ("vacuum", "start")
        elif domain == "cover":
            service = ("cover", "open_cover")
        else:
            service = ("homeassistant", "turn_on")
        await hass.services.async_call(*service, {"entity_id": entity_id}, blocking=True)
