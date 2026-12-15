"""Whose room is whose.

A shared house has bedrooms that belong to someone. She learns it from where each
person's room tracker (Bermuda or similar) puts them in the small hours: the bedroom
they are in on most nights is theirs. A person profile can say it outright with a
`bedroom` attribute (the area's name or id). Without either she doesn't guess, and the
features that need it quietly do nothing.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from typing import Any

from homeassistant.core import HomeAssistant

from .people import Person, person_area, profile, real_people
from .registry import resolve_area
from .rooms import is_bedroom

KEY = "sleeps in {}"  # memory, per person: {"YYYY-MM-DD": area}
KEEP = 21  # nights
NEEDED = 3  # nights before a room counts as theirs
SMALL_HOURS = range(2, 5)


def learn(hass: HomeAssistant, memory: Any, now: datetime) -> None:
    """In the small hours: note which bedroom each person at home is in."""
    if now.hour not in SMALL_HOURS:
        return
    night = (now - timedelta(hours=12)).date().isoformat()
    for person in real_people(hass):
        if not person.home or not (area := person_area(hass, person)) or not is_bedroom(hass, area):
            continue
        nights = json.loads(memory.get(KEY.format(person.slug)) or "{}")
        if nights.get(night) == area:
            continue
        nights[night] = area
        memory.set(KEY.format(person.slug), json.dumps(dict(sorted(nights.items())[-KEEP:])))


def own_room(hass: HomeAssistant, memory: Any, person: Person) -> str | None:
    """Their bedroom: from their profile, else the one they sleep in most nights."""
    if (given := profile(hass, person, "bedroom")) and (area := resolve_area(hass, str(given))):
        return area
    nights = list(json.loads(memory.get(KEY.format(person.slug)) or "{}").values())
    if not nights:
        return None
    best = max(set(nights), key=nights.count)
    count = nights.count(best)
    return best if count >= NEEDED and count * 2 > len(nights) else None


def owners(hass: HomeAssistant, memory: Any, area: str) -> list[Person]:
    """The people whose bedroom this is."""
    return [p for p in real_people(hass) if own_room(hass, memory, p) == area]
