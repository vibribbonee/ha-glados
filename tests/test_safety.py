"""Safety alarms, fire risks, a house left on, and 3D printers."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.glados.appliances import Appliances
from custom_components.glados.safety import Safety

from pytest_homeassistant_custom_component.common import async_mock_service

from .conftest import NOW, Home
from .sim import setup


async def _safety(home: Home, **options):
    hass = home.hass
    entry, _ = await setup(hass, options)
    calls = {"say": async_mock_service(hass, "assist_satellite", "announce"),
             "push": async_mock_service(hass, "notify", "send_message"),
             "off": async_mock_service(hass, "homeassistant", "turn_off")}
    return Safety(hass, entry.runtime_data), entry, calls


async def test_smoke_everywhere_repeats_then_all_clear(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    safety, _, calls = await _safety(home)
    home.entity("binary_sensor.hall_smoke", "on", area=home.office, device_class="smoke")
    hass.states.async_set("binary_sensor.bed_occupancy", "on", {"device_class": "occupancy"})
    [warning] = await safety.async_alarms(dt_util.now())  # in bed: said anyway
    assert warning["speech"].startswith("Warning. Smoke detected. At Office.")
    await hass.async_block_till_done()
    satellites = calls["say"][0].data["entity_id"]
    assert "assist_satellite.puck_3" in satellites and "assist_satellite.office_puck" in satellites
    assert calls["push"]  # every phone
    assert await safety.async_alarms(dt_util.now()) == []  # not every beat
    freezer.tick(timedelta(minutes=1, seconds=1))
    assert await safety.async_alarms(dt_util.now())  # every minute
    hass.states.async_set("binary_sensor.hall_smoke", "off", {"device_class": "smoke"})
    [clear] = await safety.async_alarms(dt_util.now())
    assert "has cleared" in clear["speech"]
    assert await safety.async_alarms(dt_util.now()) == []


async def test_fire_risk_has_its_own_limit_and_switches_off_at_night(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW.replace(hour=14))
    from homeassistant.helpers import label_registry as lr
    lr.async_get(hass).async_create("glados_fire_risk")
    home.entity("switch.soldering_iron", "off", area=home.office, labels={"glados_fire_risk"},
                friendly_name="Soldering Iron")
    home.entity("switch.space_heater", "off", area=home.bedroom, labels={"glados_fire_risk"},
                friendly_name="Space heater")
    safety, entry, calls = await _safety(home)
    reg = er.async_get(hass)
    heater_limit = reg.async_get_entity_id("number", "glados", "fire_risk_limit_switch.space_heater")
    assert heater_limit and reg.async_get_entity_id(
        "number", "glados", "fire_risk_limit_switch.soldering_iron")
    await hass.services.async_call("number", "set_value",
                                   {"entity_id": heater_limit, "value": 120}, blocking=True)
    hass.states.async_set("switch.soldering_iron", "on", {"friendly_name": "Soldering Iron"})
    hass.states.async_set("switch.space_heater", "on", {"friendly_name": "Space heater"})
    freezer.tick(timedelta(minutes=46))
    [iron] = await safety.async_fire_risks(dt_util.now())  # the heater may run longer
    assert iron["device"] == "switch.soldering_iron" and iron["spoken"]
    assert await safety.async_fire_risks(dt_util.now()) == []  # once
    freezer.tick(timedelta(minutes=10))  # warned, still on: off after the grace
    [iron] = await safety.async_fire_risks(dt_util.now())
    assert iron["switched_off"] and calls["off"][-1].data["entity_id"] == ["switch.soldering_iron"]
    assert "I warned you 10 minutes ago" in calls["push"][-1].data["message"]
    assert await safety.async_fire_risks(dt_util.now()) == []
    freezer.move_to(NOW.replace(hour=23, minute=30))  # the heater, still on, at night
    [heater] = await safety.async_fire_risks(dt_util.now())
    assert heater["switched_off"]
    assert calls["off"][-1].data["entity_id"] == ["switch.space_heater"]
    assert "switched it off" in calls["push"][-1].data["message"]


async def test_fire_risk_modes(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW.replace(hour=14))
    from homeassistant.helpers import label_registry as lr
    lr.async_get(hass).async_create("glados_fire_risk")
    home.entity("switch.iron", "off", area=home.office, labels={"glados_fire_risk"},
                friendly_name="Iron")
    safety, _, calls = await _safety(home)
    select = er.async_get(hass).async_get_entity_id("select", "glados", "fire_risk_mode_switch.iron")
    await hass.services.async_call("select", "select_option",
                                   {"entity_id": select, "option": "Warn only"}, blocking=True)
    hass.states.async_set("switch.iron", "on", {"friendly_name": "Iron"})
    freezer.tick(timedelta(minutes=46))
    [warned] = await safety.async_fire_risks(dt_util.now())
    assert warned["spoken"]
    freezer.tick(timedelta(minutes=30))
    assert await safety.async_fire_risks(dt_util.now()) == [] and not calls["off"]
    await hass.services.async_call("select", "select_option", {
        "entity_id": select, "option": "Switch off straight away"}, blocking=True)
    hass.states.async_set("switch.iron", "off", {"friendly_name": "Iron"})
    hass.states.async_set("switch.iron", "on", {"friendly_name": "Iron"})
    freezer.tick(timedelta(minutes=46))
    [off] = await safety.async_fire_risks(dt_util.now())
    assert off["switched_off"] and not off["spoken"]
    assert "That is its limit" in calls["push"][-1].data["message"]


async def test_left_on_with_a_switch_off_button(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    safety, _, calls = await _safety(home)
    app = async_mock_service(hass, "notify", "mobile_app_pixel_9a")
    from homeassistant.helpers import device_registry as dr
    reg = dr.async_get(hass)
    phone = er.async_get(hass).async_get("device_tracker.pixel_9a").device_id
    reg.async_update_device(phone, new_identifiers={("mobile_app", "pixel")})
    attrs = hass.states.get("person.morgan").attributes
    hass.states.async_set("person.morgan", "not_home", attrs)
    for s in hass.states.async_all("binary_sensor"):  # nobody seen anywhere
        if s.attributes.get("device_class") in ("occupancy", "presence"):
            hass.states.async_set(s.entity_id, "off", s.attributes)
    await safety.async_left_on(dt_util.now())  # starts waiting
    freezer.tick(timedelta(minutes=6))
    result = await safety.async_left_on(dt_util.now())
    assert result and "Still on: bedroom main." in result["speech"]
    [push] = app
    action = push.data["data"]["actions"][0]["action"]
    hass.bus.async_fire("mobile_app_notification_action", {"action": action})
    await hass.async_block_till_done()
    assert calls["off"][0].data["entity_id"] == ["light.bedroom_main"]
    freezer.tick(timedelta(minutes=10))
    assert await safety.async_left_on(dt_util.now()) is None  # once per absence


async def test_a_3d_print_done(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, _ = await setup(hass, {})
    async_mock_service(hass, "assist_satellite", "announce")
    appliances = Appliances(hass, entry.runtime_data)
    hass.states.async_set("sensor.p1s_print_status", "running")
    hass.states.async_set("sensor.p1s_task_name", "Benchy")
    assert await appliances.async_tick() == []
    hass.states.async_set("sensor.p1s_print_status", "finish")
    [done] = await appliances.async_tick()
    assert "The 3D print Benchy has finished." in done["speech"]
    assert await appliances.async_tick() == []


def test_the_number_to_call_is_the_countrys() -> None:
    from custom_components.glados.setpieces import safety_line

    def said(country):
        return safety_line("Smoke", "the Kitchen", True, country)

    assert "call one one two." in said("NL")
    assert "call nine one one." in said("US")
    assert "call triple zero." in said("AU")
    assert "call the emergency services." in said(None)
    assert "call" not in safety_line("A water leak", "the Kitchen", False, "NL")
