"""Her incident log: the things worth holding against you, kept for months.

A heater switched on and off six times in an hour, a night that started at three:
each is written down with its date, numbered like entries in a file. When the same
thing happens again at least a week later, the remark may carry the callback ("Entry
14. You did this on 3 November too."), now and then, so it stays a running joke and
not a nag. Kept 120 days; nothing about where anyone went.

Moods that last: each incident adds to a grudge that halves every day. While it is
high, her instructions say she is still a little put out about it, so yesterday's
heater business colours today a little, then fades. Never in gentle mode (mood.py).
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import random

from homeassistant.util import dt as dt_util

PREFIX = "incident "
KEEP = timedelta(days=120)
AGAIN_AFTER = timedelta(days=7)  # the callback only for an old habit, not this week's
CHANCE = 0.5


def record(memory, kind: str, now: datetime | None = None, rng: random.Random | None = None) -> str:
    """Write one incident; the callback line when it happened before, else ''."""
    now = now or dt_util.now()
    entries = [(k, json.loads(v["value"])) for k, v in memory.as_dict().items() if k.startswith(PREFIX)]
    for key, _ in entries:
        at = dt_util.parse_datetime(key[len(PREFIX):])
        if at is None or now - at > KEEP:
            memory.forget(key)
    earlier = sorted(dt_util.parse_datetime(k[len(PREFIX):]) for k, e in entries
                     if e.get("kind") == kind and (a := dt_util.parse_datetime(k[len(PREFIX):]))
                     and AGAIN_AFTER <= now - a <= KEEP)
    number = int(memory.get("incidents counted") or 0) + 1
    memory.set("incidents counted", str(number))
    memory.set(f"{PREFIX}{now.isoformat()}", json.dumps({"kind": kind, "number": number}))
    _add_grudge(memory, kind, now)
    if not earlier or (rng or random).random() >= CHANCE:
        return ""
    first = dt_util.as_local(earlier[0])
    return f" Entry {number} in your file. You did this on {first.day} {first.strftime('%B')} too."


def summary(memory, names: dict[str, str] | None = None) -> str:
    """'Incidents on file: late nights (3, last on 2 December); ...' for her instructions."""
    counts: dict[str, list[datetime]] = {}
    for key, item in memory.as_dict().items():
        if key.startswith(PREFIX) and (at := dt_util.parse_datetime(key[len(PREFIX):])):
            kind = json.loads(item["value"]).get("kind", "")
            label = "a heater switched on and off" if kind.startswith("fiddling") else \
                "a night started after two" if kind.startswith("late night") else kind
            for entity, name in (names or {}).items():
                if entity in kind:
                    label += f" ({name})"
            counts.setdefault(label, []).append(at)
    if not counts:
        return ""
    parts = [f"{label}: {len(ats)} times, last on {dt_util.as_local(max(ats)).day} "
             f"{dt_util.as_local(max(ats)).strftime('%B')}" for label, ats in counts.items()]
    return "Incidents on file, to bring up only rarely when the same thing happens again: " + "; ".join(parts) + "."


GRUDGE = "grudge"
HALF_LIFE = timedelta(days=1)
FELT = 1.5  # above this she is still put out


def _grudge(memory, now: datetime) -> tuple[float, str]:
    raw = json.loads(memory.get(GRUDGE) or "{}")
    at = dt_util.parse_datetime(raw.get("at", "")) if raw else None
    if at is None:
        return 0.0, ""
    halves = (now - at) / HALF_LIFE
    return float(raw.get("score", 0)) * 0.5 ** max(halves, 0), raw.get("about", "")


def _add_grudge(memory, kind: str, now: datetime) -> None:
    score, _ = _grudge(memory, now)
    memory.set(GRUDGE, json.dumps({"score": score + 1, "about": kind, "at": now.isoformat()}))


def mood_line(hass, memory, now: datetime | None = None) -> str:
    """'Your mood: still a little put out about ...' while the grudge lasts, else ''."""
    from .mood import gentle
    now = now or dt_util.now()
    score, about = _grudge(memory, now)
    if score < FELT or gentle(hass):
        return ""
    what = "the heater being switched on and off" if about.startswith("fiddling") else \
        "the late nights" if about.startswith("late night") else "recent behaviour"
    strength = "quite put out" if score >= 3 else "still a little put out"
    return (f"Your mood today: {strength} about {what}. Let it show in one dry aside at most, "
            "never in useful answers.")
