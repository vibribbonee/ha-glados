"""The add-on interface: tools, instructions and jobs from other integrations."""

from __future__ import annotations

from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
import probatio as p

from custom_components.glados.addon import (
    Addon,
    AnnounceRequest,
    GladosTool,
    async_announce,
    async_register_addon,
    glados_data,
    registered_addons,
)
from custom_components.glados.const import DOMAIN

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from .conftest import Home


class NextTrain(GladosTool):
    name = "next_train"
    description = "When the next train leaves."
    parameters = p.Schema({})

    async def run(self, hass, args, llm_context):
        return llm.ToolResult(data={"departs": "08:12"})


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS", options={"chat_agent": "conversation.x"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _ctx() -> llm.LLMContext:
    return llm.LLMContext(platform="t", context=Context(), language="en",
                          assistant="conversation", device_id=None)


async def test_addon_tools_prompt_and_job(home: Home) -> None:
    hass = home.hass
    events: list[str] = []

    @callback
    def start(hass: HomeAssistant, data) -> callback:
        events.append("start")
        return lambda: events.append("stop")

    trains = Addon(domain="glados_trains", name="Trains",
                   tools=lambda data: [NextTrain(data)],
                   prompt=lambda hass: "For trains, use next_train.", start=start)
    remove = async_register_addon(hass, trains)  # before GLaDOS is loaded
    assert events == []
    entry = await _setup(hass)
    assert events == ["start"]  # started with her

    api = await llm.async_get_api(hass, DOMAIN, _ctx())
    [tool] = [t for t in api.tools if t.name == "next_train"]
    assert tool.integration == "glados_trains"
    assert "For trains, use next_train." in api.api_prompt
    result = await api.async_call_tool(llm.ToolInput(tool_name="next_train", tool_args={}))
    assert result.data == {"departs": "08:12"}

    remove()
    assert events == ["start", "stop"] and registered_addons(hass) == []
    api = await llm.async_get_api(hass, DOMAIN, _ctx())
    assert not [t for t in api.tools if t.name == "next_train"]

    # Registered while she runs: started at once; stopped when she unloads.
    async_register_addon(hass, trains)
    assert events[-1] == "start"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert events[-1] == "stop" and glados_data(hass) is None


async def test_addon_can_announce(home: Home) -> None:
    hass = home.hass
    assert (await async_announce(hass, AnnounceRequest(facts="x")))["spoken"] is False
    await _setup(hass)
    calls = async_mock_service(hass, "assist_satellite", "announce")
    result = await async_announce(
        hass, AnnounceRequest(facts="Train in ten.", voice="announcer", ignore_schedule=True)
    )
    assert result["spoken"] and calls[0].data["entity_id"] == "assist_satellite.puck_3"


async def test_addon_facts_in_the_briefing(home: Home) -> None:
    from homeassistant.core import SupportsResponse
    from custom_components.glados.briefing import async_facts
    hass = home.hass
    entry = await _setup(hass)
    async_mock_service(hass, "calendar", "get_events", supports_response=SupportsResponse.ONLY,
                       response={})

    def broken(hass, morning):
        raise RuntimeError("offline")

    async_register_addon(hass, Addon(domain="glados_trains", name="Trains", briefing=lambda h, m: [
        "Replacement buses run between Hoogkarspel and Hoorn today." if m else
        "Replacement buses are running on the train line now."]))
    async_register_addon(hass, Addon(domain="glados_broken", name="Broken", briefing=broken))
    morning = await async_facts(hass, entry.options, morning=True)
    night = await async_facts(hass, entry.options)
    assert "Replacement buses run between Hoogkarspel and Hoorn today." in morning
    assert "Replacement buses are running on the train line now." in night


async def test_an_addon_can_be_switched_off(home: Home) -> None:
    hass = home.hass
    events: list[str] = []

    @callback
    def start(hass: HomeAssistant, data) -> callback:
        events.append("start")
        return lambda: events.append("stop")

    async_register_addon(hass, Addon(
        domain="glados_trains", name="Trains", tools=lambda data: [NextTrain(data)],
        prompt=lambda hass: "For trains, use next_train.", start=start,
        briefing=lambda h, m: ["Buses today."]))
    await _setup(hass)
    switch = next(s.entity_id for s in hass.states.async_all("switch") if "trains" in s.entity_id)
    assert hass.states.get(switch).state == "on" and events == ["start"]

    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)
    api = await llm.async_get_api(hass, DOMAIN, _ctx())
    assert "next_train" not in {t.name for t in api.tools}
    assert "next_train" not in api.api_prompt
    assert events == ["start", "stop"]
    from custom_components.glados.addon import addon_briefing
    assert addon_briefing(hass, True) == []

    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    api = await llm.async_get_api(hass, DOMAIN, _ctx())
    assert "next_train" in {t.name for t in api.tools} and events[-1] == "start"


async def test_an_addon_installed_later_gets_its_switch(home: Home) -> None:
    hass = home.hass
    await _setup(hass)
    async_register_addon(hass, Addon(domain="glados_parcels", name="Parcels"))
    await hass.async_block_till_done()
    assert any("parcels" in s.entity_id for s in hass.states.async_all("switch"))


async def test_a_module_can_give_profiles(home) -> None:
    """Pronouns, a bedtime and a birthday from a module: filling in what the person
    entity leaves out, never overriding what it says."""
    from datetime import date
    from custom_components.glados.addon import Addon, async_register_addon
    from custom_components.glados.people import person_birthday, profile, real_people
    from .sim import setup
    hass = home.hass
    await setup(hass, {})
    state = hass.states.get("person.morgan")
    hass.states.async_set("person.morgan", state.state, {**state.attributes, "bedtime": "22:30"})
    remove = async_register_addon(hass, Addon(domain="profiles_test", name="Profiles", profile=lambda h, pid: {
        "pronoun_subject": "they", "pronoun_object": "them", "pronoun_possessive": "their",
        "pronoun_reflexive": "themself", "bedtime": "01:00", "birthday": "1990-04-02"} if pid == "person.morgan" else {}))
    morgan = next(p for p in real_people(hass) if p.entity_id == "person.morgan")
    assert morgan.pronouns[0] == "they"
    assert profile(hass, morgan, "bedtime") == "22:30"  # the entity's own answer stays
    assert person_birthday(hass, morgan) == date(1990, 4, 2)
    remove()
    assert person_birthday(hass, morgan) is None


async def test_switches_of_gone_cores_are_removed(home: Home) -> None:
    """A former core's switch goes; a present one's stays."""
    from homeassistant.helpers import entity_registry as er
    from custom_components.glados.switch import _drop_gone_switches
    hass = home.hass
    entry = await _setup(hass)
    async_register_addon(hass, Addon(domain="glados_trains", name="Trains"))
    await hass.async_block_till_done()
    reg = er.async_get(hass)
    old = reg.async_get_or_create("switch", DOMAIN, f"{entry.entry_id}_addon_parcels",
                                  config_entry=entry, suggested_object_id="glados_add_on_parcels")
    _drop_gone_switches(hass, entry)
    assert reg.async_get(old.entity_id) is None
    assert any(e.unique_id == f"{entry.entry_id}_addon_glados_trains"
               for e in er.async_entries_for_config_entry(reg, entry.entry_id))
