"""How hard she may tease right now.

Her remarks are written for adults who enjoy them. A house also has children,
bad weeks and funerals. So there are two levels, full and gentle. Gentle leaves
out the jokes about dying, being stupid, smelling or getting old, the remarks
about lying in bed, and asks the chat agent to be kind.

Gentle when any of these holds:
- the setting says so ("Teasing": gentle);
- on "automatic", a child under 13 is at home (a birthday with a year in their
  profile says so);
- somebody asked her to go easy for a while (her go_easy tool);
- today's calendar has a funeral, a memorial or a day of mourning in it.
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_TEASING, DOMAIN

EASY_KEY = "easy until"
SOLEMN_KEY = "solemn day {}"
CHILD_UNDER = 13

# Not a day, or an appointment, to joke about. A few languages; names of days of
# mourning or fasting too, since they come with holiday calendars.
MOURNING = re.compile(
    r"funeral|memorial|remembrance|cremation|burial|mourning|obituary|hospice"
    r"|good friday|yom kippur|yom hashoah|tisha b|ashura|anzac|holocaust|genocide"
    r"|uitvaart|begrafenis|crematie|condoleance|herdenking|goede vrijdag"
    r"|beerdigung|trauer|bestattung|karfreitag|totensonntag|allerseelen"
    r"|enterrement|obs[eè]ques|fun[eé]railles|vendredi saint|entierro|viernes santo"
    r"|venerd[iì] santo|enterro|vel[oó]rio|sexta-feira santa"
    r"|begravning|begravelse|hautajaiset|pogrzeb", re.I)
# Nothing to joke about either, but an ordinary working day for a nurse or a lawyer:
# the appointment is left alone, the day is not.
SERIOUS = re.compile(
    r"hospital|surgery|chemo|oncolog|radiation|biopsy|\bmri\b|court (date|hearing|case)|divorce"
    r"|ziekenhuis|operatie|rechtbank|krankenhaus|chirurg|h[oô]pital|cirug[ií]a|ospedale|cirurgia"
    r"|sjukhus|sykehus|sairaala|szpital", re.I)

# Lines left out when gentle: dying, the body, being stupid or old.
HARSH = re.compile(
    r"suffocat|neurotoxin|breath(e|ing) it|stop breathing|statistic\b|case stud|anecdote|your decline"
    r"|smell|insult|disappoint|unflattering|flattering|started low|stale ideas|won't make you interesting"
    r"|your thinking|your last three decisions|thoughts are slow|bad decisions|worse decisions"
    r"|warranty|peer reviewed|competent|control group|shining is optional|residency|thinks it owns you"
    r"|had less to lose|catch(ing)? fire|caught fire|still alive|one talent|better than you do"
    r"|isn't a lie-in|nothing here does|unlike you|yours had|test failure|experiment|survived", re.I)


def is_solemn(title: str) -> bool:
    """A funeral, a hospital visit, a day of mourning: never joked about."""
    return bool(MOURNING.search(title or "") or SERIOUS.search(title or ""))


def is_mourning(title: str) -> bool:
    """The whole day is gentler."""
    return bool(MOURNING.search(title or ""))


def _child_home(hass: HomeAssistant) -> bool:
    from .people import age_on, people_home, person_birthday  # people imports nothing from here

    today = dt_util.now().date()
    for person in people_home(hass):
        born = person_birthday(hass, person)
        age = age_on(born, today) if born else None
        if age is not None and age < CHILD_UNDER:
            return True
    return False


def easy_until(memory: Any) -> datetime | None:
    """Someone asked her to go easy, until then."""
    raw = memory.get(EASY_KEY) if memory else None
    until = dt_util.parse_datetime(raw) if raw else None
    return until if until and until > dt_util.now() else None


def gentle(hass: HomeAssistant) -> bool:
    """Tease kindly, or not at all, right now."""
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        return False
    choice = str(entries[0].options.get(CONF_TEASING) or "auto")
    if choice == "gentle":
        return True
    memory = getattr(getattr(entries[0], "runtime_data", None), "memory", None)
    if memory is not None and (
            easy_until(memory) or memory.get(SOLEMN_KEY.format(dt_util.now().date().isoformat()))):
        return True
    return choice == "auto" and _child_home(hass)


GENTLE_PROMPT = (
    " Go gently today: there may be a child, or someone having a hard time. Tease warmly and only "
    "about things, never about a person's mind, body, age, worth or habits. No threats, no death, "
    "no neurotoxin. If it sounds sad or serious, be kind and plain."
)
