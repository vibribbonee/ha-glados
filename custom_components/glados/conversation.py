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
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
import logging
from typing import Literal

from homeassistant.components import conversation
from homeassistant.components.conversation import ConversationInput, ConversationResult
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers import intent, llm
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from . import agents, request
from .aloud import Aloud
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
from .ready import async_ready
from .setpieces import offline_line
from .speech import clean_for_speech
from .warmup import WarmUp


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


class _Alive:
    """Called at the first word: the agent is there, so it gets all the time there is."""

    def __init__(self, limit: asyncio.Timeout, until: float) -> None:
        self._limit, self._until = limit, until
        self.expired = False

    def __call__(self) -> None:
        if not self._limit.expired():
            self._limit.reschedule(self._until)


@asynccontextmanager
async def _patience(wait: float, until: float):
    """Wait this long for the first sign of life, then until that moment for the answer."""
    alive = None
    try:
        async with asyncio.timeout(wait) as limit:
            alive = _Alive(limit, until)
            yield alive
    except TimeoutError:
        alive.expired = True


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
    _attr_supports_streaming = True  # whatever the chat agent writes is passed on at once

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
    def entry(self) -> ConfigEntry:
        return self._entry

    async def async_added_to_hass(self) -> None:
        """Try out a local chat agent when it appears, before anyone asks it something."""
        warm_up = WarmUp(self.hass, self)

        @callback
        def tick(_now) -> None:
            if self.hass.state is CoreState.running:
                warm_up.tick()

        self.async_on_remove(async_track_time_interval(
            self.hass, tick, timedelta(seconds=30), name="glados warm-up", cancel_on_shutdown=True))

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

    async def async_ask(self, user_input: ConversationInput, brain: str, look_up: bool = True) -> ConversationResult:
        """Ask one chat agent. One that has her tools gets the short way: a fixed part
        it can keep in memory, and what is true right now with the question."""
        apis = request.agent_apis(self.hass, brain)
        data = getattr(self._entry, "runtime_data", None)
        short = apis is not None and DOMAIN in apis and data is not None
        text, lines, asked, token = user_input.text, [], None, None
        if short:
            now, lines = moment(self.hass, self.options if self.options[CONF_PERSONALITY] else {"character": "plain"})
            lines += request.live_lines(self.hass, data, user_input.device_id, user_input.context)
            ready = await self._ready(user_input, data) if look_up else ""
            text = request.with_live(self.hass, user_input.conversation_id, text, now, lines, ready)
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

    async def _ready(self, user_input: ConversationInput, data) -> str:
        """What the question plainly asks for, looked up already (ready.py)."""
        from .llm_api import GladosAPI
        context = llm.LLMContext(platform=DOMAIN, context=user_input.context, language=user_input.language,
                                 assistant="conversation", device_id=user_input.device_id)
        return await async_ready(self.hass, GladosAPI(self.hass, data).every_tool(), user_input.text, context)

    async def _try(self, user_input: ConversationInput, brain: str, wait: float, until: float,
                   chat_log: conversation.ChatLog) -> tuple[ConversationResult | None, str]:
        """One agent's answer, passed on to the voice as it is written; None when it
        failed. Also what was said aloud by then."""
        before, listener = list(chat_log.content), chat_log.delta_listener
        asked = chat_log.content[-1]
        if asked.role == "user" and asked.content == user_input.text:
            chat_log.content.pop()  # it goes in again, with what is true right now
        result = None
        async with _patience(wait, until) as alive:
            aloud = chat_log.delta_listener = Aloud(listener, alive)
            try:
                result = await self.async_ask(user_input, brain)
            except TimeoutError:
                raise
            except Exception as err:  # noqa: BLE001 - any failure: the next one, never silence
                _LOGGER.warning("Chat agent %s failed: %s; trying the next", brain, err)
            finally:
                chat_log.delta_listener = listener
        if alive.expired:
            _LOGGER.warning("Chat agent %s took over %.0fs; trying the next", brain, wait)
            result = None
        if result is not None and not _failed(result):
            aloud.finish(chat_log)
        else:
            chat_log.content[:] = before  # no half answers for the next one to read
        return result, aloud.said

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
        with (request.session_of(self.hass, user_input.conversation_id, user_input.context) as session,
              conversation.async_get_chat_log(self.hass, session) as chat_log):
            return await self._answer(replace(user_input, conversation_id=session.conversation_id), agent, chat_log)

    async def _answer(self, user_input: ConversationInput, agent: str,
                      chat_log: conversation.ChatLog) -> ConversationResult:
        """The first agent that answers."""
        result = None
        brains = agents.chain(self.hass, self.options, agent)
        loop = asyncio.get_running_loop()
        until = loop.time() + (agents.SPOKEN_LIMIT if user_input.satellite_id else agents.TYPED_LIMIT)
        for i, brain in enumerate(brains):
            if (left := until - loop.time()) <= 0:
                break
            wait = min(agents.patience(self.hass, brain, others=i + 1 < len(brains)), left)
            result, said = await self._try(user_input, brain, wait, until, chat_log)
            worked = result is not None and not _failed(result)
            (agents.worked if worked else agents.failed)(self.hass, brain)
            self.note_main(brain, worked)
            if worked:
                return clean_result(result)
            if said:  # cut off, but people heard the start: a second answer would only confuse
                response = intent.IntentResponse(language=user_input.language)
                response.async_set_speech(said.strip())
                chat_log.async_add_assistant_content_without_tools(
                    conversation.AssistantContent(agent_id=brain, content=said.strip()))
                return ConversationResult(response, user_input.conversation_id)
        # Her brain is down (a laptop asleep, a server off): simple commands
        # still work through Home Assistant's built-in assistant.
        return await self._fallback(user_input, result)

    def note_main(self, brain: str, worked: bool) -> None:
        """Remember how her main agent is doing, for who reports on it."""
        data = getattr(self._entry, "runtime_data", None)
        if brain == str(self.options[CONF_CHAT_AGENT] or "") and data is not None:
            agents.note_main(data.memory, worked)
