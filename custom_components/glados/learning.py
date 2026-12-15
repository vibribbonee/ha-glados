"""Habits: she notices what you always do, offers it, and later asks to take it over.

Somebody who walks into the office at nine and switches on the desk lamp, most days, has
a habit. She sees two kinds:

- on entering: something goes on within five minutes of a room's presence sensor seeing
  someone, around the same time of day, on most of the days someone came in then;
- at a time: something goes on around the same time, on most weekdays (or weekend days).

What happens then, and nothing sooner:

1. It has happened on five days or more, lately. The next time, with the thing still off
   and you in the room, she asks: shall I switch it on?
2. After three times yes she asks once whether to do it by herself from now on.
3. Yes: from then on she does it, silently. Undo it twice in a row and she stops.

A no means she leaves it for days, then weeks (patience.py); at most one such question a
day. Only lights, switches and fans, never something labelled a fire risk, and a heater is
offered but never taken over. Automations and scripts are not habits, so what they do is
not counted. Everything stays in her own memory in Home Assistant.

One sequence too: the phone goes on its charger in the evening, and within a few
minutes the lights in that room go off. Seen on five evenings, she asks once whether to
do it herself. A no is kept (she does not ask again), and "remember the lights after the
charger? I'd like that after all, and switch the cameras on then too" changes it, through
the learned_habits tool, which also lists what she learned and stops any of it.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from datetime import datetime, timedelta
import json
import logging
import re
from statistics import median
from typing import TYPE_CHECKING, Any

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import patience
from .const import (
    CONF_LEARN,
    CONF_SCHEDULE,
    LABEL_FIRE_RISK,
    LABEL_HEATING,
    LABEL_IGNORE,
    PRESENCE_CLASSES,
)
from .mood import easy_until
from .people import person_area, real_people, tracker_devices
from .registry import area_entities, area_of, device_entities, label_entities
from .rooms import describe
from .setpieces import habit_lines, sequence_ask
from .units import is_weekend

if TYPE_CHECKING:
    from . import GladosData

_LOGGER = logging.getLogger(__name__)

DOMAINS = ("light", "switch", "fan")
HABIT = "habit {}"
ENTRIES = "entries {}"
KEEP, LATELY = 40, timedelta(days=21)
ENTERED_WITHIN = timedelta(minutes=5)
EMPTY_FOR = timedelta(minutes=5)  # a room empty this long: coming in is an entry
AROUND = 60  # minutes either side that count as "this time of day"
DAYS_NEEDED, SHARE = 5, 0.6
YES_BEFORE_AUTO = 3
ASK_AFTER = 20  # seconds in the room: time to do it yourself
UNDO_WITHIN = timedelta(minutes=3)
ASKED = "habit asked"
SEQUENCE = "sequence charger {}"
DOCKED = "docked nights {}"
EVENING = 20
SEQUENCE_WITHIN = timedelta(minutes=5)
AFTER_CHARGER = timedelta(minutes=2)  # time to do it yourself
_CHARGER = re.compile(r"^sensor\..*charger_type$")


def _minute(at: datetime) -> int:
    at = dt_util.as_local(at)
    return at.hour * 60 + at.minute


def _apart(a: float, b: float) -> float:
    """Minutes between two times of day, around midnight too."""
    gap = abs(a - b) % 1440
    return min(gap, 1440 - gap)


class Learning:
    """Watches switches, finds the habits, offers them."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self._machines: deque[str] = deque(maxlen=300)  # contexts of automations and scripts
        self._mine: deque[str] = deque(maxlen=50)  # what she switched herself
        self._entered: dict[str, datetime] = {}
        self._docked: dict[str, datetime] = {}
        self._did: dict[str, datetime] = {}

    @property
    def on(self) -> bool:
        return bool(self.data.options.get(CONF_LEARN, True))

    # Watching ------------------------------------------------------------------------

    @callback
    def start(self) -> CALLBACK_TYPE:
        listen = self.hass.bus.async_listen

        @callback
        def machine(event: Event) -> None:
            self._machines.append(event.context.id)

        stops = [listen("automation_triggered", machine), listen("script_started", machine),
                 listen(EVENT_STATE_CHANGED, self._changed)]
        self._timers: set[CALLBACK_TYPE] = set()

        @callback
        def stop() -> None:
            for each in (*stops, *self._timers):
                each()
            self._timers.clear()

        return stop

    @callback
    def _changed(self, event: Event) -> None:
        old, new = event.data.get("old_state"), event.data.get("new_state")
        if not self.on or old is None or new is None or old.state == new.state:
            return
        if new.domain == "binary_sensor":
            if (new.state == "on" and old.state == "off"
                    and new.attributes.get("device_class") in PRESENCE_CLASSES):
                self._came_in(old, new)
        elif new.domain == "sensor" and _CHARGER.match(new.entity_id):
            if old.state in ("none", "unknown", "unavailable") and new.state not in ("none", "unknown", "unavailable"):
                self._charged(new)
        elif new.domain in DOMAINS:
            if old.state == "off" and new.state == "on":
                self._switched_on(new, event.context)
            elif old.state == "on" and new.state == "off":
                self._switched_off(new, event.context)

    def _came_in(self, old: State, new: State) -> None:
        now = dt_util.now()
        area = area_of(self.hass, new.entity_id)
        if not area or now - old.last_changed < EMPTY_FOR:
            return
        others = (self.hass.states.get(e) for e in area_entities(self.hass, area) if e != new.entity_id)
        if any(s is not None and s.domain == "binary_sensor" and s.state == "on"
               and s.attributes.get("device_class") in PRESENCE_CLASSES for s in others):
            return  # somebody was here already
        self._entered[area] = now
        times = json.loads(self.data.memory.get(ENTRIES.format(area)) or "[]")
        if not times or now - dt_util.parse_datetime(times[-1]) >= timedelta(minutes=30):
            times = [t for t in times if now - dt_util.parse_datetime(t) < LATELY]
            self.data.memory.set(ENTRIES.format(area), json.dumps([*times, now.isoformat()][-400:]))
        self.hass.async_create_task(self._do_mine(area, now), "glados habit")

        @callback
        def later(_now: datetime) -> None:
            self._timers.discard(cancel)
            self.hass.async_create_background_task(self._offer_entry(area), "glados habit offer")

        cancel = async_call_later(self.hass, ASK_AFTER, later)
        self._timers.add(cancel)

    # The phone on its charger, then the lights out -----------------------------------------

    def _charged(self, state: State) -> None:
        now = dt_util.now()
        if not (now.hour >= EVENING or now.hour < 4):
            return
        person = next((p for p in real_people(self.hass)
                       if any(state.entity_id in device_entities(self.hass, d) for d in tracker_devices(self.hass, p))),
                      None)
        if person is None or not person.home or not (area := person_area(self.hass, person)):
            return
        self._docked[area] = now
        nights = json.loads(self.data.memory.get(DOCKED.format(area)) or "[]")
        night = (now - timedelta(hours=6)).date().isoformat()
        if night not in nights:
            self.data.memory.set(DOCKED.format(area), json.dumps([*nights, night][-30:]))

        @callback
        def later(_now: datetime) -> None:
            self._timers.discard(cancel)
            self.hass.async_create_background_task(self._after_charger(area), "glados after charger")

        cancel = async_call_later(self.hass, AFTER_CHARGER.total_seconds(), later)
        self._timers.add(cancel)

    def sequence(self, entity_id: str) -> dict[str, Any]:
        return {"nights": [], "auto": False, "declined": False, "also": [],
                **json.loads(self.data.memory.get(SEQUENCE.format(entity_id)) or "{}")}

    def _keep_sequence(self, entity_id: str, record: dict[str, Any]) -> None:
        self.data.memory.set(SEQUENCE.format(entity_id), json.dumps(record))

    def _off_after_charger(self, state: State) -> None:
        area = area_of(self.hass, state.entity_id)
        docked = self._docked.get(area or "")
        now = dt_util.now()
        if state.domain != "light" or not docked or now - docked > SEQUENCE_WITHIN:
            return
        record = self.sequence(state.entity_id)
        night = (now - timedelta(hours=6)).date().isoformat()
        if night not in record["nights"]:
            record["nights"] = [*record["nights"], night][-30:]
            self._keep_sequence(state.entity_id, record)

    def sequence_holds(self, entity_id: str) -> bool:
        """Off after the charger on most of the recent evenings the phone went on it there."""
        area = area_of(self.hass, entity_id)
        cutoff = (dt_util.now() - LATELY).date().isoformat()
        nights = [n for n in self.sequence(entity_id)["nights"] if n >= cutoff]
        docked = [n for n in json.loads(self.data.memory.get(DOCKED.format(area)) or "[]") if n >= cutoff]
        return len(nights) >= DAYS_NEEDED and len(nights) >= SHARE * len(set(docked) | set(nights))

    async def _after_charger(self, area: str) -> None:
        """The phone just went on its charger: do the lights, or ask once to take them over."""
        lit = [s.entity_id for s in self.hass.states.async_all("light")
               if s.state == "on" and area_of(self.hass, s.entity_id) == area]
        for entity_id in [e for e in self._sequences() if area_of(self.hass, e) == area]:
            record = self.sequence(entity_id)
            if record["auto"]:
                context = Context()
                self._mine.append(context.id)
                if entity_id in lit:
                    await self.hass.services.async_call(
                        "homeassistant", "turn_off", {"entity_id": entity_id}, blocking=True, context=context)
                for also in record["also"]:
                    await self.hass.services.async_call(
                        "homeassistant", f"turn_{also['action']}", {"entity_id": also["entity_id"]},
                        blocking=True, context=context)
            elif (entity_id in lit and not record["declined"] and self.sequence_holds(entity_id)
                  and not self.data.memory.stored_today(ASKED)):
                ctx = describe(self.hass, area)
                state = self.hass.states.get(entity_id)
                _, yes, no, _, taken = habit_lines(state.name)
                answer = await self.data.announcer.async_ask(
                    ctx, sequence_ask(state.name), taken, no, awake_in_bed=True)
                if answer is None:
                    continue
                self.data.memory.set(ASKED, dt_util.now().isoformat())
                record["auto" if answer == "yes" else "declined"] = True
                self._keep_sequence(entity_id, record)
                if answer == "yes":
                    context = Context()
                    self._mine.append(context.id)
                    await self.hass.services.async_call(
                        "homeassistant", "turn_off", {"entity_id": entity_id}, blocking=True, context=context)
                return

    def _sequences(self) -> list[str]:
        prefix = SEQUENCE.format("")
        return [k[len(prefix):] for k in self.data.memory.as_dict() if k.startswith(prefix)]

    def set_sequence(self, entity_id: str, auto: bool, also: list[dict[str, str]] | None = None) -> None:
        """Yes after all (with more to do at that moment), or stop."""
        record = self.sequence(entity_id)
        record |= {"auto": auto, "declined": not auto}
        if also is not None:
            record["also"] = also
        self._keep_sequence(entity_id, record)

    def _by_hand(self, context: Context) -> bool:
        """A person did it: in the app, by voice, or on the thing itself."""
        return not (context.parent_id or context.id in self._machines or context.id in self._mine)

    def _learnable(self, entity_id: str) -> bool:
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None or entry.entity_category or entry.hidden_by:
            return False
        return not any(entity_id in label_entities(self.hass, label) for label in (LABEL_FIRE_RISK, LABEL_IGNORE))

    def _switched_on(self, state: State, context: Context) -> None:
        if not self._by_hand(context) or not self._learnable(state.entity_id):
            return
        now = dt_util.now()
        habit = self.habit(state.entity_id)
        seen = [s for s in habit["seen"] if now - dt_util.parse_datetime(s[0]) < LATELY]
        if seen and now - dt_util.parse_datetime(seen[-1][0]) < timedelta(minutes=20):
            return  # on, off, on: once
        area = area_of(self.hass, state.entity_id)
        entered = self._entered.get(area or "")
        seen.append([now.isoformat(), int(bool(entered and now - entered <= ENTERED_WITHIN))])
        habit["seen"] = seen[-KEEP:]
        self._keep(state.entity_id, habit)

    def _switched_off(self, state: State, context: Context) -> None:
        """Undone right after she did it by herself: twice in a row, and she stops."""
        if self._by_hand(context):
            self._off_after_charger(state)
        did = self._did.pop(state.entity_id, None)
        if did is None or not self._by_hand(context) or dt_util.now() - did > UNDO_WITHIN:
            return
        habit = self.habit(state.entity_id)
        habit["undone"] = habit.get("undone", 0) + 1
        if habit["undone"] >= 2:
            habit |= {"auto": False, "undone": 0, "yes": 0}
            patience.ignored(self.data.memory, f"habit {state.entity_id}")
        self._keep(state.entity_id, habit)

    # What is a habit -----------------------------------------------------------------------

    def habit(self, entity_id: str) -> dict[str, Any]:
        return {"seen": [], "yes": 0, "auto": False,
                **json.loads(self.data.memory.get(HABIT.format(entity_id)) or "{}")}

    def _keep(self, entity_id: str, habit: dict[str, Any]) -> None:
        self.data.memory.set(HABIT.format(entity_id), json.dumps(habit))

    def known(self) -> list[str]:
        """Everything with a record."""
        prefix = HABIT.format("")
        return [k[len(prefix):] for k in self.data.memory.as_dict()
                if k.startswith(prefix) and "." in k and " " not in k[len(prefix):]]

    def pattern(self, entity_id: str, now: datetime) -> dict[str, Any] | None:
        """The habit that holds at this time of day: {"kind", "at", "days"}, or None."""
        area = area_of(self.hass, entity_id)
        seen = [(dt_util.as_local(dt_util.parse_datetime(t)), bool(e)) for t, e in self.habit(entity_id)["seen"]]
        here = [(t, e) for t, e in seen if _apart(_minute(t), _minute(now)) <= AROUND
                and timedelta(0) <= now - t < LATELY and t.date() != now.date()]
        days = {t.date() for t, _ in here}
        if len(days) < DAYS_NEEDED:
            return None
        at = round(median(_minute(t) for t, _ in here))
        if area and sum(e for _, e in here) >= 0.7 * len(here):
            came = {t.date() for raw in json.loads(self.data.memory.get(ENTRIES.format(area)) or "[]")
                    if _apart(_minute(t := dt_util.as_local(dt_util.parse_datetime(raw))), _minute(now)) <= AROUND
                    and t.date() != now.date()}
            if len(days) >= SHARE * len(came | days):
                return {"kind": "entry", "at": at, "days": len(days), "area": area}
            return None
        # At a time: most of the same sort of days since it started.
        kind = [d for d in days if is_weekend(d) == is_weekend(now)]
        first = min(kind, default=now.date())
        possible = sum(is_weekend(first + timedelta(days=i)) == is_weekend(now)
                       for i in range((now.date() - first).days))
        if len(kind) >= DAYS_NEEDED and len(kind) >= SHARE * possible:
            return {"kind": "time", "at": at, "days": len(kind), "area": area}
        return None

    def _due(self, kind: str, area: str | None, now: datetime) -> Iterator[tuple[str, dict[str, Any]]]:
        """Habits of this kind that hold now and have not happened: off, and somebody there."""
        found = {}
        for entity_id in self.known():
            state = self.hass.states.get(entity_id)
            if state is None or state.state != "off" or not self._learnable(entity_id):
                continue
            if area and area_of(self.hass, entity_id) != area:
                continue
            if any(dt_util.as_local(dt_util.parse_datetime(t)).date() == now.date()
                   and _apart(_minute(dt_util.parse_datetime(t)), _minute(now)) <= AROUND
                   for t, _ in self.habit(entity_id)["seen"]):
                continue  # done already, and switched off again
            if (pattern := self.pattern(entity_id, now)) and pattern["kind"] == kind:
                found[entity_id] = pattern
        members = {m for e in found for m in self.hass.states.get(e).attributes.get("entity_id") or []}
        yield from ((e, p) for e, p in found.items() if e not in members)  # the group, not each lamp

    # Doing and asking ---------------------------------------------------------------------------

    async def _switch(self, entity_id: str) -> None:
        context = Context()
        self._mine.append(context.id)
        await self.hass.services.async_call(
            "homeassistant", "turn_on", {"entity_id": entity_id}, blocking=True, context=context)

    async def _do_mine(self, area: str | None, now: datetime, kind: str = "entry") -> None:
        """What she was asked to take over."""
        for entity_id, pattern in list(self._due(kind, area, now)):
            habit = self.habit(entity_id)
            if not habit["auto"] or (kind == "time" and not self._now_is(pattern, now)):
                continue
            if self.data.memory.stored_today(f"habit did {entity_id}") and kind == "time":
                continue
            self._did[entity_id] = now
            self.data.memory.set(f"habit did {entity_id}", now.isoformat())
            await self._switch(entity_id)
            # It went on at its time, as always: the habit lives on.
            habit["seen"] = [*habit["seen"], [now.isoformat(), int(kind == "entry")]][-KEEP:]
            self._keep(entity_id, habit)

    @staticmethod
    def _now_is(pattern: dict[str, Any], now: datetime) -> bool:
        late = (_minute(now) - pattern["at"]) % 1440
        return late <= 10

    async def _offer_entry(self, area: str) -> None:
        now = dt_util.now()
        for entity_id, _ in list(self._due("entry", area, now)):
            if await self._offer(entity_id, area, now):
                return

    async def async_tick(self, now: datetime | None = None) -> None:
        """Habits with a time of their own."""
        if not self.on:
            return
        now = dt_util.now()
        await self._do_mine(None, now, "time")
        if self.data.memory.stored_today(ASKED):
            return
        for entity_id, pattern in list(self._due("time", None, now)):
            if self._now_is(pattern, now) and await self._offer(entity_id, pattern["area"], now):
                return

    async def _offer(self, entity_id: str, area: str | None, now: datetime) -> bool:
        """Ask, once a day at most. True when the question was put."""
        memory, topic = self.data.memory, f"habit {entity_id}"
        habit = self.habit(entity_id)
        if (habit["auto"] or memory.stored_today(ASKED) or patience.resting(memory, topic, now)
                or easy_until(memory) or area is None):
            return False
        schedule = str(self.data.options.get(CONF_SCHEDULE) or "") or None
        ctx = describe(self.hass, area, schedule)
        if not ctx.occupied or not ctx.ask_satellite:
            return False
        state = self.hass.states.get(entity_id)
        question, yes, no, auto, taken = habit_lines(state.name)
        announcer = self.data.announcer
        answer = await announcer.async_ask(ctx, question, yes, no)
        if answer is None:
            return False  # the quiet rules: nothing was asked
        memory.set(ASKED, now.isoformat())
        if answer == "yes":
            patience.heeded(memory, topic)
            await self._switch(entity_id)
            habit["yes"] += 1
            habit["seen"] = [*habit["seen"], [now.isoformat(), int(bool(self._entered.get(area)
                             and now - self._entered[area] <= ENTERED_WITHIN))]][-KEEP:]
            heater = entity_id in label_entities(self.hass, LABEL_HEATING)
            if habit["yes"] >= YES_BEFORE_AUTO and not habit.get("offered_auto") and not heater:
                habit["offered_auto"] = True
                if await announcer.async_ask(ctx, auto, taken, no, follow_up=True) == "yes":
                    habit["auto"] = True
        else:
            patience.ignored(memory, topic, now)
        self._keep(entity_id, habit)
        return True

    # For her tools and the panel -----------------------------------------------------------------

    def overview(self) -> list[dict[str, Any]]:
        """Each habit she has found: what, when, and whether she does it herself."""
        now = dt_util.now()
        found = []
        for entity_id in self._sequences():
            record, state = self.sequence(entity_id), self.hass.states.get(entity_id)
            if state is not None and (record["auto"] or record["declined"] or self.sequence_holds(entity_id)):
                found.append({"entity_id": entity_id, "name": state.name, "kind": "after_charger",
                              "at": "", "auto": record["auto"], "declined": record["declined"],
                              "also": record["also"], "resting": False})
        for entity_id in self.known():
            state, habit = self.hass.states.get(entity_id), self.habit(entity_id)
            if state is None or len(habit["seen"]) < DAYS_NEEDED:
                continue
            middle = round(median(_minute(dt_util.parse_datetime(t)) for t, _ in habit["seen"]))
            at = now.replace(hour=middle // 60, minute=middle % 60)
            if (pattern := self.pattern(entity_id, at)) or habit["auto"]:
                found.append({"entity_id": entity_id, "name": state.name,
                              "kind": pattern["kind"] if pattern else "entry",
                              "at": at.isoformat(), "auto": habit["auto"],
                              "resting": patience.resting(self.data.memory, f"habit {entity_id}", now)})
        return found

    def set_auto(self, entity_id: str, on: bool) -> None:
        habit = self.habit(entity_id)
        habit |= {"auto": on, "undone": 0}
        if on:
            patience.heeded(self.data.memory, f"habit {entity_id}")
        self._keep(entity_id, habit)

    def forget(self, entity_id: str) -> None:
        """Start over, and leave it alone for a good while."""
        self._keep(entity_id, {"seen": [], "yes": 0, "auto": False})
        for _ in range(3):
            patience.ignored(self.data.memory, f"habit {entity_id}")
