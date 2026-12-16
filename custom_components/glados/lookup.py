"""The devices in the room first, the rest of the house when asked.

Home Assistant's own Assist tools put every exposed device in the prompt. On a big
house that is a long list a small model has to read with every sentence. She gives
the model what is in the room it is spoken to (states included, capped), and a
search for the rest: by name, alias, room or kind. When nothing matches exactly,
the closest names come back, so the model can ask "did you mean the desk lamp?".

Optionally (a setting) she also controls devices herself, so the Assist API can be
switched off on the chat agent: on, off, brightness, temperature, covers. Only
devices exposed to voice assistants; never locks, alarms or anything that unlocks.
"""

from __future__ import annotations

import difflib
import re
from typing import Any

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import area_registry as ar, entity_registry as er

from .registry import area_name, area_of

ROOM_CAP = 30  # entities in the room lines
# Not worth a word in a prompt: buttons, settings, firmware, pictures.
_SKIP = {"update", "button", "select", "number", "text", "image", "event", "tts", "stt",
         "conversation", "assist_satellite", "wake_word", "ai_task", "tag", "time", "date",
         "datetime", "input_button", "zone", "sun", "persistent_notification", "device_tracker"}
NEVER = {"lock", "alarm_control_panel", "camera", "siren"}  # she never operates these
_WORD = re.compile(r"[\w']+")


def _exposed(hass: HomeAssistant, entity_id: str) -> bool:
    try:
        from homeassistant.components.homeassistant.exposed_entities import async_should_expose
    except ImportError:  # pragma: no cover - very old Home Assistant
        return True
    return async_should_expose(hass, "conversation", entity_id)


def exposed(hass: HomeAssistant) -> list[State]:
    """What voice assistants may see, worth mentioning."""
    registry = er.async_get(hass)
    found = []
    for state in hass.states.async_all():
        if state.domain in _SKIP:
            continue
        entry = registry.async_get(state.entity_id)
        if entry and (entry.entity_category is not None or entry.hidden):
            continue
        if _exposed(hass, state.entity_id):
            found.append(state)
    return found


def _names(hass: HomeAssistant, state: State) -> list[str]:
    entry = er.async_get(hass).async_get(state.entity_id)
    aliases = [a for a in (entry.aliases if entry else ()) if isinstance(a, str)]
    return [state.name or state.entity_id, *aliases]


def brief(hass: HomeAssistant, state: State) -> dict[str, Any]:
    """One entity for the model: name, room, state with its unit."""
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    found: dict[str, Any] = {"name": state.name or state.entity_id,
                             "state": f"{state.state} {unit}" if unit else state.state}
    if area := area_of(hass, state.entity_id):
        found["room"] = area_name(hass, area)
    if (brightness := state.attributes.get("brightness")) and state.state == "on":
        found["brightness"] = f"{round(brightness / 2.55)}%"
    if (target := state.attributes.get("temperature")) is not None and state.domain == "climate":
        found["target"] = target
    return found


def room_lines(hass: HomeAssistant, area: str | None) -> str:
    """The exposed devices in the room she is spoken to, with their states."""
    if not area or not (room := area_name(hass, area)):
        return ""
    here = [s for s in exposed(hass) if area_of(hass, s.entity_id) == area]
    if not here:
        return ""
    parts = [f"{s.name or s.entity_id}: {brief(hass, s)['state']}" for s in sorted(
        here, key=lambda s: (s.domain not in ("light", "switch", "climate", "cover", "fan", "media_player"),
                             s.name or ""))[:ROOM_CAP]]
    more = f" (and {len(here) - ROOM_CAP} more: use house_lookup)" if len(here) > ROOM_CAP else ""
    return (f"Spoken to in the {room}. Devices here: " + "; ".join(parts) + more
            + ". For anything elsewhere, use house_lookup.")


def search(hass: HomeAssistant, query: str, room: str = "", limit: int = 15) -> dict[str, Any]:
    """Exposed entities matching the words: names, aliases, room, kind (domain or device class).

    No match: the closest names, for the model to ask which was meant."""
    words = {w.lower() for w in _WORD.findall(query)} - {"the", "a", "my", "in", "de", "het", "mijn"}
    area_ids = {a.id for a in ar.async_get(hass).async_list_areas()
                if room and room.lower() in (a.name.lower(), *[x.lower() for x in a.aliases])}
    scored = []
    candidates = exposed(hass)
    for state in candidates:
        area = area_of(hass, state.entity_id)
        if area_ids and area not in area_ids:
            continue
        names = " ".join(_names(hass, state)).lower()
        kind = f"{state.domain} {state.attributes.get('device_class') or ''}".lower()
        place = area_name(hass, area).lower() if area else ""
        score = sum(3 if w in names else 2 if w in kind else 1 if w in place else 0 for w in words)
        if score or (area_ids and not words):
            scored.append((score, state))
    scored.sort(key=lambda x: (-x[0], x[1].name or ""))
    if scored:
        return {"found": [brief(hass, s) for _, s in scored[:limit]],
                **({"more": len(scored) - limit} if len(scored) > limit else {})}
    names = {n: s for s in candidates for n in _names(hass, s)}
    close = difflib.get_close_matches(query, list(names), n=5, cutoff=0.5)
    return {"found": [], "closest": close} if close else {"found": []}


def pick(hass: HomeAssistant, name: str, room: str = "") -> tuple[State | None, list[str]]:
    """The one exposed entity meant by a name (and room); else the candidates."""
    wanted = name.strip().lower()
    candidates = [s for s in exposed(hass) if s.domain not in NEVER]
    if room:
        candidates = [s for s in candidates
                      if (a := area_of(hass, s.entity_id)) and area_name(hass, a).lower() == room.strip().lower()] \
            or candidates
    exact = [s for s in candidates if wanted in (n.lower() for n in _names(hass, s))]
    if len(exact) == 1:
        return exact[0], []
    if len(exact) > 1:
        return None, [f"{s.name} ({brief(hass, s).get('room', 'no room')})" for s in exact]
    found = search(hass, name, room, limit=5)
    return None, [f["name"] for f in found.get("found", [])] or found.get("closest", [])


async def async_control(hass: HomeAssistant, state: State, action: str, value: float | None,
                        context: Any = None) -> dict[str, Any]:
    """Operate one entity: on, off, brightness, temperature, open, close, position."""
    domain, entity_id = state.domain, state.entity_id
    if domain in NEVER:
        return {"done": False, "why": "she never operates that"}
    service, data = None, {"entity_id": entity_id}
    if action in ("turn_on", "turn_off"):
        if domain == "cover":
            service = ("cover", "open_cover" if action == "turn_on" else "close_cover")
        elif domain in ("scene", "script") and action == "turn_on":
            service = (domain, "turn_on")
        else:
            service = ("homeassistant", action)
    elif action == "brightness" and domain == "light" and value is not None:
        service, data = ("light", "turn_on"), {**data, "brightness_pct": max(1, min(100, int(value)))}
    elif action == "temperature" and domain == "climate" and value is not None:
        service, data = ("climate", "set_temperature"), {**data, "temperature": value}
    elif action in ("open", "close") and domain == "cover":
        service = ("cover", f"{action}_cover")
    elif action == "position" and domain == "cover" and value is not None:
        service, data = ("cover", "set_cover_position"), {**data, "position": max(0, min(100, int(value)))}
    if service is None:
        return {"done": False, "why": f"{action} doesn't work on a {domain}"}
    await hass.services.async_call(*service, data, blocking=True, context=context)
    return {"done": True, "name": state.name, "action": action, **({"value": value} if value is not None else {})}
