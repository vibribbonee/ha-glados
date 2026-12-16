"""A satellite whose voice assistant broke is moved to one that works, and back."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glados.setpieces import _CORE_AWAY_ANNOUNCER
from custom_components.glados.voices_backup import VoiceBackup

LAPTOP = SimpleNamespace(name="Laptop", stt_engine="stt.whisper_laptop",
                         conversation_engine="conversation.ollama", tts_engine="tts.piper_laptop")
LOCAL = SimpleNamespace(name="Local", stt_engine="stt.whisper",
                        conversation_engine="conversation.home_assistant", tts_engine="tts.piper")
CLOUD = SimpleNamespace(name="Cloud", stt_engine="stt.cloud",
                        conversation_engine="conversation.glados", tts_engine="tts.cloud")


class FakeMemory:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.data.get(key)

    def set(self, key: str, value: str) -> None:
        self.data[key] = value

    def forget(self, key: str) -> None:
        self.data.pop(key, None)


async def _house(hass: HomeAssistant, freezer, **options):
    hass.config.components.add("assist_pipeline")
    entry = MockConfigEntry(domain="esphome")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("esphome", "puck")})
    registry = er.async_get(hass)
    registry.async_get_or_create("assist_satellite", "esphome", "puck-sat",
                                 device_id=device.id, suggested_object_id="puck")
    registry.async_get_or_create("select", "esphome", "puck-pipeline", device_id=device.id,
                                 translation_key="pipeline", suggested_object_id="puck_assistant")
    glados = MockConfigEntry(domain="glados")
    glados.add_to_hass(hass)
    registry.async_get_or_create("conversation", "glados", glados.entry_id,
                                 suggested_object_id="glados")
    hass.states.async_set("assist_satellite.puck", "idle")
    hass.states.async_set("select.puck_assistant", "preferred")
    for entity in ("stt.whisper_laptop", "conversation.ollama", "tts.piper_laptop", "stt.whisper",
                   "conversation.home_assistant", "tts.piper", "stt.cloud",
                   "conversation.glados", "tts.cloud"):
        hass.states.async_set(entity, "unknown")
    chosen: list[str] = []

    async def _select(call: ServiceCall) -> None:
        chosen.append(call.data["option"])
        hass.states.async_set(call.data["entity_id"], call.data["option"])

    hass.services.async_register("select", "select_option", _select)
    data = SimpleNamespace(memory=FakeMemory(), options={"switch_voice": True, **options})
    backup = VoiceBackup(hass, data)
    return backup, chosen


async def test_a_broken_assistant_is_swapped_and_back(hass: HomeAssistant, freezer) -> None:
    backup, chosen = await _house(hass, freezer)
    with patch.object(VoiceBackup, "_pipelines",
                      return_value=([LAPTOP, LOCAL, CLOUD], LAPTOP)):
        assert await backup.async_tick() is None  # all fine: nothing to do
        hass.states.async_set("tts.piper_laptop", "unavailable")  # the laptop went off
        await backup.async_tick()
        assert chosen == ["Cloud"]  # works, and talks to GLaDOS: preferred over Local
        await backup.async_tick()
        assert chosen == ["Cloud"]  # once
        hass.states.async_set("tts.piper_laptop", "unknown")  # back
        await backup.async_tick()
        assert chosen == ["Cloud"]  # not straight away: it might flicker
        freezer.tick(timedelta(minutes=4))
        await backup.async_tick()
        assert chosen == ["Cloud", "preferred"]
        assert backup.data.memory.data == {}


async def test_the_chosen_backup_is_used(hass: HomeAssistant, freezer) -> None:
    backup, chosen = await _house(hass, freezer, backup_pipeline="Local")
    with patch.object(VoiceBackup, "_pipelines", return_value=([LAPTOP, LOCAL, CLOUD], LAPTOP)):
        hass.states.async_set("stt.whisper_laptop", "unavailable")
        await backup.async_tick()
    assert chosen == ["Local"]


async def test_a_choice_by_hand_stays(hass: HomeAssistant, freezer) -> None:
    backup, chosen = await _house(hass, freezer)
    with patch.object(VoiceBackup, "_pipelines", return_value=([LAPTOP, LOCAL, CLOUD], LAPTOP)):
        hass.states.async_set("conversation.ollama", "unavailable")
        await backup.async_tick()
        hass.states.async_set("select.puck_assistant", "Local")  # someone picked this
        hass.states.async_set("conversation.ollama", "unknown")
        freezer.tick(timedelta(minutes=10))
        await backup.async_tick()
        await backup.async_tick()
    assert chosen == ["Cloud"]
    assert hass.states.get("select.puck_assistant").state == "Local"


async def test_not_while_talking_and_not_when_off(hass: HomeAssistant, freezer) -> None:
    backup, chosen = await _house(hass, freezer)
    with patch.object(VoiceBackup, "_pipelines", return_value=([LAPTOP, LOCAL, CLOUD], LAPTOP)):
        hass.states.async_set("tts.piper_laptop", "unavailable")
        hass.states.async_set("assist_satellite.puck", "responding")
        await backup.async_tick()
        assert chosen == []
        backup.data.options["switch_voice"] = False
        hass.states.async_set("assist_satellite.puck", "idle")
        await backup.async_tick()
        assert chosen == []


async def test_nothing_without_voice_assistants(hass: HomeAssistant, freezer) -> None:
    backup = VoiceBackup(hass, SimpleNamespace(memory=FakeMemory(), options={}))
    assert await backup.async_tick() is None


async def test_she_is_reported_gone_and_back(hass: HomeAssistant, freezer) -> None:
    """The Announcer says it once the outage has lasted, and again when she returns."""
    backup, _ = await _house(hass, freezer)
    said = []

    async def announce(req):
        said.append(req)
        return {"spoken": True}

    backup.data.announcer = SimpleNamespace(async_announce=announce)

    async def wait(minutes: int) -> None:
        freezer.tick(timedelta(minutes=minutes))
        await backup.async_tick()

    with patch.object(VoiceBackup, "_pipelines", return_value=([LAPTOP, LOCAL, CLOUD], LAPTOP)):
        hass.states.async_set("tts.piper_laptop", "unavailable")
        await backup.async_tick()
        assert not said  # it may be a blink
        await wait(3)
        await wait(30)
        assert [r.voice for r in said] == ["announcer"] and said[0].facts in _CORE_AWAY_ANNOUNCER
        assert said[0].glados_line and said[0].chatter
        hass.states.async_set("tts.piper_laptop", "unknown")
        await backup.async_tick()
        await wait(87)
        assert len(said) == 2 and said[1].facts not in _CORE_AWAY_ANNOUNCER
        # Off again within six hours: the satellites move, she doesn't go on about it.
        hass.states.async_set("tts.piper_laptop", "unavailable")
        await backup.async_tick()
        await wait(5)
        assert len(said) == 2


async def test_not_while_home_assistant_starts(hass: HomeAssistant, freezer) -> None:
    from homeassistant.core import CoreState
    backup, chosen = await _house(hass, freezer)
    with patch.object(VoiceBackup, "_pipelines", return_value=([LAPTOP, LOCAL, CLOUD], LAPTOP)):
        hass.states.async_remove("tts.piper_laptop")
        hass.set_state(CoreState.starting)
        assert await backup.async_tick() is None
        hass.set_state(CoreState.running)
    assert chosen == []


async def test_only_her_chat_agent_down(hass: HomeAssistant, freezer) -> None:
    """Every satellite still works, but her main brain fails: reported too, and her return."""
    from custom_components.glados.agents import main_down, note_main
    backup, _ = await _house(hass, freezer)
    said = []

    async def announce(req):
        said.append(req)
        return {"spoken": True}

    backup.data.announcer = SimpleNamespace(async_announce=announce)
    memory = backup.data.memory
    with patch.object(VoiceBackup, "_pipelines", return_value=([LAPTOP, LOCAL, CLOUD], LAPTOP)):
        note_main(memory, False)
        assert not main_down(memory)  # one timeout is not an outage
        note_main(memory, False)
        await backup.async_tick()
        freezer.tick(timedelta(minutes=3))
        await backup.async_tick()
        assert len(said) == 1 and said[0].facts in _CORE_AWAY_ANNOUNCER
        note_main(memory, True)
        freezer.tick(timedelta(minutes=10))
        await backup.async_tick()
        assert len(said) == 2 and said[1].facts not in _CORE_AWAY_ANNOUNCER


async def test_a_speech_service_that_failed_at_the_start_is_set_up_again(hass: HomeAssistant, freezer) -> None:
    """Its computer was off while Home Assistant started: nothing else tries it again."""
    backup, _ = await _house(hass, freezer)
    registry = er.async_get(hass)
    failed = MockConfigEntry(domain="wyoming", state=ConfigEntryState.SETUP_ERROR)
    waiting = MockConfigEntry(domain="wyoming", state=ConfigEntryState.SETUP_RETRY)
    for entry, kind, name in ((failed, "stt", "whisper_laptop"), (waiting, "tts", "piper_laptop")):
        entry.add_to_hass(hass)
        hass.states.async_remove(f"{kind}.{name}")
        registry.async_get_or_create(kind, "wyoming", name, config_entry=entry, suggested_object_id=name)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        backup._revive([LAPTOP, LOCAL, CLOUD])
        backup._revive([LAPTOP, LOCAL, CLOUD])
        reload.assert_called_once_with(failed.entry_id)  # Home Assistant retries the other by itself
        freezer.tick(timedelta(minutes=6))
        backup._revive([LAPTOP, LOCAL, CLOUD])
        assert reload.call_count == 2
