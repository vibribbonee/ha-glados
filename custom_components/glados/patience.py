"""Knowing when to drop it.

Somebody who switches the blanket on for the fourth time has heard the remark and does
not care. So every optional remark has a topic, and she keeps track of how it landed:

- heeded: they did something about it. She may say it again another time.
- ignored: they carried on. After the first time she leaves the topic alone for three
  days, then ten, then a month, then three months.

Only remarks, offers and nags. Safety, reminders, alarms and a fridge left open are not
a matter of taste and never come through here.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from typing import Any

from homeassistant.util import dt as dt_util

KEY = "patience {}"
AWAY = (timedelta(days=3), timedelta(days=10), timedelta(days=30), timedelta(days=90))


def _read(memory: Any, topic: str) -> dict[str, Any]:
    return json.loads(memory.get(KEY.format(topic)) or "{}")


def ignored(memory: Any, topic: str, now: datetime | None = None) -> timedelta:
    """It was said and they carried on. Returns how long the topic now rests."""
    now = now or dt_util.now()
    times = int(_read(memory, topic).get("ignored", 0)) + 1
    rest = AWAY[min(times, len(AWAY)) - 1]
    memory.set(KEY.format(topic), json.dumps({"ignored": times, "until": (now + rest).isoformat()}))
    return rest


def heeded(memory: Any, topic: str) -> None:
    """They did something with it: all is forgiven."""
    memory.forget(KEY.format(topic))


def resting(memory: Any, topic: str, now: datetime | None = None) -> bool:
    """Leave this topic alone for now."""
    until = _read(memory, topic).get("until")
    return bool(until) and (now or dt_util.now()) < dt_util.parse_datetime(until)
