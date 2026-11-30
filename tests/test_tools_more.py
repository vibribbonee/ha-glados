"""The forecast, a web search through another agent, room-aware media control."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import Context, SupportsResponse
from homeassistant.helpers import device_registry as dr, llm
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.glados.const import DOMAIN

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from .conftest import Home


async def _api(home: Home, device_id: str | None = None, **options) -> llm.APIInstance:
    hass = home.hass
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS",
                            options={"chat_agent": "conversation.x", **options})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ctx = llm.LLMContext(platform="test", context=Context(), language="en",
                         assistant="conversation", device_id=device_id)
    return await llm.async_get_api(hass, DOMAIN, ctx)


async def _call(api, tool: str, **args) -> llm.ToolResult:
    return await api.async_call_tool(llm.ToolInput(tool_name=tool, tool_args=args))


async def test_forecast_tomorrow(home: Home) -> None:
    tomorrow = dt_util.now() + timedelta(days=1)
    async_mock_service(home.hass, "weather", "get_forecasts", supports_response=SupportsResponse.ONLY,
                       response={"weather.home": {"forecast": [
                           {"datetime": tomorrow.isoformat(), "condition": "rainy",
                            "temperature": 9.6, "templow": 3.2, "precipitation": 4}]}})
    api = await _api(home)
    result = await _call(api, "forecast", day="tomorrow")
    assert result.data["high"] == 10 and result.data["low"] == 3
    assert "umbrella" in result.data["tip"]
    assert "tomorrow" in result.data["weather"]
    assert (await _call(api, "forecast")).error  # nothing for today


async def test_search_only_with_an_agent(home: Home) -> None:
    api = await _api(home)
    assert "search_web" not in {t.name for t in api.tools}
    asked = async_mock_service(
        home.hass, "conversation", "process", supports_response=SupportsResponse.OPTIONAL,
        response={"response": {"speech": {"plain": {"speech": "It opens at nine."}}}})
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    home.hass.config_entries.async_update_entry(
        entry, options={**entry.options, "search_agent": "conversation.gemini"})
    await home.hass.async_block_till_done()
    ctx = llm.LLMContext(platform="test", context=Context(), language="en",
                         assistant="conversation", device_id=None)
    api = await llm.async_get_api(home.hass, DOMAIN, ctx)
    result = await _call(api, "search_web", question="When does the library open?")
    assert result.data == {"answer": "It opens at nine."}
    assert asked[-1].data["agent_id"] == "conversation.gemini"
    assert "When does the library open?" in asked[-1].data["text"]


async def test_media_in_the_room_it_was_asked(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.bedroom", "playing", area=home.bedroom, supported_features=1 | 16384,
                friendly_name="Bedroom speaker")
    home.entity("media_player.office", "playing", area=home.office, supported_features=1 | 16384)
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    puck = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "puck")})
    dr.async_get(hass).async_update_device(puck.id, area_id=home.bedroom)
    api = await _api(home, device_id=puck.id)
    paused = async_mock_service(hass, "media_player", "media_pause")
    played = async_mock_service(hass, "media_player", "media_play")
    result = await _call(api, "media", action="pause")
    assert paused[-1].data["entity_id"] == ["media_player.bedroom"]
    assert result.data["on"] == ["Bedroom speaker"]
    hass.states.async_set("media_player.bedroom", "paused",
                          {"supported_features": 1 | 16384, "friendly_name": "Bedroom speaker"})
    await _call(api, "media", action="resume")
    assert played[-1].data["entity_id"] == ["media_player.bedroom"]
    assert (await _call(api, "media", action="next")).error  # no next-track support


async def test_one_player_per_speaker(home: Home) -> None:
    from custom_components.glados.tools_more import one_each
    hass = home.hass
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    speaker = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "nest")}).id
    cast = home.entity("media_player.nest_cast", "playing", device=speaker)
    ma = home.entity("media_player.nest_ma", "playing", device=speaker)
    other = home.entity("media_player.kitchen", "playing")
    group = home.entity("media_player.everywhere", "playing", group_members=[cast, other])
    assert len(one_each(hass, [cast, ma, other, group])) == 2
    assert one_each(hass, [group]) == [group]  # a group alone is the one to use
