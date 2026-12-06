"""Which speaker you actually hear.

A TV that sends its sound to a soundbar (ARC, optical, Bluetooth) ignores its own
volume. HA knows this from the TV's sound output attribute, so a volume request
for the TV goes to the speaker in the same room that is playing instead.
"""

from __future__ import annotations

import re

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.const import ATTR_SUPPORTED_FEATURES
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .registry import area_of, device_of

_EXTERNAL = ("external", "arc", "optical", "bt_soundbar", "bluetooth", "headphone", "lineout")
_LIVE = ("playing", "paused", "on", "idle", "buffering")
_SOUND_SYSTEM = re.compile(r"sound ?bar|soundtouch|receiver|\bavr\b|home ?theat|hw-q|\bbeam\b|\barc\b|"
                           r"\bplaybar|sonos ray|denon|marantz|yamaha|onkyo|\bsub\b", re.I)


def _can_set_volume(state: State) -> bool:
    features = int(state.attributes.get(ATTR_SUPPORTED_FEATURES) or 0)
    return bool(features & MediaPlayerEntityFeature.VOLUME_SET)


def sends_sound_elsewhere(state: State) -> bool:
    """True when this player's sound comes out of another device."""
    output = str(state.attributes.get("sound_output") or "").lower()
    return any(word in output for word in _EXTERNAL)


GENERIC = re.compile(r"^(the |my |this |that )?(music|song|track|speaker|speakers|sound|audio|"
                     r"it|volume|player|media|tunes|stuff|muziek|geluid|speaker hier)$", re.I)


def plain_name(name: str) -> str:
    """'' for words that name no device ('the music', 'speaker', 'it')."""
    name = (name or "").strip()
    return "" if GENERIC.match(name) else name


def find_player(hass: HomeAssistant, name: str, area: str | None = None) -> str | None:
    """A media player by name, alias or entity id; empty name: the one playing."""
    wanted = plain_name(name).lower()
    reg = er.async_get(hass)
    players = hass.states.async_all("media_player")
    if wanted:
        for s in players:
            entry = reg.async_get(s.entity_id)
            aliases = {a.lower() for a in (entry.aliases if entry else ()) if isinstance(a, str)}
            if wanted in (s.entity_id, s.object_id, s.name.lower()) or wanted in aliases:
                return s.entity_id
        return None
    from .tools_more import player_area  # a Music Assistant player takes its speaker's room

    # What you hear: playing first; then a speaker or TV that is on without
    # "playing" (a soundbar on the TV's HDMI while gaming, a TV on an input).
    playing = [s for s in players if s.state == "playing" and _can_set_volume(s)]
    on = [s for s in players if s.state in ("on", "buffering") and _can_set_volume(s)]
    for found in (playing, on):
        in_area = [s for s in found if area and player_area(hass, s.entity_id) == area]
        if in_area:
            return in_area[0].entity_id
    if playing or on:
        return (playing or on)[0].entity_id
    # Nothing playing in a way she can see: in this room, the soundbar or TV (a Cast
    # soundbar shows "idle" or "off" while the console plays through HDMI).
    if area:
        sound = [s for s in players if s.state not in ("unavailable", "unknown")
                 and _can_set_volume(s) and player_area(hass, s.entity_id) == area
                 and ("soundbar" in s.name.lower() or s.attributes.get("device_class") == "tv")]
        sound.sort(key=lambda s: "soundbar" not in s.name.lower())  # the soundbar is what you hear
        if sound:
            return sound[0].entity_id
    return None


def audible_player(hass: HomeAssistant, entity_id: str) -> str:
    """The player whose volume you actually hear for this one."""
    state = hass.states.get(entity_id)
    if state is None or not sends_sound_elsewhere(state):
        return entity_id
    area = area_of(hass, entity_id)
    candidates = [
        s
        for s in hass.states.async_all("media_player")
        if s.entity_id != entity_id
        and s.state in _LIVE
        and _can_set_volume(s)
        and s.attributes.get("device_class") != "tv"
        and area_of(hass, s.entity_id) == area
    ]
    # Only what a TV can actually play through: the device its input names (an LG
    # shows the soundbar's model, "HW-Q990H", as the source), or one named like a
    # sound system. Never a voice assistant or a smart display in the same room.
    source = str(state.attributes.get("source") or "").lower()
    reg = dr.async_get(hass)

    def model(s: State) -> str:
        device = reg.async_get(device_of(hass, s.entity_id) or "")
        return " ".join(filter(None, (device.model, device.name) if device else ())).lower()

    named = [s for s in candidates if source and (source in model(s) or source in s.name.lower())]
    systems = [s for s in candidates if _SOUND_SYSTEM.search(f"{s.name} {model(s)}")]
    arc = "arc" in str(state.attributes.get("sound_output") or "").lower()
    for found in (named, systems):
        if arc:
            # Over ARC the TV's own volume reaches the soundbar (HDMI-CEC); the
            # soundbar's own player only counts while it plays something itself.
            found = [s for s in found if s.state == "playing"]
        if found:
            found.sort(key=lambda s: s.state != "playing")
            return found[0].entity_id
    return entity_id  # the TV's own volume
