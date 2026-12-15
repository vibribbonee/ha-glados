"""Any household: Fahrenheit and a 12-hour clock, other weekends, other characters and
languages, gentle days, and things a resident would notice about the house."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json

import pytest
from homeassistant.core import Context
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from custom_components.glados import patience
from custom_components.glados.airing import advise, minutes_for
from custom_components.glados.batteries import Batteries
from custom_components.glados.context import DayContext
from custom_components.glados.dates import parse_time
from custom_components.glados.household import Household, clock_change, place_of, streak
from custom_components.glados.mood import gentle, is_mourning, is_solemn
from custom_components.glados.openings import Openings, kind_of, night_check
from custom_components.glados.people import Person
from custom_components.glados.rooms import describe
from custom_components.glados.setpieces import FRESH, Own, co2_announcement, safety_line, wake_lines
from custom_components.glados.sleep import log_night
from custom_components.glados.units import clock, is_weekend

from pytest_homeassistant_custom_component.common import async_mock_service

from .conftest import NOW, Home
from .sim import setup


# Units, clock, week ----------------------------------------------------------------------

async def test_a_fahrenheit_home(home: Home) -> None:
    hass = home.hass
    hass.config.units = US_CUSTOMARY_SYSTEM
    hass.states.async_set("sensor.bedroom_temperature", "64.4",
                          {"device_class": "temperature", "unit_of_measurement": "°F"})
    hass.states.async_set("weather.home", "sunny", {"temperature": 30, "temperature_unit": "°F"})
    ctx = describe(hass, home.bedroom)
    assert ctx.temperature == pytest.approx(18.0)  # read, not thrown away as out of range
    assert ctx.outside == pytest.approx(-1.11, abs=0.01)
    from custom_components.glados.units import spoken_degrees
    assert spoken_degrees(ctx.temperature) == "64 degrees"


async def test_a_twelve_hour_country(home: Home) -> None:
    home.hass.config.country = "US"
    assert clock(datetime(2026, 1, 1, 19, 5)) == "7:05 PM"
    assert clock(time(0, 30)) == "12:30 AM"
    home.hass.config.country = "NL"
    assert clock(datetime(2026, 1, 1, 19, 5)) == "19:05"


def test_times_people_say() -> None:
    assert parse_time("7:30 pm") == time(19, 30)
    assert parse_time("12 am") == time(0, 0)
    assert parse_time("9 a.m.") == time(9, 0)
    assert parse_time("15:00") == time(15, 0)


async def test_a_friday_saturday_weekend(home: Home) -> None:
    home.hass.config.country = "SA"
    assert is_weekend(date(2026, 12, 4)) and not is_weekend(date(2026, 12, 6))  # Friday, Sunday
    home.hass.config.country = "NL"
    assert not is_weekend(date(2026, 12, 4))


# Days that are not for jokes --------------------------------------------------------------

def test_no_asides_on_a_sad_day() -> None:
    assert is_mourning("Funeral of grandad") and is_mourning("Uitvaart oma")
    assert is_solemn("Hospital appointment") and not is_mourning("Hospital appointment")
    assert not is_solemn("Tennis court")
    day = DayContext(weekday="Tuesday", part="afternoon", mourning=True, holidays=["X"])
    assert day.aside() == ""
    dentist = DayContext(weekday="Tuesday", part="morning",
                         next_event=("Chemo", datetime(2026, 12, 1, 14, 0)))
    assert dentist.aside() == ""


async def test_a_child_at_home_makes_her_gentle(home: Home) -> None:
    hass = home.hass
    entry, _ = await setup(hass, {})
    assert not gentle(hass)
    hass.states.async_set("person.kid", "home", {"friendly_name": "kid", "user_id": "u-kid",
                                                  "birthday": "2019-03-01"})
    assert gentle(hass)
    lines = {FRESH.choice(("If you wanted to suffocate, I'd have warmed up the neurotoxin.",
                           "Fresh air won't make you interesting.", "The air is tired.")) for _ in range(6)}
    assert lines == {"The air is tired."}


# Other characters and languages -------------------------------------------------------------

async def test_the_ship_computer_has_lines_of_its_own(home: Home) -> None:
    hass = home.hass
    entry, run = await setup(hass, {"character": "ship"})
    announcer, remark = co2_announcement("Office", 1600)
    assert isinstance(remark, Own) and "neurotoxin" not in remark
    assert "test subject" not in announcer.lower() and "1600" in announcer
    assert "suspension" not in wake_lines(0, "07:00")[0].lower()
    await hass.config_entries.async_unload(entry.entry_id)
    assert FRESH.cast == "glados"


def test_safety_in_dutch() -> None:
    line = safety_line("Smoke", "Keuken", True, "NL", "nl")
    assert line.startswith("Waarschuwing. Rook gedetecteerd. Plaats: Keuken.") and "1 1 2" in line
    assert "Kijk" not in safety_line("A water leak", "Badkamer", False, "NL", "nl")
    assert "Turn off the water" not in safety_line("A safety alarm", "Hall", False, "GB")


# Airing ------------------------------------------------------------------------------------

async def test_how_long_to_air(home: Home) -> None:
    assert minutes_for(-3) == 4 and minutes_for(8) == 10 and minutes_for(25) == 30
    assert advise(home.hass, 0, 20).why_not == ""
    home.entity("sensor.outdoor_pm25", "120", device_class="pm25", friendly_name="Outdoor PM2.5")
    assert advise(home.hass, 0, 20).why_not == "smog"


# Aware of the household ----------------------------------------------------------------------

def test_where_someone_is_is_said_carefully() -> None:
    assert place_of(Person("person.sam", "sam", "Work")) == "work"
    assert place_of(Person("person.sam", "sam", "Kantoor Amsterdam")) == "work"
    assert place_of(Person("person.sam", "sam", "Grandma's house")) == ""
    assert place_of(Person("person.sam", "sam", "not_home")) == ""


def test_the_night_the_clocks_change() -> None:
    zone = dt_util.get_time_zone("Europe/Amsterdam")
    assert clock_change(datetime(2026, 3, 28, 20, tzinfo=zone)) == "clock_forward"
    assert clock_change(datetime(2026, 10, 24, 20, tzinfo=zone)) == "clock_back"
    assert clock_change(datetime(2026, 6, 1, 20, tzinfo=zone)) == ""


async def test_you_are_home_while_they_are_at_work(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW.replace(hour=11))
    entry, run = await setup(hass, {"talkative": "chatty"})
    hass.states.async_set("person.alex", "Work", {"friendly_name": "alex", "user_id": "u-alex"})
    house = Household(hass, entry.runtime_data)
    keys = [f.key for f in house.facts(dt_util.now())]
    assert "at_work" in keys and "nobody_out" not in keys
    freezer.tick(timedelta(minutes=30))  # settled in the bedroom
    fact = next(f for f in house.facts(dt_util.now()) if f.key == "at_work")
    result = await house._say(fact, dt_util.now(), False)
    assert result["spoken"] and "Alex is at work" in result["speech"]


async def test_a_run_of_good_nights(home: Home) -> None:
    hass = home.hass
    entry, _ = await setup(hass, {})
    memory = entry.runtime_data.memory
    for i in range(6, 0, -1):
        up = NOW.replace(hour=7) - timedelta(days=i - 1)
        log_night(memory, "person.morgan", up - timedelta(hours=7, minutes=30), up)
    assert streak(memory, "person.morgan", NOW) == 6


# Doors, batteries, patience --------------------------------------------------------------------

async def test_the_fridge_twice_then_the_phone(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, run = await setup(hass, {})
    home.entity("binary_sensor.fridge_door", "on", area=home.office, device_class="door",
                friendly_name="Fridge door")
    home.entity("binary_sensor.hallway_door", "on", area=home.office, device_class="door",
                friendly_name="Hallway door")
    assert kind_of(hass, hass.states.get("binary_sensor.fridge_door")) == "fridge"
    assert kind_of(hass, hass.states.get("binary_sensor.hallway_door")) == ""  # inside door
    doors = Openings(hass, entry.runtime_data)
    said = []
    for minute in range(1, 20):
        freezer.move_to(NOW + timedelta(minutes=minute))
        said += await doors.async_tick()
    spoken = [s for s in said if s.get("spoken")]
    assert len(spoken) == 2 and "Fridge door" in spoken[0]["speech"]
    assert [s for s in said if s.get("pushed")]
    assert "Fridge door" in night_check(hass)


async def test_a_battery_is_mentioned_twice_at_most(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW.replace(hour=11))
    entry, run = await setup(hass, {})
    home.entity("sensor.leak_sensor_battery", "12", area=home.office, device_class="battery",
                unit_of_measurement="%", friendly_name="Leak sensor battery")
    home.entity("sensor.morgan_phone_battery_level", "3", device_class="battery", unit_of_measurement="%")
    batteries = Batteries(hass, entry.runtime_data)
    told = []
    for hour, level in ((1, "12"), (2, "11"), (3, "4"), (4, "3"), (5, "2")):
        freezer.move_to(NOW.replace(hour=10 + hour))
        hass.states.async_set("sensor.leak_sensor_battery", level, {
            "device_class": "battery", "unit_of_measurement": "%", "friendly_name": "Leak sensor battery"})
        if result := await batteries.async_tick():
            told.append(result["speech"])
    assert len(told) == 2 and "Leak sensor (Office)" in told[0] and "phone" not in " ".join(told).lower()


async def test_she_drops_the_blanket(home: Home, freezer) -> None:
    from .test_habits import _rooms
    from .test_character import _character
    hass = home.hass
    freezer.move_to(NOW)
    character, _ = await _character(home)
    remarks = 0
    for minute in range(0, 120, 10):
        freezer.move_to(NOW + timedelta(minutes=minute))
        hass.states.async_set("switch.heater", "on", {"friendly_name": "Heater"})
        if await character.async_fiddling(_rooms(hass), dt_util.now()):
            remarks += 1
        freezer.tick(timedelta(minutes=3))
        hass.states.async_set("switch.heater", "off", {"friendly_name": "Heater"})
        await character.async_fiddling(_rooms(hass), dt_util.now())
    assert remarks == 1
    assert patience.resting(character.data.memory, "fiddling switch.heater")


# Habits ------------------------------------------------------------------------------------------

async def test_she_learns_the_desk_lamp(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW.replace(hour=8))
    entry, run = await setup(hass, {})
    learning = entry.runtime_data.learning
    home.entity("light.desk_lamp", "off", area=home.office, friendly_name="Desk lamp")
    home.entity("binary_sensor.office_presence", "off", area=home.office, device_class="presence")
    asked = async_mock_service(hass, "assist_satellite", "ask_question",
                               supports_response=__import__("homeassistant.core", fromlist=["x"]).SupportsResponse.ONLY,
                               response={"id": "yes"})
    hass.states.async_set("assist_satellite.office_puck", "idle", {"supported_features": 3})
    for day in range(6):
        at = NOW.replace(hour=9) + timedelta(days=day)
        freezer.move_to(at - timedelta(hours=1))
        hass.states.async_set("binary_sensor.office_presence", "off", {"device_class": "presence"})
        hass.states.async_set("light.desk_lamp", "off", {"friendly_name": "Desk lamp"})
        freezer.move_to(at)
        hass.states.async_set("binary_sensor.office_presence", "on", {"device_class": "presence"})
        await hass.async_block_till_done()
        if day < 5:
            freezer.tick(timedelta(minutes=1))
            hass.states.async_set("light.desk_lamp", "on", {"friendly_name": "Desk lamp"},
                                  context=Context(user_id="user-morgan"))
            await hass.async_block_till_done()
    assert learning.pattern("light.desk_lamp", dt_util.now())["kind"] == "entry"
    await learning._offer_entry(home.office)
    assert asked and "Desk lamp" in asked[0].data["question"]
    assert json.loads(entry.runtime_data.memory.get("habit light.desk_lamp"))["yes"] == 1


async def test_a_thirsty_plant(home: Home, freezer) -> None:
    from custom_components.glados.plants import Plants
    hass = home.hass
    freezer.move_to(NOW.replace(hour=11))
    entry, run = await setup(hass, {})
    home.entity("sensor.monstera_soil_moisture", "12", area=home.bedroom, device_class="moisture",
                unit_of_measurement="%", friendly_name="Monstera soil moisture")
    home.entity("sensor.bathroom_moisture", "80", area=home.office, device_class="moisture")  # a leak sensor
    plants = Plants(hass, entry.runtime_data)
    first = await plants.async_tick()
    assert first["spoken"] and "Monstera" in first["speech"]
    assert await plants.async_tick() is None  # once a day
    freezer.tick(timedelta(days=1))
    assert (await plants.async_tick())["spoken"]
    freezer.tick(timedelta(days=1))
    assert await plants.async_tick() is None  # twice at most
    hass.states.async_set("sensor.monstera_soil_moisture", "60", {"device_class": "moisture"})
    await plants.async_tick()
    assert entry.runtime_data.memory.get("plant sensor.monstera_soil_moisture") is None  # watered


async def test_lights_off_after_the_phone_goes_on_its_charger(home: Home, freezer) -> None:
    hass = home.hass
    from homeassistant.core import SupportsResponse
    from homeassistant.helpers import device_registry as dr
    entry, run = await setup(hass, {})
    learning = entry.runtime_data.learning
    phone = next(d.id for d in dr.async_get(hass).devices if d.name == "Pixel 9a")
    home.entity("sensor.pixel_9a_charger_type", "none", device=phone)
    asked = async_mock_service(hass, "assist_satellite", "ask_question",
                               supports_response=SupportsResponse.ONLY, response={"id": "no"})
    for night in range(6):
        at = NOW.replace(hour=23) + timedelta(days=night)
        freezer.move_to(at)
        hass.states.async_set("sensor.pixel_9a_charger_type", "none")
        hass.states.async_set("light.bedroom_main", "on")
        await hass.async_block_till_done()
        hass.states.async_set("sensor.pixel_9a_charger_type", "wireless")
        await hass.async_block_till_done()
        if night < 5:
            freezer.tick(timedelta(minutes=1))
            hass.states.async_set("light.bedroom_main", "off", context=Context(user_id="user-morgan"))
            await hass.async_block_till_done()
    assert learning.sequence_holds("light.bedroom_main")
    await learning._after_charger(home.bedroom)
    assert asked and "charger" in asked[0].data["question"]
    assert learning.sequence("light.bedroom_main")["declined"]
    await learning._after_charger(home.bedroom)
    assert len(asked) == 1  # a no is remembered
    learning.set_sequence("light.bedroom_main", True, [{"entity_id": "switch.camera", "action": "on"}])
    assert [h for h in learning.overview() if h["kind"] == "after_charger"][0]["auto"]


async def test_her_sense_of_your_week(home: Home, freezer) -> None:
    """Out at about ten past eight on four Mondays: on the fifth, the heads-up before it."""
    from custom_components.glados.rhythm import Rhythm, usual_leave
    hass = home.hass
    entry, run = await setup(hass, {})
    rhythm = Rhythm(hass, entry.runtime_data)
    rhythm.start()
    said = []

    async def announce(req):
        if "usually leave" in req.facts:
            said.append(req)
        return {"spoken": True}

    entry.runtime_data.announcer.async_announce = announce
    attrs = hass.states.get("person.morgan").attributes
    monday = (NOW - timedelta(days=NOW.weekday())).replace(hour=8, minute=0) + timedelta(weeks=1)
    for week, minute in enumerate((8, 12, 10, 14)):
        freezer.move_to(monday + timedelta(weeks=week, minutes=minute))
        hass.states.async_set("person.morgan", "not_home", attrs)
        await hass.async_block_till_done()
        freezer.tick(timedelta(minutes=11))
        await rhythm.async_tick()
        freezer.move_to(monday + timedelta(weeks=week, hours=10))
        hass.states.async_set("person.morgan", "home", attrs)
        await hass.async_block_till_done()
    fifth = monday + timedelta(weeks=4)
    person = Person("person.morgan", "morgan", "home")
    assert usual_leave(entry.runtime_data.memory, person, fifth).strftime("%H:%M") == "08:11"
    assert usual_leave(entry.runtime_data.memory, person, fifth + timedelta(days=1)) is None  # Tuesday
    freezer.move_to(fifth - timedelta(minutes=12))
    await rhythm.async_tick()
    assert not said
    freezer.move_to(fifth - timedelta(minutes=3))
    await rhythm.async_tick()
    assert len(said) == 1 and "usually leave at 08:11" in said[0].facts
    await rhythm.async_tick()
    assert len(said) == 1  # once
    # Home all morning: a day off. Next week she says it again; twice in a row, it rests.
    for week in (0, 1):
        freezer.move_to(fifth.replace(hour=10) + timedelta(weeks=week))
        await rhythm.async_tick()
        if week == 0:
            freezer.move_to(fifth - timedelta(minutes=3) + timedelta(weeks=1))
            await rhythm.async_tick()
            assert len(said) == 2
    freezer.move_to(fifth - timedelta(minutes=3) + timedelta(weeks=2))
    await rhythm.async_tick()
    assert len(said) == 2


async def test_usually_back_by_six(home: Home, freezer) -> None:
    """Home at about six on three Thursdays: asked on the fourth, she knows; late, she notices."""
    from custom_components.glados.house import house_state
    from custom_components.glados.rhythm import Rhythm, usual_return
    from custom_components.glados.welcome import Welcome
    hass = home.hass
    entry, run = await setup(hass, {})
    rhythm = Rhythm(hass, entry.runtime_data)
    rhythm.start()
    attrs = hass.states.get("person.morgan").attributes
    thursday = (NOW - timedelta(days=NOW.weekday() - 3)).replace(hour=8, minute=0) + timedelta(weeks=1)
    for week, minute in enumerate((0, 10, 5)):
        freezer.move_to(thursday + timedelta(weeks=week))
        hass.states.async_set("person.morgan", "not_home", attrs)
        await hass.async_block_till_done()
        freezer.move_to(thursday.replace(hour=18, minute=minute) + timedelta(weeks=week))
        hass.states.async_set("person.morgan", "home", attrs)
        await hass.async_block_till_done()
    fourth = thursday + timedelta(weeks=3)
    person = Person("person.morgan", "morgan", "home")
    assert usual_return(entry.runtime_data.memory, person, fourth).strftime("%H:%M") == "18:05"
    freezer.move_to(fourth)
    hass.states.async_set("person.morgan", "not_home", attrs)
    freezer.move_to(fourth.replace(hour=15))
    assert "usually back around 18:05 on Thursdays" in house_state(hass)
    said = []

    async def announce(req):
        if req.facts.startswith("Welcome back"):
            said.append(req)
        return {"spoken": True}

    entry.runtime_data.announcer.async_announce = announce
    welcome = Welcome(hass, entry.runtime_data)
    await welcome.async_tick()
    freezer.move_to(fourth.replace(hour=19, minute=30))
    hass.states.async_set("person.morgan", "home", attrs)
    await hass.async_block_till_done()
    await welcome.async_tick()
    freezer.tick(timedelta(minutes=5))
    await welcome.async_tick()
    assert said and "Later than usual" in said[0].facts and "18:05" in said[0].facts


async def test_on_a_call(home: Home) -> None:
    """A call on the phone: the bedroom music pauses, she keeps quiet there, then it plays on."""
    from homeassistant.helpers import device_registry as dr
    from custom_components.glados.announce import blocked_reason
    from custom_components.glados.calls import Calls
    hass = home.hass
    entry, _ = await setup(hass, {})
    Calls(hass, entry.runtime_data).start()
    phone = next(d.id for d in dr.async_get(hass).devices if d.name == "Pixel 9a")
    home.entity("sensor.pixel_9a_phone_state", "idle", device=phone)
    home.entity("media_player.bedroom_speaker", "playing", area=home.bedroom)
    home.entity("media_player.office_speaker", "playing", area=home.office)
    paused = async_mock_service(hass, "media_player", "media_pause")
    played = async_mock_service(hass, "media_player", "media_play")
    hass.states.async_set("sensor.pixel_9a_phone_state", "offhook")
    await hass.async_block_till_done()
    assert paused[0].data["entity_id"] == ["media_player.bedroom_speaker"]
    ctx = describe(hass, home.bedroom)
    assert "on a call" in ctx.quiet and blocked_reason(ctx, False, False) == "someone is on a call"
    assert "on a call" not in describe(hass, home.office).quiet
    hass.states.async_set("media_player.bedroom_speaker", "paused")
    hass.states.async_set("sensor.pixel_9a_phone_state", "idle")
    await hass.async_block_till_done()
    assert played[0].data["entity_id"] == ["media_player.bedroom_speaker"]
    assert "on a call" not in describe(hass, home.bedroom).quiet


def test_plants_by_kind() -> None:
    from custom_components.glados.setpieces import plant_kind, plant_line
    assert plant_kind("Kitchen basil") == "herb" and plant_kind("Big cactus") == "cactus"
    assert plant_kind("Monstera") == ""
    assert "cactus" in plant_line("Big cactus", "Office").lower() or "cacti" in plant_line("Big cactus", "Office").lower()
    assert "Monstera" in plant_line("Monstera", "Office")
    FRESH.cast = "plain"
    try:
        assert plant_line("Boston fern", "Office").startswith("The Boston fern in the Office is drying out")
    finally:
        FRESH.cast = "glados"


async def test_parcels_module(home: Home) -> None:
    from homeassistant.helpers import llm
    from custom_components.glados.modules import parcels
    hass = home.hass
    await setup(hass, {})
    assert not parcels.parcel_sensors(hass)  # a house without parcel tracking: no module
    hass.states.async_set("sensor.packages_out_for_delivery", "2", {"friendly_name": "Out for delivery",
                                                                    "packages": [{"name": "Shoes"}, {"name": "Cable"}]})
    hass.states.async_set("sensor.postnl_parcel_shoes", "In transit", {"window": "14:00-16:00"})
    assert parcels.briefing(hass, True) == ["2 parcels are out for delivery today."]
    assert parcels.briefing(hass, False) == []
    result = await parcels.Parcels(None).run(hass, {}, None)
    assert isinstance(result, llm.ToolResult) and result.data["out_for_delivery_today"] == 2
    assert {"name": "postnl parcel shoes", "state": "In transit", "window": "14:00-16:00"} in [
        {**s, "name": s["name"].lower()} for s in result.data["sensors"]]


async def test_tell_someone_and_hear_back(home: Home) -> None:
    """From the office: 'tell morgan dinner's ready'. Asked in the bedroom; the yes comes back."""
    from homeassistant.helpers import device_registry as dr, llm
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from custom_components.glados.llm_api import TellSomeone
    hass = home.hass
    entry, _ = await setup(hass, {})
    data = entry.runtime_data
    source = MockConfigEntry(domain="test2")
    source.add_to_hass(hass)
    devices = dr.async_get(hass)
    office = devices.async_get_or_create(config_entry_id=source.entry_id, identifiers={("t", "office")})
    devices.async_update_device(office.id, area_id=home.office)
    asked, said = [], []

    async def ask(ctx, question, yes, no, **kw):
        asked.append((ctx.area, question))
        return "yes"

    async def announce(req, context=None):
        said.append(req)
        return {"spoken": True}

    data.announcer.async_ask, data.announcer.async_announce = ask, announce
    ctx = llm.LLMContext(platform="t", context=Context(), language="en", assistant="c", device_id=office.id)
    hass.states.async_set("binary_sensor.bedroom_presence", "on", {"device_class": "presence"})
    tool = TellSomeone(data)
    result = await tool.run(hass, {"person": "morgan", "message": "Dinner is ready. Are you coming?",
                                   "question": True}, ctx)
    await hass.async_block_till_done()
    assert result.data["room"] == "Bedroom" and asked == [(home.bedroom, "Dinner is ready. Are you coming?")]
    assert said and said[0].satellite == "assist_satellite.office_puck" and said[0].facts == "Morgan says yes."
    # Out of the house: their phone.
    pushed = async_mock_service(hass, "notify", "send_message")
    hass.states.async_set("person.morgan", "not_home", hass.states.get("person.morgan").attributes)
    result = await tool.run(hass, {"person": "morgan", "message": "Dinner is ready.", "question": False}, ctx)
    assert result.data["sent_to"] == "their phone" and pushed


async def test_warm_up_before_you_are_back(home: Home, freezer) -> None:
    """Usually home at six; a cold house at quarter past five: one question with a button."""
    from custom_components.glados.rhythm import BACK, Rhythm
    hass = home.hass
    entry, _ = await setup(hass, {})
    rhythm = Rhythm(hass, entry.runtime_data)
    rhythm.start()
    memory = entry.runtime_data.memory
    day = NOW.replace(hour=17, minute=15) + timedelta(weeks=4)
    memory.set(BACK.format("morgan"), json.dumps(
        {(day - timedelta(weeks=w)).date().isoformat(): 18 * 60 for w in (1, 2, 3)}))
    hass.states.async_set("person.morgan", "not_home", hass.states.get("person.morgan").attributes)
    hass.states.async_set("climate.living", "off", {"hvac_modes": ["off", "heat"], "current_temperature": 15,
                                                    "friendly_name": "Living room heating"})
    pushed = async_mock_service(hass, "notify", "mobile_app_pixel_9a")
    from unittest.mock import patch
    with patch("custom_components.glados.rhythm.app_phones", return_value=["mobile_app_pixel_9a"]):
        freezer.move_to(day)
        await rhythm.async_tick()
        assert len(pushed) == 1 and "usually home around 18:00" in pushed[0].data["message"]
        await rhythm.async_tick()
        assert len(pushed) == 1  # once
    modes = async_mock_service(hass, "climate", "set_hvac_mode")
    temps = async_mock_service(hass, "climate", "set_temperature")
    hass.bus.async_fire("mobile_app_notification_action", {"action": pushed[0].data["data"]["tag"]})
    await hass.async_block_till_done()
    assert modes[0].data["entity_id"] == "climate.living" and temps[0].data["temperature"] == 20.0
    # Warm enough already: no question.
    hass.states.async_set("climate.living", "heat", {"hvac_modes": ["off", "heat"], "current_temperature": 20,
                                                     "temperature": 20})
    assert rhythm._cold(Person("person.morgan", "morgan", "not_home")) is None
