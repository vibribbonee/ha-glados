"""Safety: alarms that break every quiet rule, fire risks, and a house left on.

- Safety alarm: any binary sensor for smoke, gas, carbon monoxide, a water leak
  or "safety" that turns on. The Announcer warns on every voice satellite in
  fixed, direct words, ignoring every quiet rule, and every occupant's phone
  gets it. Smoke, gas and carbon monoxide repeat every minute (up to 15 times),
  a leak every 10 minutes (up to 6). When all of it has cleared, GLaDOS says so.
- Fire risk: anything labelled glados_fire_risk (a soldering iron, a space
  heater) that has been on past its own limit, the "Fire risk limit <device>"
  number (45 minutes to start with). She warns once in its room. At night, or
  when she may not speak (someone asleep, Do Not Disturb), she switches it off
  instead and says so on the phones.
- Left on: nobody home for 5 minutes, and no presence sensor sees anyone. If
  anything labelled glados_left_on is on, a glados-labelled light is on, or a
  window is open, or keys or a wallet are still home (find.py), the occupants' phones
  get a list with a "Switch it all off"
  button (for two hours). Windows she can only mention. Optionally she switches
  things off herself later: heaters, AC and fans first, the rest after that.
- A room left on: with that same setting, heaters, AC and fans in someone's own
  bedroom go off when everyone who sleeps there has been out that long and the
  room's presence sensor has seen nobody, while others are still home. Only in a
  room with a presence sensor, so a guest in it is never left in the cold.

Everything is found by device class and label, for any number of rooms,
devices and people.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .announce import AnnounceRequest, announcer_media_id, working_voice
from .const import (
    CONF_ANNOUNCER,
    CONF_ANNOUNCER_VOICE,
    CONF_AWAY_COMFORT,
    CONF_AWAY_OFF,
    CONF_FIRE_GRACE,
    CONF_FIRE_RISK,
    DEFAULTS,
    CONF_LEFT_ON,
    CONF_SAFETY,
    LABEL_COOLING,
    LABEL_FIRE_RISK,
    LABEL_GLADOS,
    LABEL_HEATING,
    LABEL_LEFT_ON,
    VOICE_GLADOS,
)
from .ownership import learn, owners
from .people import app_phones, household_people, people_home, phones, real_people, surely_in
from .registry import area_entities, area_name, area_of, label_entities
from .language import language_code
from .setpieces import fire_risk_line, safety_clear_line, safety_line

if TYPE_CHECKING:
    from . import GladosData

FIRE_CLASSES = {"smoke": "Smoke", "carbon_monoxide": "Carbon monoxide", "gas": "Gas"}
LEAK_CLASSES = {"moisture": "A water leak", "safety": "A safety alarm"}
FIRE_REPEAT, FIRE_TIMES = timedelta(minutes=1), 15
LEAK_REPEAT, LEAK_TIMES = timedelta(minutes=10), 6

FIRE_DOMAINS = ("switch", "light", "climate", "fan", "humidifier", "water_heater", "input_boolean")
_ON = ("on", "heat", "heat_cool", "auto", "cool", "dry", "fan_only")
FIRE_LIMIT_DEFAULT = 45  # minutes
FIRE_LIMIT_UNIQUE = "fire_risk_limit_{}"
FIRE_MODE_UNIQUE = "fire_risk_mode_{}"
FIRE_WARN_THEN_OFF, FIRE_WARN, FIRE_OFF = "Warn, then switch off", "Warn only", "Switch off straight away"
FIRE_MODES = [FIRE_WARN_THEN_OFF, FIRE_WARN, FIRE_OFF]
NIGHT_FROM, NIGHT_UNTIL = 23, 7

EMPTY_FOR = timedelta(minutes=5)
BUTTON_FOR = timedelta(hours=2)
ACTION_EVENT = "mobile_app_notification_action"
COMFORT_DOMAINS = ("climate", "fan", "humidifier", "water_heater")
_PRESENCE = ("occupancy", "presence")


def fire_risks(hass: HomeAssistant) -> list[str]:
    """The glados_fire_risk entities that can be switched off."""
    return sorted(e for e in label_entities(hass, LABEL_FIRE_RISK) if e.split(".")[0] in FIRE_DOMAINS)


def fire_limit(hass: HomeAssistant, entity_id: str) -> int:
    """Minutes this device may be on: its own "Fire risk limit" number."""
    number = er.async_get(hass).async_get_entity_id(
        "number", "glados", FIRE_LIMIT_UNIQUE.format(entity_id))
    state = hass.states.get(number) if number else None
    try:
        return int(float(state.state)) if state else FIRE_LIMIT_DEFAULT
    except ValueError:
        return FIRE_LIMIT_DEFAULT


def fire_mode(hass: HomeAssistant, entity_id: str) -> str:
    """What she does at the limit: this device's "Fire risk <name>" select."""
    select = er.async_get(hass).async_get_entity_id(
        "select", "glados", FIRE_MODE_UNIQUE.format(entity_id))
    state = hass.states.get(select) if select else None
    return state.state if state and state.state in FIRE_MODES else FIRE_WARN_THEN_OFF


class Safety:
    """Safety alarms, fire risks and a house left on."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data

    @property
    def options(self) -> dict[str, Any]:
        return self.data.options

    @callback
    def start(self) -> CALLBACK_TYPE:
        """Listen for the "Switch it all off" button."""
        return self.hass.bus.async_listen(ACTION_EVENT, self._button)

    async def async_tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        now = dt_util.now()
        said: list[dict[str, Any]] = []
        if self.options.get(CONF_SAFETY, True):
            said += await self.async_alarms(now)
        if self.options.get(CONF_FIRE_RISK, True):
            said += await self.async_fire_risks(now)
        if self.options.get(CONF_LEFT_ON, True):
            if result := await self.async_left_on(now):
                said.append(result)
            said += await self.async_rooms_left(now)
        return said

    async def async_rooms_left(self, now: datetime) -> list[dict[str, Any]]:
        """Heating an empty bedroom whose owners are out, while the house isn't empty."""
        learn(self.hass, self.data.memory, now)
        minutes = int(self.options.get(CONF_AWAY_COMFORT) or 0)
        if not minutes or self._house_empty():
            return []
        wait = timedelta(minutes=minutes)
        memory = self.data.memory
        done = []
        comfort = [e for e in [s.entity_id for d in COMFORT_DOMAINS for s in self.hass.states.async_all(d)]
                   + [*label_entities(self.hass, LABEL_HEATING), *label_entities(self.hass, LABEL_COOLING)]
                   if (s := self.hass.states.get(e)) is not None and s.state in _ON]
        rooms: dict[str, list[str]] = {}
        for entity_id in dict.fromkeys(comfort):
            if area := area_of(self.hass, entity_id):
                rooms.setdefault(area, []).append(entity_id)
        for area, on in rooms.items():
            people = owners(self.hass, memory, area)
            states = [self.hass.states.get(p.entity_id) for p in people]
            if not people or any(not p.away for p in people) \
                    or any(s is None or now - s.last_changed < wait for s in states):
                continue
            sensors = [s for e in area_entities(self.hass, area) if e.startswith("binary_sensor.")
                       and (s := self.hass.states.get(e)) is not None
                       and s.attributes.get("device_class") in _PRESENCE]
            if not sensors or any(s.state != "off" or now - s.last_changed < wait for s in sensors):
                continue
            if any(surely_in(self.hass, p, area) for p in people_home(self.hass)):
                continue
            left = max(s.last_changed for s in states).isoformat()
            if memory.get(f"room off {area}") == left:  # once per time they go out
                continue
            memory.set(f"room off {area}", left)
            await self._switch_off(on)
            room = area_name(self.hass, area)
            names = ", ".join(self.hass.states.get(e).name for e in on)
            message = (f"Nobody has been in the {room} for {minutes} minutes and you're out, so I "
                       f"switched off: {names}. The rest of the house is still heated. By the rest of the house.")
            await self._push(sorted({t for p in people for t in phones(self.hass, p)}), "Switched off", message)
            done.append({"spoken": False, "switched_off": on, "speech": message, "area": area})
        return done

    # Safety alarm ---------------------------------------------------------------

    def _household_phones(self) -> list[str]:
        return sorted({p for person in household_people(self.hass) for p in phones(self.hass, person)})

    def _everyone_phones(self) -> list[str]:
        return sorted({p for person in real_people(self.hass) for p in phones(self.hass, person)})

    async def _push(self, targets: list[str], title: str, message: str) -> None:
        if targets:
            await self.hass.services.async_call(
                "notify", "send_message",
                {"entity_id": targets, "title": title, "message": message}, blocking=True)

    async def _everywhere(self, line: str, announcer: bool) -> None:
        satellites = [s.entity_id for s in self.hass.states.async_all("assist_satellite")
                      if s.state not in ("unavailable", "unknown")]
        if not satellites:
            return
        voice = working_voice(self.hass, str(self.options.get(CONF_ANNOUNCER_VOICE) or ""))
        data: dict[str, Any] = {"entity_id": satellites, "preannounce": True}
        if announcer and voice and self.options.get(CONF_ANNOUNCER, True):
            data["media_id"] = announcer_media_id(voice, line)
        else:
            data["message"] = line
        await self.hass.services.async_call("assist_satellite", "announce", data, blocking=False)

    async def async_alarms(self, now: datetime) -> list[dict[str, Any]]:
        memory = self.data.memory
        active = [s for s in self.hass.states.async_all("binary_sensor")
                  if s.state == "on" and s.attributes.get("device_class") in {**FIRE_CLASSES, **LEAK_CLASSES}]
        key = "safety alarm"
        before = json.loads(memory.get(key) or "{}")
        if not active:
            if before:
                memory.forget(key)
                line = await self.data.announcer.async_in_character(
                    safety_clear_line(before["kind"], before["where"]))
                await self._everywhere(line, announcer=False)
                await self._push(self._everyone_phones(), "All clear", line)
                return [{"spoken": True, "speech": line, "kind": "all clear"}]
            return []
        fire = [s for s in active if s.attributes.get("device_class") in FIRE_CLASSES]
        first = (fire or active)[0]
        kind = {**FIRE_CLASSES, **LEAK_CLASSES}[first.attributes["device_class"]]
        where = " and ".join(sorted({area_name(self.hass, area_of(self.hass, s.entity_id))
                                     if area_of(self.hass, s.entity_id) else s.name for s in active}))
        repeat, times = (FIRE_REPEAT, FIRE_TIMES) if fire else (LEAK_REPEAT, LEAK_TIMES)
        last = dt_util.parse_datetime(before["last"]) if before.get("last") else None
        count = int(before.get("count", 0))
        new_kind = before.get("kind") != kind
        if not new_kind and (count >= times or (last and now - last < repeat)):
            return []
        line = safety_line(kind, where, bool(fire), self.hass.config.country,
                           language_code(self.hass, self.options))
        if new_kind or count == 0:
            await self._push(self._everyone_phones(), f"{kind} at {where}", line)
        await self._everywhere(line, announcer=True)
        memory.set(key, json.dumps({"kind": kind, "where": where, "last": now.isoformat(),
                                    "count": 1 if new_kind else count + 1}))
        self.data.announcer._record(  # noqa: SLF001  (in her history, like anything she says)
            AnnounceRequest(facts=line, voice="announcer", wake=True),
            {"spoken": True, "speech": line, "after": "", "area": None, "reason": ""})
        return [{"spoken": True, "speech": line, "kind": kind}]

    # Fire risk ----------------------------------------------------------------------

    async def async_fire_risks(self, now: datetime) -> list[dict[str, Any]]:
        said = []
        grace = timedelta(minutes=int(self.options.get(CONF_FIRE_GRACE, DEFAULTS[CONF_FIRE_GRACE])))
        memory = self.data.memory
        for entity_id in fire_risks(self.hass):
            state = self.hass.states.get(entity_id)
            if state is None or state.state not in _ON:
                continue
            minutes = int((now - state.last_changed).total_seconds() // 60)
            limit = fire_limit(self.hass, entity_id)
            on_since = state.last_changed.isoformat()
            done, warned = f"fire risk {entity_id}", f"fire warned {entity_id}"
            if minutes < limit or memory.get(done) == on_since:
                continue
            mode = fire_mode(self.hass, entity_id)
            if mode == FIRE_OFF:
                memory.set(done, on_since)
                said.append(await self._fire_off(state, minutes, warned_ago=None))
            elif memory.get(warned) != on_since:
                memory.set(warned, on_since)
                result = await self._fire_risk(state, minutes, now)
                if result.get("switched_off") or mode == FIRE_WARN:
                    memory.set(done, on_since)  # once per time it is on
                said.append(result)
            elif (at := memory.stored_at(warned)) and now - at >= grace:
                memory.set(done, on_since)
                said.append(await self._fire_off(
                    state, minutes, warned_ago=int((now - at).total_seconds() // 60)))
        return said

    async def _fire_off(self, state: State, minutes: int, warned_ago: int | None) -> dict[str, Any]:
        """Switch it off and tell the phones, after a warning or straight away."""
        name = state.name
        await self._switch_off([state.entity_id])
        people = people_home(self.hass) or real_people(self.hass)
        why = (f"I warned you {warned_ago} minutes ago" if warned_ago is not None
               else "That is its limit")
        await self._push(
            sorted({p for person in people for p in phones(self.hass, person)}),
            f"{name} switched off",
            f"The {name} was on for {minutes} minutes. {why}, so I switched it off. If you "
            "were using it, you can switch it back on. I will be watching.")
        return {"spoken": False, "switched_off": True, "device": state.entity_id}

    async def _fire_risk(self, state: State, minutes: int, now: datetime) -> dict[str, Any]:
        name = state.name
        night = now.hour >= NIGHT_FROM or now.hour < NIGHT_UNTIL
        result: dict[str, Any] = {"spoken": False, "reason": "night"}
        if not night:
            line = fire_risk_line(name, minutes)
            # In its own room first; nobody there, then where people are.
            for area in (area_of(self.hass, state.entity_id), None):
                result = await self.data.announcer.async_announce(AnnounceRequest(
                    facts=line, voice=VOICE_GLADOS, glados_line=line,
                    area=area, ignore_schedule=True, awake=True))
                if result.get("spoken") or area is None:
                    break
        if not result.get("spoken"):
            await self._switch_off([state.entity_id])
            people = people_home(self.hass) or real_people(self.hass)
            await self._push(
                sorted({p for person in people for p in phones(self.hass, person)}),
                f"{name} switched off",
                f"The {name} was on for {minutes} minutes and nobody answered, so I switched it "
                "off. If you were using it, you can switch it back on. I will be watching.")
            result = {**result, "switched_off": True}
        return {**result, "device": state.entity_id}

    async def _switch_off(self, entity_ids: list[str]) -> None:
        climate = [e for e in entity_ids if e.startswith("climate.")]
        other = [e for e in entity_ids if not e.startswith("climate.")]
        if climate:
            await self.hass.services.async_call(
                "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "off"}, blocking=True)
        if other:
            await self.hass.services.async_call(
                "homeassistant", "turn_off", {"entity_id": other}, blocking=True)

    # Left on --------------------------------------------------------------------------

    def _house_empty(self) -> bool:
        if people_home(self.hass):
            return False
        # Person tracking has been wrong before: a presence sensor seeing someone wins.
        return not any(s.state == "on" and s.attributes.get("device_class") in _PRESENCE
                       for s in self.hass.states.async_all("binary_sensor"))

    async def async_left_on(self, now: datetime) -> dict[str, Any] | None:
        memory = self.data.memory
        if not self._house_empty():
            memory.forget("house empty")
            return None
        since = memory.stored_at("house empty")
        if since is None:
            memory.set("house empty", "waiting")
            return None
        if memory.get("house empty") == "told":
            return await self._away_shutdown(now)
        if memory.get("house empty") != "waiting" or now - since < EMPTY_FOR:
            return None
        memory.set("house empty", "told")  # once per absence
        things = sorted(e for e in label_entities(self.hass, LABEL_LEFT_ON)
                        if (s := self.hass.states.get(e)) is not None and s.state in _ON)
        lights = sorted(e for e in label_entities(self.hass, LABEL_GLADOS)
                        if e.startswith("light.") and self.hass.states.is_state(e, "on"))
        windows = sorted(s.entity_id for s in self.hass.states.async_all("binary_sensor")
                         if s.state == "on" and s.attributes.get("device_class") == "window")
        from .find import belongings
        behind = belongings(self.hass)
        if not (things or lights or windows or behind):
            return None
        names = lambda ids: ", ".join(self.hass.states.get(e).name for e in ids)  # noqa: E731
        parts = []
        if things or lights:
            parts.append(f"Still on: {names(things + lights)}.")
        if windows:
            parts.append(f"Open: {names(windows)}.")
        if behind:
            parts.append(f"Left at home: {', '.join(behind)}.")
        message = ("Nobody is home. " + " ".join(parts)
                   + " The house has been left to fend for itself. It is not coping.")
        tag = f"glados-left-on-{int(now.timestamp())}"
        switchable = things + lights
        memory.set("left on button", json.dumps({"tag": tag, "entities": switchable,
                                                  "until": (now + BUTTON_FOR).isoformat()}))
        data: dict[str, Any] = {"tag": tag}
        if switchable:
            data["actions"] = [{"action": f"{tag}-off", "title": "Switch it all off"}]
        services = sorted({s for p in household_people(self.hass) for s in app_phones(self.hass, p)})
        for service in services:
            await self.hass.services.async_call(
                "notify", service, {"title": "You left something on" if things or lights or windows else "You left something behind",
                                    "message": message,
                                    "data": data}, blocking=True)
        if not services:
            await self._push(self._household_phones(), "You left something on", message)
        return {"spoken": False, "pushed": True, "speech": message}

    async def _away_shutdown(self, now: datetime) -> dict[str, Any] | None:
        """Still nobody home a while after the push, and nobody pressed the button."""
        rest = int(self.options.get(CONF_AWAY_OFF) or 0)
        comfort = int(self.options.get(CONF_AWAY_COMFORT) or 0)
        memory = self.data.memory
        raw = memory.get("left on button")
        if not raw or not (rest or comfort):
            return None
        info = json.loads(raw)
        pushed = dt_util.parse_datetime(info["until"]) - BUTTON_FOR
        waited = now - pushed
        everything = bool(rest) and waited >= timedelta(minutes=rest)
        first = (bool(comfort) and not info.get("comfort_off")
                 and waited >= timedelta(minutes=comfort))
        if not everything and not first:
            return None
        minutes = rest if everything else comfort
        due = [e for e in info["entities"] if everything or self._is_comfort(e)]
        if everything:
            memory.forget("left on button")
        else:  # the lights and the rest stay under the button, and for the second step
            memory.set("left on button", json.dumps({
                **info, "comfort_off": True, "entities": [e for e in info["entities"] if e not in due]}))
        still = [e for e in due
                 if (s := self.hass.states.get(e)) is not None and s.state in _ON]
        if not still:
            return None
        await self._switch_off(still)
        names = ", ".join(self.hass.states.get(e).name for e in still)
        message = (f"Still nobody home after {minutes} minutes, so I switched off: {names}. "
                   "You're welcome. I'll add it to your file.")
        services = sorted({s for p in household_people(self.hass) for s in app_phones(self.hass, p)})
        for service in services:
            await self.hass.services.async_call(
                "notify", service, {"title": "Switched off", "message": message,
                                    "data": {"tag": info["tag"]}}, blocking=True)
        if not services:
            await self._push(self._household_phones(), "Switched off", message)
        return {"spoken": False, "switched_off": still, "speech": message}

    def _is_comfort(self, entity_id: str) -> bool:
        """Heating, cooling and the like: pointless the moment nobody is there."""
        return (entity_id.split(".")[0] in COMFORT_DOMAINS
                or entity_id in label_entities(self.hass, LABEL_HEATING)
                or entity_id in label_entities(self.hass, LABEL_COOLING))

    async def _button(self, event: Event) -> None:
        raw = self.data.memory.get("left on button")
        if not raw:
            return
        info = json.loads(raw)
        if event.data.get("action") != f"{info['tag']}-off":
            return
        if dt_util.now() > dt_util.parse_datetime(info["until"]):
            return
        self.data.memory.forget("left on button")
        await self._switch_off(info["entities"])
        services = sorted({s for p in household_people(self.hass) for s in app_phones(self.hass, p)})
        for service in services:
            await self.hass.services.async_call(
                "notify", service, {"title": "Switched off",
                                    "message": "Everything is off. The house is safe from you now.",
                                    "data": {"tag": info["tag"]}}, blocking=True)
