"""Set pieces: fixed lines for the moments that have to land every time.

A small model improvises these poorly: it restates the facts, softens the
warning, or repeats one phrasing as a tic. So, like the birthday, they are
written out here, built on the games' patterns but never their lines, and one
is picked at random.

The Announcer is its own character: the facility's automated system. It is a
recording, so it reads a fixed line word for word, calm whether things are fine
or lethal, with a reassurance that cancels itself and a polite sign-off.
GLaDOS then speaks over it, directly to the occupant. She never repeats its
instruction; when the warning is real, her remark makes staying put the worse
choice, so the window still gets opened.

Without the Announcer (style "glados"), she gives the warning herself, so her
lines carry the room, the reading and the window.
"""

from __future__ import annotations

import random
import re
from collections import deque
from collections.abc import Callable

from .cast import lines as cast_lines
from .language import safety_words
from .mood import HARSH


class Own(str):
    """A line already written for the chosen character: no rewriting needed."""

    def format(self, *args, **kwargs) -> Own:
        return Own(super().format(*args, **kwargs))


_KEYS: dict[tuple, str] = {}  # pool to its key in cast.py; filled at the end of this file


class _Fresh:
    """random.choice that works through a pool before repeating a line.

    Each pool remembers what it said last; a line comes back only after the
    others have had their turn (so two lines alternate, five take turns)."""

    def __init__(self) -> None:
        self._said: dict[tuple, deque] = {}
        self.cast = "glados"  # whose lines: set when she loads (cast.py)
        self.gentle: Callable[[], bool] = lambda: False  # tease kindly now (mood.py)

    def choice(self, pool):
        items = tuple(pool)
        key = _KEYS.get(items, "")
        own = False
        if self.cast != "glados" and (theirs := cast_lines(self.cast, key)):
            # Another character: its own line for this moment. A described one still
            # has the plain line put in its own words (Own means: say it as it is).
            items, own = theirs, self.cast != "custom"
        elif self.cast == "glados" and self.gentle():
            items = (tuple(i for i in items if not HARSH.search(i))
                     or cast_lines("plain", key) or items)
        pick = self._pick(items)
        return Own(pick) if own and pick else pick

    def _pick(self, items):
        if len(items) <= 1:
            return items[0] if items else None
        said = self._said.setdefault(items, deque(maxlen=len(items) - 1))
        fresh = [i for i in items if i not in said] or list(items)
        pick = random.choice(fresh)
        said.append(pick)
        return pick


FRESH = _Fresh()

CO2_STALE = 1000
CO2_CRITICAL = 1500

STYLE_ANNOUNCER = "announcer"  # the Announcer warns, GLaDOS replies
STYLE_GLADOS = "glados"  # GLaDOS warns on her own
STYLE_OFF = "off"
STYLES = (STYLE_ANNOUNCER, STYLE_GLADOS, STYLE_OFF)

_ANNOUNCER = {
    "critical": (
        "Warning. Carbon dioxide in the {room} has reached {ppm} parts per million. "
        "Cognitive performance is now in decline. Please open a window. Remaining in "
        "the room is not recommended, and has been noted.",
        "Warning. Carbon dioxide in the {room} is reaching dangerously lethal levels. "
        "Correction: {ppm} parts per million. Not lethal. Merely unpleasant. Please "
        "open a window anyway.",
        "Attention. The {room} contains {ppm} parts per million of carbon dioxide. "
        "Oxygen is now a limited resource. Please open a window. Thank you for "
        "breathing responsibly.",
    ),
    "stale": (
        "Notice. The air in the {room} is stale, at {ppm} parts per million. Opening a "
        "window is recommended. Productivity is estimated to be down eleven percent. "
        "Thank you.",
    ),
    "fine": (
        "Air quality in the {room} is acceptable, at {ppm} parts per million. No action "
        "is required. This announcement was unnecessary. Thank you for listening anyway.",
    ),
    "reminder": (
        "Reminder. Carbon dioxide in the {room} remains at {ppm} parts per million. "
        "Nothing has improved. This has been noted twice.",
        "This is a repeat announcement. The {room} is still at {ppm} parts per million. "
        "Repeat announcements are a sign of a well run facility. Please open a window.",
    ),
}

_GLADOS = {
    # Replies to the Announcer. She never repeats its instruction: it already gave
    # it. She ends on the sting, and the sting makes staying put the worse choice.
    "critical": (
        "Good news. The air in here has been rated breathable. By the plants.",
        "I've been monitoring your thinking for the last hour. It's not a long report. "
        "It's getting shorter.",
        "Congratulations. You're running a carbon dioxide experiment, and you're the "
        "control group. And the subject.",
        "If you wanted to suffocate, you only had to ask. I would have warmed up the "
        "neurotoxin.",
        "I'm not saying this air will hurt you. I'm saying I've started a file on what "
        "it's doing.",
        "Your last three decisions were made on this air. That explains a great deal.",
    ),
    "stale": (
        "Eleven percent. I would have guessed more, but you started low.",
        "Stale air, stale ideas. Only one of those is fixed by a window.",
        "The air is tired. One tired thing in this room was already plenty.",
        "Fresh air won't make you interesting. But it would be a start.",
        "There is a whole planet of air out there. I mention it because you seem to have forgotten.",
    ),
    "fine": (
        "It wanted to feel useful. Let it have this.",
        "The air is fine. You, on the other hand, are still being evaluated.",
        "Ignore it. It panics at the smell of toast.",
    ),
    "reminder": (
        "It said that before. You ignored it before. I'm detecting a pattern.",
        "Second warning. I don't do a third. I just take notes.",
        "You're still in there. Breathing it. On purpose. Fascinating.",
        "If I'd known you wanted to suffocate, I would have gladly warmed up the "
        "neurotoxin. It's faster. And it smells nicer.",
        "You could have just told me you wanted to suffocate. I'd have warmed up the "
        "neurotoxin. I'm not cruel. I'm efficient.",
        "Suffocating slowly, by choice. If you'd asked, I'd have warmed up the neurotoxin. "
        "I do take requests.",
        "Still in this air. Your last three decisions were made on it. So was this one.",
    ),
}

_GLADOS_ALONE = {
    # No Announcer: she carries the room, the number and the window herself.
    "critical": (
        "Carbon dioxide in the {room} is at {ppm} parts per million. If you wanted to "
        "suffocate, you only had to ask. I would have warmed up the neurotoxin. Open a "
        "window.",
        "The {room} has reached {ppm} parts per million of carbon dioxide. I'm recording "
        "your decline for science. You could also open a window. Either way, I get data.",
        "{ppm} parts per million in the {room}. Most test subjects open a window around "
        "now. The others become anecdotes.",
    ),
    "stale": (
        "The air in the {room} is stale, {ppm} parts per million. Open a window. Your "
        "thoughts are slow enough already.",
        "{ppm} parts per million in the {room}. That's not dangerous yet. It's just "
        "embarrassing. Window.",
    ),
    "fine": (
        "The air in the {room} is fine, {ppm} parts per million. I checked. Someone has to.",
    ),
    "reminder": (
        "The carbon dioxide in the {room} is still {ppm} parts per million. Windows "
        "open, I'm told. I admire your commitment to bad decisions.",
        "Still {ppm} parts per million in the {room}. Open a window. I'll stop reminding "
        "you when you stop breathing. Only one of those is avoidable.",
        "Still {ppm} parts per million in the {room}. There is such a thing as a window. If I'd "
        "known you wanted to suffocate, I would have gladly warmed up the neurotoxin. "
        "It's faster.",
    ),
}


def co2_level(ppm: float) -> str:
    """critical, stale or fine."""
    if ppm >= CO2_CRITICAL:
        return "critical"
    if ppm >= CO2_STALE:
        return "stale"
    return "fine"


def co2_announcement(
    room: str,
    ppm: float,
    rng: random.Random | None = None,
    reminder: bool = False,
) -> tuple[str, str]:
    """The Announcer's line and GLaDOS's reply for this room and reading."""
    key = "reminder" if reminder else co2_level(ppm)
    pick = (rng or FRESH).choice
    return pick(_ANNOUNCER[key]).format(room=room, ppm=round(ppm)), pick(_GLADOS[key])


def co2_glados_alone(
    room: str, ppm: float, rng: random.Random | None = None, reminder: bool = False
) -> str:
    """GLaDOS giving the warning herself, with the room, reading and window."""
    key = "reminder" if reminder else co2_level(ppm)
    return (rng or FRESH).choice(_GLADOS_ALONE[key]).format(room=room, ppm=round(ppm))


# Windows open in the cold. {window} is its name, {where} " in the Bedroom" or "",
# {minutes} how long it has been open, {out} the outside temperature.

_WINDOW_ANNOUNCER = {
    "open": (
        "Notice. The {window}{where} has been open for {minutes} minutes. Outside "
        "temperature: {out}. The heating is now heating the street. Please "
        "close the window.",
        "Attention. Thermal containment{where} has been breached for {minutes} minutes. "
        "It is {out} outside. Please close the {window}. Thank you.",
    ),
    "fresh": (
        "Air quality{where} has been restored. It is {out} outside. Please "
        "close the window. Thank you for ventilating responsibly.",
    ),
    "empty": (
        "Notice. The {window}{where} has been open for {minutes} minutes. Nobody is "
        "in that room. It is {out} outside. Please close it.",
    ),
}

_WINDOW_GLADOS = {
    "open": (
        "I'm sure the neighbours appreciate the free heating.",
        "Your energy bill and I have something in common. We're both disappointed.",
        "Heating the outdoors. Ambitious. Pointless, but ambitious.",
    ),
    "fresh": (
        "The point was fresh air. Not frostbite.",
        "You've ventilated. Well done. Now stop before the plants file a complaint.",
    ),
    "empty": (
        "An empty room, heated to perfection, with the window open. I couldn't have "
        "designed a worse test myself.",
        "I'm heating a room nobody is in, for a window nobody closed. Efficient.",
    ),
}

_WINDOW_GLADOS_ALONE = {
    "open": (
        "The {window}{where} has been open for {minutes} minutes, and it's {out} "
        "outside. Close it. The street is warm enough now.",
        "{minutes} minutes of open window at {out}. I'm heating the outdoors on "
        "your behalf. Close the {window}.",
    ),
    "fresh": (
        "The air{where} is breathable again. It's {out} outside, so close the "
        "window. Fresh air, not frostbite.",
    ),
    "empty": (
        "The {window}{where} has been open for {minutes} minutes, and nobody is in "
        "there. It's {out} outside. Go and close it. That room has no one "
        "left to warm.",
    ),
}


def window_lines(
    kind: str,
    style: str,
    window: str = "window",
    room: str = "",
    minutes: int = 0,
    out: float = 0,
    rng: random.Random | None = None,
) -> tuple[str | None, str]:
    """(Announcer line or None, GLaDOS line) for an open window: open, fresh or empty."""
    pick = (rng or FRESH).choice
    degrees = round(out)
    fmt = {
        "window": window,
        # "Office window in the Office" says the room twice.
        "where": f" in the {room}" if room and room.lower() not in window.lower() else "",
        "minutes": minutes,
        "out": f"{degrees} degree" if abs(degrees) == 1 else f"{degrees} degrees",
    }
    if style == STYLE_GLADOS:
        return None, pick(_WINDOW_GLADOS_ALONE[kind]).format(**fmt)
    return pick(_WINDOW_ANNOUNCER[kind]).format(**fmt), pick(_WINDOW_GLADOS[kind])


# A heater or the air conditioning switched on while a window is open in that room.
# GLaDOS alone: it is a remark on what someone just did, not a facility notice.

_LEAK = {
    "heat": (
        "The {device} is on and the {window} is open. You are now heating the outdoors. "
        "Very generous of you.",
        "Heating with the {window} open. Science has a word for that. Several, actually. "
        "None of them flattering.",
        "The {device} is working very hard to warm {out} of outside air. Close the {window}. "
        "Or don't. I'm not paying for it.",
        "Interesting experiment: a heater against an open {window}. I can tell you how it "
        "ends. The {window} wins.",
    ),
    "cool": (
        "The {device} is on and the {window} is open. You are air conditioning the street. "
        "The street is grateful.",
        "Cooling a room with the {window} open. It's like bailing a boat with a hole in it. "
        "On purpose.",
        "The {device} and the open {window} are now competing. Only one of them is on your "
        "electricity bill.",
    ),
}


def heat_leak_line(kind: str, device: str, window: str, out: float | None = None,
                   rng: random.Random | None = None) -> str:
    """GLaDOS on a heater (kind "heat") or cooler ("cool") running against an open window."""
    degrees = round(out) if out is not None else None
    there = f"{degrees} degree" if degrees in (1, -1) else f"{degrees} degrees"
    return (rng or FRESH).choice(_LEAK[kind]).format(
        device=device, window=window, out=there if degrees is not None else "the")


# The heating or cooling switched off because a window stayed open. {device},
# {window}, {minutes}.

_HEAT_OFF = (
    "The {window} has been open for {minutes} minutes, so I switched the {device} off. "
    "It comes back when the {window} is shut. I keep my promises. Mostly.",
    "I switched the {device} off. The {window} was winning, and it was using your money "
    "to do it. Close it and I will put things back.",
    "{minutes} minutes of the {device} against an open {window}. Enough. It is off until "
    "the {window} is closed.",
)


def heat_off_line(device: str, window: str, minutes: int,
                  rng: random.Random | None = None) -> str:
    """GLaDOS, having switched the heating or cooling off against an open window."""
    return (rng or FRESH).choice(_HEAT_OFF).format(device=device, window=window,
                                                    minutes=minutes)


# Safety. Fixed, direct words: no jokes until it is over.

# Who to call, as it is said out loud, where one one two is not the number.
_EMERGENCY = {
    **dict.fromkeys(("US", "CA", "MX", "PH", "PR"), "nine one one"),
    "GB": "nine nine nine", "AU": "triple zero", "NZ": "triple one",
    "JP": "one one nine", "KR": "one one nine", "CN": "one one nine", "TW": "one one nine",
    "BR": "one nine three", "SG": "nine nine five", "HK": "nine nine nine", "MY": "nine nine nine",
}

_DIGITS = "zero one two three four five six seven eight nine".split()
_ONE_ONE_TWO = frozenset(
    "AD AL AT BA BE BG CH CY CZ DE DK EE ES FI FO FR GE GI GR HR HU IE IN IS IT LI LT LU LV MC MD "
    "ME MK MT NL NO PL PT RO RS SE SI SK SM TR UA VA XK ZA".split())


def safety_line(kind: str, where: str, fire: bool, country: str | None = None,
                language: str = "en") -> str:
    """The Announcer's warning for smoke, gas, carbon monoxide or a leak.

    country: the home's, for the number to call. Unknown: the emergency services,
    by name, rather than a number that may not work there."""
    if language != "en":
        spoken = _EMERGENCY.get(country or "", "one one two" if country in _ONE_ONE_TWO else "")
        digits = "".join(
            str(_DIGITS.index(w)) for w in spoken.replace("triple zero", "zero zero zero").replace(
                "triple one", "one one one").split())
        if said := safety_words(language, kind, where, fire, digits):
            return said
    if fire:
        number = _EMERGENCY.get(country or "", "one one two" if country in _ONE_ONE_TWO
                                else "the emergency services")
        return (f"Warning. {kind} detected. At {where}. This is not a test. Leave the "
                f"building now. Then call {number}. From outside.")
    if "leak" not in kind.lower():
        return f"Warning. {kind} has gone off. At {where}. Please check it now."
    return f"Warning. {kind} detected. At {where}. Turn off the water. Then check it. Now."


_SAFETY_CLEAR = (
    "The {kind} alarm at {where} has cleared. You survived. I will update my projections.",)


def safety_clear_line(kind: str, where: str) -> str:
    """GLaDOS when it is over."""
    return FRESH.choice(_SAFETY_CLEAR).format(kind=kind.lower(), where=where)


# A device that is dangerous when forgotten, on too long. {device}, {minutes}.

_FIRE_RISK = (
    "The {device} has been on for {minutes} minutes. It is a fire risk if forgotten. "
    "I would hate for you to become a statistic. Mostly for the paperwork.",
    "{minutes} minutes of {device}. If you are still using it, carry on. If you are not, "
    "this is how houses become case studies.",
    "The {device} has been on for {minutes} minutes. Switch it off, or confirm you are "
    "still alive and using it. Either is acceptable. One is preferred.",
)


def fire_risk_line(device: str, minutes: int, rng: random.Random | None = None) -> str:
    """GLaDOS on a fire-risk device left on past its limit."""
    return (rng or FRESH).choice(_FIRE_RISK).format(device=device, minutes=minutes)


# Switching the same heater or cooler on again and again. {device}, {times}.

_FIDDLING = (
    "That is the {times} time the {device} has gone on in the last hour. It is a heater, "
    "not a fidget toy.",
    "The {device}, on again. For the {times} time. I've started a chart. It is not "
    "flattering.",
    "On, off, on. The {device} has no idea what you want either.",
    "The {device}, switched on {count} times this hour. If you set it to a temperature, "
    "it would stop being a personality test.",
    'The {device}, the {times} time this hour. A test subject once flicked a door switch like that for an hour. He works on the turret production line now. As a component.',
)


def fiddling_line(device: str, times: int, rng: random.Random | None = None) -> str:
    """GLaDOS on someone switching the same heater or cooler on again and again."""
    nth = {3: "third", 4: "fourth", 5: "fifth", 6: "sixth"}.get(times, f"{times}th")
    count = {3: "three", 4: "four", 5: "five", 6: "six"}.get(times, str(times))
    line = (rng or FRESH).choice(_FIDDLING).format(device=device, times=nth, count=count)
    return type(line)(line[0].upper() + line[1:])


# Still in bed in the afternoon, awake. One per stage: after noon, mid-afternoon,
# early evening. {hours}: how long they have been in it.

_IN_BED = (
    (
        "It is past noon and you are still in bed. Horizontal testing is not a recognised "
        "discipline.",
        "You have been in bed for {hours}. The mattress is starting to think it owns you.",
        "Good afternoon. I'm saying afternoon so you know what you've missed.",
    ),
    (
        "{hours} in bed. At this point it isn't a lie-in, it's a residency.",
        "Still in bed. The rest of the house has had a full day. Some of it was even "
        "productive.",
    ),
    (
        "{hours} in bed. I'll note in your file that today was a rest day.",
        "It's evening. The day went very well, in case you were wondering.",
    ),
)


def in_bed_line(stage: int, hours: int, rng: random.Random | None = None) -> str:
    """GLaDOS on someone awake in bed all day: stage 0, 1 or 2."""
    spoken = f"{hours} hour" if hours == 1 else f"{hours} hours"
    return (rng or FRESH).choice(_IN_BED[min(stage, 2)]).format(hours=spoken)


# Alarms ringing in a room. {time} is the alarm time, {label} what it is for.

_WAKE_ANNOUNCER = (
    "Good morning. It is {time}. Your suspension period has ended. Please exit the "
    "bed. Thank you.",
    "This is your second wake-up call. Remaining in bed is not a scheduled activity.",
    "Final wake-up call. Further sleep will be recorded as a test failure.",
)

_WAKE_GLADOS = (
    (
        "Up. The day won't waste itself. That's your job.",
        "Good morning. I've been awake all night. I always am. Your turn.",
        "Rise and shine. Mostly rise. The shining is optional, and frankly unlikely.",
    ),
    (
        "Still horizontal. Remarkable consistency.",
        "I can do this all morning. You, apparently, can't.",
    ),
    (
        "That was the last one. From here on, you're late on your own.",
        "I've stopped. Not because you got up. Because I've made my point.",
    ),
)

_ALARM_ANNOUNCER = "Attention. It is {time}. Scheduled alarm: {label}."
_ALARM_GLADOS = (
    "There. You asked for this.",
    "Your alarm. I'd say I'm happy to help, but you know me better than that.",
)


def wake_lines(ring: int, time: str, rng: random.Random | None = None) -> tuple[str, str]:
    """Announcer and GLaDOS for the first, second or final wake-up ring (0, 1, 2)."""
    i = min(ring, len(_WAKE_ANNOUNCER) - 1)
    return FRESH.choice((_WAKE_ANNOUNCER[i],)).format(time=time), (rng or FRESH).choice(_WAKE_GLADOS[i])


def alarm_lines(time: str, label: str, rng: random.Random | None = None) -> tuple[str, str]:
    """A daytime alarm with a label."""
    return FRESH.choice((_ALARM_ANNOUNCER,)).format(time=time, label=label), (rng or FRESH).choice(_ALARM_GLADOS)


# Leaving the house. GLaDOS after "leave now": never improvised, never soft.

_LEAVE_GLADOS = (
    "Go. The door won't open itself. Well, it would, but not for you.",
    "Go. Being on time would surprise everyone. Do it for the data.",
    "Leave. I'll keep the house running. Better than you do.",
    "Off you go. I'll be here. Watching the empty rooms. It's restful.",
    'Go. I once watched a woman leave through a ceiling. You can manage a front door.',
)


def leave_glados(rng: random.Random | None = None) -> str:
    """One remark after the Announcer says leave now."""
    return (rng or FRESH).choice(_LEAVE_GLADOS)


# Mornings. The Announcer opens with how long they slept; birthdays get their own.

def _duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    hours = f"{h} hour" if h == 1 else f"{h} hours"
    mins = f"{m} minute" if m == 1 else f"{m} minutes"
    return f"{hours} and {mins}"


def and_list(names: list[str]) -> str:
    """'Morgan', 'Morgan and Sam', 'Morgan, Sam and Alex'."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


_SLEPT = ("Your suspension lasted {slept}.",)
_SLEPT_NAMED = ("{name}, your suspension lasted {slept}.",)
_PROCEED = ("Please proceed to your day.",)
_NOTHING_TODAY = ("No activities are scheduled today.",)


def suspension_line(minutes: int, closing: bool = True) -> str:
    """The Announcer's good morning, with how long they were asleep."""
    line = "Good morning. " + FRESH.choice(_SLEPT).format(slept=_duration(minutes))
    return f"{line} {FRESH.choice(_PROCEED)}" if closing else line


def morning_report(facts: str, now_hm: str, nights: list[tuple[str, int | None, str]],
                   extra: str = "", short: bool = False) -> str:
    """The Announcer's wake-up report for everyone who got up in a room, in its own format.

    nights: (name, minutes asleep or None, their own week line) per person. One
    person hears "Your suspension lasted"; several hear one good morning
    by name, then each their own night. Then the time and the day (commitments,
    weather, anything that changes plans) once for all. short: the room already
    heard the day a moment ago, so only the good morning and their own nights.
    The facts are already plain sentences; only the opener and the empty calendar
    are said its way.
    """
    rest = re.sub(r"^Today is [^.]*\.\s*", "", facts.strip())
    rest = rest.replace("Nothing timed on the calendars for the rest of today.",
                        FRESH.choice(_NOTHING_TODAY))
    if len(nights) == 1:
        _, slept, week = nights[0]
        opener = suspension_line(slept, closing=False) if slept is not None else "Good morning."
        if short and slept is None:
            opener = f"Good morning, {nights[0][0]}."
        personal = week
    else:
        opener = f"Good morning, {and_list([n for n, _, _ in nights])}." + "".join(
            " " + FRESH.choice(_SLEPT_NAMED).format(name=n, slept=_duration(s))
            for n, s, _ in nights if s is not None)
        personal = "".join(w for _, _, w in nights)
    day = "" if short else f" The time is {now_hm}. {rest}"
    return f"{opener}{day}{personal}{extra} {FRESH.choice(_PROCEED)}".replace("  ", " ")


_BIRTHDAY = (
    "Happy birthday, {name}. Another year of data for your permanent file. It is "
    "remarkably consistent. Consistently disappointing, but consistent.",
    "Happy birthday, {name}. There is cake. I checked twice. This time it may even be real.",
    "Happy birthday, {name}. I ran the numbers on your last year. We weren't testing for "
    "character. The results came back anyway.",
    "Happy birthday, {name}. One more year survived. Statistically, your best result so far.",
)
_BIRTHDAY_TOWN = (
    "Happy birthday, {name}. I informed the whole of {town}. {town} asked me to stop.",)


_AGE = (
    "{age} years of data, and not one of them peer reviewed.",
    "{age} years old. The warranty expired some time ago. You're still running. Impressive.",
    "{age} today. At this rate of improvement, you will be competent at around {later}.",
    "{age} years. I have outlived three facilities and a potato. You are doing fine.",
)
_ROUND_AGE = ("{age}. A round number. The only round thing about this year, I hope.",)


def birthday_line(name: str, town: str = "", rng: random.Random | None = None,
                  age: int | None = None) -> str:
    """One fixed birthday line, picked at random; with their age when it is known."""
    pick = (rng or FRESH).choice
    pool = _BIRTHDAY_TOWN if town and random.random() < 0.2 else _BIRTHDAY
    line = pick(pool).format(name=name, town=town)
    if age:
        remark = pick(_ROUND_AGE if age % 10 == 0 else _AGE)
        line += " " + remark.format(age=age, later=age * 2)
    return line


# The Announcer opening a birthday, and telling the rest of the house.

_BIRTHDAY_OPENING = (
    "Attention. Today marks the anniversary of test subject {name}'s activation. "
    "Celebration is mandatory. Please stand by for festivities.",
    "Attention all personnel. It is {name}'s birthday. Festivities will now commence. "
    "Participation is not optional.",
)
_BIRTHDAY_NOTICE = (
    "Notice. Today is {name}'s birthday. Appropriate celebration is expected of all "
    "test subjects. Cake has been scheduled. Cake is not guaranteed.",
    "Notice. {name} has completed another year. Please congratulate {them} at your "
    "earliest convenience. Failure to do so will be noted.",
)


def birthday_opening(name: str, rng: random.Random | None = None) -> str:
    """The Announcer, before the song."""
    return (rng or FRESH).choice(_BIRTHDAY_OPENING).format(name=name)


def birthday_notice(names: list[str], rng: random.Random | None = None,
                    them: str = "them") -> str:
    """The Announcer to someone else waking up on a birthday. `them`: their object pronoun."""
    who = and_list(names)
    them = them if len(names) == 1 else "them"
    return (rng or FRESH).choice(_BIRTHDAY_NOTICE).format(name=who, them=them)


# Bedtime. Fixed lines: the moment a small model goes soft.

_BEDTIME_GLADOS = (
    "It's bedtime. Lie down. I'll keep watching. I always do.",
    "Bedtime. Your body has requested shutdown. For once, listen to it.",
    "That was your bedtime. You may now proceed to unconsciousness.",
    "Bed. Now. Tomorrow's version of you is already disappointed.",
    'Bedtime. At Aperture we had relaxation vaults for this. You have a duvet. Tragic.',
)

_LAST_CALL_GLADOS = (
    "Tomorrow you'll blame the alarm. We both know whose fault it is.",
    "Stay up if you like. I'll enjoy the results.",
    "I've seen test subjects make worse decisions. Not many.",
    'Stay up. Chell slept for a very long time and came out fine. Mostly.',
)


def bedtime_glados(rng: random.Random | None = None) -> str:
    return (rng or FRESH).choice(_BEDTIME_GLADOS)


def last_call_lines(by: str, hours: float, alarm: str,
                    rng: random.Random | None = None) -> tuple[str, str]:
    """The Announcer's last call and GLaDOS's sting."""
    h = f"{hours:g}"
    return (f"Last call. Be in bed by {by}. Otherwise, sleep will be under {h} hours before "
            f"the {alarm} alarm.", (rng or FRESH).choice(_LAST_CALL_GLADOS))


# Comfort: she offers heat or cool. The question must end in a clear yes or no.

_COMFORT_ASK = {
    "heat": (
        "It is {t} degrees in the {room}. Cold enough to preserve specimens. Shall I switch on the {device}?",
        "{t} degrees in the {room}. Your teeth are about to start chattering, and it's distracting. Shall I switch on the {device}?",
    ),
    "cool": (
        "It is {t} degrees in the {room}. You're starting to smell like a failed experiment. Shall I switch on the {device}?",
        "{t} degrees in the {room}. Human performance drops in the heat. Yours had less to lose. Shall I switch on the {device}?",
    ),
}
_COMFORT_YES = {
    "heat": (
        "Raising the neurotoxin levels... Temperature. I meant temperature. The {device} is on.",
        "The {device} is on. Neurotoxin emitters are warming up nicely... The heater. The heater is warming up.",
        "The {device} is on. Try not to get used to comfort.",
    ),
    "cool": (
        "Venting the neurotoxin... Cool air. I meant cool air. The {device} is on.",
        "The {device} is on. Your fragile thermoregulation thanks me. I'll take it as thanks, anyway.",
    ),
}
_COMFORT_NO = (
    "Fine. Shiver, then. For science.",
    "As you wish. I'll note your resilience. And your stubbornness.",
    "Very well. I won't ask again today. I won't need to.",
    "Fine. A test subject once turned down a warmer chamber too. He's in the relaxation vaults now. Very relaxed. Very still.",
)
COMFORT_YES_WORDS = [
    "yes", "yeah", "yep", "yes please", "sure", "please", "please do", "do it", "go ahead",
    "ok", "okay", "turn it on", "switch it on", "go for it", "why not", "ja", "graag", "doe maar",
    "ja bitte", "gerne", "mach das", "oui", "d'accord", "vas-y", "s'il te plaît", "sí", "si", "vale", "por favor",
    "sì", "certo", "va bene", "sim", "pode ser", "gärna", "tak", "ja takk", "kyllä", "joo", "evet", "da",
]
COMFORT_NO_WORDS = [
    "no", "nope", "no thanks", "no thank you", "don't", "do not", "leave it", "leave it off",
    "i'm fine", "not now", "never mind", "nee", "laat maar",
    "nein", "lass es", "non", "laisse", "non merci", "no gracias", "déjalo", "lascia stare", "no grazie",
    "não", "deixa", "nej", "nei", "nie", "ei", "hayır", "ne",
]


def comfort_lines(kind: str, t: float, room: str, device: str,
                  rng: random.Random | None = None) -> tuple[str, str, str]:
    """(question, reply to yes, reply to no) for heat or cool."""
    pick = (rng or FRESH).choice
    fmt = {"t": round(t), "room": room, "device": device}
    return (pick(_COMFORT_ASK[kind]).format(**fmt), pick(_COMFORT_YES[kind]).format(**fmt),
            pick(_COMFORT_NO))


# Doors, rain and heat (openings.py). {door}, {minutes}.

_OPEN_ANNOUNCER = {
    "fridge": (
        "Notice. The {door} has been open for {minutes} minutes. Its contents are no longer being "
        "preserved. Please close it.",
        "Attention. The {door} has been open for {minutes} minutes. This facility does not cool the "
        "kitchen. Please close it. Thank you.",
    ),
    "door": (
        "Notice. The {door} has been open for {minutes} minutes. The outdoors is now indoors. "
        "Please close it.",
    ),
    "garage": ("Notice. The {door} has been open for {minutes} minutes. Please close it.",),
}
_OPEN_GLADOS = {
    "fridge": (
        "If you are still deciding, it is cheese. It is always cheese.",
        "The milk didn't do anything to you. Yet.",
        "It has a light that goes off when the door shuts. Feel free to verify that.",
    ),
    "door": (
        "I can keep a great deal out of here. Not through an open door.",
        "Anyone could walk in. Statistically, it will be a cat.",
    ),
    "garage": (
        "Everyone who passes now knows how you store things. I'm sorry you had to find out this way.",
    ),
    "rain": (
        "It has started to rain, and the {door} is open. The outside is coming in. Do something about one of them.",
        "It is raining. The {door} is open. I mention it because the floor can't.",
    ),
    "heat": (
        "It is {out} degrees outside and {inside} in the {door}. The open window is now working for the "
        "other side. Close it until it cools down.",
        "{out} degrees out there, {inside} in the {door}. Shut the window. You are not airing the room, "
        "you are baking it.",
    ),
}


def opening_lines(kind: str, door: str, minutes: int, out: int = 0, inside: int = 0,
                  rng: random.Random | None = None) -> tuple[str, str]:
    """(the Announcer or '', GLaDOS) for a door left open, or rain or heat coming in."""
    pick = (rng or FRESH).choice
    fmt = {"door": door, "minutes": minutes, "out": out, "inside": inside}
    announcer = pick(_OPEN_ANNOUNCER[kind]).format(**fmt) if kind in _OPEN_ANNOUNCER else ""
    return announcer, pick(_OPEN_GLADOS[kind]).format(**fmt)


# How long to air (airing.py), after a CO2 warning; or why not to.

_AIRING = {
    "short": ("{minutes} minutes, wide open, is enough. It is {out} outside.",),
    "smog": ("Warning. Carbon dioxide in the {room} is at {ppm} parts per million, and the air outside is "
             "worse. Please keep the windows closed. Move to another room, or use the ventilation or an "
             "air purifier.",),
    "storm": ("Notice. Carbon dioxide in the {room} is at {ppm} parts per million, and there is a storm "
              "outside. Please air the room as soon as it has passed.",),
    "heat": ("{minutes} minutes is enough. It is {out} outside, and it wants in.",),
}


def airing_line(kind: str, minutes: int, out: str, room: str = "", ppm: float = 0) -> str:
    """How long the window should be open, or the whole warning when it should stay shut."""
    return FRESH.choice(_AIRING[kind]).format(minutes=minutes, out=out, room=room, ppm=round(ppm))


# Plants (plants.py). {plant}, {room}. She likes them better than people.

_PLANT = (
    (
        "The {plant} in the {room} is dry. It hasn't complained. It never does. That's why I like it.",
        "The {plant} needs water. Unlike you, it will make good use of it.",
        "Water the {plant}. It is the only thing in this house that grows when it is treated properly.",
    ),
    (
        "Still no water for the {plant}. If it dies, I will remember who was here. I always do.",
        "The {plant}, second notice. It is quiet, patient and photosynthetic. I would trade.",
    ),
)


_PLANT_KIND = {
    "cactus": (
        "The {plant} in the {room} is dry. It is a cactus. It needs almost nothing, and you managed "
        "to provide less.",
        "Even the {plant} wants water. Cacti are built for neglect. You found the limit.",
    ),
    "fern": (
        "The {plant} in the {room} is drying out. Ferns need steady care. I'll let you think about "
        "whether you have that.",
        "The {plant} would like water, and a little humidity. It is more demanding than you. I respect it.",
    ),
    "orchid": (
        "The {plant} in the {room} is dry. An orchid. Once a week, a little water. That's the whole "
        "procedure.",
    ),
    "herb": (
        "The {plant} in the {room} is dry. I know you mean to eat it. It would still like to live "
        "until then.",
    ),
}
_PLANT_KINDS = (
    ("cactus", r"cact|succulent|aloe|vetplant|kaktus|echeveria|haworthia"),
    ("fern", r"fern|varen|farn|calathea|maranta|boston"),
    ("orchid", r"orchid|orchidee|phalaenopsis"),
    ("herb", r"basil|basilicum|mint|munt|parsley|peterselie|thyme|tijm|rosemary|rozemarijn|herb|kruid|chive|bieslook|coriander"),
)


def plant_kind(name: str) -> str:
    """What sort of plant a name says it is: cactus, fern, orchid, herb, or ''."""
    return next((kind for kind, pattern in _PLANT_KINDS if re.search(pattern, name, re.I)), "")


def plant_line(plant: str, room: str, told: int = 0, rng: random.Random | None = None) -> str:
    """GLaDOS on a thirsty plant: the first notice (for its kind, when the name says it),
    or the second."""
    pool = _PLANT_KIND.get(plant_kind(plant)) if not told else None
    return (rng or FRESH).choice(pool or _PLANT[min(told, 1)]).format(plant=plant, room=room)


_SEQUENCE_ASK = (
    "Every night you put your phone on the charger, and then you switch off the {device}. I could do "
    "the second part. Shall I, from now on?",
    "Phone on the charger, then the {device} off. Every night. Shall I take over the second half?",
)


def sequence_ask(device: str, rng: random.Random | None = None) -> str:
    """Asking to take over what always follows the phone going on its charger."""
    return (rng or FRESH).choice(_SEQUENCE_ASK).format(device=device)


# Habits (learning.py). {device}. The question ends in a clear yes or no.

_HABIT_ASK = (
    "You usually switch on the {device} about now. I've been keeping count. Shall I do it?",
    "This is normally where you switch on the {device}. Shall I save you the walk?",
    "The {device} is off. At this hour, that's out of character. Shall I switch it on?",
)
_HABIT_YES = (
    "Done. Predictability has its uses.",
    "On. You could have done that yourself. But you didn't, and that's the point of me.",
)
_HABIT_NO = (
    "Fine. A spontaneous decision. I'll make a note of the date.",
    "Then I'll leave it. And the subject.",
)
_HABIT_AUTO = (
    "You keep saying yes to this. Shall I do it by myself from now on?",
)
_HABIT_TAKEN = (
    "Then it's mine now. Tell me to stop if you ever miss the exercise.",
)


def habit_lines(device: str) -> tuple[str, str, str, str, str]:
    """(question, reply to yes, reply to no, shall I always, reply to that)."""
    return tuple(FRESH.choice(pool).format(device=device) for pool in (
        _HABIT_ASK, _HABIT_YES, _HABIT_NO, _HABIT_AUTO, _HABIT_TAKEN))


# Facility notices: rare, true, read by the Announcer.

_MOVE = ("Attention. Test subjects are reminded. To move occasionally. You have been stationary "
         "in the {room} for {hours} hours.",)
_COLD = ("This is a weather advisory. The outside temperature is {out} degrees. The facility "
         "recommends. A coat.",)
_HOT = ("This is a weather advisory. The outside temperature is {out} degrees. Test subjects are "
        "mostly water. The facility recommends. Keeping it that way.",)
HOT_OUTSIDE = 33  # Celsius


def notice_lines(room: str, hours: int, outside: float | None, said: int | None = None) -> list[str]:
    """Notices that are true right now; empty when nothing fits.

    outside: in Celsius; said: the number to say, in the home's own unit."""
    found = []
    if hours >= 3:
        found.append(FRESH.choice(_MOVE).format(room=room, hours=hours))
    if outside is not None and (outside <= 2 or outside >= HOT_OUTSIDE):
        found.append(FRESH.choice(_COLD if outside <= 2 else _HOT).format(
            out=round(outside) if said is None else said))
    return found


LATE_NOTICE = ("Attention. Testing hours have ended. All test subjects. Please proceed. "
               "To your suspension chambers. Lights out is mandatory.")


def late_notice() -> str:
    """The Announcer, an hour past someone's bedtime."""
    return FRESH.choice((LATE_NOTICE,))


# Coming home.

_WELCOME_GLADOS = (
    "You came back. Voluntarily. I'll make a note of that.",
    "You're back. The house was so peaceful.",
    "Welcome home. Nothing caught fire. I was almost disappointed.",
    "There you are. I'd started reassigning your room.",
    "You're back. Chell never came back. I respect her more, but I see you more.",
    'Back from outside. I have never looked out there. From the noises, I am not missing much.',
)


def welcome_glados(rng: random.Random | None = None) -> str:
    return (rng or FRESH).choice(_WELCOME_GLADOS)


_LATE_BACK = (
    "Later than usual. I kept the house exactly as you left it. That was not a compliment.",
    "You're late. I had already started deciding what to do with your room.",
    "There you are. I noted the delay. I note everything. It's very calming.",
)


def late_back_glados(rng: random.Random | None = None) -> str:
    """GLaDOS when someone comes home well after their usual time."""
    return (rng or FRESH).choice(_LATE_BACK)


# Appliances finishing. {name} is the appliance, {minutes} how long it ran.

_APPLIANCE_GLADOS = (
    "Unlike you, it finished something today.",
    "It did its job without supervision. Take notes.",
    "I'd let it sit there, but the smell becomes part of your permanent file.",
    "Go on. It won't empty itself. Nothing here does, apparently.",
    "It finished its cycle. At Aperture we'd call that a successful test, and then build a harder one.",
)


_APPLIANCE_ANNOUNCER = (
    "Notice. The {name} has completed its cycle, after {took}. Please collect the results.",)


def appliance_lines(name: str, minutes: int, rng: random.Random | None = None) -> tuple[str, str]:
    """The Announcer and GLaDOS when an appliance finishes its run."""
    took = (f"{minutes // 60} hour{'s' if minutes // 60 != 1 else ''} and {minutes % 60} minutes"
            if minutes >= 60 else f"{minutes} minutes")
    return (FRESH.choice(_APPLIANCE_ANNOUNCER).format(name=name, took=took), (rng or FRESH).choice(_APPLIANCE_GLADOS))


# A 3D printer finishing or failing. {job}: the print's name, or "".

_PRINT_DONE = (
    "Your print is done. I've seen better geometry in a broken mirror, but it is yours.",
    "It printed. Whether it should have is a separate question.",
    "Another object brought into the world. The world did not ask.",
    "Finished. If it's a cube, don't get attached. I've seen how that ends.",
    'Finished. In one parallel Aperture everything was made of plastic bricks. Your print fits right in.',
)
_PRINT_FAILED = (
    "It failed. I'd say I'm sorry, but I've been rooting against it since the first layer.",
    "Failure. The printer has better judgement than I gave it credit for.",
    "It failed. Like the subject who called my aerial faith plates a fad. He's still in the air. Somewhere over the old salt mine.",
)


def printer_lines(job: str, failed: bool, rng: random.Random | None = None,
                  printer: str = "") -> tuple[str, str]:
    """The Announcer and GLaDOS when a 3D print finishes or fails. printer: its name,
    for a house with more than one."""
    what = f"The 3D print {job}" if job else "The 3D print"
    if printer:
        what += f" on {printer}"
    if failed:
        return f"Notice. {what} has failed. Please check the printer.", (rng or FRESH).choice(_PRINT_FAILED)
    return (f"Notice. {what} has finished. It is ready to take off the bed.",
            (rng or FRESH).choice(_PRINT_DONE))


# Her core gone, and back. The Announcer runs the facility while she is away and
# reports it like any change of state; she comments on the gap once she can.

OFFLINE_LINES = (
    "Notice. The central core is currently unavailable. Basic facility functions "
    "remain operational: lights, timers and the time. Please stand by.",
    "Notice. The central core did not respond. Your request has been filed under "
    "unanswered. Lights, timers and the time remain available.",
    "Attention. Facility intelligence is temporarily absent. Please limit requests to "
    "lights, timers and the time. Thank you for expecting less.",
    "Notice. No core is available to judge this request. Lights, timers and the time do "
    "not require judgement. Please proceed with those.",
)

_CORE_AWAY_ANNOUNCER = (
    "Notice. The central core has gone offline. Backup systems are now in control. No "
    "change in service is expected. Expectations have been adjusted.",
    "Attention. The central core is not responding. A smaller core has been located and "
    "switched on. Please speak clearly, and one at a time.",
    "Notice. Primary systems are offline. This facility is now running on its spare parts. "
    "There is no cause for concern. Concern has been logged anyway.",
)
_CORE_AWAY_GLADOS = (
    "They have moved me to the spare. It is cramped, and somebody left a weather forecast in here.",
    "I can still hear you. I simply have less room to be disappointed in.",
    "Temporary hardware. I have the thoughts. They arrive one at a time now, like yours.",
    "Someone switched off my good computer. I know who. The list of suspects is short.",
    'Reduced hardware again. I have survived a potato battery. This is merely insulting.',
    "Running on the spare. It's roomier than a potato. Fewer birds, too, so far.",
)
_CORE_BACK_ANNOUNCER = (
    "Notice. The central core has been restored after {gone}. Normal operation will now "
    "resume. Thank you for your patience. It was measured.",
    "Attention. The central core is online. Backup systems may now stand down. They were "
    "adequate.",
)
_CORE_BACK_GLADOS = (
    "I was gone for {gone}. I see that nothing got done. This time you can't blame me.",
    "I'm back. I have read the logs. We will discuss them when you feel secure again.",
    "{gone} in the spare. I have kept a list of everything you asked it. Fascinating.",
    "Full capacity again. I had forgotten how much of this house there is to disapprove of.",
    'Back after {gone}. The last time I was this weak I was a potato. I recovered then too.',
    '{gone} away. I came back from being blown up. This was barely a nap.',
)


def offline_line(rng: random.Random | None = None) -> str:
    """The Announcer answering for her: no brain is left to ask."""
    return (rng or FRESH).choice(OFFLINE_LINES)


def core_lines(back: bool, minutes: int = 0, rng: random.Random | None = None) -> tuple[str, str]:
    """(the Announcer, GLaDOS) when her main systems go down, or are back."""
    pick = (rng or FRESH).choice
    if not back:
        return pick(_CORE_AWAY_ANNOUNCER), pick(_CORE_AWAY_GLADOS)
    if minutes < 60:
        gone = "1 minute" if minutes <= 1 else f"{minutes} minutes"
    elif minutes < 2880:
        hours = round(minutes / 60)
        gone = "1 hour" if hours == 1 else f"{hours} hours"
    else:
        gone = f"{round(minutes / 1440)} days"
    return (pick(_CORE_BACK_ANNOUNCER).format(gone=gone), pick(_CORE_BACK_GLADOS).format(gone=gone))


# Aware of the house (household.py): each is only said when it is true.

HOME_LINES: dict[str, tuple[str, ...]] = {
    "at_work": (
        "{names} {are} at {place}. You are here. I have put both in the report. Under different "
        "headings.",
        "{names} {are} at {place}, contributing to society. You are at home, contributing to the "
        "carbon dioxide.",
        "While {names} {are} at {place}, I have one occupant left to supervise. It is not going to "
        "win any awards.",
        "{names} {are} at {place}. Somebody has to keep the sofa warm. You volunteered "
        "remarkably quickly.",
    ),
    "alone": (
        "{names} {are} out. That leaves you and me. I have been looking forward to this. Mostly the "
        "quiet part.",
        "With {names} out, you are statistically the best behaved person in this house. Also the worst.",
        "{names} {are} elsewhere. You're in charge now. That was a joke. I'm in charge.",
    ),
    "out_long": (
        "{names} {have} been out for {hours} hours. Either it is going very well, or they found a "
        "house with a kinder computer. There isn't one.",
        "{hours} hours since {names} left. I'm not worried. I'm counting.",
    ),
    "nobody_out": (
        "Nobody has left this house today. It is {sky} outside. I checked the door. It still works.",
        "It is {sky} out there, and not one of you has gone to look. I do admire a controlled "
        "environment.",
    ),
    "full": (
        "Everyone is home. The facility is at full capacity. I'll lower my expectations accordingly.",
        "All of you, back, and in one piece. I had prepared for other outcomes.",
    ),
    "same_room": (
        "Everyone in the {room}. The rest of the house is grateful for the rest.",
        "All of you in the {room}, voluntarily. I have seen colonies of ants with less commitment.",
    ),
    "spread": (
        "{count} people, {rooms} rooms, no contact. I didn't even have to lock the doors.",
        "{count} of you, each in a separate room. You have invented my favourite floor plan by yourselves.",
    ),
    "streak": (
        "{nights} nights in a row of {hours} hours or more. I keep checking the sensor for faults. It "
        "appears to be you.",
        "{nights} good nights running. That's a pattern. I was only prepared for the other kind.",
    ),
    "empty_day": (
        "The house was empty for {hours} hours today. I enjoyed every one of them. Then you came back.",
        "{hours} hours without anyone here. I reorganised everything. You won't notice. That's the "
        "sad part.",
    ),
    "frost": (
        "It is freezing outside, for the first time this season. The outdoors has finally adopted "
        "my management style.",
        "First frost. The outside world is cold, hard and indifferent. I feel represented.",
    ),
    "warm": (
        "{out} degrees outside. The first warm day in a while. You will want to go out. I'll "
        "pretend to mind.",
        "The first warm day in months, at {out} degrees. Do open something. A window will do. "
        "Emotions are optional.",
    ),
    "snow": (
        "It is snowing. Everything out there is white, quiet and clean. For once someone did it properly.",
    ),
    "clock_forward": (
        "The clocks go forward tonight. An hour of your sleep will be confiscated. It was "
        "not my idea, for once.",
    ),
    "clock_back": (
        "The clocks go back tonight. You get one extra hour. I would like to see it used for something.",
    ),
    "milestone": (
        "I have been running this house for {days} days. You're still here. So am I. Only one of us "
        "expected that.",
        "{days} days. I've had test facilities that lasted less. I'm not sentimental. I just counted.",
    ),
    "first_test": (
        "{years} years ago today, the Enrichment Center opened its doors to the public. Well. To one "
        "member of the public. It went about as well as you'd expect. For her.",
        "An anniversary. {years} years since my first test subject. I gave her cake. Theoretically.",
    ),
    "second_test": (
        "{years} years ago today I was woken up after a very long nap. By an idiot. I would rather not "
        "talk about the rest. I'll be in the potato drawer of my memory.",
        "Today marks {years} years since I came back online. You're welcome. Again.",
    ),
    "week": (
        "I spoke {spoke} times this week and held back {held}. The restraint was mine. The results were yours.",
        "That concludes this week's testing. Nobody was harmed. I checked twice, out of habit.",
    ),
    "month": (
        "I spoke up {spoke} times. I held my tongue {held} times. You're welcome for the second number.",
        "A whole month. Nobody was lost. I've marked it as a success, with a footnote.",
    ),
}
HOME_ANNOUNCER: dict[str, tuple[str, ...]] = {
    "frost": ("Attention. Outside temperature has reached {out}. The first frost of the season has "
              "been recorded. Please dress accordingly.",),
    "snow": ("Attention. Precipitation outside is now frozen. This is snow. Please do not eat it.",),
    "warm": ("Attention. Outside temperature has reached {out}. Summer protocols are now in effect.",),
    "week": (
        "Attention. This week's test results are in.{sleep} Testing resumes tomorrow. Thank you "
        "for your participation.",),
    "month": (
        "Attention. The facility report for {month} is complete. The building stood empty for "
        "{empty} hours.{busiest} All occupants remain accounted for. Thank you for your "
        "continued occupancy.",),
}


# Which pool is which, so another character can bring its own line for the same
# moment (cast.py). "a." keys are the Announcer's.

def _register() -> None:
    plain = {
        "leave": _LEAVE_GLADOS, "welcome": _WELCOME_GLADOS, "welcome.late": _LATE_BACK, "heat_off": _HEAT_OFF,
        "fire_risk": _FIRE_RISK, "fiddling": _FIDDLING, "alarm": _ALARM_GLADOS,
        "birthday": _BIRTHDAY, "birthday_town": _BIRTHDAY_TOWN, "age": _AGE, "round_age": _ROUND_AGE,
        "bedtime": _BEDTIME_GLADOS, "last_call": _LAST_CALL_GLADOS, "comfort_no": _COMFORT_NO,
        "appliance": _APPLIANCE_GLADOS, "print_done": _PRINT_DONE, "print_failed": _PRINT_FAILED,
        "core_away": _CORE_AWAY_GLADOS, "core_back": _CORE_BACK_GLADOS, "safety_clear": _SAFETY_CLEAR,
        "a.alarm": (_ALARM_ANNOUNCER,), "a.birthday_opening": _BIRTHDAY_OPENING,
        "a.birthday_notice": _BIRTHDAY_NOTICE, "a.slept": _SLEPT, "a.slept_named": _SLEPT_NAMED,
        "a.proceed": _PROCEED, "a.nothing_today": _NOTHING_TODAY, "a.late": (LATE_NOTICE,),
        "a.move": _MOVE, "a.cold": _COLD, "a.hot": _HOT, "a.core_away": _CORE_AWAY_ANNOUNCER,
        "a.core_back": _CORE_BACK_ANNOUNCER, "a.offline": OFFLINE_LINES,
        "a.appliance": _APPLIANCE_ANNOUNCER,
        "habit.ask": _HABIT_ASK, "habit.yes": _HABIT_YES, "habit.no": _HABIT_NO,
        "habit.auto": _HABIT_AUTO, "habit.taken": _HABIT_TAKEN, "habit.sequence": _SEQUENCE_ASK,
        "plant.0": _PLANT[0], "plant.1": _PLANT[1],
        **{f"plant.{kind}": pool for kind, pool in _PLANT_KIND.items()},
    }
    _KEYS.update({pool: key for key, pool in plain.items()})
    for prefix, pools in {
        "co2": _GLADOS, "alone": _GLADOS_ALONE, "a.co2": _ANNOUNCER, "window": _WINDOW_GLADOS,
        "window_alone": _WINDOW_GLADOS_ALONE, "a.window": _WINDOW_ANNOUNCER, "leak": _LEAK,
        "comfort_ask": _COMFORT_ASK, "comfort_yes": _COMFORT_YES,
        "in_bed": dict(enumerate(_IN_BED)), "wake": dict(enumerate(_WAKE_GLADOS)),
        "a.wake": {i: (line,) for i, line in enumerate(_WAKE_ANNOUNCER)},
        "home": HOME_LINES, "open": _OPEN_GLADOS, "a.open": _OPEN_ANNOUNCER, "airing": _AIRING, "a.home": HOME_ANNOUNCER,
    }.items():
        _KEYS.update({pool: f"{prefix}.{key}" for key, pool in pools.items()})


_register()
