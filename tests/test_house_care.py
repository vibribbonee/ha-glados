"""Heating off against an open window, away shutdown, welcome light, night volume."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.glados.air import AirWatch
from custom_components.glados.rooms import describe
from custom_components.glados.safety import Safety
from custom_components.glados.volume import NightVolume
from custom_components.glados.welcome_light import WelcomeLight

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from .conftest import NOW, Home
from .sim import setup


async def test_heating_off_with_the_window_open_and_back(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, _ = await setup(hass, {"heat_leak_off": 10})
    async_mock_service(hass, "assist_satellite", "announce")
    modes = async_mock_service(hass, "climate", "set_hvac_mode")
    home.entity("climate.bedroom", "heat", area=home.bedroom, hvac_modes=["off", "heat"],
                hvac_action="heating", friendly_name="Radiator")
    watch = AirWatch(hass, entry.runtime_data)
    hass.states.async_set("binary_sensor.bedroom_window", "on",
                          {"device_class": "window", "friendly_name": "Bedroom window"})
    assert await watch.async_heat_off(describe(hass, home.bedroom), 10) is None  # not yet
    freezer.tick(timedelta(minutes=11))
    result = await watch.async_heat_off(describe(hass, home.bedroom), 10)
    assert result["switched_off"] == ["climate.bedroom"]
    assert modes[-1].data == {"entity_id": "climate.bedroom", "hvac_mode": "off"}
    hass.states.async_set("climate.bedroom", "off", {"hvac_modes": ["off", "heat"]})
    assert await watch.async_heat_off(describe(hass, home.bedroom), 10) is None  # once
    hass.states.async_set("binary_sensor.bedroom_window", "off", {"device_class": "window"})
    await watch.async_heat_off(describe(hass, home.bedroom), 10)
    assert modes[-1].data == {"entity_id": "climate.bedroom", "hvac_mode": "heat"}
    # Off with the warnings off too: the tick still does it.
    assert entry.runtime_data.options.get("co2_alerts") in (None, "off")


async def test_switched_back_on_by_hand_is_left_alone(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, _ = await setup(hass, {"heat_leak_off": 5})
    async_mock_service(hass, "assist_satellite", "announce")
    on = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    home.entity("switch.heater", "on", area=home.bedroom, labels={"glados_heating"},
                friendly_name="Heater")
    watch = AirWatch(hass, entry.runtime_data)
    hass.states.async_set("binary_sensor.bedroom_window", "on", {"device_class": "window"})
    freezer.tick(timedelta(minutes=6))
    await watch.async_tick()
    hass.states.async_set("switch.heater", "on", {"friendly_name": "Heater"})  # by hand
    hass.states.async_set("binary_sensor.bedroom_window", "off", {"device_class": "window"})
    await watch.async_tick()
    assert not on


async def test_away_shutdown(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, _ = await setup(hass, {"away_shutdown": 30})
    off = async_mock_service(hass, "homeassistant", "turn_off")
    pushed = async_mock_service(hass, "notify", "send_message")
    safety = Safety(hass, entry.runtime_data)
    attrs = hass.states.get("person.morgan").attributes
    hass.states.async_set("person.morgan", "not_home", attrs)
    for s in hass.states.async_all("binary_sensor"):
        if s.attributes.get("device_class") in ("occupancy", "presence"):
            hass.states.async_set(s.entity_id, "off", s.attributes)
    await safety.async_left_on(dt_util.now())
    freezer.tick(timedelta(minutes=6))
    assert await safety.async_left_on(dt_util.now())  # the push
    freezer.tick(timedelta(minutes=20))
    assert await safety.async_left_on(dt_util.now()) is None and not off
    freezer.tick(timedelta(minutes=11))
    result = await safety.async_left_on(dt_util.now())
    assert result["switched_off"] == ["light.bedroom_main"]
    assert off[-1].data["entity_id"] == ["light.bedroom_main"]
    assert "Still nobody home after 30 minutes" in pushed[-1].data["message"]
    assert await safety.async_left_on(dt_util.now()) is None  # once


async def test_welcome_light_in_the_dark(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, _ = await setup(hass, {})
    from homeassistant.helpers import label_registry as lr
    lr.async_get(hass).async_create("glados_welcome")
    home.entity("light.hall", "off", area=home.office, labels={"glados_welcome"},
                supported_color_modes=["color_temp"])
    lit = async_mock_service(hass, "light", "turn_on")
    light = WelcomeLight(hass, entry.runtime_data)
    attrs = hass.states.get("person.morgan").attributes
    await light.async_tick()
    hass.states.async_set("person.morgan", "not_home", attrs)
    await light.async_tick()
    freezer.tick(timedelta(minutes=30))
    hass.states.async_set("sun.sun", "above_horizon")
    hass.states.async_set("person.morgan", "home", attrs)
    assert await light.async_tick() == []  # daylight
    hass.states.async_set("person.morgan", "not_home", attrs)
    await light.async_tick()
    freezer.tick(timedelta(minutes=30))
    hass.states.async_set("sun.sun", "below_horizon")
    hass.states.async_set("person.morgan", "home", attrs)
    [done] = await light.async_tick()
    assert done["welcome_light"] == ["light.hall"]
    assert lit[-1].data == {"entity_id": "light.hall", "brightness_pct": 30,
                            "color_temp_kelvin": 2700}


async def test_night_volume(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW.replace(hour=22, minute=50))
    entry, _ = await setup(hass, {"night_volume": 20})
    config = MockConfigEntry(domain="esphome")
    config.add_to_hass(hass)
    puck = dr.async_get(hass).async_get_or_create(config_entry_id=config.entry_id,
                                                  identifiers={("esphome", "puck")})
    reg = er.async_get(hass)
    reg.async_update_entity("assist_satellite.puck_3", device_id=puck.id)
    home.entity("media_player.puck_3", "idle", device=puck.id, volume_level=0.6,
                supported_features=4)
    home.entity("media_player.tv", "idle", volume_level=0.6, supported_features=4)
    volume = async_mock_service(hass, "media_player", "volume_set")
    night = NightVolume(hass, entry.runtime_data)
    assert await night.async_tick() is None  # still day
    freezer.move_to(NOW.replace(hour=23, minute=1))
    assert (await night.async_tick())["night_volume"] == ["media_player.puck_3"]
    assert volume[-1].data == {"entity_id": "media_player.puck_3", "volume_level": 0.2}
    hass.states.async_set("media_player.puck_3", "idle", {"volume_level": 0.2, "supported_features": 4})
    assert await night.async_tick() is None
    freezer.move_to((NOW + timedelta(days=1)).replace(hour=7, minute=1))
    await night.async_tick()
    assert volume[-1].data == {"entity_id": "media_player.puck_3", "volume_level": 0.6}
    assert len(volume) == 2


async def test_welcome_light_waits_for_the_room(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, _ = await setup(hass, {"welcome_light": 20})
    from homeassistant.helpers import label_registry as lr
    lr.async_get(hass).async_create("glados_welcome")
    home.entity("light.under_bed", "off", area=home.bedroom, labels={"glados_welcome"},
                supported_color_modes=["xy"])
    hass.states.async_set("binary_sensor.bedroom_presence", "off", {"device_class": "presence"})
    hass.states.async_set("light.bedroom_main", "off")
    hass.states.async_set("sun.sun", "below_horizon")
    lit = async_mock_service(hass, "light", "turn_on")
    light = WelcomeLight(hass, entry.runtime_data)
    attrs = hass.states.get("person.morgan").attributes
    hass.states.async_set("person.morgan", "not_home", attrs)
    await light.async_tick()
    freezer.tick(timedelta(minutes=30))
    hass.states.async_set("person.morgan", "home", attrs)
    assert await light.async_tick() == [] and not lit  # still at the door
    hass.states.async_set("binary_sensor.bedroom_presence", "on", {"device_class": "presence"})
    [done] = await light.async_tick()
    assert done["welcome_light"] == ["light.under_bed"]
    assert lit[-1].data == {"entity_id": "light.under_bed", "brightness_pct": 20,
                            "rgb_color": [255, 147, 41]}
    # Next time the main light is already on: left alone.
    lit.clear()
    hass.states.async_set("binary_sensor.bedroom_presence", "off", {"device_class": "presence"})
    hass.states.async_set("person.morgan", "not_home", attrs)
    await light.async_tick()
    freezer.tick(timedelta(minutes=30))
    hass.states.async_set("person.morgan", "home", attrs)
    hass.states.async_set("light.bedroom_main", "on")
    hass.states.async_set("binary_sensor.bedroom_presence", "on", {"device_class": "presence"})
    assert await light.async_tick() == [] and not lit


async def test_volume_through_the_day(home: Home, freezer) -> None:
    from custom_components.glados.volume import current_step, parse_steps
    from datetime import time
    steps = parse_steps("08:00 35, 11:00 60, 21:30 35, 23:00 7")
    assert current_step(steps, time(2, 0)) == (time(23, 0), 7)  # wraps past midnight
    assert current_step(steps, time(12, 0)) == (time(11, 0), 60)
    hass = home.hass
    freezer.move_to(NOW.replace(hour=10, minute=0))
    entry, _ = await setup(hass, {"volume_steps": "08:00 35, 11:00 60, 23:00 7"})
    config = MockConfigEntry(domain="esphome")
    config.add_to_hass(hass)
    puck = dr.async_get(hass).async_get_or_create(config_entry_id=config.entry_id,
                                                  identifiers={("esphome", "puck")})
    er.async_get(hass).async_update_entity("assist_satellite.puck_3", device_id=puck.id)
    home.entity("media_player.puck_3", "idle", device=puck.id, volume_level=0.5, supported_features=4)
    volume = async_mock_service(hass, "media_player", "volume_set")
    steps_ = NightVolume(hass, entry.runtime_data)
    await steps_.async_tick()
    assert volume[-1].data == {"entity_id": "media_player.puck_3", "volume_level": 0.35}
    assert await steps_.async_tick() is None  # a change by hand now stays until 11:00
    freezer.move_to(NOW.replace(hour=11, minute=1))
    await steps_.async_tick()
    assert volume[-1].data["volume_level"] == 0.6


async def test_away_shutdown_in_two_steps(home: Home, freezer) -> None:
    """Heaters and fans first; lights and the rest later. The button keeps what is left."""
    hass = home.hass
    freezer.move_to(NOW)
    entry, _ = await setup(hass, {"away_shutdown": 60, "away_comfort_off": 10})
    home.entity("fan.bedroom", "on", area=home.bedroom, labels={"glados_left_on"})
    home.entity("switch.heater", "on", area=home.bedroom, labels={"glados_left_on", "glados_heating"})
    home.entity("switch.screen", "on", area=home.office, labels={"glados_left_on"})
    off = async_mock_service(hass, "homeassistant", "turn_off")
    async_mock_service(hass, "notify", "send_message")
    safety = Safety(hass, entry.runtime_data)
    hass.states.async_set("person.morgan", "not_home", hass.states.get("person.morgan").attributes)
    for s in hass.states.async_all("binary_sensor"):
        if s.attributes.get("device_class") in ("occupancy", "presence"):
            hass.states.async_set(s.entity_id, "off", s.attributes)

    async def wait(minutes: int):
        freezer.tick(timedelta(minutes=minutes))
        return await safety.async_left_on(dt_util.now())

    await wait(0)
    assert await wait(6)  # the push
    assert await wait(9) is None
    assert (await wait(2))["switched_off"] == ["fan.bedroom", "switch.heater"]
    for entity in ("fan.bedroom", "switch.heater"):
        hass.states.async_set(entity, "off")
    assert await wait(30) is None
    assert (await wait(20))["switched_off"] == ["switch.screen", "light.bedroom_main"]
    assert len(off) == 2
    assert await wait(30) is None


async def test_an_empty_bedroom_while_its_owner_is_out(home: Home, freezer) -> None:
    """A housemate is home; the heater in the bedroom of the one who went out goes off."""
    hass = home.hass
    entry, _ = await setup(hass, {"away_comfort_off": 30})
    off = async_mock_service(hass, "climate", "set_hvac_mode")
    pushed = async_mock_service(hass, "notify", "send_message")
    safety = Safety(hass, entry.runtime_data)
    for night in range(3):  # three nights in the bedroom: it's morgan's
        freezer.move_to(NOW.replace(hour=3) + timedelta(days=night))
        await safety.async_rooms_left(dt_util.now())
    freezer.move_to(NOW.replace(hour=10) + timedelta(days=3))
    home.entity("climate.bedroom_heater", "heat", area=home.bedroom)
    hass.states.async_set("person.alex", "home", {"friendly_name": "alex", "user_id": "user-alex"})
    hass.states.async_set("person.morgan", "not_home", hass.states.get("person.morgan").attributes)
    hass.states.async_set("sensor.morgan_phone_area", "unknown")
    hass.states.async_set("binary_sensor.bedroom_presence", "off", {"device_class": "presence"})
    hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
    freezer.tick(timedelta(minutes=20))
    assert await safety.async_rooms_left(dt_util.now()) == []  # not long enough
    freezer.tick(timedelta(minutes=11))
    done = await safety.async_rooms_left(dt_util.now())
    assert done and done[0]["switched_off"] == ["climate.bedroom_heater"]
    assert off[-1].data["entity_id"] == ["climate.bedroom_heater"]
    assert "Bedroom" in pushed[-1].data["message"]
    assert await safety.async_rooms_left(dt_util.now()) == []  # once per time out


async def test_no_owner_known_nothing_switched(home: Home, freezer) -> None:
    hass = home.hass
    entry, _ = await setup(hass, {"away_comfort_off": 30})
    off = async_mock_service(hass, "climate", "set_hvac_mode")
    home.entity("climate.bedroom_heater", "heat", area=home.bedroom)
    hass.states.async_set("person.alex", "home", {"friendly_name": "alex", "user_id": "user-alex"})
    hass.states.async_set("person.morgan", "not_home", hass.states.get("person.morgan").attributes)
    hass.states.async_set("binary_sensor.bedroom_presence", "off", {"device_class": "presence"})
    freezer.tick(timedelta(hours=2))
    assert await Safety(hass, entry.runtime_data).async_rooms_left(dt_util.now()) == [] and not off


async def test_the_blanket_is_not_a_room_heater(home: Home, freezer) -> None:
    """An open window never switches the electric blanket off; a warm night is said."""
    hass = home.hass
    freezer.move_to(NOW)
    entry, _ = await setup(hass, {"heat_leak_off": 5})
    async_mock_service(hass, "assist_satellite", "announce")
    off = async_mock_service(hass, "homeassistant", "turn_off")
    home.entity("switch.electric_blanket", "on", area=home.bedroom, labels={"glados_heating"},
                friendly_name="Electric blanket")
    ctx = describe(hass, home.bedroom)
    assert ctx.bed_warmers == ["switch.electric_blanket"] and "switch.electric_blanket" not in ctx.heaters
    watch = AirWatch(hass, entry.runtime_data)
    hass.states.async_set("binary_sensor.bedroom_window", "on",
                          {"device_class": "window", "friendly_name": "Bedroom window"})
    freezer.tick(timedelta(minutes=30))
    assert await watch.async_heat_off(describe(hass, home.bedroom), 5) is None
    assert not off
    # A cold bedroom (the test house is 17.9 degrees): nothing to say.
    assert await watch.async_check_bed_warmer(describe(hass, home.bedroom)) is None
    # A warm one: said once, the cooler mentioned, switched off only when that is set.
    hass.states.async_set("sensor.bedroom_temperature", "25",
                          {"device_class": "temperature", "unit_of_measurement": "°C"})
    home.entity("climate.bedroom_ac", "off", area=home.bedroom, hvac_modes=["off", "cool"],
                friendly_name="Airco")
    result = await watch.async_check_bed_warmer(describe(hass, home.bedroom))
    assert result is not None and not off
    assert await watch.async_check_bed_warmer(describe(hass, home.bedroom)) is None  # once
    entry.runtime_data.options["bed_warmer_off"] = True
    hass.states.async_set("switch.electric_blanket", "off")
    hass.states.async_set("switch.electric_blanket", "on")
    await watch.async_check_bed_warmer(describe(hass, home.bedroom))
    assert off[-1].data["entity_id"] == "switch.electric_blanket"
