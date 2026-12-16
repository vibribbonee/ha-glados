"""A satellite whose voice assistant broke is moved to one that works, and back.

A voice assistant (an Assist pipeline) is a chain: speech-to-text, a conversation
agent, text-to-speech. When one link lives on a computer that is off (a laptop with
Whisper, Piper or Ollama), every satellite using it goes deaf or mute. Every half
minute she looks at each satellite's assistant: when a link is missing or
unavailable, she switches that satellite to a working assistant (the one set as
"Backup voice assistant", or else the first one whose links all work, preferring
one that talks to her). When the original has worked again for a few minutes, the
satellite goes back. A speech service whose set-up failed for good, because its computer
was off while Home Assistant started, is set up again every five minutes: Home Assistant
itself only does that for some failures. Someone choosing another assistant by hand ends it: their
choice stays.

When satellites move she says so once, if someone is up and about: the Announcer
reports that the central core is offline, and later that it is back, and for how
long it was gone. The same when only her chat agent is down (Ollama on a computer
that is off) and a backup agent answers for her. Not again within six hours, so a computer that comes and goes
is not a running commentary. Off with "Say when her main systems go down".
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .announce import AnnounceRequest
from .const import CONF_BACKUP_PIPELINE, CONF_CORE_NOTICES, CONF_SWITCH_VOICE, VOICE_ANNOUNCER
from .agents import main_down
from .setpieces import core_lines

if TYPE_CHECKING:
    from . import GladosData

_LOGGER = logging.getLogger(__name__)
KEY = "voice swap "  # memory, per select: {"from": option, "to": name, "well": iso time}
BACK_AFTER = timedelta(minutes=3)  # the original must work this long before going back
PREFERRED = "preferred"
CORE = "core away"  # memory: {"since": iso time, "said": null until announced or given up}
CORE_SAID = "core said"  # memory: when it was last announced
CORE_AGAIN = timedelta(hours=6)
CORE_SETTLED = timedelta(minutes=2)  # not for a blink of the network
CORE_STALE = timedelta(minutes=15)
REVIVE_EVERY = timedelta(minutes=5)
BUSY = ("listening", "processing", "responding")


def _up(hass: HomeAssistant, engine: str | None) -> bool:
    """A link is fine when it isn't an entity (a cloud provider name) or its entity is up."""
    if not engine or "." not in engine:
        return True
    state = hass.states.get(engine)
    return state is not None and state.state != "unavailable"


def works(hass: HomeAssistant, pipeline: Any) -> bool:
    """Every link of the voice assistant is there."""
    return all(_up(hass, getattr(pipeline, part, None))
               for part in ("stt_engine", "conversation_engine", "tts_engine"))


def _glados(hass: HomeAssistant, agent: str | None) -> bool:
    entry = er.async_get(hass).async_get(agent) if agent else None
    return entry is not None and entry.platform == "glados"


class VoiceBackup:
    """Moves satellites off a broken voice assistant, and back when it works again."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data
        self._revived: dict[str, datetime] = {}  # config entry -> when it was last set up again

    def _revive(self, pipelines: list[Any]) -> None:
        """Set up the services of the voice assistants again whose set-up failed."""
        registry, now = er.async_get(self.hass), dt_util.now()
        for engine in {e for p in pipelines for e in (p.stt_engine, p.tts_engine) if e and "." in e}:
            entity = registry.async_get(engine)
            entry = self.hass.config_entries.async_get_entry(entity.config_entry_id or "") if entity else None
            if entry is None or entry.state is not ConfigEntryState.SETUP_ERROR:
                continue
            if now - self._revived.get(entry.entry_id, now - REVIVE_EVERY) < REVIVE_EVERY:
                continue
            self._revived[entry.entry_id] = now
            _LOGGER.debug("Setting up %s again for %s", entry.title, engine)
            self.hass.config_entries.async_schedule_reload(entry.entry_id)

    def _pipelines(self) -> tuple[list[Any], Any] | None:
        if "assist_pipeline" not in self.hass.config.components:
            return None
        from homeassistant.components import assist_pipeline
        try:
            return (assist_pipeline.async_get_pipelines(self.hass),
                    assist_pipeline.async_get_pipeline(self.hass))
        except Exception:  # noqa: BLE001 - no pipelines set up: nothing to switch
            return None

    def _selects(self) -> list[str]:
        """Each satellite's (first) assistant select."""
        registry = er.async_get(self.hass)
        satellites = {e.device_id for e in registry.entities.values()
                      if e.domain == "assist_satellite" and e.device_id}
        return sorted(
            e.entity_id for e in registry.entities.values()
            if e.domain == "select" and e.translation_key == "pipeline"
            and e.device_id in satellites)

    def _busy(self, select: str) -> bool:
        registry = er.async_get(self.hass)
        entry = registry.async_get(select)
        device = entry.device_id if entry else None
        return device is not None and any(
            (s := self.hass.states.get(e.entity_id)) is not None and s.state in BUSY
            for e in registry.entities.values()
            if e.domain == "assist_satellite" and e.device_id == device)

    def _backup(self, pipelines: list[Any], broken: Any) -> Any:
        options = self.data.options
        wanted = str(options.get(CONF_BACKUP_PIPELINE) or "")
        usable = [p for p in pipelines if p is not broken and p.stt_engine and p.tts_engine
                  and works(self.hass, p)]
        if wanted:
            return next((p for p in usable if p.name == wanted), None)
        usable.sort(key=lambda p: (not _glados(self.hass, p.conversation_engine), p.name))
        return usable[0] if usable else None

    async def async_tick(self, now: datetime | None = None) -> dict[str, Any] | None:
        if self.hass.state is not CoreState.running:
            return None  # still starting: what isn't there yet is not down
        found = self._pipelines()
        if found is None:
            return None
        pipelines, preferred = found
        self._revive(pipelines)
        by_name = {p.name: p for p in pipelines}
        memory = self.data.memory
        switch = bool(self.data.options.get(CONF_SWITCH_VOICE, True))
        moved: dict[str, str] = {}
        for select in self._selects():
            state = self.hass.states.get(select)
            if state is None or state.state == "unavailable":
                continue
            swap = json.loads(memory.get(KEY + select) or "null")
            if swap:
                if state.state != swap["to"]:  # chosen by hand since: theirs stays
                    memory.forget(KEY + select)
                    continue
                original = preferred if swap["from"] == PREFERRED else by_name.get(swap["from"])
                if original is None:  # the original is gone: stay on the backup
                    memory.forget(KEY + select)
                    continue
                if not switch or works(self.hass, original):
                    since = dt_util.parse_datetime(swap.get("well") or "")
                    if switch and since is None:
                        swap["well"] = dt_util.now().isoformat()
                        memory.set(KEY + select, json.dumps(swap))
                    elif (not switch or dt_util.now() - since >= BACK_AFTER) and not self._busy(select):
                        await self._select(select, swap["from"])
                        memory.forget(KEY + select)
                        moved[select] = swap["from"]
                        _LOGGER.info("%s is back on its own voice assistant", select)
                elif swap.get("well"):
                    swap.pop("well")
                    memory.set(KEY + select, json.dumps(swap))
                continue
            if not switch:
                continue
            current = preferred if state.state == PREFERRED else by_name.get(state.state)
            if current is None or works(self.hass, current) or self._busy(select):
                continue
            backup = self._backup(pipelines, current)
            if backup is None:
                continue
            memory.set(KEY + select, json.dumps({"from": state.state, "to": backup.name}))
            await self._select(select, backup.name)
            moved[select] = backup.name
            _LOGGER.warning("Voice assistant %s has a part down; %s now uses %s",
                            current.name, select, backup.name)
        await self._core_notice()
        return moved or None

    async def _core_notice(self) -> None:
        """The Announcer on her main systems: down for a few minutes, and back."""
        memory = self.data.memory
        swapped = any(memory.get(KEY + select) for select in self._selects()) or main_down(memory)
        raw = memory.get(CORE)
        now = dt_util.now()
        if swapped and not raw:
            last = dt_util.parse_datetime(memory.get(CORE_SAID) or "")
            recent = last is not None and now - last < CORE_AGAIN
            memory.set(CORE, json.dumps({"since": now.isoformat(), "said": False if recent else None}))
        elif raw:
            core = json.loads(raw)
            gone = now - dt_util.parse_datetime(core["since"])
            if not swapped:
                memory.forget(CORE)
                if core["said"]:  # nobody heard she was gone: nothing to come back from
                    await self._say_core(True, round(gone.total_seconds() / 60))
            elif core["said"] is None and gone >= CORE_SETTLED:
                if await self._say_core(False):
                    memory.set(CORE_SAID, now.isoformat())
                    memory.set(CORE, json.dumps({**core, "said": True}))
                elif gone >= CORE_STALE:  # nobody around to tell: old news by now
                    memory.set(CORE, json.dumps({**core, "said": False}))

    async def _say_core(self, back: bool, minutes: int = 0) -> bool:
        if not self.data.options.get(CONF_CORE_NOTICES, True):
            return False
        line, remark = core_lines(back, minutes)
        result = await self.data.announcer.async_announce(AnnounceRequest(
            facts=line, voice=VOICE_ANNOUNCER, glados_line=remark, chatter=True))
        return bool(result.get("spoken"))

    async def _select(self, select: str, option: str) -> None:
        await self.hass.services.async_call(
            "select", "select_option", {"entity_id": select, "option": option}, blocking=True)
