"""A local model reads her character before anyone asks, and shows it is quick enough.

The first question to a model on your own computer is slow: it has to read everything
first. And a computer that is busy, or saving power, can be too slow to talk to at all.
So when a local agent (Ollama) appears, and again each time she had given up on it,
she asks it something small herself, while her backup answers the people. It reads what
never changes, keeps it, and is timed. Quick enough: it answers from then on. Too
slow: the backup stays, and nobody waited for it.

The trial answer is cut off after a few words and can't use a tool. Cloud agents are
never tried this way: they have nothing to warm up, and every question costs money.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
from time import monotonic
from typing import TYPE_CHECKING, Any

from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import chat_session, entity_registry as er

from . import agents

if TYPE_CHECKING:
    from .conversation import GladosAgent

_LOGGER = logging.getLogger(__name__)
LOCAL = {"ollama"}  # integrations whose models run at home
QUESTION = "Say in two short sentences, without using any tool, that you are awake."
READING = 300  # seconds it may take to read everything the first time
ENOUGH = 60  # characters: then its speed is known
ANSWER = 160  # characters in a usual answer


class Enough(Exception):
    """Seen enough of the trial answer."""


@dataclass
class _Trial:
    """Listens to a trial answer: when it began, how fast it writes."""

    asked: float = field(default_factory=monotonic)
    heard: float | None = None  # the first piece of anything
    began: float | None = None  # the first word
    chars: int = 0

    def __call__(self, chat_log: Any, delta: dict) -> None:
        self.heard = self.heard or monotonic()
        if delta.get("tool_calls"):
            raise Enough  # before it runs: never a real action
        chat_log.llm_api = None  # and none after this either
        content = delta.get("content") or ""
        if content and self.began is None:
            self.began = monotonic()
        self.chars += len(content)
        if self.chars >= ENOUGH:
            raise Enough

    def usual_answer(self) -> float | None:
        """Seconds a usual answer would take; None when it wrote nothing."""
        if self.heard is None:
            return None
        if self.began is None:  # it reached for a tool: it can read, and that is most of it
            return self.heard - self.asked
        writing = (monotonic() - self.began) / max(self.chars, 1) * ANSWER
        return self.began - self.asked + writing


def is_local(hass: HomeAssistant, agent: str) -> bool:
    entry = er.async_get(hass).async_get(agent)
    return entry is not None and entry.platform in LOCAL


class WarmUp:
    """Tries the local agents when they appear, and when it is time to try again."""

    def __init__(self, hass: HomeAssistant, entity: GladosAgent) -> None:
        self.hass = hass
        self.entity = entity
        self._warm: set[str] = set()  # tried since it appeared
        self._task: asyncio.Task | None = None

    def tick(self) -> None:
        """Every half minute: is there one to try?"""
        if self._task and not self._task.done():
            return
        for agent in agents.chain(self.hass, self.entity.options):
            if not is_local(self.hass, agent):
                continue
            state = self.hass.states.get(agent)
            if state is None or state.state == "unavailable":
                self._warm.discard(agent)  # its computer went: cold when it is back
                continue
            if agent in self._warm and not agents.to_try_again(self.hass, agent):
                continue
            self._task = self.entity.entry.async_create_background_task(
                self.hass, self.async_try(agent), f"glados warm-up {agent}")
            return

    async def async_try(self, agent: str) -> bool:
        """Let it read everything, then time a second, usual question."""
        self._warm.add(agent)
        agents.trying(self.hass, agent, True)
        took = None
        try:
            async with asyncio.timeout(READING):
                if await self._ask(agent) is not None:
                    took = await self._ask(agent)
        except Exception as err:  # noqa: BLE001 - it isn't there, or not well: the backup goes on
            _LOGGER.debug("Trying %s failed: %s", agent, err)
        finally:
            agents.trying(self.hass, agent, False)
        quick = took is not None and took <= agents.PATIENCE / 2
        if quick:
            agents.worked(self.hass, agent)
        else:
            agents.failed(self.hass, agent)
            _LOGGER.warning("Chat agent %s is too slow to talk to (%s); the backup answers for now", agent,
                            "no answer" if took is None else f"about {took:.0f}s for a usual answer")
        self.entity.note_main(agent, quick)
        return quick

    async def _ask(self, agent: str) -> float | None:
        trial = _Trial()
        # In a task: what the conversation leaves behind when it is cut off stays in there.
        await self.hass.async_create_background_task(self._talk(agent, trial), "glados trial question")
        return trial.usual_answer()

    async def _talk(self, agent: str, trial: _Trial) -> None:
        with (chat_session.async_get_chat_session(self.hass, None) as session,
              conversation.async_get_chat_log(self.hass, session, chat_log_delta_listener=trial)):
            question = conversation.ConversationInput(
                text=QUESTION, context=Context(), conversation_id=session.conversation_id, device_id=None,
                satellite_id=None, language=self.hass.config.language, agent_id=agent)
            try:
                await self.entity.async_ask(question, agent, look_up=False)
            except Exception:  # noqa: BLE001 - cut off, or it wanted a tool it didn't get
                if trial.heard is None:
                    raise
