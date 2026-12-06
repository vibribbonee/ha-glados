"""A fresh Home Assistant with almost nothing: GLaDOS must not fall over.

No people, no rooms, no speakers, no weather, no calendars, no chat agent that
answers. Every feature's tick runs, every read-only tool is called."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.glados.const import DOMAIN

from pytest_homeassistant_custom_component.common import MockConfigEntry


async def test_an_empty_house(hass: HomeAssistant, freezer) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS", options={"chat_agent": "conversation.nothing"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    heart = entry.runtime_data.heartbeat
    for hour in (3, 7, 12, 19, 23):  # night, morning, day, evening, bedtime
        freezer.move_to(dt_util.now().replace(hour=hour, minute=0))
        await heart.async_beat()
    assert heart.errors == {}, heart.errors

    ctx = llm.LLMContext(platform="test", context=Context(), language="en",
                         assistant="conversation", device_id=None)
    api = await llm.async_get_api(hass, DOMAIN, ctx)
    calls = {
        "upcoming_events": {"days": 3}, "briefing": {}, "repeat_last": {},
        "leaving_check": {}, "forecast": {}, "media": {"action": "pause"},
        "find": {"thing": "phone"}, "set_volume": {"change": "up"},
        "set_reminder": {"what": "bins", "in_minutes": 5},
        "quiet_mode": {"minutes": 30}, "note_in_file": {"new_fact": "Nobody lives here."},
        "set_alarm": {"time": "07:30"}, "stop_alarm": {}, "broadcast": {"message": "Dinner."},
        "add_to_calendar": {"what": "Dentist", "day": "tomorrow", "time": "10:00"},
        "set_leave_time": {"time": "08:00"}, "keep_window_closed": {},
    }
    for name, args in calls.items():
        if name not in {t.name for t in api.tools}:
            continue
        result = await api.async_call_tool(llm.ToolInput(tool_name=name, tool_args=args))
        assert result is not None, name  # an answer or a clear error, never a crash
    from custom_components.glados.reminders import KEPT_KEY
    assert "bins" in (entry.runtime_data.memory.get(KEPT_KEY) or "")  # kept herself
    freezer.tick(timedelta(minutes=10))
    await heart.async_beat()
    assert heart.errors == {}, heart.errors
    assert "bins" not in (entry.runtime_data.memory.get(KEPT_KEY) or "")  # and delivered
