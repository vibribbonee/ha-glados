"""GLaDOS as a conversation agent: any chat agent, in her character, cleaned for speech.

Pick "GLaDOS" as the pipeline's conversation agent. Every sentence goes to the
chat agent set in the options (any LLM agent: Ollama, OpenAI, Google, Anthropic),
with its conversation id, device and satellite, so tools, history and timers
keep working. With "Add her personality" on, her persona travels along as the
extra system prompt. The spoken reply goes through the same cleanup as her
announcements: emoji, markdown, quotes, units and minus signs.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from homeassistant.components import conversation
from homeassistant.components.conversation import ConversationInput, ConversationResult
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import agents, request
from .announce import AnnounceRequest
from .const import (
    CONF_ANNOUNCER,
    CONF_ANNOUNCER_VOICE,
    CONF_CHAT_AGENT,
    CONF_HOME_TOWN,
    CONF_PERSONALITY,
    DEFAULTS,
    DOMAIN,
    VOICE_ANNOUNCER,
)
from .prompts import moment, persona
from .setpieces import offline_line
from .speech import clean_for_speech


_LOGGER = logging.getLogger(__name__)
LOCAL_AGENT = "conversation.home_assistant"


def _failed(result: ConversationResult, local_agent: bool = False) -> bool:
    """An error reply: the agent failed (or, locally, understood nothing)."""
    response = result.response
    if response.response_type != intent.IntentResponseType.ERROR:
        return False
    if local_agent:
        return True
    # The chat agent answering "I didn't understand" is still an answer.
    return response.error_code in (intent.IntentResponseErrorCode.UNKNOWN,
                                   intent.IntentResponseErrorCode.FAILED_TO_HANDLE)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the GLaDOS conversation agent."""
    async_add_entities([GladosAgent(entry)])


def clean_result(result: ConversationResult) -> ConversationResult:
    """Clean the spoken part of a reply in place."""
    speech = result.response.speech.get("plain", {}).get("speech")
    if speech:
        result.response.async_set_speech(clean_for_speech(speech))
    return result


class GladosAgent(conversation.ConversationEntity):
    """Passes each sentence to the chat agent and cleans the reply."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "GLaDOS",
            "manufacturer": "ha-glados",
            "model": "Facility intelligence",
            "entry_type": "service",
        }

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        """Whatever the chat agent speaks."""
        return "*"

    @property
    def options(self) -> dict:
        return {**DEFAULTS, **self._entry.options}

    def _error(self, user_input: ConversationInput, text: str) -> ConversationResult:
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_error(intent.IntentResponseErrorCode.UNKNOWN, text)
        return ConversationResult(response, user_input.conversation_id)

    def _instructions(self, user_input: ConversationInput, live: bool = True) -> str | None:
        opts = self.options
        parts = [
            persona(self.hass, str(opts[CONF_HOME_TOWN] or ""), opts, live) if opts[CONF_PERSONALITY] else "",
            user_input.extra_system_prompt or "",
        ]
        return "\n\n".join(p for p in parts if p) or None

    async def _ask(self, user_input: ConversationInput, brain: str) -> ConversationResult:
        """Ask one chat agent. One that has her tools gets the short way: a fixed part
        it can keep in memory, and what is true right now with the question."""
        apis = request.agent_apis(self.hass, brain)
        data = getattr(self._entry, "runtime_data", None)
        short = apis is not None and DOMAIN in apis and data is not None
        text, lines, asked, token = user_input.text, [], None, None
        if short:
            now, lines = moment(self.hass, self.options if self.options[CONF_PERSONALITY] else {"character": "plain"})
            lines += request.live_lines(self.hass, data, user_input.device_id, user_input.context)
            text = request.with_live(self.hass, user_input.conversation_id, text, now, lines)
            if user_input.language.lower().startswith("en"):  # she picks by English words
                asked = request.Asked(user_input.text, request.ASSIST in apis,
                                      request.kept_tools(self.hass, user_input.conversation_id))
            else:
                asked = request.Asked("", request.ASSIST in apis, everything=True)
            token = request.ASKED.set(asked)
        try:
            result = await conversation.async_converse(
                self.hass, text, user_input.conversation_id, user_input.context,
                language=user_input.language, agent_id=brain, device_id=user_input.device_id,
                satellite_id=user_input.satellite_id,
                extra_system_prompt=self._instructions(user_input, live=not short))
        finally:
            if token is not None:
                request.ASKED.reset(token)
        if asked is not None and not _failed(result):
            request.remember(self.hass, result.conversation_id, lines, asked)
        return result

    async def _fallback(self, user_input: ConversationInput,
                        failed: ConversationResult | None) -> ConversationResult:
        try:
            local = await conversation.async_converse(
                self.hass, user_input.text, user_input.conversation_id, user_input.context,
                language=user_input.language, agent_id=LOCAL_AGENT,
                device_id=user_input.device_id, satellite_id=user_input.satellite_id)
        except Exception:  # noqa: BLE001
            local = None
        if local is not None and not _failed(local, local_agent=True):
            return clean_result(local)
        return self._offline(user_input)

    def _offline(self, user_input: ConversationInput) -> ConversationResult:
        """The Announcer says the core is down, in its own voice, on that satellite."""
        line = offline_line()
        opts = self.options
        data = getattr(self._entry, "runtime_data", None)
        if (user_input.satellite_id and data is not None and opts.get(CONF_ANNOUNCER, True)
                and opts.get(CONF_ANNOUNCER_VOICE)):
            self.hass.async_create_background_task(
                data.announcer.async_announce(AnnounceRequest(
                    facts=line, voice=VOICE_ANNOUNCER, satellite=user_input.satellite_id,
                    wake=True)),  # waits until the satellite has finished its turn
                "glados offline notice")
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech("")
            return ConversationResult(response, user_input.conversation_id)
        return self._error(user_input, line)

    async def async_process(self, user_input: ConversationInput) -> ConversationResult:
        """Ask the chat agent, then clean what she says."""
        agent = str(self.options[CONF_CHAT_AGENT] or "")
        if not agent:
            return self._error(
                user_input, "I have no brain. Pick a chat agent under Configure."
            )
        if agent == self.entity_id:
            return self._error(
                user_input,
                "My chat agent is set to myself. Pick another one under Configure.",
            )
        result = None
        main_worked: bool | None = None  # None: not asked this time
        brains = agents.chain(self.hass, self.options, agent)
        for i, brain in enumerate(brains):
            wait = agents.patience(self.hass, brain, others=i + 1 < len(brains))
            try:
                async with asyncio.timeout(wait):
                    result = await self._ask(user_input, brain)
            except TimeoutError:
                _LOGGER.warning("Chat agent %s took over %ss; trying the next", brain, wait)
                result = None
            except Exception as err:  # noqa: BLE001 - any failure: the next one, never silence
                _LOGGER.warning("Chat agent %s failed: %s; trying the next", brain, err)
                result = None
            if result is not None and not _failed(result):
                agents.worked(self.hass, brain)
                if brain == agent:
                    main_worked = True
                break
            agents.failed(self.hass, brain)
            if brain == agent:
                main_worked = False
        if main_worked is not None and (data := getattr(self._entry, "runtime_data", None)) is not None:
            agents.note_main(data.memory, main_worked)
        if result is None or _failed(result):
            # Her brain is down (a laptop asleep, a server off): simple commands
            # still work through Home Assistant's built-in assistant.
            return await self._fallback(user_input, result)
        return clean_result(result)
