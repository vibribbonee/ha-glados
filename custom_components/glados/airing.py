"""How long to air a room, and whether to at all.

What sets the time is the difference between inside and outside: the colder it is
out, the faster the air changes and the sooner the walls cool down. The German
environment agency's advice is three to five minutes in the cold, and ten to twenty
(the ministry: up to thirty) in summer. In between, this scales.

And sometimes the window is the wrong answer: smoke or smog outside, a storm, or a
heat wave, when ten minutes at noon heats a room that stays warm all night.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from homeassistant.core import HomeAssistant


BAD_PM25, BAD_AQI = 55.0, 150.0  # outside air worse than the room's
_OUTSIDE = re.compile(r"outdoor|outside|buiten|au(ss|ß)en|ext[eé]rieur|exterior|esterno", re.I)
_WARM = 24.0


@dataclass(frozen=True)
class Airing:
    """minutes: how long. why_not: a reason to keep it shut for now, or ''."""

    minutes: int
    why_not: str = ""


def minutes_for(outside: float | None) -> int:
    """Windows wide open, at this outside temperature in Celsius."""
    if outside is None:
        return 10
    for below, minutes in ((0, 4), (5, 5), (10, 10), (15, 15), (20, 20)):
        if outside < below:
            return minutes
    return 30


def bad_air_outside(hass: HomeAssistant) -> str:
    """'smog' when an outdoor sensor or an air quality entity says so, else ''."""
    for state in hass.states.async_all("sensor"):
        kind = state.attributes.get("device_class")
        if kind not in ("pm25", "aqi") or not _OUTSIDE.search(f"{state.entity_id} {state.name}"):
            continue
        try:
            value = float(state.state)
        except ValueError:
            continue
        if value >= (BAD_PM25 if kind == "pm25" else BAD_AQI):
            return "smog"
    return ""


def advise(hass: HomeAssistant, outside: float | None, inside: float | None) -> Airing:
    """What to do with the window right now."""
    minutes = minutes_for(outside)
    if bad_air_outside(hass):
        return Airing(minutes, "smog")
    weather = {s.state for s in hass.states.async_all("weather")}
    if weather & {"lightning", "lightning-rainy", "exceptional"}:
        return Airing(minutes, "storm")
    if outside is not None and outside >= 28 and (inside is None or outside > inside):
        return Airing(5, "heat")
    return Airing(minutes)


def hotter_out(outside: float | None, inside: float | None) -> bool:
    """An open window is now warming a room that was still cooler."""
    return (outside is not None and inside is not None and inside >= _WARM
            and outside >= inside + 2)


__all__ = ["Airing", "advise", "bad_air_outside", "hotter_out", "minutes_for"]
