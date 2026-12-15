"""More of her tools: the forecast, a web search through another agent, media.

So a fresh Home Assistant with GLaDOS needs no Assist automations for these:

- forecast: today's or tomorrow's weather from any weather entity (a glados
  labelled one first), in words, with one clothing tip;
- search_web: only when "Search agent" is set: the question goes, in a fresh
  conversation, to that conversation agent (one with web search), and its answer
  comes back for her to say;
- media: pause, resume, skip, stop for what plays in the room the request came
  from (or the speaker's room); "resume" brings back what she paused there.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
import re
from typing import Any

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.helpers import entity_registry as er, llm
from homeassistant.util import dt as dt_util
import probatio as p

from .briefing import _forecast, _weather_line
from .dates import coming_day
from .const import CONF_SEARCH_AGENT
from .registry import area_of, device_of
from .units import degrees

PAUSED_KEY = "paused {}"
OFFERED_KEY = "ring offered {}"
OFFER_VALID = timedelta(minutes=3)  # a yes to "shall I ring it?" counts for this long
RESUME_WITHIN = timedelta(hours=2)
_PLAYING = ("playing", "buffering")


def _tip(f: dict[str, Any]) -> str:
    """One practical thing to wear or carry."""
    high = float(f["temperature"]) if f.get("temperature") is not None else 15.0
    condition = str(f.get("condition", ""))
    rain = float(f.get("precipitation") or 0)
    if condition.startswith("snowy"):
        return "Boots, and a coat that takes snow seriously."
    if condition in ("rainy", "pouring", "lightning-rainy") or rain >= 1:
        return "Take a rain jacket or an umbrella."
    if high < 5:
        return "A warm coat, and a hat if you value your ears."
    if high < 12:
        return "A jacket."
    if high >= 25:
        return "Light clothes, and sunscreen."
    return "A light layer will do."


def one_each(hass, entity_ids: list[str]) -> list[str]:
    """One player per speaker, so "next" skips one song, not two.

    A group is left out (its members are in the list themselves), and of several
    players on one device (Cast and Music Assistant on the same speaker) the
    Music Assistant one is used.
    """
    chosen: dict[str, str] = {}
    names: dict[str, str] = {}  # same name, another integration: the same speaker
    for entity_id in sorted(entity_ids, key=lambda e: _platform(hass, e) != "music_assistant"):
        state = hass.states.get(entity_id)
        attrs = state.attributes
        members = attrs.get("group_members") or attrs.get("entity_id") or []
        if isinstance(members, (list, tuple)) and [m for m in members if m != entity_id]:
            if any(m in entity_ids for m in members):
                continue
        key = device_of(hass, entity_id) or entity_id
        name = state.name.strip().lower()
        if key in chosen or name in names:
            continue
        chosen[key] = entity_id
        names[name] = entity_id
    return sorted(chosen.values())


async def _same_song(hass, entity_id: str, title: str, checks: int = 6) -> bool:
    """Whether the player still shows that song after a moment (it restarted it)."""
    for _ in range(checks):
        await asyncio.sleep(0.5)
        state = hass.states.get(entity_id)
        if state is None or state.attributes.get("media_title") != title:
            return False
    return True


def one_per_song(hass, entity_ids: list[str]) -> list[str]:
    """Players showing the same song are one queue: keep one, Music Assistant first."""
    chosen: dict[tuple, str] = {}
    for entity_id in sorted(entity_ids, key=lambda e: _platform(hass, e) != "music_assistant"):
        attrs = hass.states.get(entity_id).attributes
        title = attrs.get("media_title")
        song = (title, attrs.get("media_artist")) if title else (entity_id,)
        chosen.setdefault(song, entity_id)
    return sorted(chosen.values())


def player_area(hass, entity_id: str) -> str | None:
    """Its room; a player without one (Music Assistant's) takes the room of the
    player with the same name (the speaker's own Cast or DLNA entity)."""
    if area := area_of(hass, entity_id):
        return area
    state = hass.states.get(entity_id)
    if state is None:
        return None
    name = state.name.strip().lower()
    for other in hass.states.async_all("media_player"):
        if other.entity_id != entity_id and other.name.strip().lower() == name:
            if area := area_of(hass, other.entity_id):
                return area
    return None


SERVICES = {"pause": "media_pause", "resume": "media_play", "next": "media_next_track",
            "previous": "media_previous_track", "stop": "media_stop",
            "mute": "volume_mute", "unmute": "volume_mute"}
FEATURES = {"media_pause": MediaPlayerEntityFeature.PAUSE,
            "media_play": MediaPlayerEntityFeature.PLAY,
            "media_next_track": MediaPlayerEntityFeature.NEXT_TRACK,
            "media_previous_track": MediaPlayerEntityFeature.PREVIOUS_TRACK,
            "media_stop": MediaPlayerEntityFeature.STOP,
            "volume_mute": MediaPlayerEntityFeature.VOLUME_MUTE}
REMOTE = {"pause": "MEDIA_PAUSE", "resume": "MEDIA_PLAY", "next": "MEDIA_NEXT",
          "previous": "MEDIA_PREVIOUS", "stop": "MEDIA_STOP"}
_HOME_SCREENS = ("home", "launcher", "dashboard", "apps")


def _watching(state) -> bool:
    """A TV that is on with something on screen: TVs often say "on", not "playing"."""
    if state.attributes.get("device_class") != "tv" or state.state != "on":
        return False
    app = str(state.attributes.get("app_id") or state.attributes.get("source") or "").lower()
    return bool(app) and not any(h in app for h in _HOME_SCREENS)


def hdmi_remote(hass, entity_id: str) -> str | None:
    """For a TV showing an HDMI input: the remote of the box on it, in the same room."""
    state = hass.states.get(entity_id)
    if state is None or state.attributes.get("device_class") != "tv":
        return None
    app = str(state.attributes.get("app_id") or state.attributes.get("source") or "").lower()
    if "hdmi" not in app:
        return None
    area = area_of(hass, entity_id)
    tv_device = device_of(hass, entity_id)
    for remote in hass.states.async_all("remote"):
        if remote.state != "on" or area_of(hass, remote.entity_id) != area:
            continue
        if tv_device and device_of(hass, remote.entity_id) == tv_device:
            continue  # the TV's own remote can't pause the box
        return remote.entity_id
    return None


def _platform(hass, entity_id: str) -> str:
    entry = er.async_get(hass).async_get(entity_id)
    return entry.platform if entry else ""


_NOTHING = re.compile(r"no verified|couldn.t find|could not find|unable to find|no (results|information)"
                      r"|nothing (was )?found|not find any", re.I)
_DATED = re.compile(r"^\s*(\d{4}-\d{2}-\d{2})\s*\|\s*([^|]+?)\s*\|\s*(.+)$", re.S)
_FILLER = re.compile(r"\b(what|when|where|who|which|how|does|do|is|are|the|a|an|time|please|can you|"
                     r"tell me|look up|find|search( the web)?( for)?|online)\b", re.I)


def _found_nothing(answer: str) -> bool:
    return not answer or bool(_NOTHING.search(answer[:200]))


def simplify(question: str) -> str:
    """'What time does the library in Utrecht open on Monday?' -> 'library in Utrecht open on Monday'."""
    words = " ".join(_FILLER.sub(" ", question.replace("?", " ")).split())
    return words or question


def split_answer(answer: str) -> dict[str, str]:
    """A search agent that answers 'date | source | answer' gets its parts named."""
    if match := _DATED.match(answer):
        return {"answer": match.group(3).strip(), "source": match.group(2), "date": match.group(1)}
    return {"answer": answer}


async def _ask_search(hass, agent: str, question: str, context) -> str:
    today = dt_util.now().date().isoformat()
    response = await hass.services.async_call(
        "conversation", "process",
        {"agent_id": agent, "text": f"Today is {today}. Search the web: {question}"},
        blocking=True, return_response=True, context=context)
    speech = (((response or {}).get("response") or {}).get("speech") or {}).get("plain", {})
    return str(speech.get("speech") or "").strip()


def _tools():
    from .llm_api import GladosTool, _error, _here, _who
    from .people import person_area

    class Forecast(GladosTool):
        name = "forecast"
        title = "Weather forecast"
        description = (
            "Today's or tomorrow's weather at home, in words, with the high and low and "
            "one clothing tip. For 'what's the weather', 'do I need a coat', 'will it rain "
            "tomorrow'. Say it as returned."
        )
        annotations = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True,
                                          open_world=False)
        parameters = p.Schema({p.Optional("day", default="today"): p.In(["today", "tomorrow"])})

        async def run(self, hass, args, llm_context):
            day = coming_day() if args["day"] == "tomorrow" else dt_util.now().date()
            f = await _forecast(hass, day)
            if f is None:
                return _error("No forecast: there is no weather entity, or it has none.")
            line = _weather_line(f, args["day"], f.get("_wind_unit", "km/h"))
            low = f.get("templow")
            data = {"weather": line, "tip": _tip(f), }
            if f.get("temperature") is not None:
                data["high"] = degrees(float(f["temperature"]))
            if low is not None:
                data["low"] = degrees(float(low))
            return llm.ToolResult(data=data)

    class SearchWeb(GladosTool):
        name = "search_web"
        title = "Search the web"
        description = (
            "For anything current or online: news, prices, opening hours, a shop or "
            "restaurant, results, facts you are unsure of. Give the question in full. Pass "
            "on the most useful facts of the answer in your own words, with the source when "
            "it gives one. found false: say the search found nothing."
        )
        annotations = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True,
                                          open_world=True)
        parameters = p.Schema({p.Required("question"): str})

        async def run(self, hass, args, llm_context):
            agent = str(self.data.options.get(CONF_SEARCH_AGENT) or "")
            if not agent:
                return _error("No search agent is set up.")
            question = args["question"]
            answer = await _ask_search(hass, agent, question, llm_context.context)
            if _found_nothing(answer) and (simpler := simplify(question)) != question:
                answer = await _ask_search(hass, agent, simpler, llm_context.context) or answer
            if not answer or _found_nothing(answer):
                return llm.ToolResult(data={"answer": "", "found": False})
            return llm.ToolResult(data={**split_answer(answer), "found": True})

    class Media(GladosTool):
        name = "media"
        title = "Media control"
        description = (
            "Pause, resume, skip, go back, stop, mute or unmute what is playing in the room "
            "the request came from: 'pause', 'resume', 'next song', 'stop the music', "
            "'mute', 'unmute'. Always use this for these, never HassMediaPause, "
            "HassMediaUnpause, HassMediaNext, HassMediaPrevious, HassMediaPlayerMute or "
            "HassMediaPlayerUnmute: it finds the right speaker. A device name only when they say one. Resume brings back what was "
            "paused here. 'What song is this', 'what's playing': action what. A sleep timer, "
            "'stop the music in 30 minutes': stop with in_minutes. When it returns which, ask "
            "which one. Confirm in a few words."
        )
        parameters = p.Schema({
            p.Required("action"): p.In(["pause", "resume", "next", "previous", "stop",
                                        "mute", "unmute", "what"]),
            p.Optional("device", description="Only when they name one, such as the TV."): str,
            p.Optional("in_minutes", description="Only for a sleep timer: stop or pause later."):
                p.All(p.Coerce(int), p.Range(min=1, max=600)),
        })

        async def run(self, hass, args, llm_context):
            person = _who(hass, llm_context, "")
            area = _here(hass, llm_context) or (person_area(hass, person) if person else None)
            memory = self.data.memory
            key = PAUSED_KEY.format(area or "house")
            from .audio import plain_name
            wanted = plain_name(str(args.get("device") or "")).lower()
            players = [s for s in hass.states.async_all("media_player")
                       if (not area or player_area(hass, s.entity_id) == area)
                       and (not wanted or wanted in s.name.lower() or wanted in s.entity_id)]
            action = args["action"]
            if action == "what":
                now_playing = [hass.states.get(e) for e in one_per_song(
                    hass, [s.entity_id for s in players if s.state in _PLAYING])]
                if not now_playing:
                    return _error("Nothing is playing here.")
                return llm.ToolResult(data={"playing": [
                    {"title": s.attributes.get("media_title"), "artist": s.attributes.get("media_artist"),
                     "album": s.attributes.get("media_album_name"), "on": s.name}
                    for s in now_playing]})
            if (minutes := args.get("in_minutes")) and action in ("pause", "stop"):
                later = {k: v for k, v in args.items() if k != "in_minutes"}

                async def _later(_now) -> None:
                    await self.run(hass, later, llm_context)

                from homeassistant.helpers.event import async_call_later
                async_call_later(hass, minutes * 60, _later)
                return llm.ToolResult(data={"will": action, "in_minutes": minutes})
            muted = [s.entity_id for s in players if s.state in _PLAYING
                     and s.attributes.get("is_volume_muted")]
            if action == "resume" and muted and not any(s.state == "paused" for s in players):
                action = "unmute"  # "let me hear it again": nothing paused, something muted
            if action == "resume":
                remembered = json.loads(memory.get(key) or "[]")
                recent = (memory.age(key) or RESUME_WITHIN) < RESUME_WITHIN
                targets = [e for e in remembered if recent and (s := hass.states.get(e))
                           and (s.state == "paused" or _watching(s))] or [
                    s.entity_id for s in players if s.state == "paused"]
            else:
                targets = [s.entity_id for s in players if s.state in _PLAYING or _watching(s)
                           or (action == "stop" and s.state == "paused")
                           or (action == "unmute" and s.attributes.get("is_volume_muted"))]
            service = SERVICES[action]
            # A TV on an HDMI input is driven through the streaming box's remote.
            by_remote = {e: r for e in targets if (r := hdmi_remote(hass, e)) and action in REMOTE}
            targets = one_each(hass, [e for e in targets if e in by_remote or int(
                hass.states.get(e).attributes.get("supported_features") or 0) & FEATURES[service]])
            if not targets:
                return _error("Nothing here is paused." if action == "resume" else "Nothing here is playing.")
            if action in ("next", "previous"):
                # One queue played on several speakers (a group, or Cast and Music
                # Assistant on one speaker): skipping on each would skip several songs.
                targets = one_per_song(hass, targets)
            if len(one_per_song(hass, targets)) > 1 and action in (
                    "next", "previous", "mute", "unmute") and not wanted:
                return llm.ToolResult(data={"which": [hass.states.get(e).name for e in targets]})
            for entity_id in targets:
                if remote := by_remote.get(entity_id):
                    await hass.services.async_call(
                        "remote", "send_command", {"entity_id": remote, "command": REMOTE[action]},
                        blocking=True, context=llm_context.context)
                    continue
                data: dict[str, Any] = {"entity_id": entity_id}
                if action in ("mute", "unmute"):
                    data["is_volume_muted"] = action == "mute"
                before = hass.states.get(entity_id).attributes.get("media_title")
                await hass.services.async_call("media_player", service, data,
                                               blocking=True, context=llm_context.context)
                if action == "previous" and before:
                    # Most players restart the song on the first "previous"; asked
                    # for the previous track, they mean the one before it.
                    if await _same_song(hass, entity_id, before):
                        await hass.services.async_call("media_player", service, data,
                                                       blocking=True, context=llm_context.context)
            if action == "pause":
                memory.set(key, json.dumps(targets))
            elif action == "resume":
                memory.forget(key)
            return llm.ToolResult(data={"done": action, "on": [hass.states.get(e).name for e in targets]})

    class Find(GladosTool):
        name = "find"
        title = "Find and ring"
        description = (
            "Where a phone, keys, a bag, the dog's tag or another findable thing is, and ring "
            "it. 'Where's my phone': say where it is, and when can_ring is true, ask whether "
            "to ring it. ring true only when they ask you to ring it or say yes; when it "
            "returns ring_needs_yes, ask whether to ring it and ring only on their yes. When it "
            "returns which, ask which one. thing as they said it ('my phone', 'keys'); whose "
            "only for someone else's ('Alex's phone')."
        )
        parameters = p.Schema({
            p.Optional("thing", default="phone"): str,
            p.Optional("whose"): str,
            p.Optional("ring", default=False): bool,
        })

        async def run(self, hass, args, llm_context):
            from .find import async_ring, pick, where

            person = _who(hass, llm_context, str(args.get("whose") or ""))
            matches = pick(hass, args["thing"], person)
            if not matches:
                return _error(f"Nothing called {args['thing']} can be found or rung here.")
            if len(matches) > 1 and not args["ring"]:
                return llm.ToolResult(data={"which": [m.name for m in matches]})
            thing = matches[0]
            data: dict[str, Any] = {"thing": thing.name, **where(hass, thing, person)}
            can_ring = bool(thing.ring or thing.app)
            memory = self.data.memory
            offered = OFFERED_KEY.format(thing.name)
            age = memory.age(offered)
            if args["ring"] and can_ring and (age is None or age > OFFER_VALID):
                # Never straight from one sentence: a misheard wake-up must not set off a
                # phone. She asks first; the "yes" that follows rings it.
                memory.set(offered, "asked")
                return llm.ToolResult(data={**data, "can_ring": True, "ring_needs_yes": True})
            if args["ring"]:
                memory.forget(offered)
                how = await async_ring(hass, thing, llm_context.context)
                data["rang"] = bool(how)
                if not how:
                    data["note"] = "It has no way to ring: no Play sound button, no phone app."
            else:
                data["can_ring"] = can_ring
                if can_ring:
                    memory.set(offered, "offered")
            return llm.ToolResult(data=data)

    class News(GladosTool):
        name = "news"
        title = "The news"
        description = (
            "The news: 'what's the news', 'any headlines', 'news from the Netherlands'. "
            "country only when they name one. Give two or three stories, short, then one "
            "remark."
        )
        annotations = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True,
                                          open_world=True)
        parameters = p.Schema({p.Optional("country"): str, p.Optional("topic"): str})

        async def run(self, hass, args, llm_context):
            agent = str(self.data.options.get(CONF_SEARCH_AGENT) or "")
            if not agent:
                return _error("No search agent is set up, so no news.")
            where = f" in {args['country']}" if args.get("country") else ""
            about = f" about {args['topic']}" if args.get("topic") else ""
            answer = await _ask_search(
                hass, agent, f"the three most important news headlines today{where}{about}, "
                "one short sentence each", llm_context.context)
            if _found_nothing(answer):
                return llm.ToolResult(data={"found": False})
            return llm.ToolResult(data={**split_answer(answer), "found": True})

    return Forecast, SearchWeb, Media, Find, News


def more_tools(data, hass=None) -> list[llm.Tool]:
    """Her extra tools; the web search only when a search agent is set, music only
    with Music Assistant."""
    forecast, search, media, find, news = _tools()
    tools = [forecast(data), media(data), find(data)]
    if hass is not None:
        from .music import _tool as music_tool, ma_entry
        if ma_entry(hass):
            tools.append(music_tool()(data))
        from .labels_print import _tool as label_tool, printers
        if printers(hass):
            tools.append(label_tool()(data))
    if data.options.get(CONF_SEARCH_AGENT):
        tools += [search(data), news(data)]
    return tools
