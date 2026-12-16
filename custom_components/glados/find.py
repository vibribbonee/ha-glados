"""Where's my phone, my keys, the dog's tag; and ringing it.

Anything findable, for any number of people and things, from what's already in
Home Assistant:

- What can be found: every device with a "Play sound" (or "Ring") button, as
  Google Find My Device, iCloud and tag integrations make; anything labelled
  "GLaDOS ring"; and each person's phones.
- Where it is: a room sensor for it (Bermuda's "<name> Area" or any "<name> …
  room" sensor whose state is an area), else its tracker (home, a zone, away),
  with when it was last seen.
- Taken along: keys, a wallet, a bag (by name, in several languages). Before someone
  leaves she says which room they are in, if not the one the person is in; when the
  house is empty and they are still home, the push about what's left on says so.
- How it rings, in this order: a "GLaDOS ring" button or script of its own, its
  Play sound button, then for a phone the Home Assistant app, loud even on
  silent (Android's alarm stream, an iPhone's critical sound).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util

from .const import LABEL_RING
from .people import Person, android_phones, app_phones, tracker_devices
from .registry import area_name, device_entities, device_of, label_entities, resolve_area

_RING_BUTTON = re.compile(r"play[ _]sound|\bring\b|find[ _]device|make[ _]sound", re.I)
_NOT_RING = re.compile(r"stop", re.I)
_PHONE_WORDS = re.compile(r"\b(phone|telefoon|mobile|cell|gsm)\b", re.I)
_SYMBOLS = re.compile(r"[^\w\s'’-]+", re.U)
_ROOM_SENSOR = re.compile(r"_area$|room", re.I)
_LAST_SEEN = re.compile(r"last[ _]seen", re.I)
_MY = re.compile(r"^(my|mijn|the|de|het)\s+", re.I)
_TAKE_ALONG = re.compile(
    r"\b(keys?|wallet|purse|bag|backpack|badge|sleutels?|portemonnee|portefeuille|tas|rugzak|"
    r"schlüssel|geldbörse|rucksack|clés?|portefeuille|sac)\b", re.I)
_NOT_A_PHONE = re.compile(r"watch|tablet|laptop|macbook|ipad|chromebook|desktop|pc\b", re.I)


def plain(name: str) -> str:
    """'keys 🔑 ' → 'keys'."""
    return " ".join(_SYMBOLS.sub(" ", name or "").split()).strip().lower()


@dataclass
class Findable:
    name: str
    devices: set[str] = field(default_factory=set)
    ring: list[str] = field(default_factory=list)  # buttons or scripts, best first
    app: list[str] = field(default_factory=list)  # notify actions of a phone
    android: bool = True


def _device_name(hass: HomeAssistant, device_id: str | None) -> str:
    device = dr.async_get(hass).async_get(device_id) if device_id else None
    return (device.name_by_user or device.name or "") if device else ""


def _thing_of(hass: HomeAssistant, entity_id: str) -> str:
    """The thing a ring button belongs to: its device, else its name minus 'Play sound'."""
    if name := _device_name(hass, device_of(hass, entity_id)):
        return plain(name)
    state = hass.states.get(entity_id)
    return plain(_RING_BUTTON.sub("", state.name if state else entity_id))


def findables(hass: HomeAssistant, person: Person | None = None) -> list[Findable]:
    """Everything that can be found; a person's own phones first."""
    found: dict[str, Findable] = {}

    def get(name: str) -> Findable:
        return found.setdefault(name, Findable(name))

    # A person's phones: the Home Assistant app can ring them.
    if person is not None:
        reg = dr.async_get(hass)
        androids = set(android_phones(hass, person))
        for service in app_phones(hass, person):
            for device_id in tracker_devices(hass, person):
                device = reg.async_get(device_id)
                if device and f"mobile_app_{_slug(device.name or '')}" == service:
                    thing = get(plain(device.name_by_user or device.name or ""))
                    thing.devices.add(device_id)
                    thing.app.append(service)
                    thing.android = service in androids
    labelled = label_entities(hass, LABEL_RING)
    for entity_id in sorted(labelled):
        if entity_id.split(".")[0] in ("button", "script", "input_button"):
            thing = get(_thing_of(hass, entity_id))
            thing.ring.insert(0, entity_id)
            if device := device_of(hass, entity_id):
                thing.devices.add(device)
    for state in hass.states.async_all("button"):
        text = f"{state.entity_id} {state.name}"
        if state.entity_id in labelled or not _RING_BUTTON.search(text) or _NOT_RING.search(text):
            continue
        if state.state == "unavailable":
            continue
        thing = get(_thing_of(hass, state.entity_id))
        thing.ring.append(state.entity_id)
        if device := device_of(hass, state.entity_id):
            thing.devices.add(device)
    return [f for f in found.values() if f.name]


def _slug(name: str) -> str:
    from homeassistant.util import slugify
    return slugify(name)


def pick(hass: HomeAssistant, wanted: str, person: Person | None) -> list[Findable]:
    """What they mean: 'my phone' is their phone; 'keys' is whatever is called keys."""
    things = findables(hass, person)
    text = plain(_MY.sub("", wanted.strip()))
    if not text or _PHONE_WORDS.search(text):
        # Their phones: the ones with the app, and any tracker device of theirs that
        # isn't a watch or a laptop (a Find My entry under the same name).
        names = {f.name for f in things if f.app}
        if person is not None:
            names |= {plain(_device_name(hass, d)) for d in tracker_devices(hass, person)}
        names = {n for n in names if n and not _NOT_A_PHONE.search(n)}
        mine = [f for f in things if any(f.name.startswith(n) for n in names)]
        if mine:
            return [_merge(mine)]
        if not text:
            return []
    exact = [f for f in things if f.name == text]
    if exact:
        return exact
    words = set(text.split())
    return [f for f in things if words & set(f.name.split()) or text in f.name]


def _merge(parts: list[Findable]) -> Findable:
    whole = Findable(min((p.name for p in parts), key=len))
    for p in parts:
        whole.devices |= p.devices
        whole.ring += [r for r in p.ring if r not in whole.ring]
        whole.app += [a for a in p.app if a not in whole.app]
        whole.android = whole.android and p.android
    return whole


def belongings(hass: HomeAssistant, besides: str | None = None) -> list[str]:
    """Things to take along that are at home: "Keys (Office)". With `besides` (an area
    name), only those in another room: what's with you needs no mention."""
    found = []
    for thing in findables(hass):
        if thing.app or not _TAKE_ALONG.search(thing.name):
            continue
        seen = where(hass, thing)
        if room := seen.get("room"):
            if besides is None or room != besides:
                found.append(f"{thing.name.capitalize()} ({room})")
        elif besides is None and seen.get("where") == "at home, room unknown":
            found.append(thing.name.capitalize())
    return found


def where(hass: HomeAssistant, thing: Findable, person: Person | None = None) -> dict[str, Any]:
    """Its room, else home or away, and when it was last seen.

    For someone's phone, their room tracker (Bermuda follows the phone) counts too.
    """
    candidates: list[str] = []
    for device in thing.devices:
        candidates += device_entities(hass, device)
    if thing.app and person is not None:
        for device in tracker_devices(hass, person):
            candidates += [e for e in device_entities(hass, device)
                           if e.startswith("sensor.") and e not in candidates]
    # Other integrations' entities for the same thing, by name (Bermuda, a template).
    for state in hass.states.async_all(("sensor", "device_tracker")):
        if plain(state.name).startswith(thing.name) and state.entity_id not in candidates:
            candidates.append(state.entity_id)
    room, tracker, seen = None, None, None
    for entity_id in candidates:
        state = hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable", ""):
            continue
        if entity_id.startswith("sensor.") and (_ROOM_SENSOR.search(entity_id) or _ROOM_SENSOR.search(state.name)):
            room = room or resolve_area(hass, state.state)
        elif entity_id.startswith("sensor.") and _LAST_SEEN.search(entity_id):
            seen = seen or dt_util.parse_datetime(state.state)
        elif entity_id.startswith("device_tracker.") and tracker is None:
            tracker = state.state
    result: dict[str, Any] = {}
    if room:
        result["room"] = area_name(hass, room)
    elif tracker:
        result["where"] = {"home": "at home, room unknown", "not_home": "away from home"}.get(
            tracker, tracker)
    if seen:
        minutes = int((dt_util.now() - seen).total_seconds() // 60)
        result["last_seen"] = "just now" if minutes < 2 else (
            f"{minutes} minutes ago" if minutes < 120 else f"{minutes // 60} hours ago")
    return result


async def async_ring(hass: HomeAssistant, thing: Findable, context=None) -> str:
    """Ring it the best way it can be rung. Returns how, or '' when it can't."""
    for entity_id in thing.ring:
        domain = entity_id.split(".")[0]
        if domain in ("button", "input_button"):
            await hass.services.async_call(domain, "press", {"entity_id": entity_id},
                                           blocking=True, context=context)
        else:
            await hass.services.async_call("script", "turn_on", {"entity_id": entity_id},
                                           blocking=True, context=context)
        return hass.states.get(entity_id).name if hass.states.get(entity_id) else entity_id
    for service in thing.app:
        if thing.android:
            data = {"message": "TTS", "data": {"tts_text": "Here I am. You're welcome.",
                                               "media_stream": "alarm_stream_max"}}
        else:
            data = {"message": "Here I am.", "data": {"push": {"sound": {
                "name": "default", "critical": 1, "volume": 1.0}}}}
        await hass.services.async_call("notify", service, data, blocking=True, context=context)
        return "the Home Assistant app"
    return ""
