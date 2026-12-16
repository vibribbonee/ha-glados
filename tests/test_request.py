"""One question takes along only what it needs, and the same beginning every time."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util
import pytest

from custom_components.glados import agents, request
from custom_components.glados.request import ASKED, CORE, Asked, choose, plain, with_live

from .test_conversation import DeadChat, FakeChat, _setup


class ToolChat(FakeChat):
    """A chat agent with her tools ticked: notes what it would send to a model."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[tuple[str, list[str], str]] = []

    async def async_process(self, user_input):
        ctx = llm.LLMContext(platform="t", context=user_input.context, language=user_input.language,
                             assistant="conversation", device_id=user_input.device_id)
        api = await llm.async_get_api(self.hass, "glados", ctx)
        self.sent.append((f"{api.api_prompt}\n{user_input.extra_system_prompt}", [t.name for t in api.tools],
                          user_input.text))
        return await super().async_process(user_input)


async def _chat(hass: HomeAssistant, monkeypatch, apis: list[str]) -> ToolChat:
    await _setup(hass, None)
    chat = ToolChat()
    chat.hass = hass
    conversation.async_set_agent(hass, hass.config_entries.async_entries("fake_chat")[0], chat)
    monkeypatch.setattr(request, "agent_apis", lambda hass, agent: apis)
    return chat


async def _say(hass: HomeAssistant, text: str, conversation_id: str | None = None, language: str = "en") -> None:
    await conversation.async_converse(hass, text, conversation_id, Context(), language=language,
                                      agent_id="conversation.glados")


async def test_the_beginning_never_changes(hass: HomeAssistant, monkeypatch, freezer) -> None:
    chat = await _chat(hass, monkeypatch, ["assist", "glados"])
    await _say(hass, "hello")
    freezer.tick(timedelta(hours=26))
    await _say(hass, "hello")
    (first, tools, text), (second, again, later) = chat.sent
    assert first == second and tools == again  # word for word: a model needn't read it again
    assert text != later and text.endswith("]\nhello")  # the time came with the question


async def test_only_the_tools_it_is_about(hass: HomeAssistant, monkeypatch) -> None:
    chat = await _chat(hass, monkeypatch, ["glados"])
    await _say(hass, "tell everyone dinner is ready")
    await _say(hass, "hello")
    broadcast, hello = chat.sent[0][1], chat.sent[1][1]
    assert "broadcast" in broadcast and "broadcast" not in hello and "other_ability" in hello
    assert broadcast[:len(hello)] == hello  # the core first, in the same order
    assert {plain(t) for t in hello} <= set(CORE)
    assert any(plain(t) == "HassTurnOn" for t in hello)  # the agent has no Assist: from here


async def test_assist_is_not_given_twice(hass: HomeAssistant, monkeypatch) -> None:
    chat = await _chat(hass, monkeypatch, ["assist", "glados"])
    await _say(hass, "turn on the light")
    assert not any(plain(t).startswith("Hass") for t in chat.sent[0][1])


async def test_another_language_gets_every_tool(hass: HomeAssistant, monkeypatch) -> None:
    chat = await _chat(hass, monkeypatch, ["assist", "glados"])
    await _say(hass, "zeg tegen iedereen dat het eten klaar is", language="nl")
    assert "broadcast" in chat.sent[0][1] and "other_ability" not in chat.sent[0][1]


async def test_a_follow_up_keeps_the_tools(hass: HomeAssistant, monkeypatch) -> None:
    chat = await _chat(hass, monkeypatch, ["assist", "glados"])
    await _say(hass, "tell everyone something", "abc")  # FakeChat answers in conversation abc
    await _say(hass, "that dinner is ready", "abc")
    assert "broadcast" in chat.sent[1][1]


async def test_an_agent_without_her_tools_is_asked_as_before(hass: HomeAssistant, monkeypatch) -> None:
    fake = await _setup(hass, None)
    await _say(hass, "hello")
    assert fake.seen[0].text == "hello" and "Glad-oss" in fake.seen[0].extra_system_prompt
    assert ASKED.get() is None


async def test_only_what_changed_is_said_again(hass: HomeAssistant) -> None:
    lines = ["- Bedroom: 19 degrees", "- Alex: home"]
    assert "19 degrees" in with_live(hass, "c", "hi", "20:00", lines)
    request.remember(hass, "c", lines, Asked("hi"))
    later = with_live(hass, "c", "and now", "20:01", ["- Bedroom: 20 degrees", "- Alex: home"])
    assert "20 degrees" in later and "Alex" not in later and later.endswith("]\nand now")


async def test_every_ability_stays_in_reach(hass: HomeAssistant) -> None:
    await _setup(hass, None)
    ctx = llm.LLMContext(platform="t", context=Context(), language="en", assistant="conversation", device_id=None)
    every = (await llm.async_get_api(hass, "glados", ctx)).tools
    tools = {t.name: t for t in choose(every, Asked("hello"))}
    other = tools["other_ability"]
    assert {t.name for t in every} == (set(tools) - {"other_ability"}) | set(other.others)

    async def use(**args):
        return (await other.async_call(hass, llm.ToolInput("other_ability", args), ctx)).data

    assert "note_in_file" in (await use(name="nonsense"))["names"]
    assert (await use(name="note_in_file"))["call_again_with"]["arguments"]  # says what it needs
    assert (await use(name="note_in_file", arguments="{oops"))["done"] is False
    await use(name="note_in_file", arguments='{"new_fact": "Alex likes tea"}')
    memory = hass.config_entries.async_entries("glados")[0].runtime_data.memory
    assert any("tea" in note for note in memory.notes())


@pytest.mark.parametrize(("text", "tool"), [
    ("i'm leaving at eight tomorrow", "set_leave_time"), ("put a dentist appointment on thursday", "add_to_calendar"),
    ("i hate mushrooms", "note_in_file"), ("stop the alarm", "stop_alarm"), ("let alex know i'm late", "tell_someone"),
    ("is everything off", "leaving_check"), ("good night", "briefing"), ("be quiet", "quiet_mode"),
    ("what did you say", "repeat_last"), ("what happened while i was out", "day_log"), ("i'm bored", "test_chamber"),
    ("where is my phone", "find"), ("keep the window closed", "keep_window_closed"),
])
async def test_everyday_sentences(hass: HomeAssistant, text: str, tool: str) -> None:
    await _setup(hass, None)
    ctx = llm.LLMContext(platform="t", context=Context(), language="en", assistant="conversation", device_id=None)
    tools = choose((await llm.async_get_api(hass, "glados", ctx)).tools, Asked(text))
    assert tool in {t.name for t in tools} and len(tools) <= len(CORE) + request.MOST


async def test_a_rooms_sockets_never_go_together(hass: HomeAssistant) -> None:
    await _setup(hass, None)
    ctx = llm.LLMContext(platform="t", context=Context(), language="en", assistant="conversation", device_id=None)
    on = next(t for t in await request.assist_tools(hass, ctx) if plain(t.name) == "HassTurnOn")
    assert not {"device_class", "floor"} & {str(k) for k in on.parameters.schema}
    passed = []

    async def call(hass, tool_input, llm_context):
        passed.append(tool_input.tool_args)
        return llm.ToolResult(data={})
    on.tool.async_call = call
    for args in ({"area": "Bedroom"}, {"area": "Bedroom", "device_class": ["fan"]},
                 {"area": "Bedroom", "domain": ["switch"]}, {"area": "Bedroom", "domain": ["light", "switch"]}):
        assert (await on.async_call(hass, llm.ToolInput(on.name, args), ctx)).data["done"] is False
    assert not passed
    await on.async_call(hass, llm.ToolInput(on.name, {"name": "Blanket", "device_class": "water"}), ctx)
    await on.async_call(hass, llm.ToolInput(on.name, {"area": "Bedroom", "domain": ["light"]}), ctx)
    assert passed == [{"name": "Blanket"}, {"area": "Bedroom", "domain": ["light"]}]


async def test_a_crawling_agent_costs_the_long_wait_once(hass: HomeAssistant) -> None:
    assert agents.patience(hass, "a", others=True) == agents.PATIENCE
    agents.failed(hass, "a")
    first = hass.data[agents.HEALTH]["a"]
    assert agents.patience(hass, "a", others=True) == agents.LESS_PATIENCE
    assert agents.patience(hass, "a", others=False) == agents.PATIENCE  # nobody else to ask
    agents.failed(hass, "a")
    assert hass.data[agents.HEALTH]["a"] > first + timedelta(minutes=4)
    for _ in range(40):
        agents.failed(hass, "a")
    assert hass.data[agents.HEALTH]["a"] <= dt_util.now() + agents.DOWN_MOST
    agents.worked(hass, "a")
    assert agents.patience(hass, "a", others=True) == agents.PATIENCE


async def test_a_failed_agent_leaves_nothing_behind(hass: HomeAssistant, monkeypatch) -> None:
    await _setup(hass, None)
    conversation.async_set_agent(hass, hass.config_entries.async_entries("fake_chat")[0], DeadChat())
    monkeypatch.setattr(request, "agent_apis", lambda hass, agent: ["glados"])
    await _say(hass, "hello", "abc")
    assert ASKED.get() is None and not request.kept_tools(hass, "abc")
