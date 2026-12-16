"""Config flow for GLaDOS: pick her brain at setup, the rest under Configure.

The options are grouped into sections, so nobody has to scroll past bedtime
settings to change a voice:

- brain: the chat agent, her personality, the home town, the voice agent;
- voices: the Announcer, the beeps, the speaking schedule;
- warnings: CO2 and windows;
- initiative: comfort offers, facility notices, the idle remark;
- days: reminders, alarms, leave times, the morning routine;
- nights: the morning greeting, birthdays, bedtime.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .brain import BASE, BASE_SIZE_GB, async_find_server, async_models, async_set_up_brain, normal_url
from .const import (
    CONF_ALARM_BACKUP,
    CONF_EVENT_LEAD,
    CONF_EVENT_TRAVEL,
    CONF_TOMORROW_AT_BEDTIME,
    CONF_ANNOUNCER,
    CONF_ANNOUNCER_VOICE,
    CONF_CHARACTER,
    CONF_CUSTOM_CHARACTER,
    CONF_CLOCK,
    CONF_HOUSEHOLD,
    CONF_LANGUAGE,
    CONF_PANEL,
    CONF_OPENINGS,
    CONF_BATTERIES,
    CONF_LEARN,
    CONF_CALLS,
    CONF_TALK_BACK,
    CONF_TALKATIVE,
    CONF_WEEKLY_REPORT,
    CONF_TEASING,
    CONF_BEDTIME,
    CONF_BEDTIME_STEPS,
    CONF_BEDTIME_SENSOR,
    CONF_BEEP_IN,
    CONF_BEEP_OUT,
    CONF_BIRTHDAY_NAMES,
    CONF_BIRTHDAY_SONG,
    CONF_CHAT_AGENT,
    CONF_CO2_ALERTS,
    CONF_COLD_BELOW,
    CONF_COMFORT,
    CONF_CO2_REMINDER,
    CONF_CO2_REPEATS,
    CONF_DUCK,
    CONF_AWAY_COMFORT,
    CONF_AWAY_OFF,
    CONF_CORE_NOTICES,
    CONF_DEVICE_HEALTH,
    CONF_OFFLINE_MINUTES,
    CONF_FIRE_GRACE,
    CONF_HEAT_LEAK_OFF,
    CONF_BED_WARM_ABOVE,
    CONF_BED_WARMER_OFF,
    CONF_NIGHT_FROM,
    CONF_NIGHT_UNTIL,
    CONF_NIGHT_VOLUME,
    CONF_VOLUME_STEPS,
    CONF_NEAR_METRES,
    CONF_NEAR_ONLY,
    CONF_QUIET_WHILE,
    CONF_FOCUS_WHILE,
    CONF_SETTLE,
    CONF_FIRE_RISK,
    CONF_LEFT_ON,
    CONF_SAFETY,
    CONF_COLD_OUTSIDE,
    CONF_HOME_TOWN,
    CONF_HOUSE_NOTES,
    CONF_IDLE,
    CONF_LEAVE_HEADS_UP,
    CONF_RHYTHM,
    CONF_WARM_UP,
    CONF_LIVE_HOUSE,
    CONF_ROOM_DEVICES,
    CONF_OWN_CONTROL,
    CONF_MIN_SLEEP,
    CONF_MORNING,
    CONF_MORNING_GLADOS,
    CONF_NOTICES,
    CONF_PERSONALITY,
    CONF_REMINDERS,
    CONF_ROUTINE_MINUTES,
    CONF_SCHEDULE,
    CONF_SETTLED,
    CONF_SLEEP_GOAL,
    CONF_USUAL_BEDTIME,
    CONF_KEEP_CHARGED,
    CONF_NOT_PEOPLE,
    CONF_CHARGE_BELOW,
    CONF_VOICE_AGENT,
    CONF_SEARCH_AGENT,
    CONF_BACKUP_AGENTS,
    CONF_BACKUP_PIPELINE,
    CONF_SWITCH_VOICE,
    CONF_WELCOME,
    CONF_WARM_ABOVE,
    DEFAULTS,
    DOMAIN,
)

from .units import fahrenheit, from_celsius, to_celsius

AGENT = selector.EntitySelector(selector.EntitySelectorConfig(domain="conversation"))
SOUND = selector.MediaSelector(selector.MediaSelectorConfig(accept=["audio/*"]))


def _media_id(value: Any) -> str:
    """A picked sound is stored as its media id; typed text stays as it is."""
    if isinstance(value, dict):
        return str(value.get("media_content_id") or "")
    return str(value or "")


def _as_media(value: Any) -> dict[str, str] | None:
    return {"media_content_id": value, "media_content_type": "music"} if value else None


def pipeline_names(hass) -> list[str]:
    """The home's voice assistants, for the backup dropdown. Empty: a text box."""
    if "assist_pipeline" not in hass.config.components:
        return []
    try:
        from homeassistant.components.assist_pipeline import async_get_pipelines  # noqa: PLC0415
        return sorted(p.name for p in async_get_pipelines(hass))
    except Exception:  # noqa: BLE001
        return []


def tts_voices(hass) -> list[selector.SelectOptionDict]:
    """Every voice of every text-to-speech engine, in the home's language family.

    Empty when text-to-speech is not loaded: the field is then a text box.
    """
    if "tts" not in hass.config.components:
        return []
    try:
        from homeassistant.components.tts.helper import get_engine_instance  # noqa: PLC0415
    except ImportError:
        return []

    family = (hass.config.language or "en")[:2].lower()
    found: list[selector.SelectOptionDict] = []
    for state in hass.states.async_all("tts"):
        engine = get_engine_instance(hass, state.entity_id)
        if engine is None:
            continue
        for language in sorted(getattr(engine, "supported_languages", []) or []):
            if not str(language).lower().startswith(family):
                continue
            for voice in engine.async_get_supported_voices(language) or []:
                found.append(selector.SelectOptionDict(
                    value=f"{state.entity_id}:{voice.voice_id}:{language}",
                    label=f"{state.name} · {voice.name} ({language})"))
    return found
TEXT = selector.TextSelector()
SWITCH = selector.BooleanSelector()


def _number(low: float, high: float, step: float, unit: str) -> selector.NumberSelector:
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=low, max=high, step=step, unit_of_measurement=unit,
        mode=selector.NumberSelectorMode.BOX))


# Each field: (key, required, selector, how to store it).
Field = tuple[str, bool, Any, Callable[[Any], Any]]

SECTIONS: dict[str, list[Field]] = {
    "brain": [
        (CONF_CHAT_AGENT, True, AGENT, str),
        (CONF_PERSONALITY, True, SWITCH, bool),
        (CONF_CHARACTER, True, selector.SelectSelector(selector.SelectSelectorConfig(
            options=["glados", "ship", "butler", "plain", "custom"], translation_key=CONF_CHARACTER)), str),
        (CONF_CUSTOM_CHARACTER, False, selector.TextSelector(
            selector.TextSelectorConfig(multiline=True)), str),
        (CONF_TEASING, True, selector.SelectSelector(selector.SelectSelectorConfig(
            options=["auto", "full", "gentle"], translation_key=CONF_TEASING)), str),
        (CONF_LANGUAGE, False, selector.LanguageSelector(), str),
        (CONF_CLOCK, True, selector.SelectSelector(selector.SelectSelectorConfig(
            options=["auto", "24", "12"], translation_key=CONF_CLOCK)), str),
        (CONF_HOME_TOWN, False, TEXT, str),
        (CONF_VOICE_AGENT, False, AGENT, str),
        (CONF_SEARCH_AGENT, False, AGENT, str),
        (CONF_BACKUP_AGENTS, False, selector.EntitySelector(selector.EntitySelectorConfig(
            domain="conversation", multiple=True)), list),
        (CONF_SWITCH_VOICE, True, SWITCH, bool),
        (CONF_BACKUP_PIPELINE, False, TEXT, str),  # a dropdown when pipelines are known
        (CONF_CORE_NOTICES, True, SWITCH, bool),
        (CONF_HOUSE_NOTES, False, selector.TextSelector(
            selector.TextSelectorConfig(multiline=True)), str),
        (CONF_LIVE_HOUSE, True, SWITCH, bool),
        (CONF_ROOM_DEVICES, True, SWITCH, bool),
        (CONF_OWN_CONTROL, True, SWITCH, bool),
        (CONF_NOT_PEOPLE, False, selector.EntitySelector(selector.EntitySelectorConfig(
            domain="person", multiple=True)), list),
    ],
    "voices": [
        (CONF_ANNOUNCER, True, SWITCH, bool),
        (CONF_ANNOUNCER_VOICE, False, TEXT, str),  # a voice dropdown when voices are known
        (CONF_BEEP_IN, False, SOUND, _media_id),
        (CONF_BEEP_OUT, False, SOUND, _media_id),
        (CONF_SCHEDULE, False, selector.EntitySelector(
            selector.EntitySelectorConfig(domain="schedule")), str),
        (CONF_DUCK, True, _number(0, 50, 1, "%"), int),
        (CONF_NEAR_ONLY, True, SWITCH, bool),
        (CONF_QUIET_WHILE, False, selector.EntitySelector(selector.EntitySelectorConfig(multiple=True)), list),
        (CONF_FOCUS_WHILE, False, selector.EntitySelector(selector.EntitySelectorConfig(multiple=True)), list),
        (CONF_SETTLE, True, _number(0, 600, 15, "s"), int),
        (CONF_NEAR_METRES, True, _number(0, 20, 0.5, "m"), float),
        (CONF_NIGHT_VOLUME, True, _number(0, 100, 1, "%"), int),
        (CONF_VOLUME_STEPS, False, TEXT, str),
        (CONF_NIGHT_FROM, True, selector.TimeSelector(), str),
        (CONF_NIGHT_UNTIL, True, selector.TimeSelector(), str),
    ],
    "warnings": [
        (CONF_CO2_ALERTS, True, selector.SelectSelector(selector.SelectSelectorConfig(
            options=["announcer", "glados", "off"], translation_key=CONF_CO2_ALERTS)), str),
        (CONF_CO2_REMINDER, True, _number(0, 240, 5, "min"), int),
        (CONF_CO2_REPEATS, True, _number(0, 10, 1, "×"), int),
        (CONF_COLD_OUTSIDE, True, _number(-20, 25, 1, "°C"), float),
        (CONF_SAFETY, True, SWITCH, bool),
        (CONF_FIRE_RISK, True, SWITCH, bool),
        (CONF_FIRE_GRACE, True, _number(1, 120, 1, "min"), int),
        (CONF_HEAT_LEAK_OFF, True, _number(0, 120, 1, "min"), int),
        (CONF_BED_WARM_ABOVE, True, _number(15, 30, 0.5, "°C"), float),
        (CONF_BED_WARMER_OFF, True, SWITCH, bool),
        (CONF_LEFT_ON, True, SWITCH, bool),
        (CONF_AWAY_COMFORT, True, _number(0, 240, 5, "min"), int),
        (CONF_AWAY_OFF, True, _number(0, 240, 5, "min"), int),
        (CONF_OPENINGS, True, SWITCH, bool),
        (CONF_BATTERIES, True, SWITCH, bool),
        (CONF_CALLS, True, SWITCH, bool),
        (CONF_DEVICE_HEALTH, True, SWITCH, bool),
        (CONF_OFFLINE_MINUTES, True, _number(5, 1440, 5, "min"), int),
    ],
    "initiative": [
        (CONF_COMFORT, True, SWITCH, bool),
        (CONF_COLD_BELOW, True, _number(5, 25, 0.5, "°C"), float),
        (CONF_WARM_ABOVE, True, _number(18, 35, 0.5, "°C"), float),
        (CONF_SETTLED, True, _number(1, 60, 1, "min"), int),
        (CONF_NOTICES, True, SWITCH, bool),
        (CONF_IDLE, True, SWITCH, bool),
        (CONF_LEARN, True, SWITCH, bool),
        (CONF_HOUSEHOLD, True, SWITCH, bool),
        (CONF_WEEKLY_REPORT, True, SWITCH, bool),
        (CONF_TALKATIVE, True, selector.SelectSelector(selector.SelectSelectorConfig(
            options=["rare", "normal", "chatty"], translation_key=CONF_TALKATIVE)), str),
        (CONF_TALK_BACK, True, SWITCH, bool),
        (CONF_PANEL, True, SWITCH, bool),
    ],
    "days": [
        (CONF_REMINDERS, True, SWITCH, bool),
        (CONF_WELCOME, True, SWITCH, bool),
        (CONF_LEAVE_HEADS_UP, True, _number(0, 120, 5, "min"), int),
        (CONF_RHYTHM, True, SWITCH, bool),
        (CONF_WARM_UP, True, SWITCH, bool),
        (CONF_ROUTINE_MINUTES, True, _number(5, 180, 5, "min"), int),
        (CONF_ALARM_BACKUP, True, _number(1, 60, 1, "min"), int),
        (CONF_EVENT_LEAD, True, _number(0, 240, 5, "min"), int),
        (CONF_EVENT_TRAVEL, True, _number(0, 240, 5, "min"), int),
        (CONF_TOMORROW_AT_BEDTIME, True, SWITCH, bool),
    ],
    "nights": [
        (CONF_MORNING, True, SWITCH, bool),
        (CONF_MORNING_GLADOS, True, selector.SelectSelector(selector.SelectSelectorConfig(
            options=["matters", "always", "never"], translation_key=CONF_MORNING_GLADOS)), str),
        (CONF_BIRTHDAY_SONG, False, SOUND, _media_id),
        (CONF_BIRTHDAY_NAMES, False, TEXT, str),
        (CONF_BEDTIME, True, SWITCH, bool),
        (CONF_SLEEP_GOAL, True, _number(4, 12, 0.5, "h"), float),
        (CONF_MIN_SLEEP, True, _number(3, 10, 0.5, "h"), float),
        (CONF_BEDTIME_STEPS, True, SWITCH, bool),
        (CONF_USUAL_BEDTIME, False, selector.TimeSelector(), str),
        (CONF_BEDTIME_SENSOR, False, selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="timestamp")), str),
        (CONF_KEEP_CHARGED, False, selector.EntitySelector(selector.EntitySelectorConfig(
            domain="sensor", device_class="battery", multiple=True)), list),
        (CONF_CHARGE_BELOW, True, _number(5, 95, 5, "%"), int),
    ],
}
# Kept in Celsius; shown and asked for in what the home uses.
DEGREES = {CONF_COLD_OUTSIDE: (-20, 25), CONF_COLD_BELOW: (5, 25), CONF_WARM_ABOVE: (18, 35),
           CONF_BED_WARM_ABOVE: (15, 30)}


def shown_degrees(options: dict[str, Any]) -> dict[str, Any]:
    """The settings as the form shows them."""
    if not fahrenheit():
        return options
    return {**options, **{k: round(from_celsius(float(options[k]))) for k in DEGREES
                          if options.get(k) is not None}}


def stored_degrees(user_input: dict[str, Any]) -> dict[str, Any]:
    """What the form sent, with its temperatures back in Celsius."""
    if not fahrenheit():
        return user_input
    return {key: stored_degrees(value) if isinstance(value, dict)
            else round(to_celsius(value), 2) if key in DEGREES and value is not None else value
            for key, value in user_input.items()}


_STORE = {key: store for fields in SECTIONS.values() for key, _, _, store in fields}


_SOUNDS = (CONF_BEEP_IN, CONF_BEEP_OUT, CONF_BIRTHDAY_SONG)


def _marker(key: str, required: bool, current: dict[str, Any]) -> vol.Marker:
    value = _as_media(current.get(key)) if key in _SOUNDS else current.get(key)
    if required and value not in (None, ""):
        return vol.Required(key, default=value)
    hint = {"suggested_value": value} if value not in (None, "") else None
    return (vol.Required if required else vol.Optional)(key, description=hint)


def _fields(fields: list[Field], current: dict[str, Any],
            voices: list[selector.SelectOptionDict] | None = None,
            pipelines: list[str] | None = None) -> vol.Schema:
    schema = {}
    for key, required, sel, _ in fields:
        if key in DEGREES and fahrenheit():
            low, high = DEGREES[key]
            sel = _number(round(from_celsius(low)), round(from_celsius(high)), 1, "°F")
        if key == CONF_ANNOUNCER_VOICE and voices:
            sel = selector.SelectSelector(selector.SelectSelectorConfig(
                options=voices, custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN))
        if key == CONF_BACKUP_PIPELINE and pipelines:
            sel = selector.SelectSelector(selector.SelectSelectorConfig(
                options=pipelines, custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN))
        schema[_marker(key, required, current)] = sel
    return vol.Schema(schema)


def _setup_schema(current: dict[str, Any]) -> vol.Schema:
    return _fields(SECTIONS["brain"][:3], current)


def _options_schema(current: dict[str, Any],
                    voices: list[selector.SelectOptionDict] | None = None,
                    pipelines: list[str] | None = None) -> vol.Schema:
    return vol.Schema({
        # Optional: a section left out keeps its current values instead of failing the
        # form. The default must hold those values: the frontend shows a section's
        # default as its contents, so an empty one blanks every required field.
        (vol.Required(name) if name == "brain"
         else vol.Optional(name, default=_section_values(fields, current))): section(
            _fields(fields, current, voices, pipelines), {"collapsed": name != "brain"})
        for name, fields in SECTIONS.items()
    })


def _section_values(fields: list[Field], current: dict[str, Any]) -> dict[str, Any]:
    values = {}
    for key, _, _, _ in fields:
        value = _as_media(current.get(key)) if key in _SOUNDS else current.get(key)
        if value not in (None, ""):
            values[key] = value
    return values


def clean_options(
    user_input: dict[str, Any], current: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Every option stored flat.

    In a section that was sent, a text field left out was cleared. A section
    that was not sent at all keeps the current values.
    """
    data = {**DEFAULTS, **(current or {})}
    for key, value in user_input.items():
        if key in SECTIONS and isinstance(value, dict):
            if value:
                for field, required, _, _store in SECTIONS[key]:
                    if not required and field not in value:
                        data[field] = ""
            data.update(value)
        else:
            data[key] = value
    for key, store in _STORE.items():
        if data.get(key) is not None:
            data[key] = store(data[key])
    return data


_LOGGER = logging.getLogger(__name__)


class GladosConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up GLaDOS. There is one per Home Assistant."""

    VERSION = 1

    def __init__(self) -> None:
        self._url = ""
        self._home_town = ""
        self._agent = ""
        self._task: asyncio.Task | None = None
        self._error = ""

    def _done(self, agent: str, user_input: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(
            title="GLaDOS", data={}, options=clean_options({**user_input, CONF_CHAT_AGENT: agent}))

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Her brain: a local one made for you, or an agent you already have."""
        mine = [s.entity_id for s in self.hass.states.async_all("conversation")
                if not s.entity_id.startswith(("conversation.home_assistant", f"conversation.{DOMAIN}"))]
        options = ["local", "existing"] if not mine else ["existing", "local"]
        return self.async_show_menu(step_id="user", menu_options=options)

    async def async_step_existing(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick the chat agent she thinks with."""
        if user_input is not None:
            return self._done(user_input[CONF_CHAT_AGENT], user_input)
        return self.async_show_form(step_id="existing", data_schema=_setup_schema(dict(DEFAULTS)))

    async def async_step_local(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Where Ollama runs: found by itself when it can be."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = normal_url(user_input.get("url", ""))
            self._home_town = str(user_input.get(CONF_HOME_TOWN) or "")
            if url and await async_models(self.hass, url) is not None:
                self._url = url
                return await self.async_step_build()
            errors["url"] = "cannot_connect"
        found = (user_input or {}).get("url") or await async_find_server(self.hass) or ""
        return self.async_show_form(
            step_id="local",
            data_schema=vol.Schema({
                vol.Required("url", default=found or "http://"): TEXT,
                vol.Optional(CONF_HOME_TOWN): TEXT,
            }),
            errors=errors,
            description_placeholders={"size": f"{BASE_SIZE_GB:g}", "base": BASE,
                                      "found": "found" if found else "not found"},
        )

    async def async_step_build(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Download and make her model, add the agent, with a progress bar."""
        if self._task is None:
            async def build() -> None:
                try:
                    self._agent = await async_set_up_brain(
                        self.hass, self._url, self.async_update_progress)
                except Exception as err:  # noqa: BLE001  (shown to the user)
                    _LOGGER.exception("Setting up her brain failed")
                    self._error = str(err)
            self._task = self.hass.async_create_task(build())
        if not self._task.done():
            return self.async_show_progress(
                step_id="build", progress_action="build", progress_task=self._task,
                description_placeholders={"base": BASE, "size": f"{BASE_SIZE_GB:g}"})
        return self.async_show_progress_done(next_step_id="failed" if self._error else "finish")

    async def async_step_failed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Something went wrong: say what, and try again or pick another agent."""
        error, self._error, self._task = self._error, "", None
        return self.async_abort(reason="brain_failed", description_placeholders={"error": error})

    async def async_step_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Done: her brain is the new agent."""
        return self._done(self._agent, {CONF_HOME_TOWN: self._home_town} if self._home_town else {})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Everything else, in sections."""
        return GladosOptionsFlow()


class GladosOptionsFlow(OptionsFlow):
    """Her settings, grouped."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """One form, five sections."""
        current = {**DEFAULTS, **self.config_entry.options}
        if user_input is not None:
            return self.async_create_entry(data=clean_options(stored_degrees(user_input), current))
        return self.async_show_form(
            step_id="init",
            data_schema=_options_schema(shown_degrees(current), tts_voices(self.hass), pipeline_names(self.hass)))
