"""The polite announcer: say something unprompted, in the right room, only when polite.

A port of the glados_announce script, with the same rules and the same result
({spoken, reason, speech, area}):

- stay quiet outside the speaking schedule (unless told to ignore it), when
  someone is in bed, the bedroom is dark, it is before a morning alarm,
  anything labelled glados_quiet is on, a video is playing, or no voice
  satellite is free;
- the GLaDOS voice rewrites the facts; the Announcer reads them word for word
  through its own text-to-speech voice, and GLaDOS may chime in after;
- Portal-style beeps before and after, except on satellites with their own chime.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import random
import re
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from homeassistant.core import Context, HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ANNOUNCER_VOICE,
    CONF_NEAR_ONLY,
    CONF_BEEP_IN,
    CONF_BEEP_OUT,
    CONF_SCHEDULE,
    DEFAULTS,
    LABEL_OWN_CHIME,
    VOICE_ANNOUNCER,
    VOICE_GLADOS,
    CHARACTER_GLADOS,
    CHARACTER_PLAIN,
    CONF_ANNOUNCER,
)
from .registry import area_of, area_name, label_entities
from .rooms import RoomContext, describe
from .setpieces import COMFORT_NO_WORDS, COMFORT_YES_WORDS, CO2_CRITICAL, STYLE_ANNOUNCER, Own
from .prompts import character
from .speech import clean_for_speech
from .voice import async_say, drop_repeat, translate


from .units import clock
HISTORY = 60  # kept for her panel; the sensor shows the newest few
QUIET_KEY = "quiet until"


BUSY_STEP = 0.5  # seconds between checks while a satellite is still speaking
BUSY_CHECKS = 120  # at most a minute
# Some satellites (an Echo, say) say an announcement is done the moment it starts.
# Her next line then cuts the last one off, so she gives each line the time it
# takes to say: words at this pace, plus the chime. 0 turns it off.
WORDS_PER_SECOND = 2.5
CHIME_SECONDS = 1.5
LONGEST_LINE = 90.0  # seconds: never wait longer than this for one line


SLEEP_AT_MOST = timedelta(hours=14)  # a night noted longer ago than this is not tonight
ASIDE_CHANCE = 0.5  # a routine notice gets a line about today every other time
FRESH_REMARK = 0.5  # her remark is written fresh with today's context every other time
_ROUTINE = re.compile(r"^(notice|reminder|this is a repeat)", re.I)

IN_PLAIN = ("This line was written for a sarcastic AI. Say only what is useful in it: the "
            "facts and what to do, plainly and kindly, with no joke. Short.")
IN_CUSTOM = ("This line was written for another character. Say the same facts and "
             "instruction in your own character instead. Short.")
_ANNOUNCER_OPEN = re.compile(r"^\s*(attention|notice|warning)[.:!,]\s*", re.I)
_ANNOUNCER_CLOSE = re.compile(r"\s*thank you( for your (cooperation|patience))?[.!]?\s*$", re.I)


def _clean(line: str) -> str:
    """Ready for the voice, and still known as a line written for the character."""
    return Own(clean_for_speech(line)) if isinstance(line, Own) else clean_for_speech(line)


def unannounce(line: str) -> str:
    """The Announcer's format off: 'Attention. X. Thank you.' becomes 'X.'"""
    return _ANNOUNCER_CLOSE.sub("", _ANNOUNCER_OPEN.sub("", line)).strip() or line


def chime_plan(parts: list[tuple[str, dict[str, Any]]], opened: tuple[str, ...] = ()
               ) -> list[tuple[bool, dict[str, Any], bool]]:
    """(chime in first, what to play, chime out after) for each part."""
    speakers = [who for who, _ in parts]
    first = {who: speakers.index(who) for who in speakers if who not in opened}
    last = {who: len(speakers) - 1 - speakers[::-1].index(who) for who in speakers}
    return [(first.get(who) == i, play, last[who] == i) for i, (who, play) in enumerate(parts)]


@dataclass
class AnnounceRequest:
    """What to announce and how."""

    facts: str
    task: str = ""
    area: str | None = None
    ignore_schedule: bool = False
    anywhere: bool = True
    voice: str = "glados"
    glados_after: str = ""
    satellite: str | None = None  # speak on this one, whatever room it is in
    glados_line: str = ""  # a fixed GLaDOS line: after the Announcer, or on her own
    wake: bool = False  # an alarm: rings past the sleep and quiet rules
    awake: bool = False  # the person is known to be up: an alarm later is no reason for quiet
    awake_in_bed: bool = False  # in bed but plainly awake (lights, music, phone in hand)
    chime: bool = True  # the beep first; off when it follows something that already had one
    listen: bool = False  # hear the answer, on a satellite that can (a remark to reply to)
    chatter: bool = False  # optional talk (remarks, notices, repeats): not while someone sleeps
    # Something that matters now (the doorbell, a storm warning, the train to catch): past
    # the speaking schedule, a video, "fewer remarks while", modules' quiet and the
    # near-only rule. Sleep, calls and Do Not Disturb still hold.
    important: bool = False


def blocked_reason(
    ctx: RoomContext, ignore_schedule: bool, anywhere: bool, awake: bool = False,
    awake_in_bed: bool = False, important: bool = False,
) -> str:
    """Why she must stay quiet in this room, or '' when she may speak.

    awake: the person is known to be up (for a bedtime nudge), so an alarm later
    on is no reason to think they are asleep. awake_in_bed: they are in bed (or
    in the dark) but plainly awake, so neither is a reason for quiet.
    """
    if not ctx.anyone_home:
        return "nobody is home"  # a pet on the presence sensor is no audience
    if not ignore_schedule and not important and not ctx.may_speak:
        return "outside speaking hours"
    if ctx.in_bed and not awake_in_bed and not (ctx.lights_on and len(ctx.people) <= 1):
        # The light on with one person in the room: in bed, not asleep. With two,
        # one may be reading while the other sleeps: quiet.
        return "someone is in bed"
    if ctx.dark_bedroom and not awake_in_bed:
        return "the bedroom is dark, people may be asleep"
    if ctx.before_alarm and not awake:
        return f"people may be asleep until the {ctx.before_alarm} alarm"
    if "on a call" in ctx.quiet:
        return "someone is on a call"
    if (module := next((q for q in ctx.quiet if q.startswith("addon: ")), None)) and not important:
        return module.removeprefix("addon: ")
    if [q for q in ctx.quiet if not q.startswith("addon: ")]:
        return "do not disturb is on"
    if ctx.watching and not important:
        return "a video is playing"
    if not ctx.satellite and not (anywhere and ctx.any_satellite):
        return "no free voice satellite"
    return ""


def spoken_text(data: dict[str, Any]) -> str:
    """The words a play call says: its message, or the message in a TTS media URL."""
    if message := data.get("message"):
        return str(message)
    media = str(data.get("media_id") or "")
    if media.startswith("media-source://tts/"):
        return parse_qs(urlparse(media).query).get("message", [""])[0]
    return ""


def speaking_time(data: dict[str, Any]) -> float:
    """Seconds a play call takes to hear: 0 for a sound without words."""
    if not WORDS_PER_SECOND or not (text := spoken_text(data)):
        return 0.0
    seconds = len(text.split()) / WORDS_PER_SECOND
    if data.get("preannounce", True):
        seconds += CHIME_SECONDS
    return min(seconds, LONGEST_LINE)


def announcer_media_id(voice_setting: str, line: str) -> str:
    """A media-source URL that speaks the line in the Announcer's voice.

    voice_setting is "tts.engine:voice" or "tts.engine:voice:language", such as
    "tts.piper_2:announcer:en_US". The language defaults to en_US.
    """
    engine, _, rest = voice_setting.partition(":")
    voice, _, language = rest.partition(":")
    return (
        f"media-source://tts/{engine}?message={quote(line, safe='')}"
        f"&language={language or 'en_US'}&voice={voice or 'announcer'}"
    )


_LOGGER = logging.getLogger(__name__)


def _engine_ready(hass: HomeAssistant, voice_setting: str) -> bool:
    """The Announcer's text-to-speech engine exists and is up."""
    state = hass.states.get(voice_setting.partition(":")[0])
    return state is not None and state.state != "unavailable"


def working_voice(hass: HomeAssistant, voice_setting: str) -> str:
    """The Announcer's voice, on an engine that is up. Empty: no such voice now.

    His own engine when it works. Otherwise the voice with the same name on
    another engine (a second Piper, say), so he still sounds like himself when
    a server is off: he is the one who reports that she is unavailable.
    """
    if not voice_setting or _engine_ready(hass, voice_setting):
        return voice_setting
    if "tts" not in hass.config.components:
        return ""
    from homeassistant.components.tts.helper import get_engine_instance  # noqa: PLC0415

    _, _, rest = voice_setting.partition(":")
    voice, _, language = rest.partition(":")
    voice, language = voice or "announcer", language or "en_US"
    for state in sorted(hass.states.async_all("tts"), key=lambda s: s.entity_id):
        if state.state == "unavailable":
            continue
        try:
            engine = get_engine_instance(hass, state.entity_id)
            languages = sorted(getattr(engine, "supported_languages", None) or [],
                               key=lambda name: (name != language, name))
            for name in languages:
                if name[:2].lower() != language[:2].lower():
                    continue
                if any(v.voice_id == voice for v in engine.async_get_supported_voices(name) or []):
                    return f"{state.entity_id}:{voice}:{name}"
        except Exception:  # noqa: BLE001 - one odd engine never costs the line
            _LOGGER.debug("Could not read the voices of %s", state.entity_id, exc_info=True)
    return ""


class Announcer:
    """Speaks through assist satellites, politely."""

    def __init__(self, hass: HomeAssistant, options: dict[str, Any], memory: Any = None) -> None:
        self.hass = hass
        self.options = {**DEFAULTS, **options}
        self.memory = memory  # for quiet mode; optional in tests
        self.day: Any = None  # DayWatch: what kind of day it is (context.py)
        self._turn = asyncio.Lock()  # one announcement at a time: never talk over herself
        # What she said, or why she stayed quiet: newest first, for the sensor.
        self.history: deque[dict[str, Any]] = deque(maxlen=HISTORY)
        self.listeners: list[Callable[[], None]] = []
        self.spoke = self.held = 0  # since the start: for the month report
        self._talking_until: dict[str, float] = {}  # satellite: loop time its line ends

    def quiet_until(self) -> datetime | None:
        """Quiet mode: no unprompted speech until then (alarms still ring)."""
        raw = self.memory.get(QUIET_KEY) if self.memory else None
        until = dt_util.parse_datetime(raw) if raw else None
        if until and until <= dt_util.now():
            self.memory.forget(QUIET_KEY)
            for listener in list(self.listeners):
                listener()
            return None
        return until

    def set_quiet(self, until: datetime | None) -> None:
        """Quiet until then; None ends it."""
        if self.memory is None:
            return
        if until is None:
            self.memory.forget(QUIET_KEY)
        else:
            self.memory.set(QUIET_KEY, until.isoformat())
        for listener in list(self.listeners):
            listener()

    def _record(self, req: AnnounceRequest, result: dict[str, Any]) -> dict[str, Any]:
        last = self.history[0] if self.history else None
        if (not result.get("spoken") and last and not last["spoken"]
                and last["reason"] == result.get("reason", "") and last.get("what") == req.facts):
            # The same thing held back again (a feature retrying until it may
            # speak): one entry, not a history full of it.
            last["at"] = dt_util.now().isoformat()
            return result
        if result.get("spoken"):
            self.spoke += 1
        else:
            self.held += 1
        self.history.appendleft({
            "at": dt_util.now().isoformat(), "voice": req.voice, "area": result.get("area"),
            "spoken": result.get("spoken"), "reason": result.get("reason", ""),
            "speech": result.get("speech", ""), "after": result.get("after", ""),
            "what": req.facts,
        })
        for listener in list(self.listeners):
            listener()
        return result

    async def _play(self, satellite: str, **data: Any) -> None:
        await self._until_free(satellite)
        loop = asyncio.get_running_loop()
        started = loop.time()
        await self.hass.services.async_call(
            "assist_satellite",
            "announce",
            {"entity_id": satellite, **data},
            blocking=True,
        )
        # Back sooner than the line can be said: it is still talking.
        self._talking_until[satellite] = started + speaking_time(data)

    async def _until_free(self, satellite: str) -> None:
        """Wait while the satellite is still speaking.

        Some satellites (an Android display running a voice app) report the
        announce as done before the audio has finished: a second line sent then
        is swallowed. Waiting for "responding" to end lets GLaDOS follow the
        Announcer on every kind of satellite. A satellite that never shows
        "responding" gets the time its last line takes to say.
        """
        if (left := self._talking_until.pop(satellite, 0.0) - asyncio.get_running_loop().time()) > 0:
            await asyncio.sleep(left)
        for _ in range(BUSY_CHECKS):
            state = self.hass.states.get(satellite)
            if state is None or state.state != "responding":
                return
            await asyncio.sleep(BUSY_STEP)

    async def async_announce(
        self, req: AnnounceRequest, context: Context | None = None
    ) -> dict[str, Any]:
        """Announce, or explain why not. Every outcome is kept in the history."""
        from dataclasses import replace
        from .speech import one_not_ones
        req = replace(req, facts=one_not_ones(req.facts),
                      glados_line=one_not_ones(req.glados_line) if req.glados_line else req.glados_line)
        async with self._turn:
            return self._record(req, await self._announce(req, context))

    async def _announce(
        self, req: AnnounceRequest, context: Context | None = None
    ) -> dict[str, Any]:
        area = req.area or (area_of(self.hass, req.satellite) if req.satellite else None)
        ctx = describe(self.hass, area, str(self.options[CONF_SCHEDULE] or "") or None)
        if req.wake:
            reason = "" if (req.satellite or ctx.satellite or ctx.any_satellite) else "no voice satellite"
        elif (until := self.quiet_until()) is not None:
            reason = ("quiet mode" if until.year >= 2100
                      else f"quiet mode until {clock(dt_util.as_local(until))}")
        else:
            reason = blocked_reason(
                ctx, req.ignore_schedule, req.anywhere or bool(req.satellite), req.awake,
                req.awake_in_bed, req.important,
            )
        if not reason and not req.important and ctx.focused:
            focus = self.hass.states.get(ctx.focused[0])
            reason = f"{focus.name if focus else ctx.focused[0]} is on: only what's important"
        if not reason and req.chatter and ctx.busy:
            busy = self.hass.states.get(ctx.busy[0])
            reason = f"{busy.name if busy else ctx.busy[0]} is on"
        if not reason and req.chatter and (sleeper := self._someone_asleep(ctx)):
            # Someone is asleep elsewhere in the house: the optional talk waits.
            reason = f"{sleeper} is asleep"
        if (not reason and not req.wake and not req.satellite and not req.important
                and self.options.get(CONF_NEAR_ONLY, True) and ctx.verifiable and not ctx.sure):
            # Unprompted, she speaks only where someone surely is: not to a room a
            # tracker guessed while they were on the stairs.
            reason = "not sure anyone is near that speaker"
        if reason:
            return {"spoken": False, "reason": reason, "speech": "", "after": "", "area": ctx.area}

        satellite = req.satellite or ctx.satellite or (ctx.any_satellite if req.anywhere else "")
        # (speaker, what to play): chimes are added per speaker by _scene.
        parts: list[tuple[str, dict[str, Any]]] = []
        after = _clean(req.glados_line) if req.glados_line else ""
        kind, _ = character(self.options)
        if req.voice == VOICE_ANNOUNCER:
            line = _clean(req.facts)
            if kind == CHARACTER_PLAIN:
                after = ""  # her remark on the Announcer is a joke; plain has none
            elif after:
                after = await self.async_in_character(after, context)
                if kind == CHARACTER_GLADOS and self.day is not None and random.random() < FRESH_REMARK:
                    # Now and then a remark about today instead of the pool's line
                    # (that line stays the fallback).
                    day = await self.day.async_get()
                    after = drop_repeat(await async_say(
                        self.hass, self.options, f"The facility Announcer announced: {line}",
                        task=("Reply to the Announcer in one short remark, tied to today if it "
                              f"fits. Never repeat what it said. Notes: {day.notes()}"),
                        context=context, fallback=after), line) or after
            elif req.glados_after:
                # Written before anything plays, so she follows without a pause.
                # The Announcer's line is the fact; her instruction is short and
                # holds nothing worth reading aloud. No remark beats an echo.
                after = await async_say(
                    self.hass,
                    self.options,
                    f"The facility Announcer announced: {req.facts}",
                    task=(
                        "Reply to the Announcer in one short remark. Never repeat what it "
                        f"said. {req.glados_after}"
                    ).strip(),
                    context=context,
                    fallback="",
                )
                after = drop_repeat(after, line)
            if (self.day is not None and not req.wake and _ROUTINE.match(line)
                    and random.random() < ASIDE_CHANCE):
                if aside := (await self.day.async_get()).aside():
                    line = f"{line} {aside}"
            # His speech engine is gone (a server off): the same voice elsewhere, or
            # else the satellite's own voice, rather than the announcement failing.
            announcer = working_voice(self.hass, str(self.options[CONF_ANNOUNCER_VOICE] or ""))
            if not self.options.get(CONF_ANNOUNCER, True):
                # No Announcer: the main character says the fact, in its own voice,
                # without the facility's format, then its remark: one turn, one chime pair.
                bare = unannounce(line)
                line = await self.async_in_character(
                    Own(bare) if isinstance(line, Own) else bare, context)
                parts.append((VOICE_GLADOS, {"message": line}))
            else:
                line = await translate(self.hass, self.options, line, context)
                # No Announcer voice set up: the satellite's own voice reads it.
                parts.append((VOICE_ANNOUNCER, {"media_id": announcer_media_id(announcer, line)}
                              if announcer else {"message": line}))
            if after:
                parts.append((VOICE_GLADOS, {"message": after}))
        elif after:
            # A fixed GLaDOS line on her own (a set piece): spoken as written, or
            # in the chosen character.
            line, after = await self.async_in_character(after, context), ""
            parts.append((VOICE_GLADOS, {"message": line}))
        else:
            who = (
                f"The person in the room is {ctx.people[0]}. "
                if len(ctx.people) == 1
                else ""
            )
            line = await async_say(
                self.hass,
                self.options,
                req.facts,
                task=f"Unprompted announcement. {who}{req.task}".strip(),
                context=context,
            )
            parts.append((VOICE_GLADOS, {"message": line}))
        await self._scene(satellite, parts, opened=() if req.chime else (parts[0][0],),
                          listen=req.listen and satellite == ctx.ask_satellite)
        return {"spoken": True, "reason": "", "speech": line, "after": after, "area": ctx.area}

    async def async_ask(self, ctx: RoomContext, question: str, yes: str, no: str,
                        follow_up: bool = False, awake_in_bed: bool = False) -> str | None:
        """Ask out loud in this room and hear yes or no.

        Returns yes, no or none (no answer), or None when she may not speak there now.
        follow_up: straight after another question, so no beep and no rules again."""
        req = AnnounceRequest(facts=question, area=ctx.area)
        async with self._turn:
            reason = ""
            if not follow_up:
                reason = "quiet mode" if self.quiet_until() else blocked_reason(
                    ctx, awake_in_bed, False, awake_in_bed, awake_in_bed)
                if not reason and (sleeper := self._someone_asleep(ctx)):
                    reason = f"{sleeper} is asleep"
                if not reason and not ctx.ask_satellite:
                    reason = "no voice satellite that can listen"
            if reason:
                self._record(req, {"spoken": False, "reason": reason, "area": ctx.area})
                return None
            question, yes, no = [await self.async_in_character(_clean(t)) for t in (question, yes, no)]
            own_chime = ctx.ask_satellite in label_entities(self.hass, LABEL_OWN_CHIME)
            beep = str(self.options.get(CONF_BEEP_IN) or "")
            data: dict[str, Any] = {
                "entity_id": ctx.ask_satellite, "question": question,
                "preannounce": bool(beep) and not own_chime and not follow_up,
                "answers": [{"id": "yes", "sentences": COMFORT_YES_WORDS},
                            {"id": "no", "sentences": COMFORT_NO_WORDS}],
            }
            if data["preannounce"]:
                data["preannounce_media_id"] = beep
            await self._until_free(ctx.ask_satellite)
            try:
                reply = await self.hass.services.async_call(
                    "assist_satellite", "ask_question", data, blocking=True, return_response=True)
            except Exception:  # noqa: BLE001 - not understood counts as no answer
                reply = None
            answer = (reply or {}).get("id") or "none"
            said = {"yes": yes, "no": no}.get(answer, "")
            if said:
                await self._play(ctx.ask_satellite, message=said, preannounce=False)
            self._record(req, {"spoken": True, "speech": question, "after": said, "area": ctx.area})
            return answer

    def _someone_asleep(self, ctx: RoomContext) -> str:
        """The name of someone at home asleep (a night noted, not up yet), other than
        those in this room, whose own rules apply. Empty when nobody is."""
        if self.memory is None:
            return ""
        from .people import people_home  # people imports nothing from here
        here = set(ctx.people)
        now = dt_util.now()
        for person in people_home(self.hass):
            at = self.memory.stored_at(f"asleep {person.entity_id}")
            up = self.memory.stored_at(f"up {person.entity_id}")
            if (at is not None and now - at < SLEEP_AT_MOST and (up is None or up < at)
                    and person.name not in here and person.name.capitalize() not in here):
                return person.name.capitalize()
        return ""

    async def async_in_character(self, line: str, context: Context | None = None) -> str:
        """A fixed line, said by the chosen character, in the language of her voice.

        A line written for that character (GLaDOS's, or one from cast.py) is said as it
        is; any other is put in the character's words."""
        kind, _ = character(self.options)
        if not line:
            return line
        if kind == CHARACTER_GLADOS or isinstance(line, Own):
            return await translate(self.hass, self.options, line, context)
        task = (IN_PLAIN if kind == CHARACTER_PLAIN else IN_CUSTOM)
        return await async_say(self.hass, self.options, line, task=task, context=context,
                               fallback=line)

    async def _scene(self, satellite: str, parts: list[tuple[str, dict[str, Any]]],
                     opened: tuple[str, ...] = (), listen: bool = False) -> None:
        """Play the parts with a chime around each speaker's turn, as the facility does.

        A speaker's first part opens with the chime-in, their last part closes with
        the chime-out. So the Announcer, then GLaDOS: in, Announcer, out, in,
        GLaDOS, out. The Announcer cutting into GLaDOS nests: in, GLaDOS, in,
        Announcer, out, GLaDOS, out. A speaker in opened already had their
        chime-in (a birthday song before her line).
        """
        own_chime = satellite in label_entities(self.hass, LABEL_OWN_CHIME)
        beep_in = "" if own_chime else str(self.options[CONF_BEEP_IN] or "")
        beep_out = "" if own_chime else str(self.options[CONF_BEEP_OUT] or "")
        plan = chime_plan(parts, opened)
        for i, (open_, play, close) in enumerate(plan):
            chime: dict[str, Any] = {"preannounce": bool(open_ and beep_in)}
            if chime["preannounce"]:
                chime["preannounce_media_id"] = beep_in
            if listen and i == len(plan) - 1 and "message" in play:
                # Her remark, and then the satellite listens: the answer goes to her.
                await self._until_free(satellite)
                await self.hass.services.async_call(
                    "assist_satellite", "start_conversation",
                    {"entity_id": satellite, "start_message": play["message"],
                     "extra_system_prompt": f"You just said, unprompted: {play['message']} If they "
                     "answer, reply in one short sentence. If it makes no sense, let it go.", **chime},
                    blocking=True)
                return
            await self._play(satellite, **play, **chime)
            if close and beep_out:
                await self._play(satellite, media_id=beep_out, preannounce=False)

    async def async_test(
        self,
        satellite: str | None = None,
        context: Context | None = None,
        co2: float | None = None,
        style: str = STYLE_ANNOUNCER,
        reminder: bool = False,
    ) -> dict[str, Any]:
        """The CO2 warning once, as it would sound: beeps, the voices, the lines.

        Uses the room's real CO2 reading unless co2 pretends another one.
        """
        from .air import co2_request  # air imports this module

        area = area_of(self.hass, satellite) if satellite else None
        ctx = describe(self.hass, area, None)
        room = area_name(self.hass, ctx.area) if ctx.area else "facility"
        ppm = co2 if co2 is not None else (ctx.co2 or CO2_CRITICAL)
        req = co2_request(style, ctx.area, room, ppm, reminder, satellite)
        req.ignore_schedule = True
        return await self.async_announce(req, context)
