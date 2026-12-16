"""The sleep log and the stepped bedtime, per person.

Each night she already notes when someone goes down (their phone on the
charger, or the bed sensor) and when they get up (the morning greeting). That
pair is kept per person, 30 nights back, in her own memory: Home Assistant's
recorder forgets after ten days, and no helper is needed.

A bedtime nobody keeps is a bedtime nobody hears. When the last week's nights
started later than the real bedtime (alarm minus sleep goal), the bedtime she
nudges towards is 15 minutes earlier than that average, never earlier than the
real one. Kept, it moves another 15 minutes on; a 2 a.m. habit walks back to 8
hours instead of being ignored.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from typing import Any

from homeassistant.util import dt as dt_util

LOG_KEY = "sleep log {}"
KEEP = 30  # nights
WEEK = 7
AT_LEAST = 3  # nights before an average means anything
STEP = timedelta(minutes=15)
_EVENING = 18  # times of night are counted from 18:00, so 02:00 comes after 23:00


def _memory(hass) -> Any | None:
    from .addon import glados_data  # the add-on interface finds the running data
    data = glados_data(hass)
    return data.memory if data else None


def log_night(memory, person: str, down: datetime, up: datetime) -> None:
    """Keep one night: when they went down and when they got up."""
    nights = [n for n in json.loads(memory.get(LOG_KEY.format(person)) or "[]")
              if n.get("down") != down.isoformat()]
    nights.append({"down": down.isoformat(), "up": up.isoformat()})
    local = dt_util.as_local(down)
    if 2 <= local.hour < 5:  # a night that started at three goes in her file
        from .incidents import record
        record(memory, f"late night {person}", down)
    memory.set(LOG_KEY.format(person), json.dumps(nights[-KEEP:]))


def nights(memory, person: str, now: datetime | None = None, days: int = WEEK) -> list[tuple[datetime, datetime]]:
    """(down, up) of the nights in the last `days`, oldest first."""
    now = now or dt_util.now()
    found = []
    for n in json.loads(memory.get(LOG_KEY.format(person)) or "[]"):
        down, up = dt_util.parse_datetime(n["down"]), dt_util.parse_datetime(n["up"])
        if down and up and now - up <= timedelta(days=days):
            found.append((dt_util.as_local(down), dt_util.as_local(up)))
    return found


def _after_evening(at: datetime) -> timedelta:
    """How far into the night: 23:00 is 5 hours, 02:00 is 8."""
    evening = at.replace(hour=_EVENING, minute=0, second=0, microsecond=0)
    if at < evening:
        evening -= timedelta(days=1)
    return at - evening


def week(memory, person: str, now: datetime | None = None) -> dict[str, Any] | None:
    """The last week's average sleep and average time down, or None with too few nights."""
    found = nights(memory, person, now)
    if len(found) < AT_LEAST:
        return None
    asleep = sum(((up - down) for down, up in found), timedelta()) / len(found)
    down = sum((_after_evening(d) for d, _ in found), timedelta()) / len(found)
    return {"nights": len(found), "asleep": asleep, "down_after_evening": down}


def stepped(hass, person: str, bedtime: datetime, latest: datetime | None = None) -> datetime:
    """The bedtime to nudge towards: one step earlier than the habit, never before the real one."""
    memory = _memory(hass)
    summary = week(memory, person) if memory else None
    if summary is None:
        return bedtime
    evening = bedtime.replace(hour=_EVENING, minute=0, second=0, microsecond=0)
    if bedtime < evening:
        evening -= timedelta(days=1)
    step = evening + summary["down_after_evening"] - STEP
    step = step.replace(second=0, microsecond=0) - timedelta(minutes=step.minute % 5)
    if step <= bedtime:
        return bedtime  # the habit already makes it: the real bedtime it is
    if latest is not None and step > latest:
        return latest  # never past the last call
    return step


def spoken(duration: timedelta) -> str:
    """5 hours and 50 minutes."""
    total = int(duration.total_seconds() // 60)
    h, m = divmod(total, 60)
    hours = f"{h} hour" if h == 1 else f"{h} hours"
    if not m:
        return hours
    return f"{hours} and {m} minute{'s' if m != 1 else ''}"
