"""Her own tools, as a Home Assistant LLM API that any chat agent can use.

Turn on "GLaDOS" next to "Assist" under the chat agent's Control Home Assistant
setting, and the agent gets these tools beside the usual device control:

- set_reminder: a to-do with a due time on that person's own list
- set_leave_time: when someone leaves home, with the get-up time
- add_to_calendar: an appointment or all-day event
- upcoming_events: everything on every calendar, with real dates
- note_in_file: one fact for their permanent file

Dates are worked out here and returned spelled out ("Friday 27 November",
"in 3 days"), so a small model only has to read them. The formats match the
scripts they replace, so existing automations that read the lists and the
leave helpers keep working.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import random
import re
from typing import TYPE_CHECKING, Any, override

import probatio as p

from homeassistant.components.calendar import CalendarEntityFeature
from homeassistant.const import ATTR_SUPPORTED_FEATURES
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, llm
from homeassistant.util import dt as dt_util

from .audio import audible_player, find_player
from .addon import addon_prompts, addon_tools
from .tools_more import more_tools
from .announce import AnnounceRequest, blocked_reason
from .request import ASKED, assist_tools, choose
from .setpieces import Own
from .briefing import async_briefing
from .departures import still_on
from .house import house_state
from .const import (
    CONF_ALARM_BACKUP,
    CONF_HOUSE_NOTES,
    CONF_LIVE_HOUSE,
    CONF_OWN_CONTROL,
    CONF_ROOM_DEVICES,
    CONF_ROUTINE_MINUTES,
    DOMAIN,
    LABEL_GLADOS,
    MORNING_ENDS_HOUR,
    VOICE_GLADOS,
)
from .dates import days_away, parse_time, resolve_date, resolve_moment, spoken_date
from .people import (
    Person,
    names_of,
    people_profiles,
    all_people,
    android_phone_alarms,
    async_set_leave,
    has_leave_helper,
    own_list,
    people_in_area,
    person_area,
    phones,
    resolve_person,
    routine_minutes,
)
from .registry import area_name, area_of, label_entities
from .rooms import describe
from .speech import clean_for_speech

from .units import clock
if TYPE_CHECKING:
    from . import GladosData

from .people import CLEARED  # noqa: F401  (re-exported: the cleared leave time)

API_ID = DOMAIN
API_NAME = "GLaDOS"
REMINDER_NOTE = "Reminder set by voice"
FILE_PROMPT_CHARS = 300
MAX_DAYS_AHEAD = 62

_WRITES = llm.ToolAnnotations(read_only=False, destructive=False, idempotent=False, open_world=False)
_READS = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True, open_world=False)

_DAY = "today, tomorrow, a weekday such as monday, or a date as YYYY-MM-DD"
_PERSON = "Only when it is for another person they name, such as remind Alex. Otherwise leave out."
_LEAVER = "Only when another person they name is leaving, such as Alex leaves at 8. Otherwise leave out."


def _hm(value: datetime) -> str:
    return clock(value)


def _user_id(llm_context: llm.LLMContext) -> str | None:
    return llm_context.context.user_id if llm_context.context else None


def _here(hass: HomeAssistant, llm_context: llm.LLMContext) -> str | None:
    """The area of the satellite or device the request came from."""
    if not llm_context.device_id:
        return None
    device = dr.async_get(hass).async_get(llm_context.device_id)
    return device.area_id if device else None


def _who(
    hass: HomeAssistant,
    llm_context: llm.LLMContext,
    wanted: str = "",
    among: list[Person] | None = None,
) -> Person | None:
    """Who is meant: a name said, else the one person in the speaker's room.

    Then the HA user who asked, then the only person at home. A name that
    matches nobody gives None, never a guess.
    """
    if wanted:
        return resolve_person(hass, wanted, None, among)
    if area := _here(hass, llm_context):
        here = [x for x in people_in_area(hass, area)
                if among is None or x.entity_id in {a.entity_id for a in among}]
        if len(here) == 1:
            return here[0]
    return resolve_person(hass, "", _user_id(llm_context), among)


def _error(message: str) -> llm.ToolResult:
    return llm.ToolResult(data={"error": message}, error=True)


class GladosTool(llm.Tool):
    """A tool with validated arguments and access to the entry's data."""

    annotations = _WRITES

    def __init__(self, data: GladosData) -> None:
        self.data = data
        self.integration = DOMAIN

    @override
    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        args = self.parameters(
            {k: v for k, v in tool_input.tool_args.items() if v not in (None, "")}
        )
        return await self.run(hass, args, llm_context)

    async def run(
        self, hass: HomeAssistant, args: dict[str, Any], llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        raise NotImplementedError


class SetReminder(GladosTool):
    name = "set_reminder"
    title = "Set reminder"
    description = (
        "For 'remind me to ...' at a time or in some minutes. Adds it to that person's "
        "own to-do list with a due time; at that time it is read out in the room they "
        "are in. Give what, and either in_minutes or time (with day). Not for leaving "
        "the house (set_leave_time) or for timers. Say the date and time as returned."
    )
    parameters = p.Schema(
        {
            p.Required("what", description="What to remind them of, short."): str,
            p.Optional("in_minutes", description="Remind after this many minutes."): p.All(
                p.Coerce(int), p.Range(min=1, max=1440)
            ),
            p.Optional("time", description="Time of day, such as 15:00."): str,
            p.Optional("day", description=f"{_DAY}. Empty: the next time it comes."): str,
            p.Optional("someone_else", description=_PERSON): str,
        }
    )

    async def run(self, hass, args, llm_context):
        now = dt_util.now()
        if minutes := args.get("in_minutes"):
            at = (now + timedelta(minutes=minutes)).replace(second=0, microsecond=0)
        elif (t := parse_time(args.get("time"))) is not None:
            at = resolve_moment(args.get("day"), t, now)
        else:
            return _error("Ask when: a time or a number of minutes.")
        wanted = args.get("someone_else", "")
        person = _who(hass, llm_context, wanted)
        if person is None and wanted:
            return _error(f"No person called {wanted}.")
        todo_list = own_list(hass, person)
        state = hass.states.get(todo_list)
        if state is not None and hass.services.has_service("todo", "add_item"):
            await hass.services.async_call(
                "todo",
                "add_item",
                {
                    "entity_id": todo_list,
                    "item": args["what"].strip(),
                    "due_datetime": at.strftime("%Y-%m-%d %H:%M:%S"),
                    "description": REMINDER_NOTE,
                },
                blocking=True,
                context=llm_context.context,
            )
        else:
            # No to-do list in this home: she keeps it herself, said all the same.
            from .reminders import keep_reminder
            keep_reminder(self.data.memory, args["what"].strip(), at, person)
        return llm.ToolResult(
            data={
                "reminder": args["what"].strip(),
                "for": person.name if person else "anyone at home",
                "time": _hm(at),
                "date": spoken_date(at),
                "day": days_away(at, now),
                "list": state.name if state else "her own memory",
            }
        )


class SetLeaveTime(GladosTool):
    name = "set_leave_time"
    title = "Set leave time"
    description = (
        "When someone says when they have to leave the house. They are reminded 15 "
        "minutes before and at that time, in the room they are in, and get-up time "
        "follows from their morning routine. clear true for a stay-home day. Only for "
        "leaving the house, never for other reminders. Say the date as returned."
    )
    parameters = p.Schema(
        {
            p.Optional("time", description="Leave time, such as 07:45."): str,
            p.Optional("day", description=f"{_DAY}. Empty: the next time it comes."): str,
            p.Optional("someone_else", description=_LEAVER): str,
            p.Optional("clear", description="No leave time, no reminder.", default=False): p.Boolean(),
        }
    )

    async def run(self, hass, args, llm_context):
        candidates = [x for x in all_people(hass) if has_leave_helper(hass, x)]
        if not candidates:
            return _error("Nobody has a leave time yet. Reload GLaDOS to create them.")
        person: Person | None = _who(hass, llm_context, args.get("someone_else", ""), candidates)
        if person is None:
            return _error(
                "Ask who is leaving. People with a leave time: "
                + ", ".join(x.name for x in candidates)
            )
        t = parse_time(args.get("time"))
        if args["clear"] or t is None:
            await async_set_leave(hass, person, None, llm_context.context)
            return llm.ToolResult(data={"person": person.name, "leave": "none, no reminder"})
        now = dt_util.now()
        at = resolve_moment(args.get("day"), t, now)
        await async_set_leave(hass, person, at, llm_context.context)
        routine = routine_minutes(hass, person, int(self.data.options[CONF_ROUTINE_MINUTES]))
        return llm.ToolResult(
            data={
                "person": person.name,
                "leave": _hm(at),
                "date": spoken_date(at),
                "day": days_away(at, now),
                "reminders": f"{_hm(at - timedelta(minutes=15))} and {_hm(at)}",
                "get_up_by": _hm(at - timedelta(minutes=routine)),
                "routine_minutes": routine,
            }
        )


def writable_calendars(hass: HomeAssistant, person: Person | None = None) -> list[str]:
    """Calendars that can take new events: the person's own first, then glados-labelled.

    A calendar is someone's when its name or entity id has their name in it
    ("Kim's calendar", calendar.morgan). With several people, "add it to my
    calendar" then lands on the speaker's own.
    """
    writable = [
        s for s in hass.states.async_all("calendar")
        if int(s.attributes.get(ATTR_SUPPORTED_FEATURES) or 0) & CalendarEntityFeature.CREATE_EVENT
    ]
    labelled = label_entities(hass, LABEL_GLADOS)
    names = names_of(person) if person else set()

    def theirs(state) -> bool:
        text = f"{state.entity_id} {state.name}".lower()
        return any(re.search(rf"(^|[^a-z]){re.escape(n)}([^a-z]|$)", text) for n in names if n)

    ranked = sorted(writable, key=lambda s: (not theirs(s), s.entity_id not in labelled))
    return [s.entity_id for s in ranked]


class AddToCalendar(GladosTool):
    name = "add_to_calendar"
    title = "Add to calendar"
    description = (
        "Puts an appointment or plan on the calendar. Give what and day, and a start "
        "time (no time for an all-day event). calendar: a calendar's name, empty for "
        "the default. Not for reminders that should be spoken (set_reminder). Say the "
        "date as returned."
    )
    parameters = p.Schema(
        {
            p.Required("what", description="What it is."): str,
            p.Required("day", description=_DAY): str,
            p.Optional("time", description="Start time, such as 14:30. Empty: all day."): str,
            p.Optional("duration_minutes", default=60): p.All(p.Coerce(int), p.Range(min=5, max=1440)),
            p.Optional("location"): str,
            p.Optional("calendar", description="Calendar name. Empty: the default."): str,
        }
    )

    async def run(self, hass, args, llm_context):
        calendars = writable_calendars(hass, _who(hass, llm_context, ""))
        wanted = args.get("calendar", "").strip().lower()
        if wanted:
            calendars = [
                c for c in calendars
                if wanted in (hass.states.get(c).name or "").lower()
            ] or calendars
        if not calendars:
            return _error("No calendar here can take new events.")
        cal = calendars[0]
        now = dt_util.now()
        day = resolve_date(args["day"], now)
        data: dict[str, Any] = {"entity_id": cal, "summary": args["what"].strip()}
        if args.get("location"):
            data["location"] = args["location"]
        result: dict[str, Any] = {
            "added": args["what"].strip(),
            "calendar": hass.states.get(cal).name,
            "date": spoken_date(day),
            "day": days_away(day, now),
        }
        if (t := parse_time(args.get("time"))) is not None:
            start = datetime.combine(day, t, tzinfo=now.tzinfo)
            end = start + timedelta(minutes=args["duration_minutes"])
            data |= {
                "start_date_time": start.strftime("%Y-%m-%d %H:%M:%S"),
                "end_date_time": end.strftime("%Y-%m-%d %H:%M:%S"),
            }
            result |= {"from": _hm(start), "until": _hm(end)}
        else:
            data |= {
                "start_date": day.isoformat(),
                "end_date": (day + timedelta(days=1)).isoformat(),
            }
            result["all_day"] = True
        await hass.services.async_call(
            "calendar", "create_event", data, blocking=True, context=llm_context.context
        )
        return llm.ToolResult(data=result)


class UpcomingEvents(GladosTool):
    name = "upcoming_events"
    title = "Upcoming events"
    description = (
        "Upcoming events from every calendar, sorted, each with its weekday, date and "
        "how many days away. For any question about plans, the schedule, appointments, "
        "birthdays, holidays or deliveries, and for 'how many days until'. days: 1 for "
        "today and tomorrow, 7 for this week, 31 for this month. Say the dates exactly "
        "as given, one event per sentence; never work out a date yourself."
    )
    annotations = _READS
    parameters = p.Schema(
        {
            p.Optional("days", description="How many days ahead.", default=7): p.All(
                p.Coerce(int), p.Range(min=1, max=MAX_DAYS_AHEAD)
            ),
        }
    )

    async def run(self, hass, args, llm_context):
        calendars = [
            s.entity_id
            for s in hass.states.async_all("calendar")
            if s.state not in ("unavailable", "unknown")
        ]
        now = dt_util.now()
        events: list[tuple[str, str]] = []
        if calendars:
            response = await hass.services.async_call(
                "calendar",
                "get_events",
                {"entity_id": calendars, "duration": {"days": args["days"]}},
                blocking=True,
                return_response=True,
            )
            for found in (response or {}).values():
                for ev in found.get("events", []):
                    events.append(_event_line(ev, now))
        lines = [line for _, line in sorted(events)]
        return llm.ToolResult(
            data={
                "now": f"{spoken_date(now)}, {_hm(now)}",
                "days_ahead": args["days"],
                "count": len(lines),
                "read_aloud": " ".join(lines) if lines else "Nothing scheduled.",
            }
        )


def _event_line(ev: dict[str, Any], now: datetime) -> tuple[str, str]:
    start = str(ev.get("start", ""))
    all_day = "T" not in start
    if all_day:
        when_date = resolve_date(start[:10], now)
        sort_key, clock = start[:10], ""
    else:
        at = dt_util.as_local(dt_util.parse_datetime(start))
        when_date, sort_key, clock = at.date(), at.isoformat(), f" at {_hm(at)}"
    away = days_away(when_date, now)
    when = (
        f"{away.capitalize()}, {spoken_date(when_date)}"
        if away in ("today", "tomorrow")
        else f"{spoken_date(when_date)}, {away}"
    )
    return sort_key, f"{when}{clock}, {ev.get('summary', '').strip()}."


class NoteInFile(GladosTool):
    name = "note_in_file"
    title = "Note in permanent file"
    description = (
        "Writes one short fact about a person into their permanent file, such as a "
        "preference, a plan, a habit or a failure. Use when someone tells you something "
        "about themselves worth keeping, or asks you to remember something."
    )
    parameters = p.Schema(
        {p.Required("new_fact", description=(
            "What they just told you, in a few words, with their name.")): str}
    )

    async def run(self, hass, args, llm_context):
        note = args["new_fact"].strip()[:80]
        self.data.memory.add_note(note)
        return llm.ToolResult(data={"noted": note})


class SetVolume(GladosTool):
    name = "set_volume"
    title = "Set volume"
    description = (
        "Every volume change: louder, quieter, a little up, or a level. device: only "
        "when they literally name one, such as the TV; otherwise leave it empty and "
        "whatever is playing in their room is changed. Never guess a device. A TV whose sound "
        "comes out of a soundbar is handled here: the soundbar is changed. Report "
        "the device and level it returns, never a guess."
    )
    parameters = p.Schema(
        {
            p.Optional("device", description="Name of the TV or speaker. Empty: what is playing."): str,
            p.Optional("change", description="up or down."): p.In(["up", "down"]),
            p.Optional("step", description="Percent to change by.", default=10): p.All(
                p.Coerce(int), p.Range(min=1, max=50)
            ),
            p.Optional("level", description="Set to this percent instead."): p.All(
                p.Coerce(int), p.Range(min=0, max=100)
            ),
        }
    )

    async def run(self, hass, args, llm_context):
        person = _who(hass, llm_context, "")
        here = _here(hass, llm_context) or (person_area(hass, person) if person else None)
        wanted = args.get("device", "")
        asked = find_player(hass, wanted, here)
        if wanted and asked and hass.states.get(asked).state in ("idle", "off", "standby") and (
                playing := find_player(hass, "", here)):
            # A named speaker that plays nothing while music plays in this room: the
            # model filled in a name; what they hear is the one playing.
            asked = playing
        if asked is None:
            return _error(f"No speaker or TV called {wanted}." if wanted else "Nothing is playing.")
        target = audible_player(hass, asked)
        state = hass.states.get(target)
        current = state.attributes.get("volume_level") if state else None
        if "level" in args:
            new = args["level"]
        elif current is None:
            return _error(f"{state.name if state else target} does not report its volume.")
        else:
            delta = args["step"] if args.get("change", "up") == "up" else -args["step"]
            new = min(100, max(0, round(current * 100) + delta))
        await hass.services.async_call(
            "media_player",
            "volume_set",
            {"entity_id": target, "volume_level": new / 100},
            blocking=True,
            context=llm_context.context,
        )
        result = {"device": state.name if state else target, "volume": f"{new} percent"}
        if target != asked:
            result["note"] = f"The {hass.states.get(asked).name} plays through it."
        return llm.ToolResult(data=result)


class SetAlarm(GladosTool):
    name = "set_alarm"
    title = "Set alarm"
    description = (
        "'Wake me at 7:30', 'set an alarm for 6 tomorrow', 'alarm at 4 for the oven'. "
        "A morning alarm goes on the person's own phone; every phone alarm gets a backup "
        "on the room's speaker that only rings if the phone alarm fails. Any other alarm "
        "rings on the room's speaker. ring_on only when they say where: phone or room. For a countdown (in 10 "
        "minutes) use the timer tools; for a spoken note, set_reminder. Say the time, "
        "day and where it rings as returned."
    )
    parameters = p.Schema(
        {
            p.Required("time", description="Alarm time, such as 07:30."): str,
            p.Optional("day", description=f"{_DAY}. Empty: the next time it comes."): str,
            p.Optional("someone_else", description=_PERSON): str,
            p.Optional("label", description="Short label, such as Dentist."): str,
            p.Optional("ring_on", description=(
                "Leave empty. Only when they literally say where: phone for 'on my phone', "
                "room for 'on the speaker' or 'in the bedroom'.")): p.In(
                ["phone", "room", "both"]
            ),
        }
    )

    async def run(self, hass, args, llm_context):
        t = parse_time(args["time"])
        if t is None:
            return _error("Ask for the time, such as seven thirty.")
        now = dt_util.now()
        at = resolve_moment(args.get("day"), t, now)
        wanted = args.get("someone_else", "")
        person = _who(hass, llm_context, wanted)
        if person is None and wanted:
            return _error(f"No person called {wanted}.")
        morning = 3 <= at.hour < MORNING_ENDS_HOUR
        # A phone alarm always gets the backup: it only rings when the phone fails.
        # A morning alarm always includes the phone: small models pick "room" unasked.
        ring_on = args.get("ring_on") or ("phone" if morning else "room")
        if ring_on == "phone" or morning:
            ring_on = "both"
        phones = android_phone_alarms(hass, person) if person else []
        notes: list[str] = []
        if ring_on in ("phone", "both") and not phones:
            notes.append("No phone with the Home Assistant app, so it rings on the room's speaker.")
            ring_on = "room"
        if ring_on in ("phone", "both") and at - now > timedelta(hours=24):
            notes.append("A phone alarm can only be set for the next 24 hours.")
            ring_on = "room"
        area = _here(hass, llm_context) or (person_area(hass, person) if person else None)
        if ring_on in ("room", "both") and not area:
            if ring_on == "room":
                return _error("Ask which room the alarm should ring in.")
            notes.append("No room is known, so there is no backup.")
            ring_on = "phone"
        label = (args.get("label") or "").strip()
        if ring_on in ("phone", "both"):
            service, _ = phones[0]
            extras = (
                f"android.intent.extra.alarm.HOUR:{at.hour},"
                f"android.intent.extra.alarm.MINUTES:{at.minute},"
                "android.intent.extra.alarm.SKIP_UI:true,"
                f"android.intent.extra.alarm.MESSAGE:{re.sub(r'[,:]', ' ', label or 'GLaDOS')}"
            )
            await hass.services.async_call(
                "notify",
                service,
                {"message": "command_activity",
                 "data": {"intent_action": "android.intent.action.SET_ALARM",
                          "intent_extras": extras}},
                blocking=True,
                context=llm_context.context,
            )
        if ring_on in ("room", "both"):
            backup = int(self.data.options.get(CONF_ALARM_BACKUP, 10))
            self.data.alarms.add(
                at, area, person.name if person else "", label, wake=morning or not label,
                backup_after=timedelta(minutes=backup) if ring_on == "both" else None,
                phone_sensor=phones[0][1] if ring_on == "both" else "",
            )
        where = {
            "phone": "on the phone",
            "room": f"on the speaker in the {area_name(hass, area)}" if area else "",
            "both": f"on the phone, with a backup in the {area_name(hass, area)} if the phone fails",
        }[ring_on]
        data = {"alarm": _hm(at), "day": days_away(at, now), "date": spoken_date(at),
                "rings": where}
        if person:
            data["person"] = person.name
        if notes:
            data["note"] = " ".join(notes)
        return llm.ToolResult(data=data)


class StopAlarm(GladosTool):
    name = "stop_alarm"
    title = "Stop or snooze alarm"
    description = (
        "'Stop', 'I'm up', 'snooze' while an alarm rings on a speaker: stops it, or "
        "snoozes it for nine minutes. Not for timers."
    )
    parameters = p.Schema(
        {p.Optional("snooze", description="true to snooze instead of stop.", default=False): p.Boolean()}
    )

    async def run(self, hass, args, llm_context):
        hit = self.data.alarms.stop(_here(hass, llm_context), snooze=args["snooze"])
        if not hit:
            return _error("No alarm is ringing here.")
        return llm.ToolResult(data={"snoozed" if args["snooze"] else "stopped": len(hit)})


class Broadcast(GladosTool):
    name = "broadcast"
    title = "Broadcast"
    description = (
        "'Tell everyone dinner is ready' or 'announce that I'm leaving': says a message "
        "on the voice satellites in every other room, except where someone is asleep, "
        "on Do Not Disturb or watching a video. Write the message as you would say it, "
        "one or two short sentences. Report the rooms it returns."
    )
    parameters = p.Schema(
        {p.Required("message", description="What to say, in your voice."): str}
    )

    async def run(self, hass, args, llm_context):
        message = clean_for_speech(args["message"])
        here = _here(hass, llm_context)
        sent: list[str] = []
        skipped: dict[str, str] = {}
        seen: set[str] = set()
        for state in hass.states.async_all("assist_satellite"):
            area = area_of(hass, state.entity_id)
            if state.state == "unavailable" or not area or area == here or area in seen:
                continue
            seen.add(area)
            ctx = describe(hass, area, None)
            room = area_name(hass, area)
            if reason := blocked_reason(ctx, ignore_schedule=True, anywhere=False):
                skipped[room] = reason
                continue
            await hass.services.async_call(
                "assist_satellite",
                "announce",
                {"entity_id": ctx.satellite or state.entity_id, "message": message},
                blocking=True,
                context=llm_context.context,
            )
            sent.append(room)
        if not sent:
            return _error("Nobody else could hear it: " + (
                ", ".join(f"{r}: {why}" for r, why in skipped.items()) or "no other room has a speaker"
            ))
        return llm.ToolResult(data={"said_in": sent, "skipped": skipped, "message": message})


class TellSomeone(GladosTool):
    name = "tell_someone"
    title = "Tell someone"
    description = (
        "'Tell Sam dinner's ready', 'ask Alex if they want tea', 'call Sam down': says the "
        "message in the room where that person is, and when it is a yes-or-no question, "
        "listens for their answer and brings it back to this room by itself a little later. "
        "Write the message as you would say it to them, ending with the question when there "
        "is one. Someone out gets it on their phone. Report what it returns: who, where, and "
        "that their answer will follow; never make up the answer."
    )
    parameters = p.Schema({
        p.Required("person", description="Who to tell: their name."): str,
        p.Required("message", description="What to say to them, in your voice."): str,
        p.Optional("question", default=True, description="True when it asks for a yes or no."): bool,
    })

    async def run(self, hass, args, llm_context):
        person = resolve_person(hass, args["person"])
        if person is None:
            return _error(f"Nobody here is called {args['person']}.")
        message = clean_for_speech(args["message"])
        if not person.home:
            targets = phones(hass, person)
            if not targets:
                return _error(f"{person.name.capitalize()} is out and has no phone she can reach.")
            await hass.services.async_call(
                "notify", "send_message", {"entity_id": targets, "title": "From home", "message": message},
                blocking=True, context=llm_context.context)
            return llm.ToolResult(data={"person": person.name, "where": "out", "sent_to": "their phone"})
        area = person_area(hass, person)
        here = _here(hass, llm_context)
        if area is None:
            return _error(f"I don't know which room {person.name} is in. Use broadcast to say it everywhere.")
        if area == here:
            return _error(f"{person.name.capitalize()} is in this room. Say it yourself.")
        ctx = describe(hass, area, None)
        room = area_name(hass, area)
        if reason := blocked_reason(ctx, ignore_schedule=True, anywhere=False):
            return _error(f"Not now in the {room}: {reason}.")
        announcer = self.data.announcer
        if not args.get("question", True) or not ctx.ask_satellite:
            await announcer.async_announce(AnnounceRequest(
                facts=Own(message), voice=VOICE_GLADOS, area=area, ignore_schedule=True))
            return llm.ToolResult(data={"person": person.name, "room": room, "said": message})
        back = describe(hass, here, None).satellite if here else ""

        async def ask_and_report() -> None:
            answer = await announcer.async_ask(ctx, message, "I'll pass that on.", "I'll pass that on.")
            if not back:
                return
            name = person.name.capitalize()
            line = {"yes": f"{name} says yes.", "no": f"{name} says no."}.get(
                answer or "", f"No answer from {name} in the {room}.")
            await announcer.async_announce(AnnounceRequest(
                facts=Own(line), voice=VOICE_GLADOS, satellite=back, ignore_schedule=True))

        hass.async_create_background_task(ask_and_report(), "glados tell someone")
        return llm.ToolResult(data={"person": person.name, "room": room, "asked": message,
                                    "answer": "follows here when they reply"})


class LeavingCheck(GladosTool):
    name = "leaving_check"
    title = "Leaving check"
    description = (
        "When someone says they are leaving, going out, going to bed, or asks if "
        "everything is off: what is still on that should not be, and which windows are "
        "open. Mention each item by name; turn things off only when they ask."
    )
    annotations = _READS
    parameters = p.Schema({})

    async def run(self, hass, args, llm_context):
        left_on, windows = still_on(hass)
        return llm.ToolResult(
            data={
                "still_on": left_on or "nothing",
                "open": windows or "nothing",
                "all_clear": not left_on and not windows,
            }
        )


DID = "did "  # her memory: what someone said they did, pruned after two weeks
_STOP = {"did", "i", "my", "the", "a", "an", "go", "out", "when", "was", "last", "has", "have", "been",
         "already", "today", "yet", "is", "it", "we", "you", "heb", "ik", "de", "het", "al"}


def _ago(at: datetime, now: datetime) -> str:
    """'today at 08:12', 'yesterday at 19:40', 'on Monday at 07:05'."""
    at = dt_util.as_local(at)
    days = (now.date() - at.date()).days
    day = "today" if days == 0 else "yesterday" if days == 1 else f"on {at.strftime('%A')}" if days < 7 else \
        f"{days} days ago"
    return f"{day} at {clock(at)}"


class DayLog(GladosTool):
    name = "day_log"
    title = "What happened"
    description = (
        "Her memory of the last days. done: something a person tells you they just did ('I took my "
        "pills', 'I fed the dog', 'the bins are out'), to keep it. ask: something they want to know "
        "if or when it happened ('did I take my pills?', 'did the bins go out?', 'when was the dog "
        "fed?', 'when did the washing machine finish?'): finds what people told you and the devices "
        "with that name, with when. Answer only from what comes back; nothing found means you don't "
        "know, say so.")
    annotations = _READS
    parameters = p.Schema({
        p.Optional("done", description="What they did, in a few words."): str,
        p.Optional("ask", description="What they want to know about, in a few words."): str,
    })

    async def run(self, hass, args, llm_context):
        now = dt_util.now()
        memory = self.data.memory
        person = _who(hass, llm_context) if llm_context else None
        who = person.name.capitalize() if person else ""
        if done := (args.get("done") or "").strip()[:80]:
            memory.set(f"{DID}{now.isoformat()}", json.dumps({"who": who, "what": done}))
            return llm.ToolResult(data={"kept": done})
        wanted = {w for w in re.findall(r"\w+", (args.get("ask") or "").lower()) if w not in _STOP and len(w) > 2}
        if not wanted:
            return llm.ToolResult(data={"error": "say what to look for"})
        told = []
        for key, item in memory.as_dict().items():
            if not key.startswith(DID):
                continue
            entry = json.loads(item["value"])
            at = dt_util.parse_datetime(key[len(DID):])
            words = set(re.findall(r"\w+", entry["what"].lower()))
            if at and now - at <= timedelta(days=3) and any(
                    w in words or any(x.startswith(w[:4]) for x in words) for w in wanted):
                told.append((at, entry))
        told.sort(key=lambda x: x[0], reverse=True)
        devices = []
        from .lookup import search
        for found in search(hass, " ".join(sorted(wanted)), limit=3).get("found", []):
            state = next((s for s in hass.states.async_all() if (s.name or s.entity_id) == found["name"]), None)
            if state is not None:
                devices.append({**found, "since": _ago(state.last_changed, now)})
        return llm.ToolResult(data={
            "told_me": [{"who": e["who"] or "someone", "what": e["what"], "when": _ago(at, now)}
                        for at, e in told[:5]] or "nothing",
            "devices": devices or "none by that name",
        })


class WhyQuiet(GladosTool):
    name = "why_quiet"
    title = "Why she stayed quiet"
    description = (
        "'Why didn't you say anything?', 'did you warn me?', 'what did you keep to yourself?': "
        "what she held back in the last hours and why (someone asleep, quiet mode, a film, the "
        "schedule, Do Not Disturb). Give the reason plainly.")
    annotations = _READS
    parameters = p.Schema({})

    async def run(self, hass, args, llm_context):
        now = dt_util.now()
        held = []
        for item in self.data.announcer.history:
            at = dt_util.parse_datetime(item.get("at", ""))
            if at is None or now - at > timedelta(hours=12):
                break
            if not item.get("spoken"):
                held.append({"what": item.get("what", ""), "why": str(item.get("reason", "")).replace("_", " "),
                             "when": _ago(at, now)})
        return llm.ToolResult(data={"held_back": held[:6] or "nothing: everything was said"})


CHAMBER = (  # (question, answer): short, spoken, for children and guests too
    ("What has keys but can't open a single door?", "a piano"),
    ("How many legs does a spider have?", "eight"),
    ("What gets wetter the more it dries?", "a towel"),
    ("Which planet is closest to the sun?", "Mercury"),
    ("If you have three apples and take away two, how many do you have?", "two, the ones you took"),
    ("What is frozen water called?", "ice"),
    ("How many minutes are in two hours?", "120"),
    ("What has a face and two hands but no arms or legs?", "a clock"),
    ("Which is heavier: a kilo of feathers or a kilo of bricks?", "neither, both weigh a kilo"),
    ("What is the largest ocean on Earth?", "the Pacific"),
    ("What can you catch but never throw?", "a cold"),
    ("How many sides does a hexagon have?", "six"),
    ("What goes up but never comes down?", "your age"),
    ("What colour do you get when you mix blue and yellow?", "green"),
    ("I have a neck but no head. What am I?", "a bottle"),
    ("How many days are in a leap year?", "366"),
)


class TestChamber(GladosTool):
    name = "test_chamber"
    title = "Test me"
    description = (
        "'Test me', 'quiz me', 'give me a riddle': she runs a spoken test chamber. Call with no "
        "arguments for the next question and say only the question. When they answer, call with "
        "correct true or false (judge it yourself against the answer you got) to keep score, then "
        "tell them right or wrong and the answer, in character, and ask whether to continue. "
        "Keep it kind for children.")
    parameters = p.Schema({p.Optional("correct"): bool})

    async def run(self, hass, args, llm_context):
        memory = self.data.memory
        score = json.loads(memory.get("test chamber") or "{}")
        now = dt_util.now()
        last = dt_util.parse_datetime(score.get("at", "")) if score else None
        if last is None or abs(now - last) > timedelta(minutes=30):
            score = {"asked": [], "right": 0, "done": 0}
        score["at"] = now.isoformat()
        if "correct" in args:
            score["done"] += 1
            score["right"] += 1 if args["correct"] else 0
            memory.set("test chamber", json.dumps(score))
            return llm.ToolResult(data={"score": f"{score['right']} out of {score['done']}"})
        left = [i for i in range(len(CHAMBER)) if i not in score["asked"]] or list(range(len(CHAMBER)))
        pick = random.choice(left)
        score["asked"] = (score["asked"] + [pick])[-len(CHAMBER):]
        memory.set("test chamber", json.dumps(score))
        question, answer = CHAMBER[pick]
        return llm.ToolResult(data={"chamber": score["done"] + 1, "question": question, "answer": answer})


class Briefing(GladosTool):
    name = "briefing"
    title = "Bedtime or morning briefing"
    description = (
        "Good night, 'what's on tomorrow', 'do I need an alarm', 'when should I get "
        "up', or good morning and 'what's on today': the calendar, alarms, leave times, "
        "phones that need charging and the weather, already said in your voice with "
        "only what matters. morning true for the rest of today. Reply with the say "
        "sentence exactly as returned, adding nothing."
    )
    annotations = _READS
    parameters = p.Schema(
        {p.Optional("morning", description="true for today, false for tomorrow.", default=False): p.Boolean()}
    )

    async def run(self, hass, args, llm_context):
        result = await async_briefing(
            hass, self.data.options, args["morning"], _here(hass, llm_context), llm_context.context
        )
        return llm.ToolResult(data={"say": result["say"]})


class QuietFor(GladosTool):
    name = "quiet_mode"
    title = "Quiet mode"
    description = (
        "'Be quiet for an hour', 'no announcements until 3', 'you can talk again': "
        "stops all your unprompted speech (warnings, notices, reminders out loud) for a "
        "while; reminders still reach their phone and alarms still ring. off true ends it. "
        "Confirm in at most a few words."
    )
    parameters = p.Schema(
        {
            p.Optional("minutes", description="For this many minutes."): p.All(
                p.Coerce(int), p.Range(min=1, max=1440)),
            p.Optional("until", description="Until this time, such as 15:00."): str,
            p.Optional("off", description="true to talk again.", default=False): p.Boolean(),
        }
    )

    async def run(self, hass, args, llm_context):
        announcer = self.data.announcer
        if args["off"]:
            announcer.set_quiet(None)
            return llm.ToolResult(data={"quiet": False})
        now = dt_util.now()
        if minutes := args.get("minutes"):
            until = now + timedelta(minutes=minutes)
        elif (t := parse_time(args.get("until"))) is not None:
            until = resolve_moment("", t, now)
        else:
            until = now + timedelta(hours=1)
        announcer.set_quiet(until)
        return llm.ToolResult(data={"quiet_until": _hm(until), "day": days_away(until, now)})


class GoEasy(GladosTool):
    name = "go_easy"
    title = "Go easy"
    description = (
        "'Go easy on me', 'I'm ill', 'I had a terrible day', 'not today', 'we have bad news', 'no "
        "jokes this week': kind and plain for a while, and no remarks of your own; warnings, "
        "reminders and alarms go on. Use it when they ask, or when they tell you something really "
        "sad or that they are ill. off true: 'I'm fine again', 'you can be mean again'. Answer "
        "with one warm, short sentence, without a joke."
    )
    parameters = p.Schema(
        {
            p.Optional("days", description="For how many days, today included. Ill: 3.", default=1): p.All(
                p.Coerce(int), p.Range(min=1, max=60)),
            p.Optional("off", description="true to tease as usual again.", default=False): p.Boolean(),
        }
    )

    async def run(self, hass, args, llm_context):
        from .mood import EASY_KEY
        if args["off"]:
            self.data.memory.forget(EASY_KEY)
            return llm.ToolResult(data={"gentle": False})
        until = dt_util.start_of_local_day() + timedelta(days=args["days"], hours=5)
        self.data.memory.set(EASY_KEY, until.isoformat())
        return llm.ToolResult(data={"gentle_until": spoken_date(until)})


class HouseCheck(GladosTool):
    name = "house_check"
    title = "Is everything all right?"
    description = (
        "'Is everything all right in the house?', 'is anything open?', 'which batteries are low?', "
        "'is the front door locked?', 'anything wrong?': open windows and doors, doors not locked, "
        "devices still on, batteries to replace and devices that are offline. Say what is there, the "
        "most important first; an empty answer means all is well."
    )
    annotations = _READS
    parameters = p.Schema({})

    async def run(self, hass, args, llm_context):
        from .batteries import battery_name, low_batteries
        from .departures import still_on
        from .health import OFFLINE
        from .openings import open_doors, short, unlocked
        on, open_ = still_on(hass)
        offline = [s.name for k in self.data.memory.as_dict() if k.startswith(OFFLINE)
                   and (s := hass.states.get(k[len(OFFLINE):])) and s.state == "unavailable"]
        data = {
            "open": sorted({*open_, *(short(s.name) for _, s in open_doors(hass) if s.name not in open_)}),
            "not_locked": unlocked(hass), "still_on": on,
            "replace_battery": [f"{battery_name(hass, s)}, {round(level)} percent"
                                for s, level in low_batteries(hass)][:8],
            "offline": offline,
        }
        found = {k: v for k, v in data.items() if v}
        return llm.ToolResult(data=found or {"all_well": True})


def _entity_named(hass: HomeAssistant, name: str) -> str | None:
    """The switchable entity called this, or None when it is not one clear match."""
    name = name.strip().lower()
    hits = [s.entity_id for s in hass.states.async_all(("light", "switch", "fan", "camera", "media_player", "cover",
                                                         "lock", "climate", "scene", "script"))
            if name == (s.name or "").lower()] or [
        s.entity_id for s in hass.states.async_all(("light", "switch", "fan", "camera", "cover", "lock", "scene",
                                                     "script"))
        if name in (s.name or "").lower()]
    return hits[0] if len(hits) == 1 else None


class LearnedHabits(GladosTool):
    name = "learned_habits"
    title = "Habits she learned"
    description = (
        "'What have you learned about me?', 'what do you do by yourself?', 'stop switching on the desk "
        "lamp', 'never ask about the fan again', 'do the desk lamp by yourself from now on', 'remember "
        "the lights after the charger? I'd like that after all, and switch on the cameras then too'. "
        "Without a device: the list, with suggestions they said no to. With one: action auto (she does it "
        "herself; also: more devices to switch at that moment), stop (only asks again later) or forget."
    )
    parameters = p.Schema(
        {
            p.Optional("device", description="The device's name, as they say it."): str,
            p.Optional("action", default="stop"): p.In(["auto", "stop", "forget"]),
            p.Optional("also_on", description="Names of devices to switch on at that moment too."): [str],
            p.Optional("also_off", description="Names of devices to switch off at that moment too."): [str],
        }
    )

    async def run(self, hass, args, llm_context):
        learning = self.data.learning
        if learning is None:
            return _error("Learning is not running.")
        known = learning.overview()
        if not (name := (args.get("device") or "").strip().lower()):
            return llm.ToolResult(data={"habits": [
                {"device": h["name"],
                 "when": {"entry": "on entering the room", "time": "at that time"}.get(
                     h["kind"], "off after the phone goes on its charger at night"),
                 **({"around": _hm(dt_util.parse_datetime(h["at"]))} if h["at"] else {}),
                 "does_it_herself": h["auto"], "they_said_no": h.get("declined", False)} for h in known]})
        found = [h for h in known if name in h["name"].lower() or h["name"].lower() in name]
        if len(found) != 1:
            return _error("No such habit." if not found else
                          f"Which one: {', '.join(h['name'] for h in found)}?")
        if found[0]["kind"] == "after_charger":
            also = [{"entity_id": e, "action": action} for action in ("on", "off")
                    for name in args.get(f"also_{action}") or []
                    if (e := _entity_named(hass, name))]
            learning.set_sequence(found[0]["entity_id"], args["action"] == "auto", also or None)
            return llm.ToolResult(data={"device": found[0]["name"], "done": args["action"],
                                        "also": [hass.states.get(a["entity_id"]).name for a in also]})
        if args["action"] == "forget":
            learning.forget(found[0]["entity_id"])
        else:
            learning.set_auto(found[0]["entity_id"], args["action"] == "auto")
        return llm.ToolResult(data={"device": found[0]["name"], "done": args["action"]})


class KeepWindowClosed(GladosTool):
    name = "keep_window_closed"
    title = "Stop the CO2 reminders"
    description = (
        "'I know', 'I'm keeping the window closed', 'stop about the CO2': no more CO2 "
        "reminders for the room until its air has been fresh again. It only stops "
        "reminders: air getting worse is still said. Confirm in a few words, with one "
        "sting about their lungs."
    )
    parameters = p.Schema({})

    async def run(self, hass, args, llm_context):
        from .air import dismiss_air
        memory = self.data.memory
        person = _who(hass, llm_context, "")
        here = _here(hass, llm_context) or (person_area(hass, person) if person else None)
        stale = [k.split(" ", 1)[1] for k, v in memory.as_dict().items()
                 if k.startswith("air ") and not k.startswith(("air reminders ", "air dismissed "))
                 and v.get("value") not in ("fine", None)]
        rooms = [here] if here else stale
        if not rooms:
            return _error("No room has bad air right now.")
        for area in rooms:
            dismiss_air(memory, area)
        return llm.ToolResult(data={"reminders_off_for": [area_name(hass, a) for a in rooms],
                                    "until": "the air has been fresh again"})


class RepeatLast(GladosTool):
    name = "repeat_last"
    title = "What did you say?"
    description = (
        "'What did you say?', 'say that again', 'what was that announcement?': the last "
        "things you or the Announcer said unprompted, newest first, with when and where. "
        "Repeat the newest one as it was said."
    )
    annotations = _READS
    parameters = p.Schema({})

    async def run(self, hass, args, llm_context):
        spoken = [h for h in self.data.announcer.history if h.get("spoken")][:3]
        if not spoken:
            return _error("Nothing was said recently.")
        return llm.ToolResult(data={"said": [
            {"when": _hm(dt_util.parse_datetime(h["at"])),
             "where": area_name(hass, h["area"]) if h.get("area") else "",
             "text": " ".join(x for x in (h.get("speech"), h.get("after")) if x)}
            for h in spoken]})


class HouseLookup(GladosTool):
    name = "house_lookup"
    title = "Look up a device"
    description = (
        "Devices and sensors anywhere in the house, with their state: by name, alias, kind "
        "('lights', 'temperature', 'window') and/or room. Use it for anything not in the room "
        "list above. No match gives the closest names: ask which was meant."
    )
    annotations = _READS
    parameters = p.Schema({p.Optional("query", default=""): str, p.Optional("room", default=""): str})

    async def run(self, hass, args, llm_context):
        from .lookup import search
        if not args["query"].strip() and not args["room"].strip():
            return _error("Say what to look for, or which room.")
        return llm.ToolResult(data=search(hass, args["query"], args["room"]))


class DeviceControl(GladosTool):
    name = "device_control"
    title = "Operate a device"
    description = (
        "Operate one device when clearly asked: action turn_on, turn_off, brightness (value "
        "%), temperature (value), open, close or position (value %). name as said; room when "
        "they say one or for 'the light' in the room they're in. When it returns candidates, "
        "ask which. Never guess from a misheard sentence."
    )
    annotations = _WRITES
    parameters = p.Schema({
        p.Required("name"): str,
        p.Required("action"): p.In(["turn_on", "turn_off", "brightness", "temperature", "open", "close", "position"]),
        p.Optional("value"): p.Coerce(float),
        p.Optional("room", default=""): str,
    })

    async def run(self, hass, args, llm_context):
        from .lookup import async_control, pick
        room = args["room"] or (area_name(hass, here) if (here := _here(hass, llm_context)) else "")
        state, candidates = pick(hass, args["name"], room)
        if state is None and room and not args["room"]:
            state, candidates = pick(hass, args["name"])  # not in this room: the whole house
        if state is None:
            return llm.ToolResult(data={"done": False, "which": candidates} if candidates
                                  else {"done": False, "why": "no device by that name"})
        return llm.ToolResult(data=await async_control(hass, state, args["action"], args.get("value"),
                                                       llm_context.context))


TOOLS = (SetReminder, SetLeaveTime, AddToCalendar, UpcomingEvents, NoteInFile, SetVolume,
         SetAlarm, StopAlarm, Broadcast, TellSomeone, LeavingCheck, Briefing, QuietFor, GoEasy, HouseCheck, LearnedHabits, KeepWindowClosed,
         RepeatLast, DayLog, WhyQuiet, TestChamber)


class GladosAPI(llm.API):
    """Her tools, plus today's date and her permanent file."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        super().__init__(hass=hass, id=API_ID, name=API_NAME)
        self.data = data

    def prompt(self, live: bool = True) -> str:
        """Her instructions. Without live, only what stays the same: the rest then
        travels with the question (request.py)."""
        now = dt_util.now()
        notes, used = [], 0
        for note in self.data.memory.notes():
            if used + len(note) > FILE_PROMPT_CHARS:
                break
            notes.append(note)
            used += len(note) + 2
        file = (
            "Their permanent file, everything you know about them: " + "; ".join(notes) + "."
            if notes
            else "Their permanent file is still empty."
        )
        from .incidents import summary
        from .people import real_people
        if incidents := summary(self.data.memory, {p.entity_id: p.name.capitalize() for p in real_people(self.hass)}):
            file += " " + incidents
        from .incidents import mood_line
        if live and (mood := mood_line(self.hass, self.data.memory)):
            file += " " + mood
        return (
            (f"Today is {spoken_date(now)}, {_hm(now)}. " if live else
             "The time, the live house and the devices in the room come with the newest message, between "
             "square brackets: use them, and never read them out or mention them. "
             "To operate one device, pass its name exactly as listed and nothing else: no area, no device class. "
             "Only for a whole room pass the area with the domain, such as light. ")
            + "Use these tools for reminders, "
            "leave times, the calendar and the permanent file. Dates and times come back "
            "already worked out: say them as given and never calculate one yourself. "
            "Report only what a tool returned; if it failed, say so. When told to be "
            "quiet, stop or shut up, answer in at most three words. Never end a reply "
            "with an offer of more help; ask a question only when a tool's result calls "
            "for one (which one, whether to ring it). Pause, resume, skip and mute go "
            "through the media tool. "
            f"{file}"
            + (f"\nHouse notes: {notes_text}" if (notes_text := str(
                self.data.options.get(CONF_HOUSE_NOTES) or "").strip()) else "")
            + (f"\n{shared}" if (shared := people_profiles(self.hass)) else "")
            + (f"\n{house_state(self.hass)}" if live and self.data.options.get(CONF_LIVE_HOUSE, True) else "")
        )

    @override
    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        extra = addon_prompts(self.hass)
        options = self.data.options
        if (asked := ASKED.get()) is not None:  # asked through GLaDOS: only what it takes
            tools = self.every_tool()
            if not asked.assist:
                tools = await assist_tools(self.hass, llm_context) + tools
            return llm.APIInstance(api=self, api_prompt=f"{self.prompt(live=False)} {extra}".strip(),
                                   llm_context=llm_context, tools=choose(tools, asked))
        room = ""
        if options.get(CONF_ROOM_DEVICES, True):
            from .lookup import room_lines
            area = _here(self.hass, llm_context)
            if area is None and (person := _who(self.hass, llm_context)):
                area = person_area(self.hass, person)  # typed in the app: the room they're in
            room = room_lines(self.hass, area)
        return llm.APIInstance(
            api=self,
            api_prompt="\n".join(x for x in (f"{self.prompt()} {extra}".strip(), room) if x),
            llm_context=llm_context,
            tools=self.every_tool(),
        )

    def every_tool(self) -> list[llm.Tool]:
        """Her own, and those of the modules."""
        options = self.data.options
        own = [HouseLookup(self.data)] + ([DeviceControl(self.data)] if options.get(CONF_OWN_CONTROL) else [])
        return ([tool(self.data) for tool in TOOLS] + own + more_tools(self.data, self.hass)
                + addon_tools(self.hass, self.data))
