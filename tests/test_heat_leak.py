"""A heater or the air conditioning running against an open window: one remark."""

from __future__ import annotations

from custom_components.glados.air import AirWatch
from custom_components.glados.rooms import describe

from .conftest import NOW, Home
from .sim import setup


async def _watch(home: Home):
    hass = home.hass
    entry, _ = await setup(hass, {})
    from pytest_homeassistant_custom_component.common import async_mock_service
    said = async_mock_service(hass, "assist_satellite", "announce")
    home.entity("switch.bedroom_heater", "off", area=home.bedroom, labels={"glados_heating"},
                friendly_name="Heater")
    home.entity("binary_sensor.bedroom_window", "off", area=home.bedroom,
                device_class="window", friendly_name="Bedroom window contact sensor")
    return AirWatch(hass, entry.runtime_data), said


async def test_heater_on_with_the_window_open(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    watch, said = await _watch(home)
    hass.states.async_set("binary_sensor.bedroom_window", "on",
                          {"device_class": "window", "friendly_name": "Bedroom window contact sensor"})
    assert await watch.async_check_heat_leak(describe(hass, home.bedroom)) is None  # no heater on
    hass.states.async_set("switch.bedroom_heater", "on", {"friendly_name": "Heater"})
    result = await watch.async_check_heat_leak(describe(hass, home.bedroom))
    assert result["spoken"] and "Bedroom window" in result["speech"]
    assert "contact sensor" not in result["speech"]
    assert await watch.async_check_heat_leak(describe(hass, home.bedroom)) is None  # once
    # Closed, then opened again with the heater still on: a new occurrence.
    hass.states.async_set("binary_sensor.bedroom_window", "off", {"device_class": "window"})
    await watch.async_check_heat_leak(describe(hass, home.bedroom))
    hass.states.async_set("binary_sensor.bedroom_window", "on",
                          {"device_class": "window", "friendly_name": "Bedroom window contact sensor"})
    assert (await watch.async_check_heat_leak(describe(hass, home.bedroom)))["spoken"]


async def test_a_heater_in_another_room_is_not_this_rooms(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    watch, said = await _watch(home)
    home.entity("switch.office_heater", "on", area=home.office, labels={"glados_heating"})
    hass.states.async_set("binary_sensor.bedroom_window", "on", {"device_class": "window"})
    assert await watch.async_check_heat_leak(describe(hass, home.bedroom)) is None


async def test_an_ac_with_no_room_counts_where_there_is_none(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    watch, said = await _watch(home)
    home.entity("switch.ac_unit", "on", labels={"glados_cooling"}, friendly_name="AC Unit")
    hass.states.async_set("binary_sensor.bedroom_window", "on", {"device_class": "window"})
    result = await watch.async_check_heat_leak(describe(hass, home.bedroom))
    from custom_components.glados.setpieces import _LEAK
    assert result["spoken"]
    assert any(result["speech"].startswith(line.split("{")[0]) for line in _LEAK["cool"])


async def test_a_cycling_blanket_is_one_remark_per_opening(home) -> None:
    from pytest_homeassistant_custom_component.common import async_mock_service
    from custom_components.glados.rooms import describe
    from .test_air import _watch
    hass = home.hass
    watch = await _watch(hass)
    said = async_mock_service(hass, "assist_satellite", "announce")
    home.entity("switch.blanket", "on", area=home.bedroom, labels={"glados_heating"}, friendly_name="Blanket")
    hass.states.async_set("binary_sensor.bedroom_window", "on", {"device_class": "window"})
    for state in ("on", "off", "on", "off", "on"):  # its own timer
        hass.states.async_set("switch.blanket", state, {"friendly_name": "Blanket"})
        await watch.async_check_heat_leak(describe(hass, home.bedroom))
    assert len([c for c in said if "message" in c.data or "media_id" in c.data]) <= 2  # one remark (+ beep)
