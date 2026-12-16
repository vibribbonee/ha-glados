"""Modules that used to be built in: a notice where the house used one.

Trains, parcels and the label printer were part of GLaDOS until 0.39.0, music and
plants until 0.40.0, appliances and the welcome light until 0.41.0; now they are marketplace modules. A house that has what one of them reads gets a Repairs notice
saying so, with the one step: install it from her page. The notice goes away once it
is installed, or when the house no longer has what it reads.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from ..const import DOMAIN
from .local import LOADED

RAIL = {"nederlandse_spoorwegen", "nmbs", "deutsche_bahn", "db", "trafikverket_train",
        "irish_rail_transport", "rejseplanen", "london_underground", "vasttrafik"}
PARCELS = {"seventeentrack", "parcelapp", "postnl", "aftership", "dhl", "ups", "fedex", "parcel"}
MOVED = {
    "trains": ("Trains", RAIL),
    "parcels": ("Parcels", PARCELS),
    "label_printer": ("Label printer", {"brother_label_printer"}),
    "music": ("Music", {"music_assistant"}),
    "plants": ("Plants", {"plant"}),
    "appliances": ("Appliances", set()),
    "welcome_light": ("Welcome light", set()),
}


def _has(hass: HomeAssistant, key: str, domains: set[str], options: dict) -> bool:
    if key == "trains" and options.get("departure_sensors"):
        return True  # picked in her old settings
    if key == "plants" and (hass.states.async_entity_ids("plant") or any(
            s.attributes.get("device_class") == "moisture" for s in hass.states.async_all("sensor"))):
        return True
    if key in ("appliances", "welcome_light"):
        from ..const import LABEL_APPLIANCE, LABEL_WELCOME
        from ..registry import label_entities
        return bool(label_entities(hass, LABEL_APPLIANCE if key == "appliances" else LABEL_WELCOME))
    if any(hass.config_entries.async_entries(domain) for domain in domains):
        return True
    if not domains:
        return False
    return any(entry.platform in domains for entry in er.async_get(hass).entities.values())


def check(hass: HomeAssistant, options: dict) -> list[str]:
    """Raise or clear the notices. Returns the keys with a notice, for tests."""
    installed = set(hass.data.get(LOADED, {}))
    raised = []
    for key, (name, domains) in MOVED.items():
        issue = f"module_moved_{key}"
        if key not in installed and _has(hass, key, domains, options):
            ir.async_create_issue(hass, DOMAIN, issue, is_fixable=False, is_persistent=False,
                                  severity=ir.IssueSeverity.WARNING, translation_key="module_moved",
                                  translation_placeholders={"name": name})
            raised.append(key)
        else:
            ir.async_delete_issue(hass, DOMAIN, issue)
    return raised
