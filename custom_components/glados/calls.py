"""On a call: the music in that room pauses, and she keeps quiet there.

A phone's call state (the Home Assistant app on Android reports "offhook" during a
call) or a desk phone's "on a call" sensor in a room. While it lasts, the music
playing in the caller's room pauses and that room counts as Do Not Disturb, so no
announcement talks over the call (safety alarms still do). When the call ends, the
music she paused plays again; anything you changed by hand in between stays as you
left it.

When she doesn't know which room the caller is in, nothing is paused and the whole
house keeps quiet until the call ends.
"""

from __future__ import annotations

from functools import lru_cache
import json
import re
from typing import TYPE_CHECKING

from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, callback

from .const import CONF_CALLS, LABEL_IGNORE
from .people import person_area, real_people, tracker_devices
from .registry import area_of, device_entities, label_entities

if TYPE_CHECKING:
    from . import GladosData

EVERYWHERE = "*"
_PHONE_STATE = re.compile(r"^sensor\..*_(phone|call)_state$")
_DESK = re.compile(r"on_?a?_?call|in_?a?_?call|call_active|calling|in_gesprek|telefonat", re.I)
_ON_CALL = ("offhook", "on", "active", "in_call", "talking", "connected")
PAUSED = "call paused"  # memory: {call entity: [media players she paused]}


@lru_cache(maxsize=16384)  # asked for every change in the house
def _is_call_sensor(entity_id: str) -> bool:
    return bool(_PHONE_STATE.match(entity_id)) or (
        entity_id.startswith(("binary_sensor.", "sensor.")) and bool(_DESK.search(entity_id)))


def calls(hass: HomeAssistant) -> dict[str, str]:
    """Each call going on now: its sensor, and the room (EVERYWHERE when unknown)."""
    found: dict[str, str] = {}
    ignored = label_entities(hass, LABEL_IGNORE)
    owners: dict[str, str] = {}
    for person in real_people(hass):
        for device in tracker_devices(hass, person):
            for entity_id in device_entities(hass, device):
                owners[entity_id] = person.entity_id
    for state in hass.states.async_all(("sensor", "binary_sensor")):
        if (str(state.state).lower() not in _ON_CALL or state.entity_id in ignored
                or not _is_call_sensor(state.entity_id)):
            continue
        area = area_of(hass, state.entity_id)
        if area is None and (owner := owners.get(state.entity_id)):
            area = person_area(hass, owner)
        found[state.entity_id] = area or EVERYWHERE
    return found


def call_rooms(hass: HomeAssistant) -> set[str]:
    return set(calls(hass).values())


class Calls:
    """Pauses the music for a call and plays it again after."""

    def __init__(self, hass: HomeAssistant, data: GladosData) -> None:
        self.hass = hass
        self.data = data

    @callback
    def start(self) -> CALLBACK_TYPE:
        return self.hass.bus.async_listen("state_changed", self._changed)

    @callback
    def _changed(self, event: Event) -> None:
        new, old = event.data.get("new_state"), event.data.get("old_state")
        if new is None or not _is_call_sensor(new.entity_id) or not self.data.options.get(CONF_CALLS, True):
            return
        was = old is not None and str(old.state).lower() in _ON_CALL
        now = str(new.state).lower() in _ON_CALL
        if now and not was:
            self.hass.async_create_task(self._pause(new.entity_id))
        elif was and not now:
            self.hass.async_create_task(self._resume(new.entity_id))

    def _paused(self) -> dict[str, list[str]]:
        return json.loads(self.data.memory.get(PAUSED) or "{}")

    async def _pause(self, call: str) -> None:
        area = calls(self.hass).get(call)
        if not area or area == EVERYWHERE:
            return
        playing = [s.entity_id for s in self.hass.states.async_all("media_player")
                   if s.state == "playing" and area_of(self.hass, s.entity_id) == area]
        if not playing:
            return
        await self.hass.services.async_call("media_player", "media_pause", {"entity_id": playing},
                                            blocking=True, context=Context())
        self.data.memory.set(PAUSED, json.dumps({**self._paused(), call: playing}))

    async def _resume(self, call: str) -> None:
        paused = self._paused()
        players = paused.pop(call, [])
        self.data.memory.set(PAUSED, json.dumps(paused)) if paused else self.data.memory.forget(PAUSED)
        still = [p for p in players if self.hass.states.is_state(p, "paused")]
        if still:
            await self.hass.services.async_call("media_player", "media_play", {"entity_id": still},
                                                blocking=True, context=Context())
