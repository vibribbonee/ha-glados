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
    assert {p["name"] for p in seen["people"]} == {"nico"}
    assert any(m["domain"] == "trains" and not m["available"] for m in seen["modules"])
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
