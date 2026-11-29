"""The sleep log and the bedtime that walks a late habit back, per person."""

from __future__ import annotations

from datetime import timedelta

from custom_components.glados.bedtime import bedtime_for
from custom_components.glados.people import all_people
from custom_components.glados.sleep import log_night, week

from .conftest import NOW, Home
from .sim import add_person, setup


def _person(hass, entity_id):
    return next(p for p in all_people(hass) if p.entity_id == entity_id)


def _nights(memory, person, down_hour, down_minute=0, sleep_hours=6, count=5):
    for i in range(count, 0, -1):
        day = NOW - timedelta(days=i)
        down = day.replace(hour=down_hour, minute=down_minute) + (
            timedelta(days=1) if down_hour < 12 else timedelta())
        log_night(memory, person, down, down + timedelta(hours=sleep_hours))


async def test_a_two_am_habit_walks_back_15_minutes(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    alarm = (NOW + timedelta(days=1)).replace(hour=7, minute=30)
    hass.states.async_set("sensor.pixel_9a_next_alarm", alarm.isoformat(), {"device_class": "timestamp"})
    entry, _ = await setup(hass, {"sleep_goal_hours": 8, "minimum_sleep_hours": 5})
    memory = entry.runtime_data.memory
    nico = _person(hass, "person.nico")
    assert bedtime_for(hass, entry.options, nico).bedtime.strftime("%H:%M") == "23:30"  # no log yet

    _nights(memory, "person.nico", 2, 0)  # down at 02:00, five nights
    bt = bedtime_for(hass, entry.options, nico)
    assert bt.target.strftime("%H:%M") == "23:30"
    assert bt.bedtime.strftime("%H:%M") == "01:45"  # one step earlier than the habit

    memory.forget("sleep log person.nico")
    _nights(memory, "person.nico", 1, 45, count=7)  # kept it for a week
    assert bedtime_for(hass, entry.options, nico).bedtime.strftime("%H:%M") == "01:30"


async def test_never_before_the_real_bedtime_nor_past_last_call(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    alarm = (NOW + timedelta(days=1)).replace(hour=7, minute=30)
    hass.states.async_set("sensor.pixel_9a_next_alarm", alarm.isoformat(), {"device_class": "timestamp"})
    entry, _ = await setup(hass, {"sleep_goal_hours": 8, "minimum_sleep_hours": 6})
    memory = entry.runtime_data.memory
    nico = _person(hass, "person.nico")
    _nights(memory, "person.nico", 23, 0)  # already early: the real bedtime it is
    assert bedtime_for(hass, entry.options, nico).bedtime.strftime("%H:%M") == "23:30"
    memory.forget("sleep log person.nico")
    _nights(memory, "person.nico", 3, 0, count=7)  # very late: capped at last call 01:30
    assert bedtime_for(hass, entry.options, nico).bedtime.strftime("%H:%M") == "01:30"
    hass.config_entries.async_update_entry(entry, options={**entry.options, "bedtime_steps": False})
    assert bedtime_for(hass, entry.options, nico).bedtime.strftime("%H:%M") == "23:30"


async def test_each_person_their_own_log(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    edo = add_person(home, "edo", "Office")
    entry, _ = await setup(hass, {"usual_bedtime": "23:00:00"})
    memory = entry.runtime_data.memory
    _nights(memory, "person.nico", 2, 0)
    _nights(memory, edo, 23, 0, sleep_hours=8)
    assert bedtime_for(hass, entry.options, _person(hass, "person.nico")).bedtime.strftime("%H:%M") == "01:45"
    assert bedtime_for(hass, entry.options, _person(hass, edo)).bedtime.strftime("%H:%M") == "23:00"
    assert week(memory, edo)["asleep"] == timedelta(hours=8)


async def test_the_morning_says_the_week(home: Home, freezer) -> None:
    from unittest.mock import AsyncMock, patch
    from custom_components.glados.morning import Mornings
    hass = home.hass
    freezer.move_to(NOW)
    alarm = (NOW + timedelta(days=1)).replace(hour=7, minute=30)
    hass.states.async_set("sensor.pixel_9a_next_alarm", alarm.isoformat(), {"device_class": "timestamp"})
    entry, _ = await setup(hass, {"sleep_goal_hours": 8})
    memory = entry.runtime_data.memory
    _nights(memory, "person.nico", 2, 0, sleep_hours=6)
    memory.set("asleep person.nico", "x")
    memory._data["asleep person.nico"]["at"] = (NOW - timedelta(hours=6, minutes=30)).isoformat()
    hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
    from pytest_homeassistant_custom_component.common import async_mock_service
    async_mock_service(hass, "assist_satellite", "announce")
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Up.")):
        result = await Mornings(hass, entry.runtime_data).async_greet(_person(hass, "person.nico"))
    assert "You have been in suspension for 6 hours and 30 minutes." in result["speech"]
    assert "Weekly average: 6 hours" in result["speech"]
    assert "Tonight's bedtime is 01:30. The target remains 23:30." in result["speech"]
