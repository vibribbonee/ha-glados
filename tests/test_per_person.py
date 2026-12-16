"""Settings that differ per person: sleep goal, usual bedtime, their own calendar."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.helpers import entity_registry as er

from custom_components.glados.bedtime import bedtime_for
from custom_components.glados.llm_api import writable_calendars
from custom_components.glados.people import all_people

from .conftest import NOW, Home
from .sim import add_person, setup


def _person(hass, entity_id):
    return next(p for p in all_people(hass) if p.entity_id == entity_id)


async def test_each_person_their_own_bedtime(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    alarm = (NOW + timedelta(days=1)).replace(hour=7, minute=0)
    kim = add_person(home, "kim", "Office", alarm=alarm)
    hass.states.async_set("sensor.pixel_9a_next_alarm", alarm.isoformat(), {"device_class": "timestamp"})
    entry, _ = await setup(hass, {"usual_bedtime": "23:00:00", "sleep_goal_hours": 8})
    reg = er.async_get(hass)
    goal = reg.async_get_entity_id("number", "glados", f"sleep_goal_{kim}")
    usual = reg.async_get_entity_id("time", "glados", "usual_bedtime_person.morgan")
    assert goal and usual
    await hass.services.async_call("number", "set_value", {"entity_id": goal, "value": 9.5},
                                   blocking=True)
    morgan, kim_p = _person(hass, "person.morgan"), _person(hass, kim)
    assert bedtime_for(hass, entry.options, morgan).bedtime.strftime("%H:%M") == "23:00"
    assert bedtime_for(hass, entry.options, kim_p).bedtime.strftime("%H:%M") == "21:30"

    # No alarm: the usual bedtime, Morgan's own over the house's.
    hass.states.async_set("sensor.pixel_9a_next_alarm", "unavailable", {"device_class": "timestamp"})
    await hass.services.async_call("time", "set_value", {"entity_id": usual, "time": "00:45:00"},
                                   blocking=True)
    assert bedtime_for(hass, entry.options, morgan).bedtime.strftime("%H:%M") == "00:45"


async def test_my_calendar_is_the_speakers(home: Home) -> None:
    hass = home.hass
    feats = {"supported_features": 1}
    hass.states.async_set("calendar.family", "off", {"friendly_name": "Family", **feats})
    hass.states.async_set("calendar.kim", "off", {"friendly_name": "Kim's calendar", **feats})
    kim = add_person(home, "kim", "Office")
    assert writable_calendars(hass, _person(hass, kim))[0] == "calendar.kim"
    assert writable_calendars(hass, _person(hass, "person.morgan"))[0] != "calendar.kim"


async def test_not_people(home: Home) -> None:
    from custom_components.glados.house import house_state
    from custom_components.glados.people import real_people
    from custom_components.glados.prompts import persona
    hass = home.hass
    hass.states.async_set("person.tablet", "unknown", {"friendly_name": "Tablet", "user_id": "u-t"})
    hass.states.async_set("person.alex", "not_home", {"friendly_name": "alex", "user_id": "u-b"})
    entry, _ = await setup(hass, {})
    hass.config_entries.async_update_entry(entry, options={
        **entry.options, "not_people": ["person.tablet"]})
    await hass.async_block_till_done()
    assert {p.entity_id for p in real_people(hass)} == {"person.morgan", "person.alex"}
    assert "The occupants are Alex and Morgan." in persona(hass)
    assert "- Alex: away" in house_state(hass)
    assert "Tablet" not in house_state(hass)


async def test_a_new_roommate_counts_at_once(home: Home) -> None:
    from custom_components.glados.people import real_people
    hass = home.hass
    entry, _ = await setup(hass, {"not_people": ["person.tablet"]})
    add_person(home, "kim", "Office")
    assert "person.kim" in {p.entity_id for p in real_people(hass)}


async def test_entities_of_someone_who_left_go(home: Home) -> None:
    hass = home.hass
    hass.states.async_set("person.guest", "unknown", {"friendly_name": "Guest", "user_id": "u-guest"})
    entry, _ = await setup(hass, {})
    reg = er.async_get(hass)
    assert reg.async_get_entity_id("number", "glados", "sleep_goal_person.guest")
    hass.config_entries.async_update_entry(entry, options={**entry.options,
                                                           "not_people": ["person.guest"]})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get_entity_id("number", "glados", "sleep_goal_person.guest") is None
    assert reg.async_get_entity_id("number", "glados", "sleep_goal_person.morgan")


async def test_household_notices_per_person(home: Home) -> None:
    """Pushes about the house: always, only when home, or never, per person."""
    from pytest_homeassistant_custom_component.common import async_mock_service

    from custom_components.glados.openings import Openings
    from custom_components.glados.people import household_people, phones
    from custom_components.glados.safety import Safety
    hass = home.hass
    kim = add_person(home, "kim", "Office")
    entry, _ = await setup(hass, {})

    def told() -> set[str]:
        return {p.entity_id for p in household_people(hass)}

    async def choose(option: str) -> None:
        select = er.async_get(hass).async_get_entity_id("select", "glados", f"household_notices_{kim}")
        await hass.services.async_call("select", "select_option",
                                       {"entity_id": select, "option": option}, blocking=True)

    assert told() == {"person.morgan", kim}  # nothing chosen: as before
    await choose("When home")
    assert kim in told()
    attrs = hass.states.get(kim).attributes
    for away in ("not_home", "unknown"):
        hass.states.async_set(kim, away, attrs)
        assert told() == {"person.morgan"}
    hass.states.async_set(kim, "home", attrs)
    await choose("Never")
    assert told() == {"person.morgan"}

    kims, morgans = (phones(hass, _person(hass, p)) for p in (kim, "person.morgan"))
    assert kims and morgans
    pushed = async_mock_service(hass, "notify", "send_message")
    hass.states.async_set("binary_sensor.fridge", "on", {"friendly_name": "Fridge"})
    await Openings(hass, entry.runtime_data)._push(hass.states.get("binary_sensor.fridge"), 10)
    assert pushed[-1].data["entity_id"] == morgans
    # Danger ignores the choice.
    assert set(kims) <= set(Safety(hass, entry.runtime_data)._everyone_phones())
