"""Calendar events said before they start: the default, their own reminder, whose."""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import unquote

from homeassistant.core import SupportsResponse
from homeassistant.util import dt as dt_util

from custom_components.glados.events import Events, own_lead

from pytest_homeassistant_custom_component.common import async_mock_service

from .conftest import NOW, Home
from .sim import add_person, setup


def test_own_reminder_in_the_event() -> None:
    assert own_lead("Dentist (remind 30m)") == timedelta(minutes=30)
    assert own_lead("Exam. Remind me 1h before") == timedelta(hours=1)
    assert own_lead("Tandarts herinner 10 min") == timedelta(minutes=10)
    assert own_lead("Call ⏰ 45") == timedelta(minutes=45)
    assert own_lead("Standup, no reminder") == timedelta(0)
    assert own_lead("Lunch") is None


async def _events(home: Home, events: dict, **options):
    hass = home.hass
    entry, _ = await setup(hass, options)
    for cal in events:
        hass.states.async_set(cal, "off", {"friendly_name": cal.split(".")[1].replace("_", " ")})
    async_mock_service(hass, "calendar", "get_events", supports_response=SupportsResponse.ONLY,
                       response={cal: {"events": evs} for cal, evs in events.items()})
    said = async_mock_service(hass, "assist_satellite", "announce")
    pushed = async_mock_service(hass, "notify", "send_message")
    return Events(hass, entry.runtime_data), said, pushed


def _at(minutes):
    return (NOW + timedelta(minutes=minutes)).isoformat()


async def test_default_own_and_travel(home: Home, freezer) -> None:
    freezer.move_to(NOW)
    events, said, pushed = await _events(home, {"calendar.personal": [
        {"summary": "Lunch", "start": _at(40), "end": _at(90)},
        {"summary": "Exam (remind 1h)", "start": _at(70), "end": _at(130)},
        {"summary": "Dentist", "location": "Westerstraat 1", "start": _at(55), "end": _at(85)},
        {"summary": "Standup, no reminder", "start": _at(16), "end": _at(30)},
        {"summary": "Holiday", "start": NOW.date().isoformat(), "end": NOW.date().isoformat()},
    ]})
    assert [r["event"] for r in await events.async_tick()] == []  # nothing due yet
    freezer.tick(timedelta(minutes=10))  # 10:10: exam in 60, dentist in 45 (15 + 30 travel)
    got = [r["event"] for r in await events.async_tick()]
    assert got == ["Exam (remind 1h)", "Dentist"]
    text = " ".join(unquote(str(c.data)) for c in said)
    assert "Time to leave for Dentist, at Westerstraat 1. It starts at 10:55." in text
    freezer.tick(timedelta(minutes=15))  # 10:25: lunch in 15
    assert [r["event"] for r in await events.async_tick()] == ["Lunch"]
    freezer.tick(timedelta(minutes=5))
    assert await events.async_tick() == []  # each once; the standup never


async def test_someone_elses_calendar_goes_to_them(home: Home, freezer) -> None:
    freezer.move_to(NOW)
    hass = home.hass
    kim = add_person(home, "kim", "Office")
    attrs = dict(hass.states.get(kim).attributes)
    hass.states.async_set(kim, "not_home", attrs)  # Kim is out
    events, said, pushed = await _events(home, {"calendar.kim_s_calendar": [
        {"summary": "Gym", "start": _at(15), "end": _at(75)}]})
    [result] = await events.async_tick()
    assert not said  # not said to Morgan
    assert pushed and pushed[0].data["entity_id"] == ["notify.kim_phone"]
    assert dt_util.now() == NOW


def test_several_and_night_before() -> None:
    from custom_components.glados.events import night_before, own_leads
    assert own_leads("Doctor, remind 1h, 15m") == [timedelta(hours=1), timedelta(minutes=15)]
    assert own_leads("Tandarts herinner 2 uur en 10 min") == [timedelta(hours=2), timedelta(minutes=10)]
    assert night_before("Doctor (remind night before)")
    assert own_leads("Doctor (remind night before)") is None  # no amount: the defaults apply


async def test_tomorrow_at_bedtime(home: Home, freezer) -> None:
    from custom_components.glados.events import tomorrow_line
    from custom_components.glados.people import all_people
    freezer.move_to(NOW)
    hass = home.hass
    tomorrow = NOW + timedelta(days=1)
    events, said, pushed = await _events(home, {"calendar.personal": [
        {"summary": "Doctor", "start": tomorrow.replace(hour=10).isoformat(), "end": tomorrow.replace(hour=11).isoformat()},
        {"summary": "Standup, no reminder", "start": tomorrow.replace(hour=9).isoformat(), "end": tomorrow.replace(hour=9, minute=15).isoformat()},
    ]})
    morgan = next(p for p in all_people(hass) if p.entity_id == "person.morgan")
    entry = hass.config_entries.async_entries("glados")[0]
    assert await tomorrow_line(hass, entry.options, morgan) == "Tomorrow: Doctor at 10:00."
    assert await tomorrow_line(hass, {**entry.options, "tomorrow_at_bedtime": False}, morgan) == ""
