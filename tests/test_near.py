"""Unprompted, she speaks only where someone surely is."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.helpers import entity_registry as er

from custom_components.glados.announce import AnnounceRequest

from pytest_homeassistant_custom_component.common import async_mock_service

from .conftest import NOW, Home
from .sim import setup


async def _on_the_stairs(home: Home, freezer, **options):
    """Bermuda just flipped Morgan to the Office; nothing there sees anyone."""
    hass = home.hass
    freezer.move_to(NOW)
    entry, _ = await setup(hass, options)
    said = async_mock_service(hass, "assist_satellite", "announce")
    for s in hass.states.async_all("binary_sensor"):
        if s.attributes.get("device_class") in ("occupancy", "presence", "motion"):
            hass.states.async_set(s.entity_id, "off", s.attributes)
    hass.states.async_set("sensor.morgan_phone_area", "Office")
    return entry, said


async def _say(entry, area):
    return await entry.runtime_data.announcer.async_announce(
        AnnounceRequest(facts="Reminder: water the plants.", voice="announcer", area=area,
                        ignore_schedule=True))


async def test_a_flipping_guess_is_not_enough(home: Home, freezer) -> None:
    entry, said = await _on_the_stairs(home, freezer)
    freezer.tick(timedelta(seconds=30))
    result = await _say(entry, home.office)
    assert not result["spoken"] and result["reason"] == "not sure anyone is near that speaker"
    freezer.tick(timedelta(seconds=90))  # the room has held for two minutes now
    assert (await _say(entry, home.office))["spoken"]


async def test_a_presence_sensor_is_sure_at_once(home: Home, freezer) -> None:
    entry, said = await _on_the_stairs(home, freezer)
    home.entity("binary_sensor.office_motion", "on", area=home.office, device_class="motion")
    assert (await _say(entry, home.office))["spoken"]


async def test_too_far_from_the_scanner(home: Home, freezer) -> None:
    hass = home.hass
    entry, said = await _on_the_stairs(home, freezer, near_metres=3)
    device = er.async_get(hass).async_get("sensor.morgan_phone_area").device_id
    home.entity("sensor.morgan_phone_distance", "7.5", device=device)
    freezer.tick(timedelta(minutes=5))
    assert not (await _say(entry, home.office))["spoken"]
    hass.states.async_set("sensor.morgan_phone_distance", "1.2")
    assert (await _say(entry, home.office))["spoken"]


async def test_off_speaks_as_before(home: Home, freezer) -> None:
    entry, said = await _on_the_stairs(home, freezer, speak_when_near=False)
    assert (await _say(entry, home.office))["spoken"]
