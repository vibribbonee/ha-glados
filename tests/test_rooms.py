"""Room context, compared with what the glados_room_context script returns."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.helpers import entity_registry as er

from custom_components.glados.rooms import describe

from .conftest import NOW, Home

SCHEDULE = "schedule.glados_may_speak_up"


async def test_finds_the_room_people_are_in(home: Home) -> None:
    ctx = describe(home.hass, None, SCHEDULE)
    assert ctx.area == home.bedroom
    assert ctx.area_name == "Bedroom"
    assert ctx.people == ["morgan"]
    assert ctx.occupied and ctx.anyone_home and ctx.may_speak
    assert ctx.co2 == 1240
    assert ctx.temperature == 17.9
    assert ctx.outside == 0.4
    assert ctx.windows == ["binary_sensor.bedroom_window"]
    assert ctx.open_windows == []
    assert ctx.satellite == "assist_satellite.puck_3"
    assert ctx.ask_satellite == "assist_satellite.puck_3"
    assert not ctx.sleeping


async def test_another_room_has_no_people(home: Home) -> None:
    ctx = describe(home.hass, home.office, SCHEDULE)
    assert ctx.people == []
    assert not ctx.occupied
    assert ctx.satellite == "assist_satellite.office_puck"
    assert ctx.ask_satellite == ""


async def test_dark_bedroom_counts_as_sleeping(home: Home) -> None:
    home.hass.states.async_set("light.bedroom_main", "off")
    home.hass.states.async_set("sun.sun", "below_horizon")
    ctx = describe(home.hass, home.bedroom, SCHEDULE)
    assert ctx.dark_bedroom and ctx.sleeping
    # Daylight with the lights off is not a dark bedroom; a light sensor decides when there is one.
    home.hass.states.async_set("sun.sun", "above_horizon")
    assert not describe(home.hass, home.bedroom, SCHEDULE).dark_bedroom
    home.entity("sensor.bedroom_light_level", "3", area=home.bedroom, device_class="illuminance")
    assert describe(home.hass, home.bedroom, SCHEDULE).dark_bedroom  # curtains shut


async def test_bed_sensor(home: Home) -> None:
    home.hass.states.async_set("binary_sensor.bed_occupancy", "on", {"device_class": "occupancy"})
    ctx = describe(home.hass, home.bedroom, SCHEDULE)
    assert ctx.in_bed and ctx.sleeping
    # The bed does not count as sitting in the room.
    assert ctx.occupied_minutes == 0


async def test_morning_alarm_still_to_ring(home: Home) -> None:
    alarm = (NOW + timedelta(hours=1)).isoformat()
    home.hass.states.async_set("sensor.pixel_9a_next_alarm", alarm, {"device_class": "timestamp"})
    assert describe(home.hass, home.bedroom, SCHEDULE).before_alarm == "11:00"


async def test_afternoon_alarm_is_not_a_morning_alarm(home: Home) -> None:
    alarm = (NOW + timedelta(hours=4)).isoformat()
    home.hass.states.async_set("sensor.pixel_9a_next_alarm", alarm, {"device_class": "timestamp"})
    assert describe(home.hass, home.bedroom, SCHEDULE).before_alarm == ""


async def test_video_keeps_her_quiet_but_music_does_not(home: Home) -> None:
    home.entity("media_player.bedroom_tv", "playing", area=home.bedroom, media_content_type="movie")
    assert describe(home.hass, home.bedroom, SCHEDULE).watching == ["media_player.bedroom_tv"]
    home.hass.states.async_set("media_player.bedroom_tv", "playing", {"media_content_type": "music"})
    assert describe(home.hass, home.bedroom, SCHEDULE).watching == []


async def test_do_not_disturb_label(home: Home) -> None:
    home.entity("input_boolean.dnd", "on", labels={"glados_quiet"})
    assert describe(home.hass, home.bedroom, SCHEDULE).quiet == ["input_boolean.dnd"]


async def test_heaters_in_the_room_or_unplaced(home: Home) -> None:
    home.entity("switch.blanket", "off", labels={"glados_heating"})
    ctx = describe(home.hass, home.bedroom, SCHEDULE)
    assert ctx.heaters == [] and ctx.bed_warmers == ["switch.blanket"]  # warms a bed, not the room
    home.entity("switch.oil_heater", "off", labels={"glados_heating"})
    assert describe(home.hass, home.bedroom, SCHEDULE).heaters == ["switch.oil_heater"]
    home.entity("switch.bedroom_heater", "off", area=home.bedroom, labels={"glados_heating"})
    assert describe(home.hass, home.bedroom, SCHEDULE).heaters == ["switch.bedroom_heater"]


async def test_glados_label_picks_the_sensor(home: Home) -> None:
    home.entity("sensor.better_co2", "600", area=home.bedroom,
                labels={"glados"}, device_class="carbon_dioxide")
    assert describe(home.hass, home.bedroom, SCHEDULE).co2 == 600


async def test_no_one_home_falls_back_to_presence(home: Home) -> None:
    home.hass.states.async_set("person.morgan", "not_home", {"friendly_name": "morgan"})
    ctx = describe(home.hass, None, SCHEDULE)
    assert ctx.area == home.bedroom
    assert ctx.people == []


async def test_sleep_is_not_time_spent_sitting(home: Home, freezer) -> None:
    from datetime import timedelta
    hass = home.hass
    hass.states.async_set("binary_sensor.bedroom_presence", "on", {"device_class": "presence"})
    hass.states.async_set("binary_sensor.bed_occupancy", "on", {"device_class": "occupancy"})
    freezer.tick(timedelta(hours=9))  # the night
    hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
    freezer.tick(timedelta(minutes=30))
    assert describe(hass, home.bedroom, SCHEDULE).occupied_minutes == 30


async def test_a_bed_sensor_offline_falls_back_to_the_phone(home: Home) -> None:
    """In the dark, with the phone on its wireless charger: in bed. Not merely offline: up."""
    hass = home.hass
    hass.states.async_set("binary_sensor.bed_occupancy", "unavailable", {"device_class": "occupancy"})
    hass.states.async_set("light.bedroom_main", "off")
    hass.states.async_set("sun.sun", "below_horizon")
    ctx = describe(hass, home.bedroom)
    assert ctx.bed_offline and not ctx.in_bed
    phone = er.async_get(hass).async_get("sensor.pixel_9a_next_alarm").device_id
    home.entity("sensor.pixel_9a_charger_type", "wireless", device=phone)
    assert describe(hass, home.bedroom).in_bed
    hass.states.async_set("light.bedroom_main", "on")
    assert not describe(hass, home.bedroom).in_bed
    hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
    assert not describe(hass, home.bedroom).bed_offline


async def test_a_thing_is_called_by_its_name_not_its_model(home) -> None:
    """No renaming needed: a sensor's own name, else its device's given name, else its room."""
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from custom_components.glados.registry import spoken_name
    hass = home.hass
    home.entity("sensor.monstera_moisture", "40", area=home.office, friendly_name="Monstera Moisture")
    assert spoken_name(hass, "sensor.monstera_moisture", "plant") == "Monstera"
    source = MockConfigEntry(domain="test"); source.add_to_hass(hass)
    devices = dr.async_get(hass)
    flora = devices.async_get_or_create(config_entry_id=source.entry_id, identifiers={("test", "flora")},
                                        name="Flower care")
    devices.async_update_device(flora.id, area_id=home.office)
    home.entity("sensor.flower_care_moisture", "40", device=flora.id,
                friendly_name="Flower care Moisture")
    assert spoken_name(hass, "sensor.flower_care_moisture", "plant") == "office plant"
    devices.async_update_device(flora.id, name_by_user="Basil")
    assert spoken_name(hass, "sensor.flower_care_moisture", "plant") == "Basil"
    home.entity("sensor.plug_3_power", "2", friendly_name="Smart Plug 3 Power")
    assert spoken_name(hass, "sensor.plug_3_power", "appliance") == "Smart Plug 3"
    home.entity("sensor.ts011f_power", "2", area=home.bedroom, friendly_name="TS011F Power")
    assert spoken_name(hass, "sensor.ts011f_power", "appliance") == "bedroom appliance"
