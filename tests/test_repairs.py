"""Two personas: noticed, and fixed in one click with the old prompt kept."""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.glados.const import DOMAIN
from custom_components.glados.repairs import ISSUE, KEPT, TwoPersonas, async_check

from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import Home


async def _agent(hass, prompt: str) -> tuple[MockConfigEntry, str]:
    agent = MockConfigEntry(domain="ollama", title="Ollama", subentries_data=[ConfigSubentryData(
        data={"model": "glados", "prompt": prompt}, subentry_type="conversation",
        title="GLaDOS", unique_id=None)])
    agent.add_to_hass(hass)
    sub = next(iter(agent.subentries.values()))
    item = er.async_get(hass).async_get_or_create(
        "conversation", "ollama", "agent1", config_entry=agent, config_subentry_id=sub.subentry_id)
    return agent, item.entity_id


async def test_two_personas(home: Home) -> None:
    hass = home.hass
    assert await async_setup_component(hass, "homeassistant", {})
    agent, entity_id = await _agent(hass, "You are GLaDOS from Aperture Science. Be mean.")
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS",
                            options={"chat_agent": entity_id, "personality": False})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert async_check(hass, entry)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)
    assert issue and issue.translation_key == "two_personas_off"
    flow = TwoPersonas(entry.entry_id)
    flow.hass = hass
    await flow.async_step_confirm({})
    await hass.async_block_till_done()
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert entry.options["personality"] is True
    assert next(iter(agent.subentries.values())).data["prompt"] == ""
    assert "Be mean" in entry.runtime_data.memory.get(KEPT)
    assert not async_check(hass, entry)


async def test_a_plain_agent_prompt_is_fine(home: Home) -> None:
    hass = home.hass
    _, entity_id = await _agent(hass, "Answer briefly.")
    entry = MockConfigEntry(domain=DOMAIN, options={"chat_agent": entity_id})
    entry.add_to_hass(hass)
    assert not async_check(hass, entry)
