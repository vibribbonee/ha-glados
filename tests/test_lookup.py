"""The room's devices first; the rest found by search; her own control, when on."""

from __future__ import annotations

from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.glados.lookup import pick, room_lines, search

from .conftest import Home
from .sim import setup


async def _house(home: Home) -> None:
    hass = home.hass
    await async_setup_component(hass, "homeassistant", {})
    home.entity("light.desk_lamp", "on", area=home.office, friendly_name="Desk lamp", brightness=128)
    home.entity("light.bedside", "off", area=home.bedroom, friendly_name="Bedside light")
    home.entity("sensor.office_temperature", "21.5", area=home.office, friendly_name="Office temperature",
                device_class="temperature", unit_of_measurement="°C")
    home.entity("lock.front_door", "locked", area=home.office, friendly_name="Front door")


async def test_the_room_first_then_a_search(home: Home) -> None:
    await _house(home)
    hass = home.hass
    lines = room_lines(hass, home.office)
    assert "Desk lamp: on" in lines and "Office temperature: 21.5 °C" in lines and "Bedside" not in lines
    found = search(hass, "bedside")
    assert found["found"][0]["name"] == "Bedside light" and found["found"][0]["room"] == "Bedroom"
    assert [f["name"] for f in search(hass, "", "Office")["found"]]  # a whole room
    assert search(hass, "temperature")["found"][0]["state"] == "21.5 °C"
    close = search(hass, "Dsk lmp")
    assert close["found"] == [] and "Desk lamp" in close["closest"]


async def test_her_own_control_never_touches_a_lock(home: Home) -> None:
    await _house(home)
    hass = home.hass
    state, _ = pick(hass, "desk lamp")
    assert state.entity_id == "light.desk_lamp"
    assert pick(hass, "front door")[0] is None  # locks are never hers to operate
    await setup(hass, {"own_control": True})
    calls = async_mock_service(hass, "light", "turn_on")
    api = await llm.async_get_api(hass, "glados", llm.LLMContext(
        platform="test", context=None, language="en", assistant="conversation", device_id=None))
    tools = {t.name: t for t in api.tools}
    done = (await tools["device_control"].async_call(
        hass, llm.ToolInput("device_control", {"name": "Desk lamp", "action": "brightness", "value": 30}),
        api.llm_context)).data
    assert done["done"] and calls[-1].data == {"entity_id": "light.desk_lamp", "brightness_pct": 30}


async def test_the_prompt_has_the_room_of_the_one_asking(home: Home) -> None:
    """Typed in the app, no satellite: the room the person is in (Morgan: the bedroom)."""
    await _house(home)
    hass = home.hass
    await setup(hass, {})
    api = await llm.async_get_api(hass, "glados", llm.LLMContext(
        platform="test", context=None, language="en", assistant="conversation", device_id=None))
    assert "Spoken to in the Bedroom" in api.api_prompt and "Bedside light: off" in api.api_prompt
    assert "Desk lamp" not in api.api_prompt
    assert "device_control" not in {t.name for t in api.tools}  # off unless chosen
