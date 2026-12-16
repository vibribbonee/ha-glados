"""The add-on interface: how other integrations extend GLaDOS.

GLaDOS works on her own. Anything that needs another integration (train times,
a vacuum, a doorbell) is an add-on: its own integration, its own repository,
with "glados" in its manifest's dependencies. An add-on registers once, when it
is set up, and gets:

- tools: added to her own LLM API next to the built-in ones;
- prompt: a few lines added to her tool instructions;
- start: a background job (such as a check every minute), started while GLaDOS
  is loaded and stopped when either side unloads.

It reuses her parts instead of copying them: AnnounceRequest and announce()
(the room, the quiet rules, both voices, the beeps), her memory, the date
helpers, and GladosTool (validated arguments, her data).

Only what this module exports is the stable interface. Everything else in the
glados package can change between versions.

    from custom_components.glados.addon import Addon, GladosTool, async_register_addon

    async def async_setup_entry(hass, entry):
        entry.async_on_unload(async_register_addon(hass, Addon(
            domain="glados_trains", name="Trains", tools=lambda data: [SetTrain(data)],
        )))
        return True
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.util.hass_dict import HassKey

from .announce import AnnounceRequest
from .const import DOMAIN, VOICE_ANNOUNCER, VOICE_GLADOS
from .dates import days_away, parse_time, resolve_date, resolve_moment, spoken_date
from .people import Person, household_people, people_home, person_area, phones
from .speech import clean_for_speech

if TYPE_CHECKING:
    from . import GladosData

_LOGGER = logging.getLogger(__name__)

API_VERSION = 4  # 2: Addon.briefing; 3: quiet; 4: profile

__all__ = [
    "API_VERSION",
    "VOICE_ANNOUNCER",
    "VOICE_GLADOS",
    "Addon",
    "AnnounceRequest",
    "GladosTool",  # noqa: F822  (provided lazily by __getattr__ below)
    "Person",
    "async_announce",
    "async_register_addon",
    "clean_for_speech",
    "days_away",
    "glados_data",
    "parse_time",
    "household_people",
    "people_home",
    "person_area",
    "phones",
    "addon_enabled",
    "registered_addons",
    "resolve_date",
    "resolve_moment",
    "spoken_date",
    "who_is_asking",
]


@dataclass(frozen=True)
class Addon:
    """What an add-on brings to GLaDOS."""

    domain: str  # the add-on integration's own domain
    name: str
    tools: Callable[[GladosData], Iterable[llm.Tool]] = field(default=lambda data: ())
    prompt: Callable[[HomeAssistant], str] | None = None
    start: Callable[[HomeAssistant, GladosData], CALLBACK_TYPE] | None = None
    # Facts for the morning (True) or bedtime (False) briefing, in plain sentences:
    # "Replacement buses run between Hoogkarspel and Hoorn." Since API_VERSION 2.
    briefing: Callable[[HomeAssistant, bool], list[str]] | None = None
    # Rooms that should be quiet now, and why: {area id or "*": "someone is focusing"}.
    # Her quiet rules then keep unprompted talk out of them (alarms and safety still
    # get through). Since API_VERSION = 3.
    quiet: Callable[[HomeAssistant], dict[str, str]] | None = None
    # Profile fields for a person entity: {"pronoun_subject": "they", "bedtime": "23:00",
    # "birthday": "1990-04-02", "bedroom": "<area id>", "notify_entity": ...}. They fill in
    # what the person entity's own attributes leave out. Since API_VERSION = 4.
    profile: Callable[[HomeAssistant, str], dict[str, Any]] | None = None


@dataclass
class _Registered:
    addon: Addon
    stop: CALLBACK_TYPE | None = None


_ADDONS: HassKey[dict[str, _Registered]] = HassKey(f"{DOMAIN}_addons")


def _registry(hass: HomeAssistant) -> dict[str, _Registered]:
    return hass.data.setdefault(_ADDONS, {})


@callback
def glados_data(hass: HomeAssistant) -> GladosData | None:
    """GLaDOS's running data, or None while she is not loaded."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    for entry in hass.config_entries.async_entries(DOMAIN):  # starting: modules read their settings
        if (data := getattr(entry, "runtime_data", None)) is not None and hasattr(data, "memory"):
            return data
    return None


_ADDER: HassKey[Callable[[Addon], None]] = HassKey(f"{DOMAIN}_addon_switches")
OFF_KEY = "addon off {}"


@callback
def addon_enabled(hass: HomeAssistant, domain: str) -> bool:
    """On unless its switch was turned off (kept in her memory, so it survives a restart)."""
    data = glados_data(hass)
    return data is None or data.memory.get(OFF_KEY.format(domain)) is None


@callback
def async_set_addon_enabled(hass: HomeAssistant, domain: str, on: bool) -> None:
    """Its switch: off stops its tools, instructions, briefing lines and job."""
    data = glados_data(hass)
    if data is None:
        return
    reg = _registry(hass).get(domain)
    if on:
        data.memory.forget(OFF_KEY.format(domain))
        if reg is not None:
            _start(hass, reg, data)
    else:
        data.memory.set(OFF_KEY.format(domain), "yes")
        if reg is not None:
            _stop(reg)


@callback
def registered_addons(hass: HomeAssistant, include_off: bool = False) -> list[Addon]:
    """Every add-on registered right now, and switched on unless include_off."""
    return [r.addon for r in _registry(hass).values()
            if include_off or addon_enabled(hass, r.addon.domain)]


@callback
def _start(hass: HomeAssistant, reg: _Registered, data: GladosData) -> None:
    if reg.addon.start is not None and reg.stop is None and addon_enabled(hass, reg.addon.domain):
        reg.stop = reg.addon.start(hass, data)


@callback
def _stop(reg: _Registered) -> None:
    if reg.stop is not None:
        reg.stop()
        reg.stop = None


@callback
def async_register_addon(hass: HomeAssistant, addon: Addon) -> CALLBACK_TYPE:
    """Register an add-on. Call the returned function to remove it again."""
    registry = _registry(hass)
    if addon.domain in registry:
        _stop(registry[addon.domain])
    reg = registry[addon.domain] = _Registered(addon)
    if (data := glados_data(hass)) is not None:
        _start(hass, reg, data)
    if (add_switch := hass.data.get(_ADDER)) is not None:
        add_switch(addon)  # GLaDOS already loaded: its switch appears now

    @callback
    def unregister() -> None:
        if registry.get(addon.domain) is reg:
            _stop(reg)
            registry.pop(addon.domain)

    return unregister


@callback
def async_start_addons(hass: HomeAssistant, data: GladosData) -> CALLBACK_TYPE:
    """GLaDOS loaded: start the add-ons' jobs. Returns the stop for her unload."""
    for reg in _registry(hass).values():
        _start(hass, reg, data)

    @callback
    def stop_all() -> None:
        for reg in _registry(hass).values():
            _stop(reg)

    return stop_all


def addon_tools(hass: HomeAssistant, data: GladosData) -> list[llm.Tool]:
    """The tools of every add-on, each marked with the add-on's own domain."""
    tools: list[llm.Tool] = []
    for addon in registered_addons(hass):
        for tool in addon.tools(data):
            tool.integration = addon.domain
            tools.append(tool)
    return tools


QUIET_PREFIX = "addon: "


def addon_profile(hass: HomeAssistant, person_id: str) -> dict[str, Any]:
    """Profile fields the add-ons give for this person. One that fails is left out."""
    fields: dict[str, Any] = {}
    for addon in registered_addons(hass):
        if addon.profile is None:
            continue
        try:
            for key, value in (addon.profile(hass, person_id) or {}).items():
                if value not in (None, "", []):
                    fields.setdefault(str(key), value)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("The %s add-on's profile failed", addon.name)
    return fields


def addon_quiet(hass: HomeAssistant, area: str | None) -> list[str]:
    """The add-ons' reasons for this room to be quiet now. One that fails is left out."""
    reasons: list[str] = []
    for addon in registered_addons(hass):
        if addon.quiet is None:
            continue
        try:
            for where, why in (addon.quiet(hass) or {}).items():
                if where in ("*", area):
                    reasons.append(QUIET_PREFIX + str(why))
        except Exception:  # noqa: BLE001
            _LOGGER.exception("The %s add-on's quiet rule failed", addon.name)
    return reasons


def addon_briefing(hass: HomeAssistant, morning: bool) -> list[str]:
    """The add-ons' facts for the briefing. One that fails is left out."""
    facts: list[str] = []
    for addon in registered_addons(hass):
        if addon.briefing is None:
            continue
        try:
            facts += [f.strip() for f in addon.briefing(hass, morning) if f and f.strip()]
        except Exception:  # noqa: BLE001  (an add-on never breaks the briefing)
            _LOGGER.exception("The %s add-on's briefing failed", addon.name)
    return facts


def addon_prompts(hass: HomeAssistant) -> str:
    """The add-ons' extra instructions, one paragraph each."""
    parts = [addon.prompt(hass) for addon in registered_addons(hass) if addon.prompt]
    return " ".join(p.strip() for p in parts if p and p.strip())


async def async_announce(
    hass: HomeAssistant, request: AnnounceRequest, context: Context | None = None
) -> dict[str, Any]:
    """Announce through GLaDOS: her room choice, quiet rules, voices and beeps."""
    if (data := glados_data(hass)) is None:
        return {"spoken": False, "reason": "GLaDOS is not loaded", "speech": "", "after": ""}
    return await data.announcer.async_announce(request, context)


def who_is_asking(hass: HomeAssistant, llm_context: llm.LLMContext, name: str = "") -> Person | None:
    """Who a tool call is for: a name said, else the one person in the speaker's room,
    else the Home Assistant user who asked, else the only person at home."""
    from .llm_api import _who

    return _who(hass, llm_context, name)


def __getattr__(name: str) -> Any:
    # GladosTool lives in llm_api, which imports this module's neighbours; load it lazily.
    if name == "GladosTool":
        from .llm_api import GladosTool

        return GladosTool
    raise AttributeError(name)


# Module settings ----------------------------------------------------------------------
# A module lists its settings in glados_module.json under "settings", in Home
# Assistant's form format: [{"name": "walk_minutes", "required": true, "default": 10,
# "selector": {"number": {"min": 0, "max": 60, "unit_of_measurement": "min"}},
# "label": "Walk to the station", "help": "..."}]. Her page shows them on the module's
# card; the module reads them with module_settings().

MODULE_SETTINGS = "module settings {}"


def module_setting_fields(hass: HomeAssistant, key: str) -> list[dict[str, Any]]:
    from .modules.local import LOADED
    fields = (hass.data.get(LOADED, {}).get(key) or {}).get("settings") or []
    return [f for f in fields if isinstance(f, dict) and isinstance(f.get("name"), str)]


def module_settings(hass: HomeAssistant, key: str) -> dict[str, Any]:
    """The module's settings: what was saved on her page, else each one's default."""
    import json
    values = {f["name"]: f.get("default") for f in module_setting_fields(hass, key)}
    if (data := glados_data(hass)) is not None:
        try:
            values.update(json.loads(data.memory.get(MODULE_SETTINGS.format(key)) or "{}"))
        except ValueError:
            pass
    return values


def save_module_settings(hass: HomeAssistant, key: str, values: dict[str, Any]) -> dict[str, Any]:
    import json
    if (data := glados_data(hass)) is None:
        raise ValueError("GLaDOS is not loaded")
    names = {f["name"] for f in module_setting_fields(hass, key)}
    kept = {k: v for k, v in values.items() if k in names}
    data.memory.set(MODULE_SETTINGS.format(key), json.dumps(kept))
    return module_settings(hass, key)
