"""Mornings: when they fell asleep, the wake-up, and the greeting.

- Asleep: between 20:00 and 05:00, their phone going on a wireless charger (or a
  bed sensor in their room with the lights off) notes
  the start of that person's "suspension" (a re-dock within 20 minutes is
  ignored). Only phones: a watch on its pad all evening is not going to bed.
- Wake-up: a phone alarm reaching its time, or an alarm clock's "alarm ringing"
  sensor, between 04:00 and 13:00. The lights labelled glados_wakeup in that room
  fade on while it is still dark; a person without a leave time for today gets
  one: the alarm plus their morning routine. Once they are out of bed (waited for
  up to 45 minutes), she greets them.
- No alarm: the first time a light labelled glados goes on in the room a person
  is in, she greets them there.
- The night goes into their sleep log (sleep.py). With three nights or more, the
  greeting adds the weekly average, and tonight's bedtime while it is still a
  step away from the real one.

The greeting, once per person per day: on their birthday the birthday song and
a fixed birthday line, with their first commitment. Otherwise the Announcer's
"your suspension lasted" (when the night was noted), then GLaDOS with
the morning briefing. Quiet while someone is in bed in the dark, on Do Not
Disturb, during a video or without a speaker.

Only the people she looks after who are at home: a wall tablet's person, a guest
login or someone whose whereabouts are unknown is never asleep in someone else's bed.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import re
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .announce import AnnounceRequest
from .setpieces import CO2_STALE
from .briefing import async_facts
from .prompts import character
from .const import (
    BED_PATTERN,
    CONF_BIRTHDAY_NAMES,
    CONF_BEEP_IN,
    CONF_BIRTHDAY_SONG,
    CONF_HOME_TOWN,
    CONF_MORNING,
    CONF_MORNING_GLADOS,
    CONF_ROUTINE_MINUTES,
    LABEL_GLADOS,
    VOICE_ANNOUNCER,
    VOICE_GLADOS,
)
from .people import (
    Person,
    async_set_leave,
    has_leave_helper,
    phone_idle,
    leave_time,
    age_on,
    names_of,
    on_wireless_charger,
    pronoun,
    people_in_area,
    person_birthday,
    person_area,
    real_people,
    routine_minutes,
    tracker_devices,
)
from .registry import area_name, area_entities, area_of, bed_sensor, device_of, label_entities
from .rooms import describe
from .setpieces import and_list, birthday_line, birthday_notice, morning_report
from .sleep import log_night, spoken, week
from .voice import async_say, drop_repeat

from .units import clock
if TYPE_CHECKING:
    from . import GladosData

CHECK_EVERY = timedelta(seconds=30)
WAIT_FOR_UP = timedelta(minutes=45)
AFTER_ALARM = timedelta(minutes=2)
LIGHT_WAIT_MINUTES = 120
GREETING_NOW = "glados_greeting_now"  # hass.data: a greeting under way, per person
GREETED_RUN = "glados_greeted_today"  # hass.data: greeted, for as long as Home Assistant runs
SETTLE_AFTER_GREETING = timedelta(minutes=3)
REPORTED = "morning report"  # memory, per room: when it last heard the day
SHARED_REPORT = timedelta(minutes=30)  # a later riser within this hears only their night
LABEL_WAKEUP = "glados_wakeup"
_BED = re.compile(BED_PATTERN)
_NEXT_ALARM = re.compile(r"^sensor\..*next_alarm$")
_RINGING = re.compile(r"^binary_sensor\..*alarm_ringing$")
_BIRTHDAY = re.compile(r"birthday|bday|verjaardag|jarig|compleanno|geburtstag", re.I)
SETTLED_MINUTES = 20  # screen off and no motion this long: settled for the night
LIGHTS_KEY = "morning_lights_on"  # what was on, for after a restart
LIGHTS_FRESH = timedelta(minutes=30)
LIGHTS_SAVE_EVERY = timedelta(minutes=5)
PENDING_KEY = "morning pending"

REMARK = (
    "The facility Announcer has just given {name} the morning report. Reply with one "
    "short, dry remark of your own about this, the one thing worth it: {worth}. Never "
    "repeat the report, never list, never more than two sentences."
)
# What makes a morning worth her attention. Otherwise she doesn't bother.
_WORTH = (
    (re.compile(r"First commitment: ([^.]*)"), "the first appointment, {0}"),
    (re.compile(r"\b(rain|snow|storm|stormy)\b", re.I), "the {0}"),
    (re.compile(r"No trains ([^:]*)"), "the replacement buses {0}"),
    (re.compile(r"delivery is due|deliveries? today", re.I), "the delivery"),
    (re.compile(r"too late", re.I), "an alarm that is too late"),
)
SHORT_NIGHT = 6 * 60  # minutes


def worth_a_remark(facts: str, slept: int | None) -> str:
    """The one thing in the morning worth a GLaDOS remark, or "" when nothing is."""
    if slept is not None and slept < SHORT_NIGHT:
        h, m = divmod(slept, 60)
        return f"only {h} hours and {m} minutes of sleep"
    for pattern, what in _WORTH:
        if match := pattern.search(facts):
            return what.format(*(match.groups() or [match.group(0)]))
    return ""


TASK = (
    "Good morning, said directly to {name}, as you, never in the third person. In this "
    "order: first any birthdays and other all-day items today; then the first commitment "
    "if there is one; then the weather only if it changes what to wear or carry, in "
    "words, never wind speeds or rain amounts. They have just woken up, so keep it "
    "brief: two or three short sentences, the last a dry remark about them finally "
    "being conscious."
)


def _morning(now: datetime) -> bool:
    return 4 <= now.hour < 13


LATE_MORNING_ENDS = 16  # the greeting waits this long for someone with a noted late night


def birthday_names(option: str, person: Person) -> list[str]:
    """The names a person's birthday goes by: their own, plus the setting's.

    Setting format: "morgan: Robin, Morgan; alex: Lex".
    """
    names = names_of(person)
    for part in (option or "").split(";"):
        key, _, value = part.partition(":")
        if key.strip().lower() in names:
            names.update(v.strip().lower() for v in value.split(",") if v.strip())
    return sorted(n for n in names if n)


class Mornings:
    """Notes the night, watches for the wake-up, and greets."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self._lights_on: set[str] | None = None  # None: not looked yet (just started)

    @callback
    def start(self) -> CALLBACK_TYPE:
        return async_track_time_interval(self.hass, self.async_tick, CHECK_EVERY)

    @property
    def enabled(self) -> bool:
        return bool(self.data.options.get(CONF_MORNING, True))

    async def async_tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        now = dt_util.now()
        self._note_sleep(now)
        self._night_air()
        said: list[dict[str, Any]] = []
        if _morning(now):
            self._got_up(now)
            await self._alarms_now(now)
            said += await self._greet_pending(now)
            said += await self._lights_mornings(now)
        elif now.hour < LATE_MORNING_ENDS:
            # A late night: someone who went to sleep late and stays in bed past one
            # still gets their good morning when they get up.
            self._got_up(now)
            said += await self._greet_pending(now)
            said += await self._lights_mornings(now, late=True)
        else:
            self._lights_on = None
        return said

    # The night ---------------------------------------------------------------

    def _docked(self, person: Person, dark: bool = True) -> bool:
        """Their phone on a wireless charger, or in bed (dark, for the night).

        A phone is the device with an alarm sensor: a watch or an earbuds case on
        its own pad is not going to bed."""
        # Their own room only: without one, "the room people are in" would put
        # everyone in the bed of whoever is asleep there.
        area = person_area(self.hass, person)
        room = describe(self.hass, area, None) if area else None
        if room and room.in_bed and (room.dark_bedroom or not dark):
            return True
        if on_wireless_charger(self.hass, person):
            return True
        return bool(room and not room.bed_sensor and not room.bed_offline and self._settled(person, room, dark))

    def _settled(self, person: Person, room, dark: bool) -> bool:
        """Without a bed sensor or a wireless charger: settled for the night. In their
        dark bedroom, nothing playing there, and what can tell says still: the phone's
        screen off for 20 minutes, no motion in the room for as long. At least one of
        those must be there to ask; a dark room alone could be someone reading."""
        if (dark and not room.dark_bedroom) or room.watching:
            return False
        screen = phone_idle(self.hass, person, SETTLED_MINUTES)
        if screen is False:
            return False
        motion = [st for e in area_entities(self.hass, room.area)
                  if e.startswith("binary_sensor.") and not bed_sensor(self.hass, e)
                  and (st := self.hass.states.get(e)) is not None
                  and st.attributes.get("device_class") == "motion"
                  and st.state in ("on", "off")]
        still = timedelta(minutes=SETTLED_MINUTES)
        if any(st.state == "on" or dt_util.utcnow() - st.last_changed < still for st in motion):
            return False
        return screen is True or bool(motion)

    def _cannot_tell(self, person: Person) -> bool:
        """What said they were lying down went offline, and the room is still dark.

        A bed sensor or a phone dropping off the Wi-Fi at four in the morning is
        not someone getting up. Light in the room (a lamp, the day) settles it."""
        area = person_area(self.hass, person)
        room = describe(self.hass, area, None) if area else None
        if room is None or not (room.dark_bedroom or dt_util.now().hour < 5):
            return False
        return room.bed_offline or (
            not room.bed_sensor and on_wireless_charger(self.hass, person) is None)

    def _got_up(self, now: datetime) -> None:
        """Out of bed or the phone off its charger after a noted night: greet them.

        Whatever woke them (an alarm, a sunrise light, nothing at all), getting up
        is the morning. Waits a minute, then until they are out of bed."""
        memory = self.data.memory
        pending = self._pending()
        changed = False
        for person in real_people(self.hass):
            key = f"lying {person.entity_id}"
            lying = person.home and self._docked(person, dark=False)
            was = memory.get(key) == "yes"
            if was and not lying and person.home and self._cannot_tell(person):
                continue  # still lying down, as far as anyone knows
            memory.set(key, "yes" if lying else "")
            if was and not lying:
                memory.set(f"up {person.entity_id}", now.isoformat())  # no longer asleep
            if (was and not lying and person.home and person.entity_id not in pending
                    and not self._greeted(person, now)
                    and memory.stored_at(f"asleep {person.entity_id}") is not None):
                area = person_area(self.hass, person) or ""
                pending[person.entity_id] = {"at": (now - AFTER_ALARM).isoformat(), "area": area}
                changed = True
        if changed:
            self._save_pending(pending)

    def _note_sleep(self, now: datetime) -> None:
        if 5 <= now.hour < 20:
            return
        memory = self.data.memory
        for person in real_people(self.hass):
            if not person.home:  # not known to be here: not asleep here
                continue
            docked = self._docked(person)
            key = f"asleep {person.entity_id}"
            last = memory.age(key)
            if docked and (last is None or last > timedelta(minutes=20)) and not memory.get(f"docked {person.entity_id}"):
                memory.set(key, now.isoformat())
            memory.set(f"docked {person.entity_id}", "yes" if docked else "")

    def _night_air(self) -> None:
        """While someone sleeps, the worst CO2 of their room, for the morning report."""
        memory = self.data.memory
        for person in real_people(self.hass):
            if not person.home or memory.stored_at(f"asleep {person.entity_id}") is None:
                continue
            area = person_area(self.hass, person)
            co2 = describe(self.hass, area, None).co2 if area else None
            if co2 is None:
                continue
            key = f"night air {person.entity_id}"
            worst = json.loads(memory.get(key) or "{}")
            if co2 > float(worst.get("ppm") or 0):
                memory.set(key, json.dumps({"ppm": round(co2), "room": area_name(self.hass, area)}))

    def _night_air_line(self, person: Person) -> str:
        """ "Overnight, the Bedroom reached 1520 parts per million." when it was stale."""
        key = f"night air {person.entity_id}"
        worst = json.loads(self.data.memory.get(key) or "{}")
        self.data.memory.forget(key)
        if float(worst.get("ppm") or 0) < CO2_STALE:
            return ""
        return f" Overnight, the {worst['room']} reached {worst['ppm']} parts per million."

    def _still_asleep(self, person: Person) -> bool:
        """A night noted and not up since. A partner switching the light on does not
        wake them. Where their room has a bed sensor it decides; elsewhere their
        phone still on its charger means still in bed."""
        memory = self.data.memory
        down = memory.stored_at(f"asleep {person.entity_id}")
        up = memory.stored_at(f"up {person.entity_id}")
        if down is None or (up is not None and up >= down):
            return False
        area = person_area(self.hass, person)
        if area and any(e.startswith("binary_sensor.") and bed_sensor(self.hass, e)
                        for e in area_entities(self.hass, area)):
            room = describe(self.hass, area, None)
            if not room.bed_offline:
                return room.in_bed
        return self._docked(person, dark=False)

    def _week_line(self, person: Person, now: datetime, named: bool = False) -> str:
        """This week's average, and tonight's bedtime when it is still a step away.

        named: in a report for several people, whose week it is."""
        summary = week(self.data.memory, person.entity_id, now)
        if summary is None:
            return ""
        whose = f"{person.name.capitalize()}'s" if named else ""
        line = f" {whose or 'Weekly'} {'weekly ' if named else ''}average: {spoken(summary['asleep'])}."
        from .bedtime import bedtime_for  # bedtime imports nothing from here
        bt = bedtime_for(self.hass, self.data.options, person, now)
        if bt.bedtime and bt.target and bt.bedtime > bt.target:
            line += (f" {whose + ' bedtime tonight' if named else 'Tonight' + chr(39) + 's bedtime'} "
                     f"is {clock(bt.bedtime)}. "
                     f"The target remains {clock(bt.target)}.")
        return line

    async def _up_with(self, person: Person, area: str | None, now: datetime) -> list[Person]:
        """Others in the room who are up and not greeted yet: they hear the same report.

        Still lying down (in bed, the phone on its charger) is not up: they get
        their own report when they rise. A birthday gets its own song."""
        if not area:
            return []
        memory = self.data.memory
        return [p for p in people_in_area(self.hass, area)
                if p.entity_id != person.entity_id and not self._greeted(p, now)
                and memory.get(f"lying {p.entity_id}") != "yes" and not self._still_asleep(p)
                and not await self._birthday(p)]

    def slept_minutes(self, person: Person, now: datetime) -> int | None:
        at = self.data.memory.stored_at(f"asleep {person.entity_id}")
        if at is None:
            return None
        minutes = int((now - at).total_seconds() // 60)
        return minutes if 120 <= minutes <= 960 else None

    # The wake-up -------------------------------------------------------------

    def _owner(self, entity_id: str) -> list[Person]:
        device = device_of(self.hass, entity_id)
        owners = [p for p in real_people(self.hass) if device and device in tracker_devices(self.hass, p)]
        if owners:
            return owners
        area = area_of(self.hass, entity_id)
        return people_in_area(self.hass, area) if area else []

    def _lights_before(self, now: datetime) -> set[str] | None:
        raw = self.data.memory.get(LIGHTS_KEY)
        try:
            seen = json.loads(raw) if raw else None
            at = dt_util.parse_datetime(seen["at"]) if seen else None
        except (ValueError, KeyError, TypeError):
            return None
        if at is None or now - at > LIGHTS_FRESH:
            return None
        return set(seen.get("on", []))

    def _save_lights(self, now: datetime, on_now: set[str]) -> None:
        """Stored when it changes, and every few minutes, so a restart knows what was on."""
        raw = self.data.memory.get(LIGHTS_KEY)
        try:
            seen = json.loads(raw) if raw else {}
            at = dt_util.parse_datetime(seen.get("at", ""))
        except (ValueError, TypeError, AttributeError):
            seen, at = {}, None
        if set(seen.get("on", [])) != on_now or at is None or now - at >= LIGHTS_SAVE_EVERY:
            self.data.memory.set(LIGHTS_KEY, json.dumps({"at": now.isoformat(), "on": sorted(on_now)}))

    def _pending(self) -> dict[str, dict[str, str]]:
        raw = self.data.memory.get(PENDING_KEY)
        return json.loads(raw) if raw else {}

    def _save_pending(self, pending: dict[str, dict[str, str]]) -> None:
        self.data.memory.set(PENDING_KEY, json.dumps(pending))

    async def _alarms_now(self, now: datetime) -> None:
        minute = now.strftime("%Y-%m-%d %H:%M")
        ringing = []
        for state in self.hass.states.async_all("sensor"):
            if _NEXT_ALARM.match(state.entity_id) and (t := dt_util.parse_datetime(state.state)):
                if dt_util.as_local(t).strftime("%Y-%m-%d %H:%M") == minute:
                    ringing.append(state.entity_id)
        for state in self.hass.states.async_all("binary_sensor"):
            if _RINGING.match(state.entity_id) and state.state == "on":
                ringing.append(state.entity_id)
        if not ringing:
            return
        pending = self._pending()
        for entity_id in ringing:
            for person in self._owner(entity_id):
                if not person.home or person.entity_id in pending or self._greeted(person, now):
                    continue
                area = area_of(self.hass, entity_id) or person_area(self.hass, person) or ""
                pending[person.entity_id] = {"at": now.isoformat(), "area": area}
                await self._wake_lights(area)
                await self._leave_follows_alarm(person, now)
        self._save_pending(pending)

    async def _wake_lights(self, area: str) -> None:
        if not area or not self.hass.states.is_state("sun.sun", "below_horizon"):
            return
        lights = [e for e in label_entities(self.hass, LABEL_WAKEUP)
                  if e.startswith("light.") and e in area_entities(self.hass, area)
                  and self.hass.states.is_state(e, "off")]
        if lights:
            await self.hass.services.async_call(
                "light", "turn_on",
                {"entity_id": lights, "brightness_pct": 35, "transition": 180}, blocking=False,
            )

    async def _leave_follows_alarm(self, person: Person, now: datetime) -> None:
        if not has_leave_helper(self.hass, person):
            return
        leave = leave_time(self.hass, person)
        if leave and dt_util.as_local(leave).date() == now.date():
            return
        minutes = routine_minutes(self.hass, person, int(self.data.options.get(CONF_ROUTINE_MINUTES, 35)))
        at = (now + timedelta(minutes=minutes)).replace(second=0, microsecond=0)
        await async_set_leave(self.hass, person, at)

    async def _greet_pending(self, now: datetime) -> list[dict[str, Any]]:
        pending = self._pending()
        if not pending:
            return []
        said, keep = [], {}
        for entity_id, info in pending.items():
            at = dt_util.parse_datetime(info["at"])
            if now - at > timedelta(minutes=int(info.get("wait") or WAIT_FOR_UP.seconds // 60)):
                continue  # never got up, or slept through: no greeting
            person = next((p for p in real_people(self.hass) if p.entity_id == entity_id), None)
            if (now - at < AFTER_ALARM or describe(self.hass, info["area"] or None, None).in_bed
                    or (person and self._still_asleep(person))):
                keep[entity_id] = info
                continue
            if person and self._greeted(person, now):
                continue  # greeted another way already: once a day
            if person and (result := await self.async_greet(person, info["area"] or None)):
                said.append(result)
                if not result.get("spoken"):
                    keep[entity_id] = info  # held back (a dark room, a video): try again
        self._save_pending(keep)
        return said

    async def _lights_mornings(self, now: datetime, late: bool = False) -> list[dict[str, Any]]:
        """No alarm: the first real light on in the room someone is in. Late (after
        one): only for someone whose night she noted, so an afternoon lamp is not a
        good morning."""
        lights = {e for e in label_entities(self.hass, LABEL_GLADOS) if e.startswith("light.")}
        on_now = {e for e in lights if self.hass.states.is_state(e, "on")}
        if self._lights_on is None:  # just started
            # What was on before the restart, if she saw it recently: a light switched
            # on while she restarted still counts as the morning's first light.
            self._lights_on = self._lights_before(now)
            if self._lights_on is None:  # nothing recent: lights already on were not just switched on
                self._lights_on = on_now
                self._save_lights(now, on_now)
                return []
        switched_on, self._lights_on = on_now - self._lights_on, on_now
        self._save_lights(now, on_now)
        if not switched_on:
            return []
        said = []
        for person in real_people(self.hass):
            area = person_area(self.hass, person)
            if (person.home and area and not self._greeted(person, now)
                    and person.entity_id not in self._pending()
                    and (not late or self.slept_minutes(person, now) is not None)
                    and any(area_of(self.hass, e) == area for e in switched_on)):
                if describe(self.hass, area, None).in_bed or self._still_asleep(person):
                    # A sunrise light while they're still in bed: the morning starts
                    # when they get up, within two hours.
                    pending = self._pending()
                    pending[person.entity_id] = {"at": now.isoformat(), "area": area,
                                                 "wait": LIGHT_WAIT_MINUTES}
                    self._save_pending(pending)
                elif result := await self.async_greet(person, area):
                    said.append(result)
        return said

    # The greeting -------------------------------------------------------------

    def _greeted(self, person: Person, now: datetime) -> bool:
        today = now.date().isoformat()
        if self.hass.data.setdefault(GREETED_RUN, {}).get(person.entity_id) == today:
            return True  # kept for this run too: a reload with older memory can't greet twice
        at = self.data.memory.stored_at(f"greeted {person.entity_id}")
        return at is not None and dt_util.as_local(at).date() == now.date()

    async def _birthday(self, person: Person) -> bool:
        """Their birthday today: from their profile, else from a calendar that names them."""
        today = dt_util.now().date()
        if (born := person_birthday(self.hass, person)) is not None:
            return (born.month, born.day) == (today.month, today.day)
        names = birthday_names(str(self.data.options.get(CONF_BIRTHDAY_NAMES) or ""), person)
        start = dt_util.start_of_local_day()
        calendars = [s.entity_id for s in self.hass.states.async_all("calendar")
                     if s.state not in ("unavailable", "unknown")]
        if not calendars:
            return False
        response = await self.hass.services.async_call(
            "calendar", "get_events",
            {"entity_id": calendars, "start_date_time": start.isoformat(),
             "end_date_time": (start + timedelta(days=1)).isoformat()},
            blocking=True, return_response=True,
        )
        for found in (response or {}).values():
            for ev in found.get("events", []):
                title = str(ev.get("summary") or "").lower()
                if _BIRTHDAY.search(title) and any(
                    re.search(rf"(^|[^a-z]){re.escape(n)}([^a-z]|$)", title) for n in names
                ):
                    return True
        return False

    async def async_greet(
        self, person: Person, area: str | None = None, context: Context | None = None,
        pretend_birthday: bool = False, satellite: str | None = None,
    ) -> dict[str, Any] | None:
        """Greet one person, once a day. None when already greeted or it cannot be said."""
        now = dt_util.now()
        if self._greeted(person, now):
            return None
        busy = self.hass.data.setdefault(GREETING_NOW, {})
        if (started := busy.get(person.entity_id)) and now - started < timedelta(minutes=5):
            return None  # a greeting for them is already under way
        busy[person.entity_id] = now
        try:
            return await self._greet(person, area, context, pretend_birthday, satellite, now)
        finally:
            busy.pop(person.entity_id, None)

    async def _greet(self, person: Person, area: str | None, context: Context | None,
                     pretend_birthday: bool, satellite: str | None, now: datetime,
                     ) -> dict[str, Any] | None:
        if satellite:  # a test on a chosen speaker
            area = area_of(self.hass, satellite)
        area = area or person_area(self.hass, person)
        ctx = describe(self.hass, area, None)
        speaker = satellite or ctx.satellite
        if (ctx.in_bed and ctx.dark_bedroom) or ctx.quiet or ctx.watching or not speaker:
            return None
        name = person.name.capitalize()
        options = self.data.options
        announcer = self.data.announcer
        if pretend_birthday or await self._birthday(person):
            # The chime, then the song, then GLaDOS straight after it (no second chime).
            # The Announcer is for the rest of the house: their wake-up notice.
            song = str(options.get(CONF_BIRTHDAY_SONG) or "")
            if song:
                beep = str(options.get(CONF_BEEP_IN) or "")
                chime = {"preannounce": bool(beep), **({"preannounce_media_id": beep} if beep else {})}
                await announcer._play(speaker, media_id=song, **chime)
            facts = await async_facts(self.hass, options, morning=True, area=area)
            plan = re.search(r"First commitment: ([^.]*)\.", facts)
            born = person_birthday(self.hass, person)
            age = age_on(born, now.date()) if born else None
            line = birthday_line(name, str(options.get(CONF_HOME_TOWN) or ""), age=age)
            if plan:
                line += f" Your first commitment today is {plan.group(1)}. Try to be on time."
            result = await announcer.async_announce(
                AnnounceRequest(facts=line, voice=VOICE_GLADOS, area=area, glados_line=line,
                                ignore_schedule=True, satellite=satellite or "",
                                chime=not song), context)
            result["birthday"] = True
            together = [person]
        else:
            # Everyone up in the room hears one report, each with their own night.
            together = [person] + ([] if satellite else await self._up_with(person, area, now))
            facts = await async_facts(self.hass, options, morning=True, area=area)
            # The room heard the day a moment ago: a later riser gets only their night.
            heard = self.data.memory.age(f"{REPORTED} {area}") if area and not satellite else None
            short = heard is not None and heard < SHARED_REPORT
            nights: list[tuple[str, int | None, str]] = []
            air = ""
            for who in together:
                slept = self.slept_minutes(who, now)
                if slept is not None:
                    down = self.data.memory.stored_at(f"asleep {who.entity_id}")
                    if down is not None and not satellite:  # a test greeting is not a night
                        log_night(self.data.memory, who.entity_id, dt_util.as_local(down), now)
                week_line = self._week_line(who, now, named=len(together) > 1) if slept is not None else ""
                nights.append((who.name.capitalize(), slept, week_line))
                if (overnight := self._night_air_line(who)) and not air:
                    air = overnight  # the room's air: once, whoever slept in it
            # The Announcer gives the morning report. GLaDOS doesn't do mornings: she
            # remarks only when something in it is worth it (setting: always, never).
            mode = str(options.get(CONF_MORNING_GLADOS) or "matters")
            worth = worth_a_remark("" if short else facts,
                                   min((s for _, s, _ in nights if s is not None), default=None))
            spoken = ""
            if character(options)[0] == "plain":
                mode = "never"  # her morning remark is a joke; plain has none
            if mode == "always" or (mode == "matters" and worth):
                names = and_list([n for n, _, _ in nights])
                spoken = await async_say(
                    self.hass, options, facts, task=REMARK.format(name=names, worth=worth or "the day"),
                    context=context, fallback="")
            ids = {p.entity_id for p in together}
            others = [] if short else [p for p in real_people(self.hass)
                                       if p.entity_id not in ids and await self._birthday(p)]
            notice = birthday_notice(
                [p.name.capitalize() for p in others],
                them=pronoun(others[0]) if len(others) == 1 else "them") + " " if others else ""
            line = notice + morning_report(facts, clock(now), nights, air, short=short)
            result = await announcer.async_announce(
                AnnounceRequest(facts=line, voice=VOICE_ANNOUNCER, area=area,
                                glados_line=drop_repeat(spoken, line) if spoken else "",
                                ignore_schedule=True, satellite=satellite or ""), context)
        if result.get("spoken"):
            for who in together:
                self.data.memory.set(f"greeted {who.entity_id}", now.isoformat())
                self.hass.data.setdefault(GREETED_RUN, {})[who.entity_id] = now.date().isoformat()
            if area := result.get("area") or area:
                self.data.memory.set(f"settle {area}", now.isoformat())
                if not satellite:
                    self.data.memory.set(f"{REPORTED} {area}", now.isoformat())
            await self.data.memory.async_flush()  # on disk now: a restart must not undo it
            for who in together:
                self.data.memory.forget(f"asleep {who.entity_id}")
        return {**result, "person": person.entity_id, "people": [p.entity_id for p in together]}
