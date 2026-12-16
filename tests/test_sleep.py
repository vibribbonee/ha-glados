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
    morgan = _person(hass, "person.morgan")
    assert bedtime_for(hass, entry.options, morgan).bedtime.strftime("%H:%M") == "23:30"  # no log yet

    _nights(memory, "person.morgan", 2, 0)  # down at 02:00, five nights
    bt = bedtime_for(hass, entry.options, morgan)
    assert bt.target.strftime("%H:%M") == "23:30"
    assert bt.bedtime.strftime("%H:%M") == "01:45"  # one step earlier than the habit

    memory.forget("sleep log person.morgan")
    _nights(memory, "person.morgan", 1, 45, count=7)  # kept it for a week
    assert bedtime_for(hass, entry.options, morgan).bedtime.strftime("%H:%M") == "01:30"


async def test_never_before_the_real_bedtime_nor_past_last_call(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    alarm = (NOW + timedelta(days=1)).replace(hour=7, minute=30)
    hass.states.async_set("sensor.pixel_9a_next_alarm", alarm.isoformat(), {"device_class": "timestamp"})
    entry, _ = await setup(hass, {"sleep_goal_hours": 8, "minimum_sleep_hours": 6})
    memory = entry.runtime_data.memory
    morgan = _person(hass, "person.morgan")
    _nights(memory, "person.morgan", 23, 0)  # already early: the real bedtime it is
    assert bedtime_for(hass, entry.options, morgan).bedtime.strftime("%H:%M") == "23:30"
    memory.forget("sleep log person.morgan")
    _nights(memory, "person.morgan", 3, 0, count=7)  # very late: capped at last call 01:30
    assert bedtime_for(hass, entry.options, morgan).bedtime.strftime("%H:%M") == "01:30"
    hass.config_entries.async_update_entry(entry, options={**entry.options, "bedtime_steps": False})
    assert bedtime_for(hass, entry.options, morgan).bedtime.strftime("%H:%M") == "23:30"
    await hass.async_block_till_done()  # the options change reloads her: let it finish
    await hass.config_entries.async_unload(entry.entry_id)


async def test_each_person_their_own_log(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    kim = add_person(home, "kim", "Office")
    entry, _ = await setup(hass, {"usual_bedtime": "23:00:00"})
    memory = entry.runtime_data.memory
    _nights(memory, "person.morgan", 2, 0)
    _nights(memory, kim, 23, 0, sleep_hours=8)
    assert bedtime_for(hass, entry.options, _person(hass, "person.morgan")).bedtime.strftime("%H:%M") == "01:45"
    assert bedtime_for(hass, entry.options, _person(hass, kim)).bedtime.strftime("%H:%M") == "23:00"
    assert week(memory, kim)["asleep"] == timedelta(hours=8)


async def test_the_morning_says_the_week(home: Home, freezer) -> None:
    from unittest.mock import AsyncMock, patch
    from custom_components.glados.morning import Mornings
    hass = home.hass
    freezer.move_to(NOW)
    alarm = (NOW + timedelta(days=1)).replace(hour=7, minute=30)
    hass.states.async_set("sensor.pixel_9a_next_alarm", alarm.isoformat(), {"device_class": "timestamp"})
    entry, _ = await setup(hass, {"sleep_goal_hours": 8})
    memory = entry.runtime_data.memory
    _nights(memory, "person.morgan", 2, 0, sleep_hours=6)
    memory.set("asleep person.morgan", "x")
    memory._data["asleep person.morgan"]["at"] = (NOW - timedelta(hours=6, minutes=30)).isoformat()
    hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
    from pytest_homeassistant_custom_component.common import async_mock_service
    async_mock_service(hass, "assist_satellite", "announce")
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Up.")):
        result = await Mornings(hass, entry.runtime_data).async_greet(_person(hass, "person.morgan"))
    assert "Your suspension lasted 6 hours and 30 minutes." in result["speech"]
    assert "Weekly average: 6 hours" in result["speech"]
    assert "Tonight's bedtime is 01:30. The target remains 23:30." in result["speech"]


async def test_sleep_sensor(home) -> None:
    from datetime import timedelta
    from homeassistant.setup import async_setup_component
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from custom_components.glados.const import DOMAIN
    from custom_components.glados.sleep import log_night
    hass = home.hass
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS", options={"chat_agent": "conversation.x"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    now = dt_util.now()
    memory = entry.runtime_data.memory
    for n in range(3):
        down = now - timedelta(days=n + 1, hours=8)
        log_night(memory, "person.morgan", down, down + timedelta(hours=7, minutes=30))
    sensor = next(s for s in hass.states.async_all("sensor") if s.entity_id.startswith("sensor.glados_sleep_morgan"))
    # It refreshes every few minutes; force one now.
    from homeassistant.helpers import entity_platform
    ent = next(e for p in entity_platform.async_get_platforms(hass, DOMAIN) if p.domain == "sensor"
               for e in p.entities.values() if e.entity_id == sensor.entity_id)
    ent._refresh()
    state = hass.states.get(sensor.entity_id)
    assert state.state == "7.5" and state.attributes["unit_of_measurement"] == "h"
    assert state.attributes["week_average"] == 7.5 and len(state.attributes["nights"]) == 3
