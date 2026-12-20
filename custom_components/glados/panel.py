"""Her page in the sidebar: what she said, why she stayed quiet, and what she knows.

For administrators (setting: Her page in the sidebar). One page, no build step: a web
component in frontend/glados-panel.js that asks three websocket commands:

- glados/overview: what she said and held back (with the reason), the rooms, the
  people (where, their usual leave and return, last week's sleep), the habits she
  learned, the modules and add-ons, today in the house, and whether her brain is up;
- glados/module: switch a module or add-on on or off (the same as its switch);
- glados/habit: a learned habit done by herself, stopped, or forgotten;
- glados/market, market_source, market_install, market_remove: the module marketplace
  (modules/market.py). Installing or removing restarts GLaDOS to load the change.

The look is a test facility's: white, thin grey rules, numbered chambers, one orange
and one blue accent. Our own drawing and words; nothing from the games.
"""

from __future__ import annotations

import json
import re
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.helpers import config_validation as cv
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.util import dt as dt_util

from .addon import addon_enabled, async_set_addon_enabled, glados_data, registered_addons
from .agents import BRAIN_DOWN, main_down
from .const import CONF_CHARACTER, CONF_PANEL, DOMAIN, ROUTINE_HELPER_PREFIX
from .household import place_of
from .memory import NOTE_PREFIX
from .people import (
    NOTICES_UNIQUE,
    ROUTINE_UNIQUE,
    SLEEP_GOAL_UNIQUE,
    USUAL_BEDTIME_UNIQUE,
    Person,
    has_leave_helper,
    leave_helper,
    leave_time,
    names_of,
    person_area,
    profile_bits,
    real_people,
)
from .registry import area_name
from .rhythm import usual_leave, usual_return
from .rooms import describe
from .safety import FIRE_LIMIT_UNIQUE, FIRE_MODE_UNIQUE, fire_risks
from .sleep import week
from .units import clock, degrees, fahrenheit

_LOGGER = logging.getLogger(__name__)

URL_PATH = "glados"
STATIC = "/glados_static"
COMPONENT = "glados-panel"
_DONE = f"{DOMAIN}_panel_static"
_WS = f"{DOMAIN}_panel_ws"
# Read once at import, which Home Assistant does outside the event loop; reading them later,
# in a coroutine or websocket handler, would block it.
_VERSION: str = json.loads((Path(__file__).parent / "manifest.json").read_text(encoding="utf-8"))["version"]
_TEXTS: dict[str, Any] = json.loads(
    (Path(__file__).parent / "translations" / "en.json").read_text(encoding="utf-8"))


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
    version = _VERSION
    current = hass.data.get(frontend.DATA_PANELS, {}).get(URL_PATH)
    if current is not None:
        # Still there from before a reload: leave it, or the open page is sent to the
        # default dashboard while it's gone. Only a new version replaces it.
        if (current.config or {}).get("version") == version:
            return True
        frontend.async_remove_panel(hass, URL_PATH)
    await panel_custom.async_register_panel(
        hass, webcomponent_name=f"{COMPONENT}-{re.sub(r'[^a-z0-9]', '-', version.lower())}", frontend_url_path=URL_PATH,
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
    for command in (ws_market, ws_market_source, ws_market_install, ws_market_update_all, ws_market_remove,
                    ws_settings, ws_settings_save, ws_module_settings, ws_recipes, ws_note):
        websocket_api.async_register_command(hass, command)


def _control(hass: HomeAssistant, entity_id: str | None, label: str, help_text: str = "") -> dict[str, Any] | None:
    """One of her entities as a field on the page; None when it isn't there.

    The page changes it with the entity's own action, like its device page does."""
    state = hass.states.get(entity_id) if entity_id else None
    if state is None or state.state == "unavailable":
        return None
    attrs = state.attributes
    return {"entity_id": entity_id, "kind": entity_id.split(".")[0].removeprefix("input_"),
            "label": label, "help": help_text,
            "value": "" if state.state == "unknown" else state.state,
            "options": attrs.get("options", []), "min": attrs.get("min"), "max": attrs.get("max"),
            "step": attrs.get("step"), "unit": attrs.get("unit_of_measurement", "")}


def _controls(*found: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [c for c in found if c]


def person_settings(hass: HomeAssistant, person: Person) -> list[dict[str, Any]]:
    """Everything that can be set per person. Their own helpers win, as everywhere."""
    def own(domain: str, unique: str) -> str | None:
        return er.async_get(hass).async_get_entity_id(domain, DOMAIN, unique.format(person.entity_id))

    routine = f"{ROUTINE_HELPER_PREFIX}{person.slug}"
    if hass.states.get(routine) is None:
        routine = own("number", ROUTINE_UNIQUE)
    leave = None
    if has_leave_helper(hass, person):
        leave = _control(hass, leave_helper(hass, person), "Leaves home",
                         "The next time they leave. Also set by voice.")
        if leave:
            at = leave_time(hass, person)  # local time; none when cleared
            leave["value"] = at.strftime("%Y-%m-%dT%H:%M") if at else ""
    return _controls(
        _control(hass, own("select", NOTICES_UNIQUE), "Household notices",
                 "Pushes about the house: dry plants, batteries, things left open or on. "
                 "Smoke, gas and fire risks always come through."),
        _control(hass, own("number", SLEEP_GOAL_UNIQUE), "Sleep goal", "Sets bedtime before a morning alarm."),
        _control(hass, own("time", USUAL_BEDTIME_UNIQUE), "Usual bedtime", "For nights without a morning alarm."),
        _control(hass, routine, "Morning routine", "From the alarm to the door."),
        leave,
    )


def house_settings(hass: HomeAssistant) -> list[dict[str, Any]]:
    """What is set for the house on her device: quiet mode, and each fire risk."""
    reg = er.async_get(hass)
    entry = next(iter(hass.config_entries.async_entries(DOMAIN)), None)
    found = [_control(hass, reg.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_quiet_mode"),
                      "Quiet mode", "She keeps her remarks to herself. Alarms still sound, phones still get pushes.")
             ] if entry else []
    for entity_id in fire_risks(hass):
        name = _name(hass, entity_id)
        found += [
            _control(hass, reg.async_get_entity_id("number", DOMAIN, FIRE_LIMIT_UNIQUE.format(entity_id)),
                     f"{name}: may stay on for", "A fire risk: past this she steps in."),
            _control(hass, reg.async_get_entity_id("select", DOMAIN, FIRE_MODE_UNIQUE.format(entity_id)),
                     f"{name}: and then"),
        ]
    return _controls(*found)


def is_about(person: Person, note: str) -> bool:
    """The note names this person, by any name they go by."""
    return any(re.search(rf"\b{re.escape(name)}\b", note.lower()) for name in names_of(person))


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
    filed: set[str] = set()  # notes shown on somebody's own screen
    for person in real_people(hass):
        area = person_area(hass, person) if person.home else None
        slept = week(memory, person.entity_id, now)
        leave, back = usual_leave(memory, person, now), usual_return(memory, person, now)
        mine = [n for n in memory.file() if is_about(person, n["note"])]
        filed |= {n["key"] for n in mine}
        people.append({
            "entity_id": person.entity_id, "name": person.name, "home": person.home, "notes": mine, "profile": profile_bits(hass, person),
            "settings": person_settings(hass, person),
            "where": area_name(hass, area) if area else ("home" if person.home else (place_of(person) or "away")),
            "usual_leave": clock(leave) if leave else "", "usual_back": clock(back) if back else "",
            "sleep": (f"{slept['asleep'].total_seconds() / 3600:.1f} h over {slept['nights']} nights"
                      if slept else ""),
        })
    from .modules import all_modules
    modules = []
    built_in = set()
    from .modules.local import ERRORS, LOADED
    errors, local = hass.data.get(ERRORS, {}), hass.data.get(LOADED, {})
    for module in all_modules(hass):
        built_in.add(module.key)
        modules.append({"domain": module.key, "name": module.name, "what": module.what,
                        "kind": "installed" if module.key in local else "module",
                        "available": module.available(hass), "on": addon_enabled(hass, module.key),
                        "version": str((local.get(module.key) or {}).get("version") or ""),
                        "settings": bool((local.get(module.key) or {}).get("settings")),
                        **_described(local.get(module.key)),
                        "found": _found(hass, local.get(module.key)),
                        "broken": errors.get(module.key, "")})
    for key, problem in errors.items():
        if key not in built_in:
            modules.append({"domain": key, "name": key, "what": "", "kind": "installed",
                            "available": False, "on": False, "version": "", "broken": problem})
            built_in.add(key)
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
        "file": [n for n in memory.file() if n["key"] not in filed],  # about nobody in particular
        "house_settings": house_settings(hass),
        "today": {"empty_minutes": round(today.get("empty", 0)), "out": [_name(hass, p) for p in today.get("out", [])]},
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
    vol.Required("type"): "glados/note", vol.Optional("add"): vol.All(str, vol.Length(min=1, max=300)),
    vol.Optional("person"): str, vol.Optional("remove"): str})
@websocket_api.require_admin
@callback
def ws_note(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Her permanent file, by hand: add a note, or take one out. From a person's own
    screen the note is about them, so it gets their name when it doesn't say it."""
    data = glados_data(hass)
    if data is None:
        connection.send_error(msg["id"], "not_ready", "GLaDOS is not running")
        return
    if text := (msg.get("add") or "").strip():
        about = next((p for p in real_people(hass) if p.entity_id == msg.get("person")), None)
        if about and not is_about(about, text):
            text = f"{about.name}: {text}"
        data.memory.add_note(text)
    if (key := msg.get("remove", "")).startswith(NOTE_PREFIX):
        data.memory.forget(key)
    connection.send_result(msg["id"], {"file": data.memory.file()})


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


def _found(hass: HomeAssistant, manifest: dict[str, Any] | None) -> list[str]:
    from .modules.market import described, found_here
    return found_here(hass, described(manifest or {})["uses"])


def _described(manifest: dict[str, Any] | None) -> dict[str, Any]:
    from .modules.market import described
    return described(manifest or {})


def _name(hass: HomeAssistant, entity_id: str) -> str:
    """A person's name, not their entity id."""
    state = hass.states.get(entity_id)
    return state.name if state else entity_id.split(".", 1)[-1].replace("_", " ").title()


def _restart_glados(hass: HomeAssistant) -> None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        hass.config_entries.async_schedule_reload(entry.entry_id)


async def _market_reply(hass: HomeAssistant, connection, msg_id: int, work) -> None:
    from .modules.market import MarketError
    from .modules.market import found_here
    try:
        result = await work()
        for offer in (result or {}).get("offers", []) if isinstance(result, dict) else []:
            if isinstance(offer, dict):
                offer["found"] = found_here(hass, offer.get("uses"))
        connection.send_result(msg_id, result)
    except MarketError as err:
        connection.send_error(msg_id, "market", str(err))


@websocket_api.websocket_command({vol.Required("type"): "glados/market", vol.Optional("refresh", default=False): bool})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_market(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    from .modules.market import async_catalog
    data = glados_data(hass)
    await _market_reply(hass, connection, msg["id"], lambda: async_catalog(hass, data.memory, msg["refresh"]))


@websocket_api.websocket_command({vol.Required("type"): "glados/market_source", vol.Required("repo"): str,
                                  vol.Required("add"): bool})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_market_source(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    from .modules.market import add_source, async_catalog, remove_source
    data = glados_data(hass)

    async def work():
        (add_source if msg["add"] else remove_source)(data.memory, msg["repo"])
        return await async_catalog(hass, data.memory, refresh=True)

    await _market_reply(hass, connection, msg["id"], work)


@websocket_api.websocket_command({vol.Required("type"): "glados/market_update_all"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_market_update_all(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Every installed module with a newer version: updated, then one restart."""
    from .modules.market import MarketError, async_catalog, async_install
    data = glados_data(hass)

    async def work():
        catalog = await async_catalog(hass, data.memory, refresh=True)
        updated, failed = [], {}
        for offer in catalog.get("offers", []):
            if offer.get("installed") and offer["installed"] != offer["ref"] and not offer.get("local") \
                    and not offer.get("needs_glados"):
                try:
                    await async_install(hass, offer["repo"], offer["key"], offer["ref"])
                    updated.append(offer["key"])
                except MarketError as err:  # one failing never stops the others
                    failed[offer["key"]] = str(err)
        if updated:
            _restart_glados(hass)
        return {"updated": updated, "failed": failed}

    await _market_reply(hass, connection, msg["id"], work)


@websocket_api.websocket_command({vol.Required("type"): "glados/market_install", vol.Required("repo"): str,
                                  vol.Required("key"): str, vol.Required("ref"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_market_install(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    from .modules.market import async_install

    async def work():
        source = await async_install(hass, msg["repo"], msg["key"], msg["ref"])
        _restart_glados(hass)
        return {"installed": msg["key"], **source}

    await _market_reply(hass, connection, msg["id"], work)


@websocket_api.websocket_command({vol.Required("type"): "glados/market_remove", vol.Required("key"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_market_remove(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    from .modules.market import async_remove

    async def work():
        await async_remove(hass, msg["key"])
        _restart_glados(hass)
        return {"removed": msg["key"]}

    await _market_reply(hass, connection, msg["id"], work)


# Her settings on the page: the same list as Configure, saved the same way ------------

def _texts() -> dict[str, Any]:
    return _TEXTS


def _form(schema: vol.Schema) -> list[dict[str, Any]]:
    """The schema as Home Assistant's frontend form wants it, the way flows send it."""
    try:
        import probatio
        return probatio.to_field_list(schema, custom_serializer=cv.custom_serializer)
    except (ImportError, AttributeError):  # older Home Assistant
        import voluptuous_serialize
        return voluptuous_serialize.convert(schema, custom_serializer=cv.custom_serializer)


def settings_form(hass: HomeAssistant) -> dict[str, Any]:
    """Each section of her settings: its fields with their selector, value and words."""
    from .config_flow import SECTIONS, _fields, _section_values, pipeline_names, shown_degrees, tts_voices
    data = glados_data(hass)
    entry = next(iter(hass.config_entries.async_entries(DOMAIN)), None)
    if data is None or entry is None:
        return {"loaded": False}
    texts = _texts()
    words = texts["options"]["step"]["init"]["sections"]
    choices = texts.get("selector", {})
    current = shown_degrees({**data.options})
    voices, pipelines = tts_voices(hass), pipeline_names(hass)
    sections = []
    for name, fields in SECTIONS.items():
        schema = _fields(fields, current, voices, pipelines).schema
        own = words.get(name, {})
        values = _section_values(fields, current)
        items = []
        for marker, sel in schema.items():
            key = str(marker.schema)
            shape = sel.serialize()["selector"]
            kind, config = next(iter(shape.items()))
            config = dict(config or {})
            if kind == "select" and (labels := choices.get(config.get("translation_key", ""), {}).get("options")):
                config["options"] = [{"value": o, "label": labels.get(o, o)} if isinstance(o, str) else o
                                     for o in config.get("options", [])]
            items.append({"key": key, "required": isinstance(marker, vol.Required), "kind": kind,
                          "config": config, "value": values.get(key),
                          "label": own.get("data", {}).get(key, key),
                          "help": own.get("data_description", {}).get(key, "")})
        # The same form Configure shows: Home Assistant's own pickers draw it.
        form = _form(vol.Schema(schema))
        for field in form:
            if field.get("name") in values:
                field.pop("default", None)
        sections.append({"name": name, "title": own.get("name", name.title()),
                         "help": own.get("description", ""), "fields": items, "schema": form,
                         "data": {k: v for k, v in values.items()}})
    return {"loaded": True, "sections": sections, "choices": choices}


def save_section(hass: HomeAssistant, name: str, values: dict[str, Any]) -> None:
    """Check one section like Configure does, and store it; GLaDOS reloads with it."""
    from .config_flow import SECTIONS, _fields, clean_options, shown_degrees, stored_degrees
    entry = next(iter(hass.config_entries.async_entries(DOMAIN)), None)
    data = glados_data(hass)
    if entry is None or data is None or name not in SECTIONS:
        raise vol.Invalid("unknown section")
    fields = SECTIONS[name]
    sent = {k: v for k, v in values.items() if v not in (None, "", [])}
    checked = _fields(fields, shown_degrees({**data.options}))(sent)
    hass.config_entries.async_update_entry(
        entry, options=clean_options(stored_degrees({name: checked}), {**entry.options}))


@websocket_api.websocket_command({vol.Required("type"): "glados/settings"})
@websocket_api.require_admin
@callback
def ws_settings(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    connection.send_result(msg["id"], settings_form(hass))


@websocket_api.websocket_command({vol.Required("type"): "glados/settings_save", vol.Required("section"): str,
                                  vol.Required("values"): dict})
@websocket_api.require_admin
@callback
def ws_settings_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    try:
        save_section(hass, msg["section"], msg["values"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], {"saved": msg["section"]})


@websocket_api.websocket_command({vol.Required("type"): "glados/module_settings", vol.Required("key"): str,
                                  vol.Optional("values"): dict})
@websocket_api.require_admin
@callback
def ws_module_settings(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """A module's settings form, and saving it when values are sent."""
    from .addon import module_setting_fields, module_settings, save_module_settings
    fields = module_setting_fields(hass, msg["key"])
    try:
        values = save_module_settings(hass, msg["key"], msg["values"]) if "values" in msg \
            else module_settings(hass, msg["key"])
        if "values" in msg:
            _restart_glados(hass)  # what a module offers and watches can depend on its settings
    except ValueError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    schema = [{k: v for k, v in f.items() if k not in ("label", "help", "default")} for f in fields]
    connection.send_result(msg["id"], {"schema": schema, "data": values,
                                       "labels": {f["name"]: f.get("label", f["name"]) for f in fields},
                                       "helps": {f["name"]: f.get("help", "") for f in fields}})


@websocket_api.websocket_command({vol.Required("type"): "glados/recipes",
                                  vol.Optional("save"): dict, vol.Optional("delete"): str,
                                  vol.Optional("paste"): str, vol.Optional("run"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_recipes(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """The recipes, their form, and saving, deleting, pasting or trying one."""
    import json
    from . import recipes as rc
    data = glados_data(hass)
    if data is None:
        connection.send_error(msg["id"], "not_loaded", "GLaDOS is not loaded")
        return
    found = rc.load(data.memory)
    try:
        if "paste" in msg:
            pasted = json.loads(msg["paste"])
            if not isinstance(pasted, dict):
                raise ValueError("That isn't a recipe.")
            pasted.pop("id", None)
            found.append(rc.clean(pasted))
        if "save" in msg:
            recipe = rc.clean(msg["save"])
            found = [recipe if r["id"] == recipe["id"] else r for r in found]
            if recipe not in found:
                found.append(recipe)
        if "delete" in msg:
            found = [r for r in found if r["id"] != msg["delete"]]
    except (ValueError, TypeError) as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    result: dict[str, Any] = {}
    if any(k in msg for k in ("paste", "save", "delete")):
        rc.save(data.memory, found)
        if data.recipes is not None:
            data.recipes.reload()
    if "run" in msg and data.recipes is not None:
        recipe = next((r for r in found if r["id"] == msg["run"]), None)
        result["ran"] = await data.recipes.fire(recipe) if recipe else {"ran": False}
    schema = [{k: v for k, v in f.items() if k not in ("label", "help", "default")} for f in rc.FIELDS]
    connection.send_result(msg["id"], {
        **result, "recipes": [{**r, "shared": rc.shared(r)} for r in found], "schema": schema,
        "defaults": {f["name"]: f["default"] for f in rc.FIELDS if "default" in f},
        "labels": {f["name"]: f["label"] for f in rc.FIELDS},
        "helps": {f["name"]: f.get("help", "") for f in rc.FIELDS}})
