"""People: who someone is, where they are, and their own settings.

Everything is found through the person entities and the devices of their
device trackers, so new people work without configuration:

- the room comes from a Bermuda "<device> area" sensor on a tracker device;
- alarms from "next alarm" sensors on those devices;
- phones from notify entities on those devices;
- per-person settings from helpers named after the person (see const.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
import re

from homeassistant.const import STATE_HOME, STATE_NOT_HOME
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import slugify
from homeassistant.util import dt as dt_util

from .const import (
    BED_PATTERN,
    CONF_NEAR_METRES,
    CONF_NOT_PEOPLE,
    CONF_SETTLE,
    DOMAIN,
    LEAVE_HELPER_PREFIX,
    OWN_LIST_TEMPLATE,
    ROUTINE_DEFAULT_HELPER,
    ROUTINE_HELPER_PREFIX,
    SHARED_LIST,
)
from .registry import area_of, bed_sensor, device_entities, device_of, resolve_area

_AREA_SENSOR = re.compile(r"^sensor\..*_area$")
_NEXT_ALARM = re.compile(r"^sensor\..*next_alarm$")
_CHARGER = re.compile(r"^sensor\..*charger_type$")
_BED = re.compile(BED_PATTERN)
_NOTIFY = re.compile(r"^notify\.")
# Notify targets that are not phones: headsets and watches stay quiet.
_NOT_A_PHONE = re.compile(r"quest|watch|tv|tablet", re.IGNORECASE)
_UNUSABLE = ("unknown", "unavailable", "")


@dataclass(frozen=True)
class Person:
    """A person entity, with the slug their own helpers are named after."""

    entity_id: str
    name: str  # what she calls them: their preferred name when a profile gives one
    state: str
    aliases: tuple[str, ...] = ()  # every name they go by: entity name, preferred, nicknames
    pronouns: tuple[str, str, str, str] = ()  # subject, object, possessive, reflexive

    @property
    def slug(self) -> str:
        """The object id, such as "morgan" for person.morgan."""
        return self.entity_id.split(".", 1)[1]

    @property
    def home(self) -> bool:
        """True when the person is at home."""
        return self.state == STATE_HOME

    @property
    def away(self) -> bool:
        """True when the person is known to be away."""
        return self.state == STATE_NOT_HOME


def profile_attrs(hass: HomeAssistant | None, state: State) -> dict[str, Any]:
    """A person's profile: their entity's attributes (Person Profiles, or any integration
    that puts them there), with what modules add filling the gaps."""
    attrs = dict(state.attributes)
    if hass is not None:
        from .addon import addon_profile
        for key, value in addon_profile(hass, state.entity_id).items():
            if attrs.get(key) in (None, "", []):
                attrs[key] = value
    return attrs


def _person(state: State, hass: HomeAssistant | None = None) -> Person:
    """A person, with what a profile gives: preferred name, nicknames, pronouns.

    Read live and never required: without a profile it is their entity name and no
    pronouns.
    """
    attrs = profile_attrs(hass, state)
    preferred = str(attrs.get("preferred_name") or "").strip()
    nicknames = attrs.get("nicknames") or []
    if isinstance(nicknames, str):
        nicknames = [n.strip() for n in nicknames.split(",")]
    names = [n for n in (state.name, preferred, *nicknames) if n]
    forms = tuple(str(attrs.get(k) or "").strip() for k in (
        "pronoun_subject", "pronoun_object", "pronoun_possessive", "pronoun_reflexive"))
    return Person(state.entity_id, preferred or state.name, state.state,
                  aliases=tuple(dict.fromkeys(n.strip() for n in names if n.strip())),
                  pronouns=forms if all(forms) else ())


def names_of(person: Person) -> set[str]:
    """Every name a person goes by, lowercased, with their object id."""
    return {n.lower() for n in (person.name, *person.aliases, person.slug) if n}


def pronoun(person: Person, form: str = "object") -> str:
    """their / them / they / themselves for this person; "they" forms without a profile."""
    forms = dict(zip(("subject", "object", "possessive", "reflexive"),
                     person.pronouns or ("they", "them", "their", "themselves")))
    return forms[form]


def profile(hass: HomeAssistant, person: Person, key: str) -> Any:
    """One shared profile field from the person entity, or None."""
    state = hass.states.get(person.entity_id)
    value = profile_attrs(hass, state).get(key) if state else None
    return None if value in (None, "", []) else value


def all_people(hass: HomeAssistant) -> list[Person]:
    """Every person entity."""
    return [_person(s, hass) for s in hass.states.async_all("person")]


def real_people(hass: HomeAssistant) -> list[Person]:
    """The people GLaDOS looks after.

    Everyone with a device tracker or a Home Assistant login, so a new roommate
    counts from the day their person is made, except the "Not people" in the
    settings (a wall tablet, a guest login). A profile's `lives_here` (Person
    Profiles, say) decides for that person when it is there. Living here or
    staying over makes no difference: everything follows who is home.
    """
    not_people = set(_setting(hass, CONF_NOT_PEOPLE))
    found = []
    for state in hass.states.async_all("person"):
        if state.entity_id in not_people:
            continue
        lives_here = profile_attrs(hass, state).get("lives_here")
        if isinstance(lives_here, bool):  # a profile says so: that is the answer
            if lives_here:
                found.append(_person(state, hass))
        elif state.attributes.get("device_trackers") or state.attributes.get("user_id"):
            found.append(_person(state, hass))
    return found


def _setting(hass: HomeAssistant, key: str) -> list[str]:
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        return []
    value = entries[0].options.get(key) or []
    return [value] if isinstance(value, str) else list(value)


def on_wireless_charger(hass: HomeAssistant, person: Person) -> bool | None:
    """Their phone lies on a wireless charger. None: nothing can tell right now.

    A phone is the device with an alarm sensor: a watch or an earbuds case on its
    own pad is not going to bed."""
    known = False
    for device in tracker_devices(hass, person):
        ents = device_entities(hass, device)
        if not any(_NEXT_ALARM.match(e) for e in ents):
            continue
        for charger in (hass.states.get(e) for e in ents if _CHARGER.match(e)):
            if charger is None or charger.state in ("unavailable", "unknown"):
                continue
            if charger.state == "wireless":
                return True
            known = True
    return False if known else None


_INTERACTIVE = re.compile(r"binary_sensor\..*_(interactive|screen_on|is_interactive)$")


def phone_idle(hass: HomeAssistant, person: Person, minutes: int = 20) -> bool | None:
    """Their phone's screen has been off for a while (the app's "interactive" sensor).
    None: no phone tells."""
    known = False
    for device in tracker_devices(hass, person):
        ents = device_entities(hass, device)
        if not any(_NEXT_ALARM.match(e) for e in ents):
            continue
        for screen in (hass.states.get(e) for e in ents if _INTERACTIVE.match(e)):
            if screen is None or screen.state in ("unavailable", "unknown"):
                continue
            if screen.state == "on" or dt_util.utcnow() - screen.last_changed < timedelta(minutes=minutes):
                return False
            known = True
    return True if known else None


def people_home(hass: HomeAssistant) -> list[Person]:
    """The occupants at home (people with a phone or a login).

    A person entity for a guest or a wall tablet is set by hand and is not an
    occupant: it is not briefed, named or counted as someone else being home.
    """
    return [p for p in real_people(hass) if p.home]


def household_people(hass: HomeAssistant) -> list[Person]:
    """Who gets pushes about the house: a dry plant, a low battery, a window left open.

    Everyone who lives here, unless their "Household notices <name>" says only when
    they're home, or never. Not for a person's own things (their alarm, train or
    reminder), nor for danger (smoke, gas, a fire risk): those ignore it.
    """
    return [p for p in real_people(hass)
            if (mode := household_notices(hass, p)) == NOTICES_ALWAYS or (mode == NOTICES_HOME and p.home)]


def household_notices(hass: HomeAssistant, person: Person) -> str:
    """This person's choice; always when it isn't set (yet)."""
    entity_id = _own_entity(hass, "select", NOTICES_UNIQUE.format(person.entity_id))
    state = hass.states.get(entity_id) if entity_id else None
    return state.state if state and state.state in NOTICES_MODES else NOTICES_ALWAYS


def tracker_devices(hass: HomeAssistant, person: Person | str) -> list[str]:
    """Device ids of a person's device trackers."""
    entity_id = person.entity_id if isinstance(person, Person) else person
    state = hass.states.get(entity_id)
    trackers = state.attributes.get("device_trackers", []) if state else []
    devices: list[str] = []
    for tracker in trackers or []:
        if (device := device_of(hass, tracker)) and device not in devices:
            devices.append(device)
    return devices


def _device_matches(hass: HomeAssistant, person: Person, pattern: re.Pattern) -> list[str]:
    found: list[str] = []
    for device in tracker_devices(hass, person):
        found.extend(e for e in device_entities(hass, device) if pattern.match(e))
    return found


def person_area(hass: HomeAssistant, person: Person | str) -> str | None:
    """The area a person is in, from a Bermuda area sensor on one of their devices."""
    if isinstance(person, str):
        state = hass.states.get(person)
        if state is None:
            return None
        person = _person(state, hass)
    for sensor in _device_matches(hass, person, _AREA_SENSOR):
        state = hass.states.get(sensor)
        if state and (area := resolve_area(hass, state.state)):
            return area
    # No room tracking (such as Bermuda): when they are the only one home and
    # exactly one room shows presence, that is where they are.
    if not person.home or [p.entity_id for p in people_home(hass)] != [person.entity_id]:
        return None
    occupied = _occupied_rooms(hass)
    return occupied[0] if len(occupied) == 1 else None


def _occupied_rooms(hass: HomeAssistant) -> list[str]:
    rooms = set()
    for state in hass.states.async_all("binary_sensor"):
        if (state.state == "on"
                and state.attributes.get("device_class") in ("occupancy", "presence", "motion")
                and not bed_sensor(hass, state.entity_id)
                and (area := area_of(hass, state.entity_id))):
            rooms.add(area)
    return sorted(rooms)


def people_in_area(hass: HomeAssistant, area_id: str) -> list[Person]:
    """People at home whose devices put them in this area."""
    return [p for p in people_home(hass) if person_area(hass, p) == area_id]


def phones(hass: HomeAssistant, person: Person) -> list[str]:
    """Where a person's pushes go: their profile's notify entity first, then their phones.

    Phones are the notify entities of their tracked devices (not a headset or watch).
    """
    own = profile(hass, person, "notify_entity")
    found = sorted({e for e in _device_matches(hass, person, _NOTIFY) if not _NOT_A_PHONE.search(e)})
    if isinstance(own, str) and own.startswith("notify.") and hass.states.get(own) is not None:
        return [own] + [e for e in found if e != own]
    return found


def android_phones(hass: HomeAssistant, person: Person) -> list[str]:
    """notify actions (mobile_app_<device>) of a person's Android phones.

    These take companion-app commands, such as opening the alarm clock app.
    """
    return [service for service, _ in android_phone_alarms(hass, person)]


def app_phones(hass: HomeAssistant, person: Person) -> list[str]:
    """notify actions (mobile_app_<device>) of a person's phones, Android or iPhone.

    These take actionable notifications: a button that sends an event back.
    """
    reg = dr.async_get(hass)
    found: list[str] = []
    for device_id in tracker_devices(hass, person):
        device = reg.async_get(device_id)
        if device is None or not any(d == "mobile_app" for d, _ in device.identifiers):
            continue
        if _NOT_A_PHONE.search(device.name or ""):
            continue
        service = f"mobile_app_{slugify(device.name or '')}"
        if hass.services.has_service("notify", service) and service not in found:
            found.append(service)
    return found


def android_phone_alarms(hass: HomeAssistant, person: Person) -> list[tuple[str, str]]:
    """(notify action, next-alarm sensor or "") for a person's Android phones."""
    reg = dr.async_get(hass)
    found: list[tuple[str, str]] = []
    for device_id in tracker_devices(hass, person):
        device = reg.async_get(device_id)
        if device is None or not any(d == "mobile_app" for d, _ in device.identifiers):
            continue
        if (device.manufacturer or "").lower() == "apple" or _NOT_A_PHONE.search(device.name or ""):
            continue
        service = f"mobile_app_{slugify(device.name or '')}"
        if hass.services.has_service("notify", service) and service not in [f for f, _ in found]:
            sensor = next((e for e in device_entities(hass, device_id) if _NEXT_ALARM.match(e)), "")
            found.append((service, sensor))
    return found


def next_alarms(hass: HomeAssistant, person: Person) -> list[tuple[str, datetime]]:
    """(sensor, time) for every next-alarm sensor on a person's devices that is set."""
    alarms: list[tuple[str, datetime]] = []
    for sensor in _device_matches(hass, person, _NEXT_ALARM):
        state = hass.states.get(sensor)
        if state and (at := dt_util.parse_datetime(state.state)):
            alarms.append((sensor, at))
    return alarms


def resolve_person(
    hass: HomeAssistant,
    name: str | None = None,
    user_id: str | None = None,
    among: list[Person] | None = None,
) -> Person | None:
    """Work out who is meant.

    In order: the name given (person name, object id or entity id); the person
    linked to the user who asked; the only one of them at home; the only one.
    With a name that matches nobody, the answer is None rather than a guess.
    """
    people = among if among is not None else all_people(hass)
    wanted = (name or "").strip().lower()
    if wanted:
        for p in people:
            if wanted == p.entity_id or wanted in names_of(p):
                return p
        return None
    if user_id:
        for p in people:
            state = hass.states.get(p.entity_id)
            if state and state.attributes.get("user_id") == user_id:
                return p
    home = [p for p in people if p.home]
    if len(home) == 1:
        return home[0]
    if len(people) == 1:
        return people[0]
    return None


# Per-person settings -------------------------------------------------------


LEAVE_UNIQUE = "leave_home_{}"  # GLaDOS's own entity per person
ROUTINE_UNIQUE = "morning_routine_{}"
SLEEP_GOAL_UNIQUE = "sleep_goal_{}"
USUAL_BEDTIME_UNIQUE = "usual_bedtime_{}"
NOTICES_UNIQUE = "household_notices_{}"
NOTICES_ALWAYS, NOTICES_HOME, NOTICES_NEVER = "Always", "When home", "Never"
NOTICES_MODES = [NOTICES_ALWAYS, NOTICES_HOME, NOTICES_NEVER]
CLEARED = "2000-01-01 00:00:00"


def _own_entity(hass: HomeAssistant, domain: str, unique: str) -> str | None:
    return er.async_get(hass).async_get_entity_id(domain, "glados", unique)


def leave_helper(hass: HomeAssistant, person: Person) -> str:
    """Where the person's leave time lives.

    Their own input_datetime.leave_home_<person> if there is one, else the
    "Leave home <name>" entity GLaDOS makes for everyone.
    """
    own = f"{LEAVE_HELPER_PREFIX}{person.slug}"
    if hass.states.get(own) is not None:
        return own
    return _own_entity(hass, "datetime", LEAVE_UNIQUE.format(person.entity_id)) or own


def has_leave_helper(hass: HomeAssistant, person: Person) -> bool:
    """True when the person has somewhere to keep a leave time."""
    return hass.states.get(leave_helper(hass, person)) is not None


def leave_time(hass: HomeAssistant, person: Person) -> datetime | None:
    """The person's leave time, or None when it is cleared (the year 2000) or unset."""
    state = hass.states.get(leave_helper(hass, person))
    if state is None or state.state in _UNUSABLE:
        return None
    at = dt_util.parse_datetime(state.state)
    if at is None:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=dt_util.get_default_time_zone())
    return None if at.year <= 2000 else dt_util.as_local(at)


async def async_set_leave(hass: HomeAssistant, person: Person, value: datetime | None,
                          context: Any = None) -> None:
    """Set (or with None, clear) the person's leave time, wherever it lives."""
    helper = leave_helper(hass, person)
    text = value.strftime("%Y-%m-%d %H:%M:%S") if value else CLEARED
    if helper.startswith("datetime."):
        at = value or datetime(2000, 1, 1, tzinfo=dt_util.get_default_time_zone())
        await hass.services.async_call(
            "datetime", "set_value", {"entity_id": helper, "datetime": at},
            blocking=True, context=context)
    else:
        await hass.services.async_call(
            "input_datetime", "set_datetime", {"entity_id": helper, "datetime": text},
            blocking=True, context=context)


def routine_minutes(hass: HomeAssistant, person: Person, default: int = 35) -> int:
    """Minutes from alarm to the door.

    Their own input_number.morning_routine_<person>, else GLaDOS's "Morning
    routine <name>", else the house's input_number.morning_routine_minutes,
    else the default from the settings.
    """
    candidates = [
        f"{ROUTINE_HELPER_PREFIX}{person.slug}",
        _own_entity(hass, "number", ROUTINE_UNIQUE.format(person.entity_id)),
        ROUTINE_DEFAULT_HELPER,
    ]
    for entity_id in filter(None, candidates):
        state = hass.states.get(entity_id)
        if state and state.state not in _UNUSABLE:
            try:
                return int(float(state.state))
            except ValueError:
                continue
    return default


def own_list(hass: HomeAssistant, person: Person | None) -> str:
    """The person's own to-do list, or the shared one."""
    if person is not None:
        own = OWN_LIST_TEMPLATE.format(slug=person.slug)
        state = hass.states.get(own)
        if state is not None and state.state not in ("unknown", "unavailable"):
            return own
    return SHARED_LIST


def _own_value(hass: HomeAssistant, domain: str, unique: str) -> str | None:
    entity_id = _own_entity(hass, domain, unique)
    state = hass.states.get(entity_id) if entity_id else None
    return state.state if state and state.state not in _UNUSABLE else None


def sleep_goal_hours(hass: HomeAssistant, person: Person, default: float = 8) -> float:
    """Their own "Sleep goal <name>", else the house setting."""
    value = _own_value(hass, "number", SLEEP_GOAL_UNIQUE.format(person.entity_id))
    try:
        return float(value) if value is not None else float(default)
    except ValueError:
        return float(default)


def usual_bedtime(hass: HomeAssistant, person: Person, default: str = "") -> str:
    """Their own "Usual bedtime <name>" (HH:MM:SS), else their profile's, else the house's."""
    own = _own_value(hass, "time", USUAL_BEDTIME_UNIQUE.format(person.entity_id))
    shared = profile(hass, person, "bedtime")
    return own or (str(shared) if shared else "") or default


def wake_time(hass: HomeAssistant, person: Person) -> str:
    """When their profile says they get up (HH:MM:SS), or "" when it doesn't."""
    value = profile(hass, person, "wake_time")
    return str(value) if value else ""


def preferred_temperature(hass: HomeAssistant, person: Person) -> float | None:
    """The room temperature their profile says they like, in Celsius, or None."""
    from .units import to_celsius
    value = to_celsius(profile(hass, person, "preferred_temperature"))
    return value if value is not None and 10 <= value <= 35 else None


_DISTANCE_SENSOR = re.compile(r"^sensor\..*_distance$")


def surely_in(hass: HomeAssistant, person: Person, area: str, now: datetime | None = None) -> bool:
    """Their room tracker has put them in this area long enough, and close enough.

    Bermuda's nearest room flips while someone is on the stairs. A room that has
    held for "Room settles after" seconds counts; with "Near a scanner within"
    set, their device must also be that close to it.
    """
    settle = float(_setting_value(hass, CONF_SETTLE, 90))
    near = float(_setting_value(hass, CONF_NEAR_METRES, 0))
    now = now or dt_util.utcnow()
    reg = er.async_get(hass)
    for sensor in _device_matches(hass, person, _AREA_SENSOR):
        state = hass.states.get(sensor)
        if not state or resolve_area(hass, state.state) != area:
            continue
        if (now - state.last_changed).total_seconds() < settle:
            continue
        if near > 0:
            entry = reg.async_get(sensor)
            device = entry.device_id if entry else None
            distances = [hass.states.get(e) for e in device_entities(hass, device)
                         if _DISTANCE_SENSOR.match(e)] if device else []
            values = [float(d.state) for d in distances
                      if d and d.state.replace(".", "", 1).isdigit()]
            if values and min(values) > near:
                continue
        return True
    return False


def tracked_by_room(hass: HomeAssistant, person: Person) -> bool:
    """They have a room tracker (Bermuda or similar) on one of their devices."""
    return bool(_device_matches(hass, person, _AREA_SENSOR))


def _setting_value(hass: HomeAssistant, key: str, default: Any) -> Any:
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        return default
    value = entries[0].options.get(key)
    return default if value in (None, "") else value


_BIRTHDAY_KEYS = ("birthday", "birth_date", "birthdate", "date_of_birth", "dob")


def person_birthday(hass: HomeAssistant, person: Person) -> date | None:
    """Their date of birth, when a profile puts one on the person entity.

    Any of the usual attribute names; with a year when known. Read, never stored:
    whatever keeps people's profiles stays the one place it lives.
    """
    state = hass.states.get(person.entity_id)
    if state is None:
        return None
    attrs = profile_attrs(hass, state)
    for key in _BIRTHDAY_KEYS:
        value = attrs.get(key)
        if isinstance(value, date):
            return value
        if isinstance(value, str) and value:
            parsed = dt_util.parse_date(value[:10])
            if parsed:
                return parsed
    return None


def age_on(born: date, day: date) -> int | None:
    """Their age on that day, or None for a birthday stored without a real year."""
    if born.year < 1900:
        return None
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


_TASTES = (
    ("diet", "diet"), ("allergies", "allergic to"), ("intolerances", "intolerant of"),
    ("dislikes", "dislikes"), ("favourite_foods", "likes eating"),
    ("favourite_artists", "listens to"), ("music_genres", "music"), ("languages", "speaks"),
)
PROFILES_MAX = 700  # characters in her instructions


def profile_bits(hass: HomeAssistant, person: Person) -> list[str]:
    """What one person shared on their profile: pronouns, food, music."""
    state = hass.states.get(person.entity_id)
    if state is None:
        return []
    bits = []
    if shown := state.attributes.get("pronouns"):
        bits.append(str(shown))
    for key, said in _TASTES:
        value = state.attributes.get(key)
        if isinstance(value, (list, tuple)):
            value = ", ".join(str(v) for v in value if v)
        if value:
            bits.append(f"{said} {value}")
    return bits


def people_profiles(hass: HomeAssistant) -> str:
    """What the people who live here shared about themselves, for her instructions.

    From their profiles (Person Profiles, say): pronouns, food, music. Only what
    is on the entity, which is only what they chose to share. Empty without any.
    """
    lines = []
    for person in real_people(hass):
        if bits := profile_bits(hass, person):
            lines.append(f"{person.name.capitalize()}: {'; '.join(bits)}.")
    text = " ".join(lines)
    return f"About the people here: {text}"[:PROFILES_MAX] if text else ""
