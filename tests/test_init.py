"""Setting up the entry and calling the services."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.glados.const import DOMAIN

from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import Home


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _call(hass: HomeAssistant, service: str, **data):
    return await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=True
    )


async def test_services(home: Home) -> None:
    hass = home.hass
    entry = await _setup(hass)

    assert (await _call(hass, "clean_text", text="It is -3°C"))["text"] == "It is minus 3 degrees"

    ctx = await _call(hass, "room_context")
    assert ctx["area"] == home.bedroom and ctx["people"] == ["morgan"]

    who = await _call(hass, "who", person="")
    assert who["name"] == "morgan" and who["area"] == home.bedroom
    assert who["phones"] == ["notify.pixel_9a"] and who["list"] == "todo.to_do"
    assert (await _call(hass, "who", person="Kim")) == {"found": False}

    await hass.services.async_call(
        DOMAIN, "remember", {"key": "greeted person.morgan", "value": "yes"}, blocking=True
    )
    recall = await _call(hass, "recall", key="greeted person.morgan")
    assert recall["value"] == "yes" and recall["today"]

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not hass.services.has_service(DOMAIN, "announce")


async def test_options_flow(home: Home) -> None:
    hass = home.hass
    entry = await _setup(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    # The form comes in sections; only Brain is open.
    sections = [k.schema for k in flow["data_schema"].schema]
    assert sections == ["brain", "voices", "warnings", "initiative", "days", "nights", "modules"]
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            "brain": {"chat_agent": "conversation.chat", "personality": False,
                      "voice_agent": "conversation.glados_voice"},
            "voices": {"announcer_voice": "tts.piper_2:announcer",
                       "speaking_schedule": "schedule.glados_may_speak_up"},
            "warnings": {"co2_alerts": "announcer", "co2_reminder_minutes": 30,
                         "cold_outside_below": 8},
            "days": {"reminders": True, "leave_heads_up_minutes": 15, "routine_minutes": 40,
                     "alarm_backup_minutes": 10},
            "nights": {"morning_greeting": True, "bedtime_nudges": False,
                       "sleep_goal_hours": 8, "minimum_sleep_hours": 6},
        },
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    options = entry.runtime_data.options
    assert options["routine_minutes"] == 40 and options["co2_alerts"] == "announcer"
    assert options["bedtime_nudges"] is False and options["beep_in"] == ""  # stored flat

    # A section left out keeps what was there: CO2 warnings stay on.
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        flow["flow_id"], {"brain": {"chat_agent": "conversation.chat", "personality": False}})
    await hass.async_block_till_done()
    assert entry.runtime_data.options["co2_alerts"] == "announcer"


async def test_user_flow(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    # No agent yet: the local brain comes first.
    assert result["type"] == "menu" and result["menu_options"] == ["local", "existing"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "existing"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"chat_agent": "conversation.chat", "personality": True}
    )
    assert result["type"] == "create_entry"
    options = result["result"].options
    assert options["chat_agent"] == "conversation.chat" and options["personality"]
    assert options["announcer_voice"] == "" and options["speaking_schedule"] == ""


async def test_sounds_are_picked_and_stored_as_media_ids(home: Home) -> None:
    from custom_components.glados.announce import announcer_media_id
    from custom_components.glados.config_flow import clean_options
    picked = clean_options({"voices": {
        "beep_in": {"media_content_id": "media-source://media_source/local/in.mp3",
                    "media_content_type": "audio/mpeg"},
        "announcer_voice": "tts.piper_2:announcer:en_GB"}})
    assert picked["beep_in"] == "media-source://media_source/local/in.mp3"
    assert "language=en_GB&voice=announcer" in announcer_media_id(picked["announcer_voice"], "Hi.")
    assert "language=en_US&voice=announcer" in announcer_media_id("tts.piper_2:announcer", "Hi.")


def test_every_section_opens_filled_in() -> None:
    """A collapsed section shows its default as its contents: an empty one blanked
    every required field, and the form refused to save."""
    from custom_components.glados.config_flow import SECTIONS, _options_schema
    from custom_components.glados.const import DEFAULTS

    schema = _options_schema(dict(DEFAULTS))
    for marker in schema.schema:
        name = str(marker)
        if name == "brain":
            continue
        default = marker.default()
        for key, required, _, _ in SECTIONS[name]:
            if required and DEFAULTS.get(key) not in (None, ""):
                assert key in default, f"{name}.{key} opens empty"


async def test_a_dead_voice_is_replaced_before_she_speaks(home: Home) -> None:
    """Only an alarm goes before it: anything else said first would be lost."""
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS", options={"chat_agent": "conversation.x"})
    entry.add_to_hass(home.hass)
    assert await async_setup_component(home.hass, "homeassistant", {})
    assert await home.hass.config_entries.async_setup(entry.entry_id)
    assert list(entry.runtime_data.heartbeat.features)[:2] == ["alarms", "voice backup"]
