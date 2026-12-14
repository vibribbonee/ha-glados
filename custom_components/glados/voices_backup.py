"""A satellite whose voice assistant broke is moved to one that works, and back.

A voice assistant (an Assist pipeline) is a chain: speech-to-text, a conversation
agent, text-to-speech. When one link lives on a computer that is off (a laptop with
Whisper, Piper or Ollama), every satellite using it goes deaf or mute. Every half
minute she looks at each satellite's assistant: when a link is missing or
unavailable, she switches that satellite to a working assistant (the one set as
"Backup voice assistant", or else the first one whose links all work, preferring
one that talks to her). When the original has worked again for a few minutes, the
satellite goes back. Someone choosing another assistant by hand ends it: their
choice stays.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import CONF_BACKUP_PIPELINE, CONF_SWITCH_VOICE

if TYPE_CHECKING:
    from . import GladosData

_LOGGER = logging.getLogger(__name__)
KEY = "voice swap "  # memory, per select: {"from": option, "to": name, "well": iso time}
BACK_AFTER = timedelta(minutes=3)  # the original must work this long before going back
PREFERRED = "preferred"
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
        found = self._pipelines()
        if found is None:
            return None
        pipelines, preferred = found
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
        return moved or None

    async def _select(self, select: str, option: str) -> None:
        await self.hass.services.async_call(
            "select", "select_option", {"entity_id": select, "option": option}, blocking=True)
