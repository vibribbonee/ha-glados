"""Her labels, made in Home Assistant so they're there to pick, with what each does.

Created once at setup when missing (by id or name); never changed or removed
afterwards, so a label you renamed, recoloured or deleted stays as you left it.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import label_registry as lr

from .const import (
    LABEL_APPLIANCE,
    LABEL_BEDROOM,
    LABEL_COOLING,
    LABEL_DOOR,
    LABEL_FIRE_RISK,
    LABEL_IGNORE,
    LABEL_GLADOS,
    LABEL_HEATING,
    LABEL_LEFT_ON,
    LABEL_OWN_CHIME,
    LABEL_QUIET,
    LABEL_RING,
    LABEL_SPEAKER,
    LABEL_WELCOME,
)

# id: (name, icon, colour, description). The id is what the name slugifies to.
LABELS: dict[str, tuple[str, str, str, str]] = {
    LABEL_GLADOS: ("GLaDOS", "mdi:robot-outline", "orange",
                   "She knows about this: a thermometer, a light, a weather entity."),
    LABEL_SPEAKER: ("GLaDOS speaker", "mdi:speaker-message", "orange",
                    "The voice satellite she speaks on in its room, when the room has more than one."),
    LABEL_RING: ("GLaDOS ring", "mdi:bell-ring-outline", "orange",
                 "A button or script that rings a phone, keys or a tag when you ask where it is. "
                 "Without one she uses its Play sound button, or the phone app."),
    LABEL_QUIET: ("GLaDOS quiet", "mdi:volume-off", "grey",
                  "Do Not Disturb: while this is on, she stays quiet."),
    LABEL_OWN_CHIME: ("GLaDOS own chime", "mdi:bell-outline", "grey",
                      "A satellite with its own chime, so she plays no beeps of her own."),
    LABEL_HEATING: ("GLaDOS heating", "mdi:radiator", "red",
                    "A heater she may offer to switch on when it's cold."),
    LABEL_COOLING: ("GLaDOS cooling", "mdi:snowflake", "light-blue",
                    "A fan or cooler she may offer to switch on when it's warm."),
    LABEL_LEFT_ON: ("GLaDOS left on", "mdi:power-plug-off", "amber",
                    "Shouldn't stay on when nobody's home: in the 'you left something on' push."),
    LABEL_FIRE_RISK: ("GLaDOS fire risk", "mdi:fire-alert", "red",
                      "Dangerous when forgotten, such as a soldering iron: gets its own fire risk limit."),
    LABEL_APPLIANCE: ("GLaDOS appliance", "mdi:washing-machine", "teal",
                      "A power sensor: she says when its cycle is done."),
    LABEL_WELCOME: ("GLaDOS welcome", "mdi:lightbulb-on-outline", "yellow",
                    "A light that goes on dim and warm when someone comes home in the dark."),
    LABEL_DOOR: ("GLaDOS door", "mdi:door-open", "brown",
                 "A door to outside: she says when it stays open."),
    LABEL_IGNORE: ("GLaDOS ignore", "mdi:eye-off-outline", "grey",
                   "She leaves this alone: no remarks about it, no battery push, no habits learned."),
    LABEL_BEDROOM: ("GLaDOS bedroom", "mdi:bed", "indigo",
                    "On an area: a bedroom, whatever it's called."),
}


def ensure_labels(hass: HomeAssistant) -> list[str]:
    """Make the labels that are missing. Returns the ids it made."""
    reg = lr.async_get(hass)
    made = []
    for label_id, (name, icon, color, description) in LABELS.items():
        if reg.async_get_label(label_id) or reg.async_get_label_by_name(name):
            continue
        try:
            made.append(reg.async_create(name, icon=icon, color=color, description=description).label_id)
        except ValueError:  # a race or a near-identical name: leave it
            continue
    return made
