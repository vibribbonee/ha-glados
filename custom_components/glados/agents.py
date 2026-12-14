"""Her brains, in order: the chat agent, then the backups, then Home Assistant's own.

A home may have more than one conversation agent: a local Ollama model, a cloud one
(OpenAI, Gemini, Anthropic), another Ollama server. When the main one is down (a
laptop asleep, a server off, a key run out), she goes on with the next, in the order
set under "Backup chat agents", without anyone noticing more than a moment.

An agent that failed is skipped for a few minutes, so the next request doesn't wait
for it again; after that it is tried again, and used again as soon as it answers.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_BACKUP_AGENTS, CONF_CHAT_AGENT

DOWN_FOR = timedelta(minutes=5)
HEALTH = "glados_agent_health"  # hass.data: agent -> down until


def chain(hass: HomeAssistant, options: dict[str, Any], first: str = "") -> list[str]:
    """The agents to try, in order, never GLaDOS herself. One that is down right now
    goes to the end: still tried as a last resort, after the ones that are up."""
    wanted = [first or str(options.get(CONF_CHAT_AGENT) or "")]
    wanted += [a for a in (options.get(CONF_BACKUP_AGENTS) or []) if isinstance(a, str)]
    agents: list[str] = []
    for agent in wanted:
        if agent and agent not in agents and not _is_glados(hass, agent):
            agents.append(agent)
    healthy = [a for a in agents if usable(hass, a)]
    return healthy + [a for a in agents if a not in healthy]


def usable(hass: HomeAssistant, agent: str) -> bool:
    state = hass.states.get(agent)
    if state is not None and state.state == "unavailable":
        return False
    until = hass.data.get(HEALTH, {}).get(agent)
    return until is None or dt_util.now() >= until


def failed(hass: HomeAssistant, agent: str) -> None:
    hass.data.setdefault(HEALTH, {})[agent] = dt_util.now() + DOWN_FOR


def worked(hass: HomeAssistant, agent: str) -> None:
    hass.data.setdefault(HEALTH, {}).pop(agent, None)


def down(hass: HomeAssistant) -> dict[str, datetime]:
    """The agents skipped right now, and until when (for diagnostics)."""
    now = dt_util.now()
    return {a: t for a, t in hass.data.get(HEALTH, {}).items() if t > now}


def _is_glados(hass: HomeAssistant, agent: str) -> bool:
    from homeassistant.helpers import entity_registry as er
    entry = er.async_get(hass).async_get(agent)
    return entry is not None and entry.platform == "glados"
