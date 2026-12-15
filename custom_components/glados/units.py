"""The home's own units, clock and week, so she sounds local anywhere.

Inside, every temperature is in Celsius: settings, thresholds and comparisons.
What is read from Home Assistant is converted on the way in, and what is said is
converted on the way out, to what the home uses. The same for the time: "07:30"
or "7:30 AM", and for which days are the weekend.

Nothing here needs passing around: the running Home Assistant is looked up, and
without one (a plain unit test) it is Celsius and a 24-hour clock.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant, State, async_get_hass_or_none
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_CLOCK, DOMAIN

# Where the 12-hour clock is the one people say.
_TWELVE = frozenset(
    "US CA AU NZ PH IN PK BD EG SA AE JO KW QA BH OM LB MY CO SV HN NI PR GU LK NP KE".split())
# Weekend days, Monday is 0. Everywhere else: Saturday and Sunday.
_FRIDAY_SATURDAY = frozenset("BH BD DZ EG IL IQ JO KW LY OM QA SA SD SY YE PS MV".split())
_WEEKENDS = {**dict.fromkeys(_FRIDAY_SATURDAY, (4, 5)), "IR": (3, 4), "NP": (5,), "BN": (4, 6)}


def option(hass: HomeAssistant | None, key: str, default: Any = None) -> Any:
    """One of her settings, read live."""
    entries = hass.config_entries.async_entries(DOMAIN) if hass else []
    return entries[0].options.get(key, default) if entries else default


# Temperature --------------------------------------------------------------------

def fahrenheit(hass: HomeAssistant | None = None) -> bool:
    """The home uses Fahrenheit."""
    hass = hass or async_get_hass_or_none()
    return bool(hass) and hass.config.units.temperature_unit == UnitOfTemperature.FAHRENHEIT


def to_celsius(value: Any, unit: str | None = None) -> float | None:
    """A reading in Celsius; unit: what it is in, the home's own when not given."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if unit not in (UnitOfTemperature.CELSIUS, UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.KELVIN):
        unit = UnitOfTemperature.FAHRENHEIT if fahrenheit() else UnitOfTemperature.CELSIUS
    return TemperatureConverter.convert(number, unit, UnitOfTemperature.CELSIUS)


def state_celsius(state: State | None) -> float | None:
    """A temperature sensor's reading in Celsius."""
    if state is None:
        return None
    return to_celsius(state.state, state.attributes.get("unit_of_measurement"))


def weather_celsius(state: State | None, value: Any = None) -> float | None:
    """A weather entity's temperature (or a value from its forecast) in Celsius."""
    if state is None:
        return to_celsius(value)
    return to_celsius(state.attributes.get("temperature") if value is None else value,
                      state.attributes.get("temperature_unit"))


def from_celsius(celsius: float) -> float:
    """What the home would call this temperature."""
    if not fahrenheit():
        return celsius
    return TemperatureConverter.convert(celsius, UnitOfTemperature.CELSIUS, UnitOfTemperature.FAHRENHEIT)


def degrees(celsius: float) -> int:
    """The number to say: whole degrees, in the home's unit."""
    return round(from_celsius(celsius))


def spoken_degrees(celsius: float) -> str:
    """'minus' and all is left to the speech cleaner: '1 degree', '64 degrees'."""
    number = degrees(celsius)
    return f"{number} degree" if abs(number) == 1 else f"{number} degrees"


# The clock ------------------------------------------------------------------------

def twelve_hour(hass: HomeAssistant | None = None) -> bool:
    """The home says 7:30 PM, not 19:30: the setting, else what its country does."""
    hass = hass or async_get_hass_or_none()
    choice = str(option(hass, CONF_CLOCK) or "auto")
    if choice in ("12", "24"):
        return choice == "12"
    return bool(hass) and (hass.config.country or "") in _TWELVE


def clock(value: datetime | time) -> str:
    """A time of day, ready to be said: '07:30', or '7:30 AM'."""
    if not twelve_hour():
        return value.strftime("%H:%M")
    hour = value.hour % 12 or 12
    return f"{hour}:{value.minute:02d} {'AM' if value.hour < 12 else 'PM'}"


# The week --------------------------------------------------------------------------

def weekend_days(hass: HomeAssistant | None = None) -> tuple[int, ...]:
    """Monday is 0."""
    hass = hass or async_get_hass_or_none()
    return _WEEKENDS.get((hass.config.country or "") if hass else "", (5, 6))


def is_weekend(day: date | datetime | None = None) -> bool:
    return (day or dt_util.now()).weekday() in weekend_days()


def first_workday(day: date | datetime) -> bool:
    """The first day after the weekend."""
    days = weekend_days()
    return day.weekday() not in days and (day.weekday() - 1) % 7 in days


def last_workday(day: date | datetime) -> bool:
    """The last day before the weekend."""
    days = weekend_days()
    return day.weekday() not in days and (day.weekday() + 1) % 7 in days
