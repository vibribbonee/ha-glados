"""Recipes: little rules made on her page. When, only if, say / push / run."""

from __future__ import annotations

from datetime import timedelta
import json

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from custom_components.glados import recipes as rc

from .conftest import NOW, Home
from .sim import setup


async def _house(home: Home, recipes: list[dict], monkeypatch):
    hass = home.hass
    entry, _ = await setup(hass, {})
    data = entry.runtime_data
    rc.save(data.memory, [rc.clean(r) for r in recipes])
    data.recipes.reload()
    said: list[str] = []

    async def announce(hass, request, context=None):
        said.append(request.facts)
        return {"spoken": True}

    monkeypatch.setattr("custom_components.glados.addon.async_announce", announce)
    return data, said


def test_a_recipe_needs_enough_to_work() -> None:
    with pytest.raises(ValueError):
        rc.clean({"name": "", "entity": "sensor.x", "say": "hi"})
    with pytest.raises(ValueError):
        rc.clean({"name": "Nothing to do", "entity": "sensor.x"})
    with pytest.raises(ValueError):
        rc.clean({"name": "No time", "trigger": "time", "say": "hi"})
    kept = rc.clean({"name": "Dryer", "entity": "sensor.dryer_power", "below": 5, "say": "Done.",
                     "run": ["lock.front_door", "script.x"], "nonsense": 1})
    assert kept["run"] == ["script.x"]  # a recipe never unlocks a door
    assert "nonsense" not in kept and kept["id"] and kept["on"]
    shared = json.loads(rc.shared(kept))
    assert "id" not in shared and shared["name"] == "Dryer"


async def test_the_dryer_is_done(home: Home, freezer, monkeypatch) -> None:
    """Power below 5 W for 2 minutes: said where people are, once per crossing."""
    hass = home.hass
    freezer.move_to(NOW)
    home.entity("sensor.dryer_power", "800", friendly_name="Dryer power", unit_of_measurement="W")
    data, said = await _house(home, [{"name": "Dryer done", "entity": "sensor.dryer_power", "below": 5,
                                      "for_minutes": 2, "say": "The laundry is dry."}], monkeypatch)
    hass.states.async_set("sensor.dryer_power", "2")
    await hass.async_block_till_done()
    assert said == []  # not for two minutes yet
    freezer.tick(timedelta(minutes=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert said == ["The laundry is dry."]
    hass.states.async_set("sensor.dryer_power", "1")  # still low: no new crossing
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert said == ["The laundry is dry."]


async def test_changed_back_in_time_is_nothing(home: Home, freezer, monkeypatch) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    home.entity("binary_sensor.fridge_door", "off", friendly_name="Fridge door")
    data, said = await _house(home, [{"name": "Fridge", "entity": "binary_sensor.fridge_door", "to": "on",
                                      "for_minutes": 3, "say": "The fridge is open."}], monkeypatch)
    hass.states.async_set("binary_sensor.fridge_door", "on")
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.fridge_door", "off")
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert said == []


async def test_a_tag_runs_a_script_and_ask_first_is_a_button(home: Home, monkeypatch) -> None:
    hass = home.hass
    home.entity("tag.shop", "2026-11-27T09:00:00+00:00", friendly_name="Shop")
    home.entity("script.print_list", "off", friendly_name="Print list")
    data, said = await _house(home, [{"name": "At the shop", "entity": "tag.shop", "run": ["script.print_list"]}],
                              monkeypatch)
    on = async_mock_service(hass, "homeassistant", "turn_on")
    hass.states.async_set("tag.shop", "2026-11-27T10:00:00+00:00")
    await hass.async_block_till_done()
    assert on, data.recipes.ran
    assert on[-1].data["entity_id"] == "script.print_list"
    # Ask first: nothing runs until the phone's button is pressed.
    recipe = rc.clean({"name": "Heat up", "entity": "tag.shop", "run": ["script.print_list"], "ask": True})
    result = await data.recipes.fire(recipe)
    assert result["asked"] == ["script.print_list"] and len(on) == 1


async def test_only_between_times_and_when_someone_is_home(home: Home, freezer, monkeypatch) -> None:
    freezer.move_to(NOW.replace(hour=23))
    data, said = await _house(home, [], monkeypatch)
    night = rc.clean({"name": "Night", "trigger": "time", "at": "23:00", "say": "Night.",
                      "after": "22:00", "before": "07:00"})
    day = rc.clean({"name": "Day", "trigger": "time", "at": "23:00", "say": "Day.",
                    "after": "08:00", "before": "20:00"})
    assert (await data.recipes.fire(night))["ran"]
    assert not (await data.recipes.fire(day))["ran"]
    assert said == ["Night."]


async def test_recipes_on_her_page(home: Home, hass_ws_client) -> None:
    hass = home.hass
    from homeassistant.setup import async_setup_component
    from custom_components.glados.panel import _register_commands
    await setup(hass, {})
    assert await async_setup_component(hass, "websocket_api", {})
    _register_commands(hass)
    home.entity("sensor.dryer_power", "800")
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "glados/recipes"})
    reply = await ws.receive_json()
    assert reply.get("success"), reply
    empty = reply["result"]
    assert empty["recipes"] == [] and any(f["name"] == "entity" for f in empty["schema"])
    await ws.send_json({"id": 2, "type": "glados/recipes",
                        "save": {"name": "Dryer", "entity": "sensor.dryer_power", "below": 5, "say": "Dry."}})
    saved = (await ws.receive_json())["result"]["recipes"]
    assert saved[0]["name"] == "Dryer" and saved[0]["shared"]
    await ws.send_json({"id": 3, "type": "glados/recipes", "paste": saved[0]["shared"]})
    assert len((await ws.receive_json())["result"]["recipes"]) == 2  # its own copy
    await ws.send_json({"id": 4, "type": "glados/recipes", "save": {"name": "Broken"}})
    assert not (await ws.receive_json())["success"]
    await ws.send_json({"id": 5, "type": "glados/recipes", "delete": saved[0]["id"]})
    assert len((await ws.receive_json())["result"]["recipes"]) == 1
