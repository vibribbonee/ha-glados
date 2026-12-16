"""Her brains, in order: the chat agent, then the backups, then Home Assistant's own.

A home may have more than one conversation agent: a local Ollama model, a cloud one
(OpenAI, Gemini, Anthropic), another Ollama server. When the main one is down (a
laptop asleep, a server off, a key run out), she goes on with the next, in the order
set under "Backup chat agents", without anyone noticing more than a moment.

When the main one fails twice in a row, her main systems count as down (the Announcer
says so, voices_backup.py) until it answers again.

An agent that failed is skipped for five minutes, and longer each time it fails again
(an hour at most), so the next request doesn't wait for it; after that it is tried
again, briefly, and used again as soon as it answers.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_BACKUP_AGENTS, CONF_CHAT_AGENT

DOWN_FOR = timedelta(minutes=5)  # after a failure; twice as long after each next one
DOWN_MOST = timedelta(hours=1)
HEALTH = "glados_agent_health"  # hass.data: agent -> down until
FAILS = "glados_agent_fails"  # hass.data: agent -> failures in a row
TRYING = "glados_agents_tried_out"  # hass.data: the agents being tried right now
PATIENCE = 12  # seconds for the first word, while another agent is ready to answer
LESS_PATIENCE = 6  # the same, for one that failed last time
ALONE = 25  # for the first word when there is nobody else to ask
SPOKEN_LIMIT = 25  # for everything, all agents together: a satellite gives up after about 30
TYPED_LIMIT = 60


def patience(hass: HomeAssistant, agent: str, others: bool) -> int:
    """How long this agent gets to say its first word."""
    if not others:
        return ALONE
    return LESS_PATIENCE if hass.data.get(FAILS, {}).get(agent) else PATIENCE


def trying(hass: HomeAssistant, agent: str, now: bool) -> None:
    """It is being tried out (warmup.py): not for people's questions until that is over."""
    (hass.data.setdefault(TRYING, set()).add if now else hass.data.setdefault(TRYING, set()).discard)(agent)


def to_try_again(hass: HomeAssistant, agent: str) -> bool:
    """It failed before, and its time away is over."""
    return bool(hass.data.get(FAILS, {}).get(agent)) and dt_util.now() >= hass.data.get(HEALTH, {}).get(
        agent, dt_util.now())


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
    if agent in hass.data.get(TRYING, ()):
        return False
    until = hass.data.get(HEALTH, {}).get(agent)
    return until is None or dt_util.now() >= until


def failed(hass: HomeAssistant, agent: str) -> None:
    fails = hass.data.setdefault(FAILS, {})
    fails[agent] = fails.get(agent, 0) + 1
    away = min(DOWN_FOR * 2 ** (fails[agent] - 1), DOWN_MOST) if fails[agent] < 10 else DOWN_MOST
    hass.data.setdefault(HEALTH, {})[agent] = dt_util.now() + away


def worked(hass: HomeAssistant, agent: str) -> None:
    hass.data.setdefault(HEALTH, {}).pop(agent, None)
    hass.data.setdefault(FAILS, {}).pop(agent, None)


def down(hass: HomeAssistant) -> dict[str, datetime]:
    """The agents skipped right now, and until when (for diagnostics)."""
    now = dt_util.now()
    return {a: t for a, t in hass.data.get(HEALTH, {}).items() if t > now}


def _is_glados(hass: HomeAssistant, agent: str) -> bool:
    from homeassistant.helpers import entity_registry as er
    entry = er.async_get(hass).async_get(agent)
    return entry is not None and entry.platform == "glados"


BRAIN_DOWN = "brain down"  # memory: {"since": iso, "fails": n} while the main agent fails
DOWN_AFTER = 2  # failures in a row: one timeout is not an outage


def note_main(memory: Any, worked: bool) -> None:
    """The main chat agent answered, or failed, just now."""
    if worked:
        memory.forget(BRAIN_DOWN)
        return
    import json
    known = json.loads(memory.get(BRAIN_DOWN) or "null") or {"since": dt_util.now().isoformat(), "fails": 0}
    memory.set(BRAIN_DOWN, json.dumps({**known, "fails": known["fails"] + 1}))


def main_down(memory: Any) -> bool:
    """Her main chat agent has failed more than once since it last answered."""
    import json
    known = json.loads(memory.get(BRAIN_DOWN) or "null")
    return bool(known) and known["fails"] >= DOWN_AFTER
