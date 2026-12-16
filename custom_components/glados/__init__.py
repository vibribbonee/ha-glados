"""GLaDOS: a sarcastic, genuinely helpful home assistant.

Phase 1 of docs/PLAN.md: the core, as services. Nothing runs on its own yet;
the existing scripts can call these instead of their own Jinja:

- glados.clean_text: make text safe for the text-to-speech voice
- glados.say: plain facts in her voice, cleaned
- glados.room_context: everything about one room (same fields as the script)
- glados.announce: the polite announcer, GLaDOS or the facility Announcer
- glados.who: work out which person is meant, with their own settings
- glados.remember / glados.recall: her memory, in HA's own storage

It also adds the GLaDOS conversation agent, which cleans every chat reply, and
her own LLM API with tools for reminders, leave times, the calendar and her
permanent file (see llm_api.py).
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import (
    Event,
    callback,
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers import llm

from .addon import async_start_addons
from .modules import async_setup_modules
from .panel import async_remove_panel, async_setup_panel
from .air import AirWatch
from .alarms import AlarmClock
from .departures import Departures
from .health import DeviceHealth
from .heartbeat import Heartbeat
from .household import Household
from .batteries import Batteries
from .bedtime import Bedtimes
from .learning import Learning
from .openings import Openings
from .rhythm import Rhythm
from .calls import Calls
from .character import Character
from .morning import Mornings
from .ducking import Ducking
from .events import Events
from .reminders import Reminders
from .safety import Safety, fire_risks
from .voices_backup import VoiceBackup
from .volume import NightVolume
from .welcome import Welcome
from .announce import AnnounceRequest, Announcer
from .briefing import async_briefing, async_facts
from .const import (
    ATTR_ANYWHERE,
    ATTR_AREA,
    ATTR_CO2,
    ATTR_MORNING,
    ATTR_PLAIN,
    ATTR_PRETEND_BIRTHDAY,
    ATTR_REMINDER,
    ATTR_STYLE,
    ATTR_FACTS,
    ATTR_GLADOS_AFTER,
    ATTR_IGNORE_SCHEDULE,
    ATTR_KEY,
    ATTR_PERSON,
    ATTR_REQUEST,
    ATTR_SATELLITE,
    ATTR_TASK,
    ATTR_TEXT,
    ATTR_VALUE,
    ATTR_VOICE,
    CONF_ROUTINE_MINUTES,
    CONF_SCHEDULE,
    DEFAULTS,
    DOMAIN,
    OBSOLETE_OPTIONS,
    SERVICE_ANNOUNCE,
    SERVICE_BRIEFING,
    SERVICE_GREET,
    SERVICE_CLEAN_TEXT,
    SERVICE_RECALL,
    SERVICE_REMEMBER,
    SERVICE_ROOM_CONTEXT,
    SERVICE_SAY,
    SERVICE_TEST_ANNOUNCEMENT,
    SERVICE_WHO,
    VOICE_ANNOUNCER,
    VOICE_GLADOS,
)
from .llm_api import GladosAPI
from .memory import GladosMemory
from .people import (
    has_leave_helper,
    leave_helper,
    leave_time,
    own_list,
    person_area,
    phones,
    real_people,
    resolve_person,
    routine_minutes,
)
from .rooms import describe
from .context import DayWatch
from .labels import ensure_labels
from .mood import gentle
from .prompts import character
from .setpieces import FRESH, STYLE_ANNOUNCER, STYLE_GLADOS
from .speech import clean_for_speech
from .voice import async_say

PLATFORMS = [
    Platform.BUTTON,
    Platform.SWITCH,
    Platform.CONVERSATION,
    Platform.DATETIME,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.TIME,
]

SERVICES = (
    SERVICE_CLEAN_TEXT,
    SERVICE_SAY,
    SERVICE_ROOM_CONTEXT,
    SERVICE_ANNOUNCE,
    SERVICE_WHO,
    SERVICE_REMEMBER,
    SERVICE_RECALL,
    SERVICE_TEST_ANNOUNCEMENT,
    SERVICE_BRIEFING,
    SERVICE_GREET,
)

CLEAN_TEXT_SCHEMA = vol.Schema({vol.Required(ATTR_TEXT): cv.string})
SAY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_FACTS): cv.string,
        vol.Optional(ATTR_REQUEST, default=""): cv.string,
        vol.Optional(ATTR_TASK, default=""): cv.string,
    }
)
ROOM_SCHEMA = vol.Schema({vol.Optional(ATTR_AREA, default=""): cv.string})
ANNOUNCE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_FACTS): cv.string,
        vol.Optional(ATTR_TASK, default=""): cv.string,
        vol.Optional(ATTR_AREA, default=""): cv.string,
        vol.Optional(ATTR_IGNORE_SCHEDULE, default=False): cv.boolean,
        vol.Optional(ATTR_ANYWHERE, default=True): cv.boolean,
        vol.Optional(ATTR_VOICE, default=VOICE_GLADOS): vol.In(
            [VOICE_GLADOS, VOICE_ANNOUNCER]
        ),
        vol.Optional(ATTR_GLADOS_AFTER, default=""): cv.string,
        vol.Optional(ATTR_SATELLITE): cv.entity_id,
    }
)
BRIEFING_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_MORNING, default=False): cv.boolean,
        vol.Optional(ATTR_AREA, default=""): cv.string,
        vol.Optional(ATTR_PLAIN, default=False): cv.boolean,
    }
)
GREET_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_PERSON, default=""): cv.string,
        vol.Optional(ATTR_AREA, default=""): cv.string,
        vol.Optional(ATTR_PRETEND_BIRTHDAY, default=False): cv.boolean,
        vol.Optional(ATTR_SATELLITE): cv.entity_id,
    }
)
TEST_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_SATELLITE): cv.entity_id,
        vol.Optional(ATTR_CO2): vol.All(vol.Coerce(float), vol.Range(min=0, max=10000)),
        vol.Optional(ATTR_STYLE, default=STYLE_ANNOUNCER): vol.In([STYLE_ANNOUNCER, STYLE_GLADOS]),
        vol.Optional(ATTR_REMINDER, default=False): cv.boolean,
    }
)
WHO_SCHEMA = vol.Schema({vol.Optional(ATTR_PERSON, default=""): cv.string})
REMEMBER_SCHEMA = vol.Schema(
    {vol.Required(ATTR_KEY): cv.string, vol.Required(ATTR_VALUE): cv.string}
)
RECALL_SCHEMA = vol.Schema({vol.Required(ATTR_KEY): cv.string})


@dataclass
class GladosData:
    """What the entry keeps while it runs."""

    memory: GladosMemory
    announcer: Announcer
    options: dict[str, Any]
    alarms: AlarmClock | None = None
    mornings: Mornings | None = None
    heartbeat: Heartbeat | None = None
    ducking: Ducking | None = None
    household: Household | None = None
    learning: Learning | None = None
    recipes: Any = None  # recipes.Recipes


type GladosConfigEntry = ConfigEntry[GladosData]


def _options(entry: ConfigEntry) -> dict[str, Any]:
    return {**DEFAULTS, **entry.options}


async def async_setup_entry(hass: HomeAssistant, entry: GladosConfigEntry) -> bool:
    """Set up GLaDOS from a config entry."""
    if stale := [k for k in OBSOLETE_OPTIONS if k in entry.options]:
        hass.config_entries.async_update_entry(  # before the update listener exists: no reload
            entry, options={k: v for k, v in entry.options.items() if k not in stale})
    ensure_labels(hass)
    memory = GladosMemory(hass)
    await memory.async_load()
    options = _options(entry)
    entry.runtime_data = GladosData(memory, Announcer(hass, options, memory), options)
    entry.runtime_data.announcer.day = DayWatch(hass, entry.runtime_data)
    # Whose lines, and how hard she may tease: the fixed lines ask these two.
    FRESH.cast = character(options)[0]
    FRESH.gentle = lambda: gentle(hass)

    @callback
    def _default_lines() -> None:
        FRESH.cast, FRESH.gentle = "glados", lambda: False

    entry.async_on_unload(_default_lines)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    entry.async_on_unload(llm.async_register_api(hass, GladosAPI(hass, entry.runtime_data)))
    run = entry.runtime_data
    run.alarms = AlarmClock(hass, run)
    run.mornings = Mornings(hass, run)
    heart = run.heartbeat = Heartbeat(hass)
    heart.add("alarms", run.alarms.async_tick)  # first: an alarm must never wait
    # Before anything that speaks: a satellite without a voice would lose the line.
    heart.add("voice backup", VoiceBackup(hass, run).async_tick)
    heart.add("reminders", Reminders(hass, run).async_tick)
    heart.add("leave times", Departures(hass, run).async_tick)
    heart.add("mornings", run.mornings.async_tick)
    heart.add("bedtime", Bedtimes(hass, run).async_tick)
    air = AirWatch(hass, run)
    heart.add("air and windows", air.async_tick)
    heart.add("her own initiative", Character(hass, run).async_tick)
    run.learning = Learning(hass, run)
    heart.add("habits", run.learning.async_tick)
    entry.async_on_unload(Calls(hass, run).start())
    rhythm = Rhythm(hass, run)
    heart.add("usual leave", rhythm.async_tick)
    entry.async_on_unload(rhythm.start())
    entry.async_on_unload(run.learning.start())
    heart.add("doors", Openings(hass, run).async_tick)
    heart.add("batteries", Batteries(hass, run).async_tick)
    run.household = Household(hass, run)
    heart.add("the household", run.household.async_tick)
    heart.add("welcome home", Welcome(hass, run).async_tick)
    heart.add("night volume", NightVolume(hass, run).async_tick)
    heart.add("calendar events", Events(hass, run).async_tick)
    run.ducking = Ducking(hass, run)
    entry.async_on_unload(run.ducking.start())
    safety = Safety(hass, run)
    heart.add("safety", safety.async_tick)
    heart.add("device health", DeviceHealth(hass, run).async_tick)
    entry.async_on_unload(safety.start())

    async def _quiet_ends(now) -> None:  # so the Quiet mode switch goes off on time
        run.announcer.quiet_until()

    heart.add("quiet mode", _quiet_ends)
    entry.async_on_unload(heart.start())

    risks = set(fire_risks(hass))

    @callback
    def _people_changed(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        """Someone moved in or out, or a fire-risk label changed: reload, so the
        per-person and per-device entities appear or go."""
        if event.data["entity_id"].startswith("person.") and event.data["action"] in ("create", "remove"):
            hass.config_entries.async_schedule_reload(entry.entry_id)
        elif (event.data["action"] == "update" and (old := event.data.get("old_entity_id"))
              and old.startswith("person.")):
            # Renamed (person.sam to person.robin): their memories, sleep log and own
            # entities move with them instead of starting over.
            new = event.data["entity_id"]
            run.memory.rename(old, new)
            reg = er.async_get(hass)
            for item in er.async_entries_for_config_entry(reg, entry.entry_id):
                if item.unique_id and item.unique_id.endswith(old):
                    reg.async_update_entity(item.entity_id,
                                            new_unique_id=item.unique_id[: -len(old)] + new)
            hass.config_entries.async_schedule_reload(entry.entry_id)
        elif set(fire_risks(hass)) != risks:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(
        hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, _people_changed)
    )

    @callback
    def _device_labels(event: Event) -> None:
        if set(fire_risks(hass)) != risks:  # a whole device labelled glados_fire_risk
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, _device_labels))
    entry.async_on_unload(await async_setup_modules(hass, dict(entry.options)))
    from .recipes import Recipes
    entry.runtime_data.recipes = Recipes(hass, entry.runtime_data)
    entry.async_on_unload(entry.runtime_data.recipes.start())
    if await async_setup_panel(hass, options):
        # A reload keeps her page (it would otherwise jump to the default dashboard);
        # switching her off takes it away. Deleting her: async_remove_entry.
        entry.async_on_unload(lambda: async_remove_panel(hass) if entry.disabled_by else None)
    else:
        async_remove_panel(hass)  # the page setting was turned off
    entry.async_on_unload(async_start_addons(hass, entry.runtime_data))

    def data() -> GladosData:
        return entry.runtime_data

    async def _clean_text(call: ServiceCall) -> ServiceResponse:
        return {ATTR_TEXT: clean_for_speech(call.data[ATTR_TEXT])}

    async def _say(call: ServiceCall) -> ServiceResponse:
        speech = await async_say(
            hass,
            data().options,
            call.data[ATTR_FACTS],
            call.data[ATTR_REQUEST],
            call.data[ATTR_TASK],
            context=call.context,
        )
        return {"speech": speech}

    async def _room_context(call: ServiceCall) -> ServiceResponse:
        ctx = describe(hass, call.data[ATTR_AREA] or None, str(data().options[CONF_SCHEDULE] or "") or None)
        return ctx.as_dict()

    async def _announce(call: ServiceCall) -> ServiceResponse:
        req = AnnounceRequest(
            facts=call.data[ATTR_FACTS],
            task=call.data[ATTR_TASK],
            area=call.data[ATTR_AREA] or None,
            ignore_schedule=call.data[ATTR_IGNORE_SCHEDULE],
            anywhere=call.data[ATTR_ANYWHERE],
            voice=call.data[ATTR_VOICE],
            glados_after=call.data[ATTR_GLADOS_AFTER],
            satellite=call.data.get(ATTR_SATELLITE),
        )
        return await data().announcer.async_announce(req, call.context)

    async def _briefing(call: ServiceCall) -> ServiceResponse:
        area = call.data[ATTR_AREA] or None
        if call.data[ATTR_PLAIN]:
            return {"facts": await async_facts(hass, data().options, call.data[ATTR_MORNING], area)}
        return await async_briefing(
            hass, data().options, call.data[ATTR_MORNING], area, call.context
        )

    async def _greet(call: ServiceCall) -> ServiceResponse:
        person = resolve_person(hass, call.data[ATTR_PERSON], call.context.user_id)
        if person is None:
            return {"spoken": False, "reason": "no such person"}
        mornings = data().mornings
        memory = data().memory
        memory.forget(f"greeted {person.entity_id}")  # a test greets again
        result = await mornings.async_greet(
            person, call.data[ATTR_AREA] or None, call.context, call.data[ATTR_PRETEND_BIRTHDAY],
            call.data.get(ATTR_SATELLITE),
        )
        return result or {"spoken": False, "reason": "quiet: in bed in the dark, Do Not Disturb, a video, or no speaker"}

    async def _test(call: ServiceCall) -> ServiceResponse:
        return await data().announcer.async_test(
            call.data.get(ATTR_SATELLITE),
            call.context,
            call.data.get(ATTR_CO2),
            call.data[ATTR_STYLE],
            call.data[ATTR_REMINDER],
        )

    async def _who(call: ServiceCall) -> ServiceResponse:
        person = resolve_person(hass, call.data[ATTR_PERSON], call.context.user_id)
        if person is None:
            return {"found": False}
        leave = leave_time(hass, person)
        return {
            "found": True,
            "person": person.entity_id,
            "name": person.name,
            "home": person.home,
            "area": person_area(hass, person) or "",
            "phones": phones(hass, person),
            "leave_helper": leave_helper(hass, person) if has_leave_helper(hass, person) else "",
            "leave": leave.isoformat() if leave else "",
            "routine_minutes": routine_minutes(
                hass, person, int(data().options[CONF_ROUTINE_MINUTES])
            ),
            "list": own_list(hass, person),
        }

    async def _remember(call: ServiceCall) -> None:
        data().memory.set(call.data[ATTR_KEY], call.data[ATTR_VALUE])

    async def _recall(call: ServiceCall) -> ServiceResponse:
        key = call.data[ATTR_KEY]
        at = data().memory.stored_at(key)
        return {
            "key": key,
            "value": data().memory.get(key) or "",
            "stored_at": at.isoformat() if at else "",
            "today": data().memory.stored_today(key),
        }

    register = hass.services.async_register
    register(DOMAIN, SERVICE_CLEAN_TEXT, _clean_text, CLEAN_TEXT_SCHEMA, SupportsResponse.ONLY)
    register(DOMAIN, SERVICE_SAY, _say, SAY_SCHEMA, SupportsResponse.ONLY)
    register(DOMAIN, SERVICE_ROOM_CONTEXT, _room_context, ROOM_SCHEMA, SupportsResponse.ONLY)
    register(DOMAIN, SERVICE_ANNOUNCE, _announce, ANNOUNCE_SCHEMA, SupportsResponse.OPTIONAL)
    register(DOMAIN, SERVICE_GREET, _greet, GREET_SCHEMA, SupportsResponse.OPTIONAL)
    register(DOMAIN, SERVICE_BRIEFING, _briefing, BRIEFING_SCHEMA, SupportsResponse.ONLY)
    register(DOMAIN, SERVICE_TEST_ANNOUNCEMENT, _test, TEST_SCHEMA, SupportsResponse.OPTIONAL)
    register(DOMAIN, SERVICE_WHO, _who, WHO_SCHEMA, SupportsResponse.ONLY)
    register(DOMAIN, SERVICE_REMEMBER, _remember, REMEMBER_SCHEMA)
    register(DOMAIN, SERVICE_RECALL, _recall, RECALL_SCHEMA, SupportsResponse.ONLY)
    _drop_entities_of_former_occupants(hass, entry)
    _check_personas_after_start(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _check_personas_after_start(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Two personas (repairs.py), once the chat agents have loaded."""
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState

    from .repairs import async_check

    @callback  # or it runs in a thread, where it may not touch the repairs
    def check(_event: Event | None = None) -> None:
        async_check(hass, entry)

    if hass.state is CoreState.running:
        check()
    else:
        entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, check))


def _drop_entities_of_former_occupants(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Per-person entities of someone who is no longer an occupant go.

    A person removed, or left out of "People who live here": their leave time,
    routine and bedtime entities would otherwise linger as unavailable.
    """
    keep = {p.entity_id for p in real_people(hass)}
    reg = er.async_get(hass)
    for item in er.async_entries_for_config_entry(reg, entry.entry_id):
        person = re.search(r"(person\.[a-z0-9_]+)$", item.unique_id or "")
        if person and person.group(1) not in keep:
            reg.async_remove(item.entity_id)


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply new options."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GladosConfigEntry) -> bool:
    """Unload the config entry."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.memory.async_flush()
    for service in SERVICES:
        hass.services.async_remove(DOMAIN, service)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: GladosConfigEntry) -> None:
    """Deleted: her page goes too (a reload keeps it)."""
    async_remove_panel(hass)
