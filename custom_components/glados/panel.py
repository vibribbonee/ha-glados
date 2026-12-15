"""Her page in the sidebar: what she said, why she stayed quiet, and what she knows.

For administrators (setting: Her page in the sidebar). One page, no build step: a web
component in frontend/glados-panel.js that asks three websocket commands:

- glados/overview: what she said and held back (with the reason), the rooms, the
  people (where, their usual leave and return, last week's sleep), the habits she
  learned, the modules and add-ons, today in the house, and whether her brain is up;
- glados/module: switch a module or add-on on or off (the same as its switch);
- glados/habit: a learned habit done by herself, stopped, or forgotten.

The look is a test facility's: white, thin grey rules, numbered chambers, one orange
and one blue accent. Our own drawing and words; nothing from the games.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.util import dt as dt_util

from .addon import addon_enabled, async_set_addon_enabled, glados_data, registered_addons
from .agents import BRAIN_DOWN, main_down
from .const import CONF_CHARACTER, CONF_PANEL, DOMAIN
from .household import place_of
from .people import person_area, real_people
from .registry import area_name
from .rhythm import usual_leave, usual_return
from .rooms import describe
from .sleep import week
from .units import clock, degrees, fahrenheit

_LOGGER = logging.getLogger(__name__)

URL_PATH = "glados"
STATIC = "/glados_static"
COMPONENT = "glados-panel"
_DONE = f"{DOMAIN}_panel_static"
_WS = f"{DOMAIN}_panel_ws"


async def async_setup_panel(hass: HomeAssistant, options: dict[str, Any]) -> bool:
    """Her page, when the setting is on and the frontend is there. True when added."""
    if not options.get(CONF_PANEL, True) or getattr(hass, "http", None) is None \
            or "frontend" not in hass.config.components:
        return False
    try:
        from homeassistant.components import frontend, panel_custom
        from homeassistant.components.http import StaticPathConfig
    except ImportError:
        return False
    if not hass.data.get(_DONE):
        await hass.http.async_register_static_paths([StaticPathConfig(
            STATIC, str(Path(__file__).parent / "frontend"), cache_headers=False)])
        hass.data[_DONE] = True
    _register_commands(hass)
    if URL_PATH in hass.data.get(frontend.DATA_PANELS, {}):
        frontend.async_remove_panel(hass, URL_PATH)
    version = json.loads((Path(__file__).parent / "manifest.json").read_text())["version"]
    await panel_custom.async_register_panel(
        hass, webcomponent_name=COMPONENT, frontend_url_path=URL_PATH,
        module_url=f"{STATIC}/glados-panel.js?v={version}",
        sidebar_title="GLaDOS", sidebar_icon="mdi:eye-circle-outline", require_admin=True,
        config={"version": version})
    return True


@callback
def async_remove_panel(hass: HomeAssistant) -> None:
    try:
        from homeassistant.components import frontend
    except ImportError:
        return
    if URL_PATH in hass.data.get(frontend.DATA_PANELS, {}):
        frontend.async_remove_panel(hass, URL_PATH)


@callback
def _register_commands(hass: HomeAssistant) -> None:
    if hass.data.get(_WS):
        return
    hass.data[_WS] = True
    websocket_api.async_register_command(hass, ws_overview)
    websocket_api.async_register_command(hass, ws_module)
    websocket_api.async_register_command(hass, ws_habit)


def overview(hass: HomeAssistant) -> dict[str, Any]:
    """Everything the page shows, as plain data."""
    data = glados_data(hass)
    if data is None:
        return {"loaded": False}
    now = dt_util.now()
    memory = data.memory
    announcer = data.announcer
    history = [{**item, "time": clock(dt_util.as_local(dt_util.parse_datetime(item["at"])))}
               for item in list(announcer.history)]
    rooms = []
    for area in sorted(ar.async_get(hass).async_list_areas(), key=lambda a: a.name):
        ctx = describe(hass, area.id)
        if not (ctx.satellite or ctx.any_satellite or ctx.temperature is not None or ctx.people
                or ctx.windows or ctx.co2 is not None):
            continue  # a hallway with nothing in it
        rooms.append({
            "area": area.id, "name": area.name, "people": ctx.people, "occupied": ctx.occupied,
            "in_bed": ctx.in_bed, "sleeping": ctx.sleeping, "may_speak": ctx.may_speak,
            "quiet": ctx.quiet, "watching": ctx.watching,
            "temperature": (f"{degrees(ctx.temperature)}°{'F' if fahrenheit() else 'C'}"
                            if ctx.temperature is not None else ""),
            "co2": round(ctx.co2) if ctx.co2 is not None else None,
            "open_windows": ctx.open_windows, "satellite": bool(ctx.satellite or ctx.any_satellite),
        })
    people = []
    for person in real_people(hass):
        area = person_area(hass, person) if person.home else None
        slept = week(memory, person.entity_id, now)
        leave, back = usual_leave(memory, person, now), usual_return(memory, person, now)
        people.append({
            "name": person.name, "home": person.home,
            "where": area_name(hass, area) if area else ("home" if person.home else (place_of(person) or "away")),
            "usual_leave": clock(leave) if leave else "", "usual_back": clock(back) if back else "",
            "sleep": (f"{slept['asleep'].total_seconds() / 3600:.1f} h over {slept['nights']} nights"
                      if slept else ""),
        })
    from .modules import all_modules
    modules = []
    built_in = set()
    for module in all_modules():
        built_in.add(module.key)
        modules.append({"domain": module.key, "name": module.name, "what": module.what,
                        "kind": "module", "available": module.available(hass),
                        "on": addon_enabled(hass, module.key)})
    for addon in registered_addons(hass, include_off=True):
        if addon.domain not in built_in:
            modules.append({"domain": addon.domain, "name": addon.name, "what": "", "kind": "add-on",
                            "available": True, "on": addon_enabled(hass, addon.domain)})
    today = data.household.today(now) if data.household else {}
    return {
        "loaded": True,
        "now": clock(now),
        "character": data.options.get(CONF_CHARACTER, "glados"),
        "spoke": announcer.spoke, "held": announcer.held,
        "quiet_until": (clock(dt_util.as_local(q)) if (q := announcer.quiet_until()) else ""),
        "brain_down": main_down(memory), "brain_since": json.loads(memory.get(BRAIN_DOWN) or "{}").get("since", ""),
        "history": history, "rooms": rooms, "people": people,
        "habits": data.learning.overview() if data.learning else [],
        "modules": modules,
        "today": {"empty_minutes": round(today.get("empty", 0)), "out": today.get("out", [])},
    }


@websocket_api.websocket_command({vol.Required("type"): "glados/overview"})
@websocket_api.require_admin
@callback
def ws_overview(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    connection.send_result(msg["id"], overview(hass))


@websocket_api.websocket_command({
    vol.Required("type"): "glados/module", vol.Required("domain"): str, vol.Required("on"): bool})
@websocket_api.require_admin
@callback
def ws_module(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    async_set_addon_enabled(hass, msg["domain"], msg["on"])
    connection.send_result(msg["id"], {"domain": msg["domain"], "on": addon_enabled(hass, msg["domain"])})


@websocket_api.websocket_command({
    vol.Required("type"): "glados/habit", vol.Required("entity_id"): str,
    vol.Required("action"): vol.In(["auto", "stop", "forget"])})
@websocket_api.require_admin
@callback
def ws_habit(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    data = glados_data(hass)
    if data is None or data.learning is None:
        connection.send_error(msg["id"], "not_loaded", "GLaDOS is not loaded")
        return
    learning, entity_id, action = data.learning, msg["entity_id"], msg["action"]
    if entity_id in learning._sequences():
        learning.set_sequence(entity_id, action == "auto")
    elif action == "forget":
        learning.forget(entity_id)
    else:
        learning.set_auto(entity_id, action == "auto")
    connection.send_result(msg["id"], {"habits": learning.overview()})
