"""Sooner: looked up in advance, spoken while it is written, and a model that is warm."""

from __future__ import annotations

import asyncio
from typing import Literal

from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import chat_session, intent, llm
from homeassistant.setup import async_setup_component
import pytest

from custom_components.glados import agents, request, warmup
from custom_components.glados.aloud import Aloud, Sentences
from custom_components.glados.const import DOMAIN
from custom_components.glados.ready import async_ready, wanted

from pytest_homeassistant_custom_component.common import MockConfigEntry

STALL = object()


class Writer(conversation.AbstractConversationAgent):
    """A chat agent that writes piece by piece, like a real one."""

    def __init__(self, hass: HomeAssistant, *script, silent: bool = False) -> None:
        self.hass, self.script, self.silent = hass, script, silent
        self.read: list[list] = []  # what was in the conversation at each question

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return "*"

    async def async_process(self, user_input):
        with (chat_session.async_get_chat_session(self.hass, user_input.conversation_id) as session,
              conversation.async_get_chat_log(self.hass, session, user_input) as log):
            await log.async_provide_llm_data(user_input.as_llm_context("t"), [DOMAIN], None,
                                             user_input.extra_system_prompt)
            self.read.append([(c.role, getattr(c, "content", "")) for c in log.content[1:]])

            async def pieces():
                if not self.silent:
                    yield {"role": "assistant"}
                for piece in self.script:
                    if piece is STALL:
                        await asyncio.Event().wait()
                    yield piece if isinstance(piece, dict) else {"content": piece}

            async for _ in log.async_add_delta_content_stream("conversation.writer", pieces()):
                pass
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech(getattr(log.content[-1], "content", None) or "")
            return conversation.ConversationResult(response, session.conversation_id)


async def _house(hass: HomeAssistant, monkeypatch, *writers: Writer) -> list[str]:
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    ids = []
    for writer in writers:
        entry = MockConfigEntry(domain="fake_chat")
        entry.add_to_hass(hass)
        conversation.async_set_agent(hass, entry, writer)
        ids.append(entry.entry_id)
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS", options={"chat_agent": ids[0], "backup_agents": ids[1:]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    monkeypatch.setattr(request, "agent_apis", lambda hass, agent: [DOMAIN])
    return ids


async def _say(hass: HomeAssistant, text: str) -> tuple[str, str]:
    """Like a voice assistant does: what the voice was given on the way, and the final answer."""
    heard: list[str] = []

    def listen(log, delta):
        heard.append(delta.get("content") or "")

    with (chat_session.async_get_chat_session(hass) as session,
          conversation.async_get_chat_log(hass, session, chat_log_delta_listener=listen) as log):
        log.async_add_user_content(conversation.UserContent(text))
        result = await conversation.async_converse(hass, text, session.conversation_id, Context(), language="en",
                                                   agent_id="conversation.glados")
    return "".join(heard), result.response.speech["plain"]["speech"]


# Looked up in advance -------------------------------------------------------------------


@pytest.mark.parametrize(("text", "found"), [
    ("When is the next train?", [("next_train", {})]), ("which bin goes out tonight", [("bins", {})]),
    ("What's the weather?", [("forecast", {"day": "today"})]), ("will it rain tomorrow", [("forecast", {"day": "tomorrow"})]),
    ("tell me what the weather is like", [("forecast", {"day": "today"})]),
    ("what's on tomorrow", [("upcoming_events", {"days": 1})]), ("any appointments this month", [("upcoming_events", {"days": 31})]),
    ("has the cat been fed", [("pets", {})]), ("how's the print going", [("printer_status", {})]),
    # not for her to look up, or not here and now
    ("remind me to catch the train", []), ("tell me when to leave for the train", [("next_train", {})]),
    ("if it rains, close the window", []), ("what's the weather on saturday", []), ("weather in paris", []),
    ("play songs about rain", []), ("add a dentist appointment", []), ("print my shopping list", []),
    ("i fed the cat", []), ("turn off the printer", []), ("how are you", []),
    ("will the weather delay my train with the parcels", []),
])
def test_what_a_question_asks_for(text: str, found: list) -> None:
    assert wanted(text) == found


class Slow(llm.Tool):
    name = "bins"
    description = ""

    def __init__(self, seconds: float = 0, fails: bool = False) -> None:
        self.seconds, self.fails, self.integration = seconds, fails, "t"

    async def async_call(self, hass, tool_input, llm_context):
        await asyncio.sleep(self.seconds)
        if self.fails:
            raise ValueError
        return llm.ToolResult(data={"paper": "tonight"})


async def test_the_answer_travels_along(hass: HomeAssistant, monkeypatch) -> None:
    assert "tonight" in await async_ready(hass, [Slow()], "which bin tonight", None)
    assert await async_ready(hass, [Slow(fails=True)], "which bin tonight", None) == ""
    assert await async_ready(hass, [], "which bin tonight", None) == ""
    monkeypatch.setattr("custom_components.glados.ready.WITHIN", 0.01)
    assert await async_ready(hass, [Slow(5)], "which bin tonight", None) == ""  # she doesn't wait for it


async def test_the_model_reads_what_was_found(hass: HomeAssistant, monkeypatch) -> None:
    writer = Writer(hass, "Nothing. How empty.")
    await _house(hass, monkeypatch, writer)
    await _say(hass, "what's on tomorrow")
    role, text = writer.read[0][-1]
    assert role == "user" and "looked up for this with upcoming_events" in text and text.endswith("what's on tomorrow")
    assert len(writer.read[0]) == 1  # the question is there once


# Spoken while it is written --------------------------------------------------------------


def test_whole_clean_sentences() -> None:
    s = Sentences()
    assert s.feed("It is 19") == "" and s.feed(".5°C. Put") == "It is 19.5 degrees. "
    assert s.feed(" on a **coat**") == "" and s.rest() == "Put on a coat " and s.rest() == ""
    assert Sentences().feed("1. Milk") == ""  # a list, not a sentence


async def test_the_voice_gets_clean_sentences(hass: HomeAssistant, monkeypatch) -> None:
    await _house(hass, monkeypatch, Writer(hass, "It is **19", "°C** inside 🙂. ", "You will ", "live."))
    heard, final = await _say(hass, "hello")
    assert heard.split() == final.split() == "It is 19 degrees inside. You will live.".split()


async def test_a_stall_before_the_first_sentence(hass: HomeAssistant, monkeypatch) -> None:
    """Nothing was said yet: the backup answers, and only the backup is heard."""
    monkeypatch.setattr(agents, "PATIENCE", 0.05)
    backup = Writer(hass, "I am still here. Sadly for you.")
    ids = await _house(hass, monkeypatch, Writer(hass, STALL, silent=True), backup)
    heard, final = await _say(hass, "hello")
    assert heard.split() == final.split() == "I am still here. Sadly for you.".split()
    assert len(backup.read[0]) == 1  # no half answer, no error, no second question to read
    assert ids[0] in agents.down(hass)


async def test_a_stall_halfway_is_not_answered_twice(hass: HomeAssistant, monkeypatch) -> None:
    monkeypatch.setattr(agents, "TYPED_LIMIT", 0.1)
    backup = Writer(hass, "Something else.")
    await _house(hass, monkeypatch, Writer(hass, "The bin is paper. ", "And also", STALL), backup)
    heard, final = await _say(hass, "hello")
    assert heard.strip() == final == "The bin is paper." and not backup.read


async def test_a_satellite_always_gets_an_answer_in_time(hass: HomeAssistant, monkeypatch) -> None:
    """All of them hang: something is said before the satellite gives up, not after."""
    assert agents.PATIENCE * 2 < agents.SPOKEN_LIMIT < 29  # the backup still has time after the first
    monkeypatch.setattr(agents, "SPOKEN_LIMIT", 0.2)
    await _house(hass, monkeypatch, *(Writer(hass, STALL, silent=True) for _ in range(3)))
    start = asyncio.get_running_loop().time()
    result = await conversation.async_converse(hass, "hello", None, Context(), language="en",
                                               agent_id="conversation.glados", satellite_id="assist_satellite.x")
    assert asyncio.get_running_loop().time() - start < 2 and result.response.speech is not None


async def test_a_word_is_a_sign_of_life(hass: HomeAssistant, monkeypatch) -> None:
    """Slow to finish but writing: it isn't cut off after the short wait."""
    monkeypatch.setattr(agents, "LESS_PATIENCE", 0.05)

    class Steady(Writer):
        async def async_process(self, user_input):
            asyncio.get_running_loop()
            return await super().async_process(user_input)

    async def slow_piece():
        await asyncio.sleep(0.1)

    writer = Steady(hass, "First. ", "Second.")
    ids = await _house(hass, monkeypatch, writer, Writer(hass, "Backup."))
    agents.failed(hass, ids[0])
    hass.data[agents.HEALTH].clear()
    original = conversation.ChatLog.async_add_delta_content_stream

    async def delayed(self, agent_id, stream):
        async def slower():
            async for piece in stream:
                yield piece
                await slow_piece()
        async for x in original(self, agent_id, slower()):
            yield x
    monkeypatch.setattr(conversation.ChatLog, "async_add_delta_content_stream", delayed)
    _, final = await _say(hass, "hello")
    assert final == "First. Second."


def test_text_before_a_tool_is_said_first() -> None:
    got = []
    aloud = Aloud(lambda log, delta: got.append(delta))
    for delta in ({"role": "assistant", "content": "Let me look"}, {"tool_calls": ["x"]},
                  {"role": "tool_result", "result": "raw"}, {"role": "assistant"}, {"content": "Done"}):
        aloud(None, delta)
    aloud.finish(None)
    assert [g["content"] for g in got if "content" in g] == ["Let me look ", "Done "]  # never the raw result


# Warm ------------------------------------------------------------------------------------


class Local(conversation.ConversationEntity):
    """The writer as an agent entity, as a local model's is."""

    def __init__(self, writer: Writer) -> None:
        self.writer = writer
        self.entity_id = "conversation.local"
        self._attr_available = True

    supported_languages = "*"

    async def async_process(self, user_input):
        return await self.writer.async_process(user_input)


async def _warm(hass: HomeAssistant, monkeypatch, *script) -> tuple[Writer, Local, warmup.WarmUp]:
    writer = Writer(hass, *script)
    await _house(hass, monkeypatch, Writer(hass, "Backup."))
    local = Local(writer)
    await hass.data["conversation"].async_add_entities([local])
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_update_entry(entry, options={
        **entry.options, "chat_agent": local.entity_id, "backup_agents": [entry.options["chat_agent"]]})
    await hass.async_block_till_done()
    monkeypatch.setattr(warmup, "is_local", lambda hass, agent: agent == local.entity_id)
    return writer, local, warmup.WarmUp(hass, hass.data["conversation"].get_entity("conversation.glados"))


async def test_a_quick_one_is_ready_before_anyone_asks(hass: HomeAssistant, monkeypatch) -> None:
    writer, local, warm = await _warm(hass, monkeypatch, "I am awake. " * 20, "Never reached.")
    agent = local.entity_id
    agents.failed(hass, agent)  # given up on before
    warm.tick()
    await warm._task
    assert len(writer.read) == 2 and agents.usable(hass, agent) and not hass.data[agents.FAILS].get(agent)
    warm.tick()
    await hass.async_block_till_done()
    assert len(writer.read) == 2  # once is enough
    for local._attr_available in (False, True):
        local.async_write_ha_state()
        warm.tick()
    await warm._task
    assert len(writer.read) == 4  # its computer was away: cold again


async def test_a_crawling_one_stays_aside(hass: HomeAssistant, monkeypatch) -> None:
    _, local, warm = await _warm(hass, monkeypatch, "I am", STALL)
    agent = local.entity_id
    monkeypatch.setattr(warmup, "READING", 0.05)
    task = hass.async_create_task(warm.async_try(agent))
    await asyncio.sleep(0)
    assert agents.chain(hass, warm.entity.options)[0] != agent  # people get the backup meanwhile
    assert await task is False
    assert not agents.usable(hass, agent) and agents.chain(hass, warm.entity.options)[0] != agent


async def test_a_trial_never_does_anything(hass: HomeAssistant, monkeypatch) -> None:
    _, local, warm = await _warm(
        hass, monkeypatch, {"tool_calls": [llm.ToolInput("other_ability", {
            "name": "note_in_file", "arguments": '{"new_fact": "oops"}'})]})
    agent = local.entity_id
    await warm.async_try(agent)
    memory = hass.config_entries.async_entries(DOMAIN)[0].runtime_data.memory
    assert not memory.notes() and agents.usable(hass, agent)


async def test_a_cloud_agent_is_never_tried(hass: HomeAssistant, monkeypatch) -> None:
    writer = Writer(hass, "Expensive.")
    await _house(hass, monkeypatch, writer)
    warmup.WarmUp(hass, hass.data["conversation"].get_entity("conversation.glados")).tick()
    await hass.async_block_till_done()
    assert not writer.read
