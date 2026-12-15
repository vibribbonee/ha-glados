"""Person profiles, read live from the person entity, never required."""

from __future__ import annotations

from homeassistant.core import Context
from homeassistant.helpers import llm

from custom_components.glados.bedtime import bedtime_for
from custom_components.glados.people import all_people, phones, pronoun, resolve_person
from custom_components.glados.setpieces import birthday_notice

from .conftest import NOW, Home
from .sim import setup

PROFILE = {
    "preferred_name": "Robin", "nicknames": ["Morgan", "Robbie"], "pronouns": "he/him",
    "pronoun_subject": "he", "pronoun_object": "him", "pronoun_possessive": "his",
    "pronoun_possessive_pronoun": "his", "pronoun_reflexive": "himself",
    "diet": ["vegetarian"], "allergies": ["peanuts"], "wake_time": "08:00:00",
    "preferred_temperature": 20.5, "notify_entity": "notify.telegram_robin",
}


def _morgan(hass):
    return next(p for p in all_people(hass) if p.entity_id == "person.morgan")


async def test_without_a_profile_nothing_changes(home: Home) -> None:
    hass = home.hass
    morgan = _morgan(hass)
    assert morgan.name.lower() == "morgan" and pronoun(morgan) == "them"
    assert phones(hass, morgan) == ["notify.pixel_9a"]


async def test_with_a_profile(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    attrs = dict(hass.states.get("person.morgan").attributes)
    hass.states.async_set("person.morgan", "home", {**attrs, **PROFILE})
    hass.states.async_set("notify.telegram_robin", "unknown")
    entry, _ = await setup(hass, {"sleep_goal_hours": 8, "usual_bedtime": "00:30:00"})
    morgan = _morgan(hass)
    assert morgan.name == "Robin" and pronoun(morgan) == "him"
    assert resolve_person(hass, "robbie") == morgan and resolve_person(hass, "morgan") == morgan
    assert phones(hass, morgan)[0] == "notify.telegram_robin"
    # No phone alarm: bedtime counts back from the profile's wake time.
    bt = bedtime_for(hass, entry.options, morgan)
    assert bt.target.strftime("%H:%M") == "00:00"
    import random
    lines = {birthday_notice(["Robin"], rng=random.Random(i), them="him") for i in range(20)}
    assert any("congratulate him" in line for line in lines)
    ctx = llm.LLMContext(platform="t", context=Context(), language="en",
                         assistant="conversation", device_id=None)
    prompt = (await llm.async_get_api(hass, "glados", ctx)).api_prompt
    assert "Robin: he/him; diet vegetarian; allergic to peanuts." in prompt


async def test_lives_here_from_the_profile(home: Home) -> None:
    from custom_components.glados.people import real_people
    hass = home.hass
    hass.states.async_set("person.guest", "unknown", {"friendly_name": "Guest", "user_id": "u", "lives_here": False})
    hass.states.async_set("person.kim", "not_home", {"friendly_name": "Kim", "lives_here": True})
    found = {p.entity_id for p in real_people(hass)}
    assert "person.kim" in found and "person.guest" not in found


async def test_a_renamed_person_keeps_their_memories(home: Home) -> None:
    from homeassistant.helpers import entity_registry as er
    hass = home.hass
    entry, _ = await setup(hass, {})
    memory = entry.runtime_data.memory
    memory.set("sleep log person.morgan", "[]")
    reg = er.async_get(hass)
    assert reg.async_get_entity_id("number", "glados", "sleep_goal_person.morgan")
    attrs = dict(hass.states.get("person.morgan").attributes)
    hass.states.async_remove("person.morgan")
    hass.states.async_set("person.robin", "home", attrs)
    hass.bus.async_fire(er.EVENT_ENTITY_REGISTRY_UPDATED, {
        "action": "update", "entity_id": "person.robin", "old_entity_id": "person.morgan",
        "changes": {"entity_id": "person.morgan"}})
    await hass.async_block_till_done()
    assert memory.get("sleep log person.robin") == "[]"
    assert memory.get("sleep log person.morgan") is None
    assert reg.async_get_entity_id("number", "glados", "sleep_goal_person.robin")
