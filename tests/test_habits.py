"""Habits: the heater on again and again, and a whole day in bed."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.helpers import area_registry as ar
from homeassistant.util import dt as dt_util

from .conftest import NOW, Home
from .test_character import _character


def _rooms(hass):
    from custom_components.glados.rooms import describe
    return [describe(hass, a.id) for a in ar.async_get(hass).async_list_areas()]


async def test_the_heater_on_again_and_again(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    character, calls = await _character(home)
    for minute in (0, 10, 20):
        freezer.move_to(NOW + timedelta(minutes=minute))
        hass.states.async_set("switch.heater", "on", {"friendly_name": "Heater"})
        result = await character.async_fiddling(_rooms(hass), dt_util.now())
        freezer.tick(timedelta(minutes=3))
        hass.states.async_set("switch.heater", "off", {"friendly_name": "Heater"})
        await character.async_fiddling(_rooms(hass), dt_util.now())
    assert result["spoken"] and ("third" in result["speech"] or "three" in result["speech"])
    # Twice more within two hours: no second remark.
    for _ in range(2):
        freezer.tick(timedelta(minutes=5))
        hass.states.async_set("switch.heater", "on", {"friendly_name": "Heater"})
        assert await character.async_fiddling(_rooms(hass), dt_util.now()) is None
        hass.states.async_set("switch.heater", "off", {"friendly_name": "Heater"})


async def test_twice_is_not_fiddling(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    character, calls = await _character(home)
    for _ in range(2):
        hass.states.async_set("switch.heater", "on", {"friendly_name": "Heater"})
        assert await character.async_fiddling(_rooms(hass), dt_util.now()) is None
        freezer.tick(timedelta(minutes=10))
        hass.states.async_set("switch.heater", "off", {"friendly_name": "Heater"})


async def test_awake_in_bed_all_day(home: Home, freezer) -> None:
    from custom_components.glados.rooms import describe
    hass = home.hass
    freezer.move_to(NOW.replace(hour=11))
    character, calls = await _character(home)
    hass.states.async_set("binary_sensor.bed_occupancy", "on", {"device_class": "occupancy"})
    hass.states.async_set("light.bedroom_main", "off")
    freezer.move_to(NOW.replace(hour=12, minute=30))
    # In bed, but nothing says awake: a nap, left alone.
    assert await character.async_in_bed(describe(hass, home.bedroom), dt_util.now()) is None
    home.entity("media_player.bedroom_radio", "playing", area=home.bedroom,
                media_content_type="music")  # music: awake, and not a video
    result = await character.async_in_bed(describe(hass, home.bedroom), dt_util.now())
    assert result["spoken"], result
    assert await character.async_in_bed(describe(hass, home.bedroom), dt_util.now()) is None
    freezer.move_to(NOW.replace(hour=15, minute=10))
    assert (await character.async_in_bed(describe(hass, home.bedroom), dt_util.now()))["spoken"]
    freezer.move_to(NOW.replace(hour=22))
    assert await character.async_in_bed(describe(hass, home.bedroom), dt_util.now()) is None
