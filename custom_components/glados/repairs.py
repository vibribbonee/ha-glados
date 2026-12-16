"""Repairs she can fix herself.

Two personas: her character is sent with every request ("Add her personality"), but
the chat agent may also carry its own GLaDOS prompt, from before or set up by hand.
With both, the model gets two characters that disagree; with only the agent's own, her
rationed memories, her capabilities and her rules never reach it. She notices, and
the fix is one click: her character on, the agent's own character prompt cleared. The
old prompt is kept in her memory, so nothing is lost.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from .const import CONF_CHAT_AGENT, CONF_PERSONALITY, DOMAIN

ISSUE = "two_personas"
KEPT = "agent prompt before"  # her memory key for the agent's old prompt
WHO = ("glados", "aperture")  # an agent prompt that plays her


def agent_subentry(hass: HomeAssistant, agent: str) -> tuple[ConfigEntry, ConfigSubentry] | None:
    """The config subentry behind a chat agent entity (Ollama, OpenAI, …), if it has one."""
    item = er.async_get(hass).async_get(agent) if agent else None
    if not item or not item.config_entry_id or not item.config_subentry_id:
        return None
    entry = hass.config_entries.async_get_entry(item.config_entry_id)
    sub = entry.subentries.get(item.config_subentry_id) if entry else None
    return (entry, sub) if entry and sub else None


def own_character(hass: HomeAssistant, agent: str) -> str:
    """The agent's own prompt, when it plays GLaDOS."""
    found = agent_subentry(hass, agent)
    prompt = str(found[1].data.get("prompt") or "") if found else ""
    return prompt if any(w in prompt.lower() for w in WHO) else ""


def async_check(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Raise or clear the two-personas repair. True when raised."""
    if own_character(hass, entry.options.get(CONF_CHAT_AGENT, "")):
        ir.async_create_issue(
            hass, DOMAIN, ISSUE, is_fixable=True, is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="two_personas_on" if entry.options.get(CONF_PERSONALITY, True) else "two_personas_off",
            data={"entry_id": entry.entry_id})
        return True
    ir.async_delete_issue(hass, DOMAIN, ISSUE)
    return False


class TwoPersonas(RepairsFlow):
    """Her character on, the agent's own character prompt cleared (and kept)."""

    def __init__(self, entry_id: str) -> None:
        self._entry_id = entry_id

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        if user_input is None:
            return self.async_show_form(step_id="confirm", data_schema=vol.Schema({}))
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None:
            return self.async_abort(reason="gone")
        found = agent_subentry(self.hass, entry.options.get(CONF_CHAT_AGENT, ""))
        if found:
            agent_entry, sub = found
            old = str(sub.data.get("prompt") or "")
            if entry.runtime_data and old:
                entry.runtime_data.memory.set(KEPT, old)
            self.hass.config_entries.async_update_subentry(
                agent_entry, sub, data={**sub.data, "prompt": ""})
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE)
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_PERSONALITY: True})
        return self.async_create_entry(data={})


async def async_create_fix_flow(hass: HomeAssistant, issue_id: str,
                                data: dict[str, Any] | None) -> RepairsFlow:
    return TwoPersonas(str((data or {}).get("entry_id", "")))
