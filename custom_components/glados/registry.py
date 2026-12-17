"""Small lookups in Home Assistant's area, device, entity and label registries.

These mirror the template functions the scripts use (area_entities, area_id,
label_entities), so the integration finds the same things the scripts did.
"""

from __future__ import annotations

from functools import lru_cache
import re

from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    label_registry as lr,
)


def area_of(hass: HomeAssistant, entity_id: str) -> str | None:
    """The area of an entity, or of its device when the entity has none."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None:
        return None
    if entry.area_id:
        return entry.area_id
    if entry.device_id and (device := dr.async_get(hass).async_get(entry.device_id)):
        return device.area_id
    return None


def area_entities(hass: HomeAssistant, area_id: str) -> list[str]:
    """Every entity in an area, including entities that inherit their device's."""
    ent_reg = er.async_get(hass)
    ids = {e.entity_id for e in er.async_entries_for_area(ent_reg, area_id)}
    for device in dr.async_entries_for_area(dr.async_get(hass), area_id):
        for entry in er.async_entries_for_device(ent_reg, device.id):
            if entry.area_id is None:
                ids.add(entry.entity_id)
    return sorted(ids)


def area_name(hass: HomeAssistant, area_id: str) -> str:
    """The area's display name, or '' when it does not exist."""
    area = ar.async_get(hass).async_get_area(area_id)
    return area.name if area else ""


def resolve_area(hass: HomeAssistant, value: str | None) -> str | None:
    """Turn an area id or an area name (as Bermuda reports it) into an area id."""
    if not value:
        return None
    reg = ar.async_get(hass)
    if area := reg.async_get_area(value):
        return area.id
    if area := reg.async_get_area_by_name(value):
        return area.id
    return None


def label_entities(hass: HomeAssistant, label: str) -> set[str]:
    """Entities with a label (by name or id), directly or through their device."""
    label_reg = lr.async_get(hass)
    found = label_reg.async_get_label(label) or label_reg.async_get_label_by_name(label)
    if found is None:
        return set()
    ent_reg = er.async_get(hass)
    ids = {e.entity_id for e in er.async_entries_for_label(ent_reg, found.label_id)}
    for device in dr.async_entries_for_label(dr.async_get(hass), found.label_id):
        ids.update(e.entity_id for e in er.async_entries_for_device(ent_reg, device.id))
    return ids


def device_of(hass: HomeAssistant, entity_id: str) -> str | None:
    """The device id of an entity."""
    entry = er.async_get(hass).async_get(entity_id)
    return entry.device_id if entry else None


def device_entities(hass: HomeAssistant, device_id: str) -> list[str]:
    """Every entity of a device."""
    return [
        e.entity_id
        for e in er.async_entries_for_device(er.async_get(hass), device_id)
    ]


@lru_cache(maxsize=16384)
def _bed_name(name: str) -> bool:
    from .const import BED_PATTERN
    return bool(re.search(BED_PATTERN, name))


def bed_sensor(hass: HomeAssistant, entity_id: str) -> bool:
    """A sensor on a bed, by its id or its name: 'Bed Sensor Seat 1' counts even when
    its id says something else entirely (a pressure mat reused from another product)."""
    if _bed_name(entity_id):
        return True
    state = hass.states.get(entity_id)
    return bool(state is not None and state.name and _bed_name(state.name.lower().replace(" ", "_")))


# Names that say what a thing is made by or measures, not what it is: "Flower care",
# "Smart plug 3", "TS011F", "Soil moisture", "Shelly Plug S 1A2B".
_GENERIC = re.compile(
    r"^(the\s+)?((smart\s+)?(plug|socket|outlet|switch|sensor|meter|relay|device|power|energy|"
    r"moisture|soil|humidity|temperature|contact|vibration|door|window|light|lamp|bulb|"
    r"flower\s*care|mi\s*flora|plant\s*sensor|fyta|tuya|shelly|sonoff|tapo|kasa|aqara|xiaomi|"
    r"ikea|hue|zigbee|z-?wave|ble|wifi|mini|pro|s|[0-9a-f]{2,}|ts\d+\w*|[a-z]{1,4}\d+\w*|\d+)"
    r"[\s_\-.:()#]*)+$", re.I)
_MEASURE = re.compile(
    r"\s*\b(soil\s*)?(moisture|humidity|power|energy|consumption|current|voltage|battery|"
    r"contact|opening|vibration|occupancy|state|status|vocht(igheid)?|feuchtigkeit|vermogen)\s*$",
    re.I)


def spoken_name(hass: HomeAssistant, entity_id: str, kind: str = "") -> str:
    """What to call a thing out loud, without asking anyone to rename it.

    Its own name ("Monstera moisture" → "Monstera"); when that only says what it is
    made by or measures ("Flower care", "Smart plug 3 power"), the name given to its
    device; else, with kind, its room and kind ("kitchen plant"); else its own name.
    """
    state = hass.states.get(entity_id)
    own = _MEASURE.sub("", state.name if state and state.name else "").strip()
    if own and not _GENERIC.match(own):
        return own
    if (device_id := device_of(hass, entity_id)) and (
            device := dr.async_get(hass).async_get(device_id)):
        given = _MEASURE.sub("", device.name_by_user or "").strip()
        if given and not _GENERIC.match(given):
            return given
    if kind and (area := area_of(hass, entity_id)) and (room := area_name(hass, area)):
        return f"{room.lower()} {kind}"
    return own or kind or entity_id.split(".", 1)[-1].replace("_", " ")
