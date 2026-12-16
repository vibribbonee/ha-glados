"""Her page: the overview it shows, and the switches it flips."""

from __future__ import annotations

from homeassistant.components import websocket_api
from homeassistant.setup import async_setup_component

from custom_components.glados.addon import Addon, addon_enabled, async_register_addon
from custom_components.glados.announce import AnnounceRequest
from custom_components.glados.panel import _register_commands, overview

from .conftest import Home
from .sim import setup


async def test_the_overview(home: Home) -> None:
    hass = home.hass
    entry, _ = await setup(hass, {})
    await entry.runtime_data.announcer.async_announce(
        AnnounceRequest(facts="Notice. A test.", voice="announcer", area=home.bedroom))
    seen = overview(hass)
    assert seen["loaded"] and seen["history"] and seen["history"][0]["time"]
    assert [r["name"] for r in seen["rooms"]] == ["Bedroom", "Office"]
    assert seen["rooms"][0]["temperature"] == "18°C"
    assert {p["name"] for p in seen["people"]} == {"morgan"}
    assert seen["modules"] == []  # no built-in modules: all come from the marketplace
    assert not seen["brain_down"]


async def test_switches_from_the_page(home: Home, hass_ws_client) -> None:
    hass = home.hass
    await setup(hass, {})
    assert await async_setup_component(hass, "websocket_api", {})
    _register_commands(hass)
    async_register_addon(hass, Addon(domain="vacuum_addon", name="Vacuum"))
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "glados/module", "domain": "vacuum_addon", "on": False})
    reply = await client.receive_json()
    assert reply["success"] and reply["result"] == {"domain": "vacuum_addon", "on": False}
    assert not addon_enabled(hass, "vacuum_addon")
    await client.send_json_auto_id({"type": "glados/overview"})
    reply = await client.receive_json()
    assert any(m["domain"] == "vacuum_addon" and m["kind"] == "add-on" and not m["on"]
               for m in reply["result"]["modules"])
    await client.send_json_auto_id({"type": "glados/habit", "entity_id": "light.desk", "action": "forget"})
    assert (await client.receive_json())["success"]


async def test_no_page_without_the_frontend(home: Home) -> None:
    from custom_components.glados.panel import async_setup_panel
    assert await async_setup_panel(home.hass, {"panel": True}) is False
    assert websocket_api  # imported for the commands' module


async def test_settings_on_the_page(home: Home) -> None:
    import pytest
    import voluptuous as vol
    from custom_components.glados.panel import save_section, settings_form
    hass = home.hass
    entry, _ = await setup(hass, {})
    form = settings_form(hass)
    names = [s["name"] for s in form["sections"]]
    assert names == ["brain", "voices", "warnings", "initiative", "days", "nights"]
    days = next(s for s in form["sections"] if s["name"] == "days")
    heads_up = next(f for f in days["fields"] if f["key"] == "leave_heads_up_minutes")
    assert heads_up["kind"] == "number" and heads_up["value"] == 15 and heads_up["label"]
    character = next(f for s in form["sections"] for f in s["fields"] if f["key"] == "character")
    assert {"value": "ship", "label": character["config"]["options"][1]["label"]} in character["config"]["options"]
    values = {f["key"]: f["value"] for f in days["fields"]}
    save_section(hass, "days", {**values, "leave_heads_up_minutes": 20})
    await hass.async_block_till_done()
    assert entry.options["leave_heads_up_minutes"] == 20
    assert entry.options["chat_agent"]  # other sections untouched
    with pytest.raises(vol.Invalid):
        save_section(hass, "days", {**values, "leave_heads_up_minutes": 999})


async def test_the_permanent_file_on_the_page(home: Home, hass_ws_client) -> None:
    """Notes show under the person they name, and can be added and removed."""
    hass = home.hass
    await setup(hass, {})
    assert await async_setup_component(hass, "websocket_api", {})
    _register_commands(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "glados/note", "add": "Morgan is allergic to nuts"})
    reply = await client.receive_json()
    [note] = reply["result"]["file"]
    seen = overview(hass)
    assert seen["people"][0]["notes"] == [note]
    assert seen["file"] == []  # on Morgan's own screen, not in the general list too
    await client.send_json_auto_id({"type": "glados/note", "remove": note["key"]})
    assert (await client.receive_json())["result"]["file"] == []


async def test_settings_per_person_and_for_the_house(home: Home) -> None:
    """What lives in her entities can be set on her page; own helpers win."""
    from homeassistant.helpers import entity_registry as er, label_registry as lr
    hass = home.hass
    home.entity("switch.soldering_iron", "off", friendly_name="Soldering iron")
    label = lr.async_get(hass).async_create("glados_fire_risk")
    er.async_get(hass).async_update_entity("switch.soldering_iron", labels={label.label_id})
    hass.states.async_set("input_number.morning_routine_morgan", "50", {"min": 0, "max": 90, "step": 5})
    await setup(hass, {})
    await hass.async_block_till_done()

    def shown() -> dict:
        seen = overview(hass)
        [morgan] = seen["people"]
        return {c["label"]: c for c in [*morgan["settings"], *seen["house_settings"]]}

    controls = shown()
    assert list(controls) == ["Household notices", "Sleep goal", "Usual bedtime", "Morning routine", "Leaves home",
                              "Quiet mode", "Soldering iron: may stay on for", "Soldering iron: and then"]
    assert controls["Household notices"]["options"] == ["Always", "When home", "Never"]
    assert controls["Morning routine"]["entity_id"] == "input_number.morning_routine_morgan"
    assert controls["Morning routine"]["kind"] == "number"
    assert controls["Leaves home"]["value"] == "" and controls["Usual bedtime"]["value"] == ""
    # The same calls the page makes.
    for label_, service, data in (
        ("Household notices", "select_option", {"option": "Never"}),
        ("Usual bedtime", "set_value", {"time": "23:30"}),
        ("Leaves home", "set_value", {"datetime": "2030-05-01 08:15:00"}),
        ("Quiet mode", "turn_on", {}),
    ):
        entity_id = controls[label_]["entity_id"]
        await hass.services.async_call(entity_id.split(".")[0], service, {"entity_id": entity_id, **data}, blocking=True)
    controls = shown()
    assert controls["Household notices"]["value"] == "Never" and controls["Quiet mode"]["value"] == "on"
    assert controls["Usual bedtime"]["value"].startswith("23:30")
    assert controls["Leaves home"]["value"] == "2030-05-01T08:15"
    leave = controls["Leaves home"]["entity_id"]
    await hass.services.async_call("datetime", "set_value",
                                   {"entity_id": leave, "datetime": "2000-01-01 00:00:00"}, blocking=True)
    assert shown()["Leaves home"]["value"] == ""


async def test_notes_go_to_the_person_they_are_about(home: Home, hass_ws_client) -> None:
    hass = home.hass
    state = hass.states.get("person.morgan")
    hass.states.async_set("person.morgan", state.state, {**state.attributes, "nicknames": ["Momo"]})
    await setup(hass, {})
    assert await async_setup_component(hass, "websocket_api", {})
    _register_commands(hass)
    client = await hass_ws_client(hass)
    for message, theirs, general in (
        ({"add": "is vegetarian", "person": "person.morgan"}, ["morgan: is vegetarian"], []),  # their own screen
        ({"add": "Morgan likes tea", "person": "person.morgan"}, ["Morgan likes tea"], []),  # names them already
        ({"add": "Momo plays chess"}, ["Momo plays chess"], []),  # the general list, by nickname
        ({"add": "The spare key is in the shed"}, [], ["The spare key is in the shed"]),
    ):
        await client.send_json_auto_id({"type": "glados/note", **message})
        [note] = (await client.receive_json())["result"]["file"]
        seen = overview(hass)
        assert [n["note"] for n in seen["people"][0]["notes"]] == theirs
        assert [n["note"] for n in seen["file"]] == general
        await client.send_json_auto_id({"type": "glados/note", "remove": note["key"]})
        assert (await client.receive_json())["result"]["file"] == []
