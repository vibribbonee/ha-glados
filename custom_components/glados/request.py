"""What one question takes along: short, and the same at the front every time.

A model reads the whole request before it answers: her character, her instructions,
every tool, the live house. A local model keeps what it has already read, but only up
to the first character that differs from last time. So:

- what never changes goes first: her character, instructions and a small core of tools;
- what changes (the time, the live house, her mood) travels with the question itself,
  and in a running conversation only the lines that changed since;
- of all her other tools, and those of the modules, only the ones the question is about
  come along, after the core. A wrong guess costs nothing: other_ability reaches every
  one of them.

An agent with only GLaDOS ticked under "Control Home Assistant" (not Assist) gets the
Assist tools it needs from here too, chosen the same way. With Assist ticked as well a
small model (Qwen3 8B) picks the right action more often, so that stays the advice.

This works for agents that are asked through GLaDOS. One that uses her tools directly
gets everything at once, as before.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import inspect
import json
import re
from typing import TYPE_CHECKING, Any

import probatio as p

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import chat_session, entity_registry as er, llm
from homeassistant.util import dt as dt_util

from .const import DOMAIN

if TYPE_CHECKING:
    from . import GladosData

ASSIST = "assist"
MOST = 6  # tools picked for one question, next to the core
KEEP = timedelta(minutes=4)  # a conversation this old starts afresh
_TALKS = "glados_conversations"  # hass.data: conversation id -> _Talk


@dataclass
class Asked:
    """The question being answered now."""

    text: str
    assist: bool = True  # the agent has Home Assistant's own tools by itself
    kept: tuple[str, ...] = ()  # picked earlier in this conversation
    picked: list[str] = field(default_factory=list)
    everything: bool = False  # another language than the words below: no choosing


@dataclass
class _Talk:
    at: datetime
    lines: list[str]
    tools: tuple[str, ...]


ASKED: ContextVar[Asked | None] = ContextVar("glados_asked", default=None)


def agent_apis(hass: HomeAssistant, agent: str) -> list[str] | None:
    """The toolsets ticked on a chat agent; None when it doesn't say."""
    entry = er.async_get(hass).async_get(agent)
    if entry is None or not entry.config_entry_id:
        return None
    config = hass.config_entries.async_get_entry(entry.config_entry_id)
    if config is None:
        return None
    sub = config.subentries.get(entry.config_subentry_id) if entry.config_subentry_id else None
    apis = sub.data.get("llm_hass_api") if sub else config.options.get("llm_hass_api")
    if isinstance(apis, str):
        return [apis]
    return [a for a in apis if isinstance(a, str)] if isinstance(apis, (list, tuple)) else None


_OWNED = "context" in inspect.signature(chat_session.async_get_chat_session).parameters


def session_of(hass: HomeAssistant, conversation_id: str | None,
               context: Context | None) -> AbstractContextManager[chat_session.ChatSession]:
    """The conversation, for the one who is talking: newer versions of Home Assistant
    keep somebody else's conversation closed."""
    owner = {"context": context} if _OWNED else {}
    return chat_session.async_get_chat_session(hass, conversation_id, **owner)


# The running conversation --------------------------------------------------------------


def _talk(hass: HomeAssistant, conversation_id: str | None) -> _Talk | None:
    talk = hass.data.get(_TALKS, {}).get(conversation_id) if conversation_id else None
    return talk if talk and dt_util.utcnow() - talk.at < KEEP else None


def kept_tools(hass: HomeAssistant, conversation_id: str | None) -> tuple[str, ...]:
    return talk.tools if (talk := _talk(hass, conversation_id)) else ()


def with_live(hass: HomeAssistant, conversation_id: str | None, text: str, now: str, lines: list[str],
              ready: str = "") -> str:
    """The question with what is true right now in front; later on, only what changed."""
    before = talk.lines if (talk := _talk(hass, conversation_id)) else []
    new = [line for line in lines if line not in before]
    return f"[Right now, from the house, not said by anyone: {now}." + "".join(f"\n{x}" for x in new) + f"{ready}]\n{text}"


def remember(hass: HomeAssistant, conversation_id: str | None, lines: list[str], asked: Asked) -> None:
    if not conversation_id:
        return
    talks = hass.data.setdefault(_TALKS, {})
    talks.pop(conversation_id, None)
    talks[conversation_id] = _Talk(dt_util.utcnow(), lines, tuple(asked.picked))
    while len(talks) > 20:
        talks.pop(next(iter(talks)))


# Which tools --------------------------------------------------------------------------

# Always there, in this order. Home Assistant's own only when the agent lacks Assist.
CORE = ("HassTurnOn", "HassTurnOff", "HassLightSet", "HassStartTimer", "GetDateTime", "house_lookup",
        "device_control", "set_reminder", "set_alarm", "set_volume", "media", "forecast", "upcoming_events",
        "other_ability")
# She has her own for these.
DOUBLE = {"GetLiveContext", "broadcast", "get_events", "HassBroadcast", "HassMediaPause", "HassMediaUnpause",
          "HassMediaNext", "HassMediaPrevious", "HassMediaPlayerMute", "HassMediaPlayerUnmute", "HassSetVolume",
          "HassSetVolumeRelative", "search_media", "play_media", "HassGetState", "HassGetWeather"}
# How people ask for a tool when its own name and description don't say it.
WORDS = {
    "set_leave_time": "leave leaving depart away",
    "add_to_calendar": "calendar appointment meeting dentist doctor plan put add",
    "note_in_file": "remember note hate hates like likes love loves allergic file prefer",
    "stop_alarm": "alarm snooze stop awake ringing shut",
    "broadcast": "everyone everybody announce tell house",
    "tell_someone": "tell message let know ask say",
    "leaving_check": "leaving heading going out off bye goodbye",
    "briefing": "morning night bed briefing tomorrow day sleep",
    "quiet_mode": "quiet silent silence shut talk mute speak",
    "go_easy": "easy gentle nice sad tired sick bad rough cry upset",
    "house_check": "check house okay alright wrong problem broken status everything",
    "learned_habits": "habit habits learned learn automatically",
    "keep_window_closed": "window open closed leave",
    "repeat_last": "repeat again said say pardon sorry",
    "day_log": "happened log today earlier yesterday did while",
    "why_quiet": "why quiet silent",
    "test_chamber": "test chamber game play quiz bored",
    "find": "find where lost phone keys ring",
    "search_web": "search look online internet google who shop store supermarket pharmacy open opening close hours price near",
    "news": "news headlines happening world",
    "warm_bed": "bed blanket warm cold",
    "parcels": "parcel parcels package packages delivery mail post order",
    "food_preferences": "food cook eat eating dinner lunch recipe order meal allergic diet",
    "pet_fed": "fed feed cat dog food", "pets": "fed feed cat dog litter",
    "printer_status": "print printer printing printed", "printer_power": "printer off on",
    "dry_filament": "filament dry dryer", "print_receipt": "print receipt list note",
    "print_label": "print label labels", "next_train": "train trains station ns",
    "set_train_reminder": "train trains catch", "bins": "bin bins trash garbage waste rubbish recycling collected",
    "run_routine": "routine run script scene automation time mode start",
    "play_music": "play music song songs album artist playlist favourites favorites spotify radio listen",
    "focus": "focus concentrate study pomodoro", "guests": "guest guests visitor visitors wifi",
    "HassListAddItem": "list add buy groceries shopping", "get_items": "list shopping groceries todo",
    "HassListCompleteItem": "list done complete tick check bought", "HassListRemoveItem": "list remove delete",
    "HassCancelTimer": "timer timers cancel stop", "HassCancelAllTimers": "timer timers cancel stop",
    "HassTimerStatus": "timer timers left long", "HassIncreaseTimer": "timer add longer more",
    "HassDecreaseTimer": "timer shorter less", "HassPauseTimer": "timer pause", "HassUnpauseTimer": "timer resume",
    "HassClimateSetTemperature": "temperature heating thermostat degrees warmer colder",
    "HassSetPosition": "blinds curtain curtains shade position",
}
_COMMON = set("""the and for with that this they them their when what from have has not only use give
gives say says said said asked asks ask is are was it its in on at to of a an or be by as if no yes me my i
you your can could would will please one any all out now do does did how there here some about into more than
empty name names room tool time day returned returns leave else such same another person home house""".split())
_WORD = re.compile(r"[a-z]{2,}")


def plain(name: str) -> str:
    """"light__HassLightSet" -> "HassLightSet": the part before it differs per version."""
    return name.rsplit("__", 1)[-1]


def _stem(word: str) -> str:
    for end in ("ing", "ies", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            return word[:-len(end)]
    return word


def _stems(text: str) -> set[str]:
    return {_stem(w) for w in _WORD.findall(text.lower())}


_COMMON_STEMS = {_stem(w) for w in _COMMON}


def pick(tools: list[llm.Tool], asked: Asked) -> list[str]:
    """The names of the tools this question is about, the best few, in their own order.

    A word counts for more the fewer tools use it: "filament" settles it, "print" leaves
    three to choose from, and "say" says nothing."""
    said = _stems(asked.text)
    known = {t.name: _stems(WORDS.get(plain(t.name), "")) | (
        _stems(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", plain(t.name)).replace("_", " ")) - _COMMON_STEMS) for t in tools}
    told = {t.name: _stems(t.description or "") - _COMMON_STEMS for t in tools}
    score: dict[str, float] = {}
    for tool in tools:
        points = 0.0
        for word in said:
            if word in known[tool.name]:
                points += 1 + 2 / sum(word in k for k in known.values())
            elif len(word) > 3 and word in told[tool.name]:
                shared = sum(word in k for k in told.values())
                points += 1 if shared == 1 else 0.5 if shared == 2 else 0
        if points >= 1:
            score[tool.name] = points
    best = sorted(score, key=lambda n: -score[n])[:MOST]
    return [t.name for t in tools if t.name in best or t.name in asked.kept]


class OtherAbility(llm.Tool):
    """Reaches every tool that was left out of this request."""

    name = "other_ability"
    title = "Another ability"
    annotations = llm.ToolAnnotations(read_only=False, destructive=False, idempotent=False, open_world=False)
    parameters = p.Schema({
        p.Required("name", description="One of the names above."): str,
        p.Optional("arguments", default="", description="Its arguments as JSON; leave out to hear what it needs."): str,
    })

    def __init__(self, others: list[llm.Tool]) -> None:
        self.others = {plain(t.name): t for t in others}
        self.integration = DOMAIN
        self.description = ("Only when no other tool fits what they ask. These abilities are there too, by name: "
                            + ", ".join(sorted(self.others)) + ".")

    async def async_call(self, hass: HomeAssistant, tool_input: llm.ToolInput,
                         llm_context: llm.LLMContext) -> llm.ToolResult:
        args = self.parameters(dict(tool_input.tool_args))
        tool = self.others.get(plain(str(args["name"]).strip()))
        if tool is None:
            return llm.ToolResult(data={"error": "No ability by that name.", "names": sorted(self.others)})
        needs = {"name": plain(tool.name), "what": tool.description, "arguments": sorted(
            str(k) + ("" if isinstance(k, p.Optional) else " (required)") for k in tool.parameters.schema)}
        raw: Any = args["arguments"].strip()
        try:
            given = json.loads(raw) if raw else {}
        except ValueError:
            given = None
        if not isinstance(given, dict) or (not raw and needs["arguments"]):
            return llm.ToolResult(data={"done": False, "call_again_with": needs})
        try:
            return await tool.async_call(hass, llm.ToolInput(tool.name, given), llm_context)
        except p.Invalid as err:
            return llm.ToolResult(data={"done": False, "why": str(err), "call_again_with": needs})


WHOLE_ROOM = {"light", "cover", "fan", "media_player"}  # fine to operate all at once


class ByName(llm.Tool):
    """Home Assistant's on, off and light tools, with less to guess.

    A small model fills in every field it is offered: a made-up device class finds
    nothing, and a room alone is every device in it. Those are not offered here, and
    without a name only lights, covers, fans and players go together: never a room's
    sockets, with who knows what plugged in."""

    LEFT_OUT = ("device_class", "floor")

    def __init__(self, tool: llm.Tool) -> None:
        self.tool = tool
        self.name, self.title, self.annotations = tool.name, tool.title, tool.annotations
        self.description, self.integration = tool.description, tool.integration
        self.parameters = p.Schema({k: v for k, v in tool.parameters.schema.items() if str(k) not in self.LEFT_OUT})

    async def async_call(self, hass: HomeAssistant, tool_input: llm.ToolInput,
                         llm_context: llm.LLMContext) -> llm.ToolResult:
        args = {k: v for k, v in tool_input.tool_args.items() if k not in self.LEFT_OUT and v not in (None, "", [])}
        if not args.get("name") and plain(self.name) != "HassLightSet":
            domains = args.get("domain") or []
            domains = {domains} if isinstance(domains, str) else set(domains)
            if not domains or not domains <= WHOLE_ROOM:
                return llm.ToolResult(data={"done": False, "why": "Nothing was switched. Call again with the name "
                                            "of the one device, or with the area and the domain light."})
        return await self.tool.async_call(hass, llm.ToolInput(tool_input.tool_name, args), llm_context)


async def assist_tools(hass: HomeAssistant, llm_context: llm.LLMContext) -> list[llm.Tool]:
    """Home Assistant's own tools, without the ones she has a better one for."""
    api = await llm.async_get_api(hass, ASSIST, llm_context)
    return [ByName(t) if plain(t.name) in ("HassTurnOn", "HassTurnOff", "HassLightSet") else t
            for t in api.tools if plain(t.name) not in DOUBLE]


def choose(tools: list[llm.Tool], asked: Asked) -> list[llm.Tool]:
    """The core, always the same and first, then what this question is about."""
    if asked.everything:
        return tools
    by_name = {plain(t.name): t for t in tools}
    rest = [t for t in tools if plain(t.name) not in CORE]
    by_name["other_ability"] = OtherAbility(rest)
    asked.picked = pick(rest, asked)
    return [by_name[n] for n in CORE if n in by_name] + [t for t in rest if t.name in asked.picked]


def live_lines(hass: HomeAssistant, data: GladosData, device_id: str | None, context: Any) -> list[str]:
    """What she should know right now, one thing per line."""
    from .const import CONF_LIVE_HOUSE, CONF_ROOM_DEVICES
    from .house import house_state
    from .incidents import mood_line
    from .llm_api import _here, _who
    from .lookup import room_lines
    from .people import person_area

    lines = []
    if mood := mood_line(hass, data.memory):
        lines.append(mood)
    if data.options.get(CONF_LIVE_HOUSE, True):
        lines += house_state(hass).splitlines()[1:]  # its first line is the time
    if data.options.get(CONF_ROOM_DEVICES, True):
        ctx = llm.LLMContext(platform=DOMAIN, context=context, language=None, assistant="conversation",
                             device_id=device_id)
        area = _here(hass, ctx)
        if area is None and (person := _who(hass, ctx)):
            area = person_area(hass, person)
        if room := room_lines(hass, area):
            lines.append(room)
    return lines
