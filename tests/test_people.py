"""Who is who, and their own settings."""

from __future__ import annotations

from custom_components.glados.people import (
    leave_time,
    own_list,
    person_area,
    phones,
    resolve_person,
    routine_minutes,
)

from .conftest import Home


async def test_resolve_by_name_user_or_only_one_home(home: Home) -> None:
    hass = home.hass
    assert resolve_person(hass, "Alex").entity_id == "person.alex"
    assert resolve_person(hass, "person.morgan").slug == "morgan"
    assert resolve_person(hass, user_id="user-morgan").entity_id == "person.morgan"
    # Nobody named: the only person at home.
    assert resolve_person(hass).entity_id == "person.morgan"
    # A name that matches nobody is not guessed.
    assert resolve_person(hass, "Kim") is None


async def test_two_people_home_needs_a_name(home: Home) -> None:
    home.hass.states.async_set("person.alex", "home", {"friendly_name": "alex"})
    assert resolve_person(home.hass) is None


async def test_room_and_phones(home: Home) -> None:
    morgan = resolve_person(home.hass, "morgan")
    assert person_area(home.hass, morgan) == home.bedroom
    # The watch is not a phone.
    assert phones(home.hass, morgan) == ["notify.pixel_9a"]


async def test_routine_minutes_own_then_default(home: Home) -> None:
    hass = home.hass
    morgan = resolve_person(hass, "morgan")
    assert routine_minutes(hass, morgan, 35) == 35
    hass.states.async_set("input_number.morning_routine_minutes", "40.0")
    assert routine_minutes(hass, morgan) == 40
    hass.states.async_set("input_number.morning_routine_morgan", "30.0")
    assert routine_minutes(hass, morgan) == 30


async def test_cleared_leave_time_is_none(home: Home) -> None:
    hass = home.hass
    morgan = resolve_person(hass, "morgan")
    assert leave_time(hass, morgan) is None
    hass.states.async_set("input_datetime.leave_home_morgan", "2000-01-01 00:00:00")
    assert leave_time(hass, morgan) is None
    hass.states.async_set("input_datetime.leave_home_morgan", "2026-11-30 07:45:00")
    assert leave_time(hass, morgan).strftime("%a %H:%M") == "Mon 07:45"


async def test_own_list_or_shared(home: Home) -> None:
    hass = home.hass
    morgan = resolve_person(hass, "morgan")
    assert own_list(hass, morgan) == "todo.to_do"
    hass.states.async_set("todo.morgan_s_list", "3")
    assert own_list(hass, morgan) == "todo.morgan_s_list"
