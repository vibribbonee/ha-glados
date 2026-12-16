"""Mornings: the night noted, the alarm, out of bed, then one greeting a day."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.glados.const import DOMAIN
from custom_components.glados.morning import Mornings, birthday_names
from custom_components.glados.people import all_people

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from .conftest import NOW, Home

WAKE = NOW.replace(hour=7, minute=0)


async def _mornings(home: Home, events: list[dict] | None = None) -> tuple[Mornings, list]:
    hass: HomeAssistant = home.hass
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS",
                            options={"chat_agent": "conversation.x",
                                     "announcer_voice": "tts.piper:announcer",
                                     "birthday_names": "morgan: Robin"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("calendar.personal", "off")
    async_mock_service(hass, "calendar", "get_events", supports_response=SupportsResponse.ONLY,
                       response={"calendar.personal": {"events": events or []}})
    return Mornings(hass, entry.runtime_data), async_mock_service(hass, "assist_satellite", "announce")


def _morgan(hass: HomeAssistant):
    return next(p for p in all_people(hass) if p.entity_id == "person.morgan")


def test_birthday_names(hass: HomeAssistant) -> None:
    from custom_components.glados.people import Person
    morgan = Person("person.morgan", "Morgan", "home")
    assert birthday_names("morgan: Robin, Nicholas; alex: Lex", morgan) == ["morgan", "nicholas", "robin"]


async def test_alarm_then_out_of_bed_then_greeting(home: Home, freezer) -> None:
    hass = home.hass
    phone = er.async_get(hass).async_get("device_tracker.pixel_9a").device_id
    home.entity("sensor.pixel_9a_charger_type", "none", device=phone)
    mornings, said = await _mornings(home)

    # 23:30: on the wireless charger, so asleep from then.
    freezer.move_to(WAKE - timedelta(hours=7, minutes=30))
    hass.states.async_set("sensor.pixel_9a_charger_type", "wireless")
    await mornings.async_tick()
    hass.states.async_set("binary_sensor.bed_occupancy", "on", {"device_class": "occupancy"})

    # 07:00: the alarm. Still in bed, so no greeting yet.
    freezer.move_to(WAKE)
    hass.states.async_set("sensor.pixel_9a_next_alarm", WAKE.isoformat(), {"device_class": "timestamp"})
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Up. Finally.")):
        assert await mornings.async_tick() == []
        freezer.move_to(WAKE + timedelta(minutes=3))
        assert await mornings.async_tick() == []  # in bed
        hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
        [greeting] = await mornings.async_tick()
    assert "Your suspension lasted 7 hours and 33 minutes" in greeting["speech"]
    assert greeting["after"] == ""  # a normal morning: GLaDOS doesn't bother
    # Once a day: a light later does not greet again.
    hass.states.async_set("light.bedroom_main", "off")
    await mornings.async_tick()
    hass.states.async_set("light.bedroom_main", "on")
    assert await mornings.async_tick() == []


async def test_birthday(home: Home) -> None:
    mornings, said = await _mornings(home, [
        {"start": "2026-11-27", "end": "2026-11-28", "summary": "Robin's birthday"},
        {"start": "2026-11-27T13:00:00+01:00", "end": "2026-11-27T14:00:00+01:00", "summary": "Lunch"},
    ])
    result = await mornings.async_greet(_morgan(home.hass))
    assert result["birthday"] and result["speech"].startswith("Happy birthday, Morgan.")
    assert "Your first commitment today is Lunch at 13:00. Try to be on time." in result["speech"]


async def test_no_alarm_first_light(home: Home) -> None:
    hass = home.hass
    mornings, said = await _mornings(home)
    hass.states.async_set("light.bedroom_main", "off")
    await mornings.async_tick()
    hass.states.async_set("light.bedroom_main", "on")
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Oh. Awake.")):
        [greeting] = await mornings.async_tick()
    # No night noted: no suspension line, the Announcer's report alone.
    assert greeting["speech"].startswith("Good morning. The time is 10:00.")
    assert "suspension" not in greeting["speech"]


async def test_quiet_in_bed_in_the_dark(home: Home) -> None:
    hass = home.hass
    mornings, said = await _mornings(home)
    hass.states.async_set("binary_sensor.bed_occupancy", "on", {"device_class": "occupancy"})
    hass.states.async_set("light.bedroom_main", "off")
    hass.states.async_set("sun.sun", "below_horizon")
    assert await mornings.async_greet(_morgan(hass)) is None and not said


async def test_greet_on_a_chosen_speaker(home: Home) -> None:
    mornings, said = await _mornings(home, [
        {"start": "2026-11-27", "end": "2026-11-28", "summary": "Robin's birthday"}])
    mornings.data.options = {**mornings.data.options, "birthday_song": "media-source://song.mp3"}
    result = await mornings.async_greet(_morgan(home.hass), satellite="assist_satellite.office_puck")
    assert result["birthday"]
    assert {c.data["entity_id"] for c in said} == {"assist_satellite.office_puck"}
    assert said[0].data["media_id"] == "media-source://song.mp3"  # the song first
    assert "voice=announcer" not in str(said)  # the Announcer is for the others


async def test_a_watch_on_its_pad_is_not_going_to_bed(home: Home, freezer) -> None:
    from homeassistant.helpers import entity_registry as er
    hass = home.hass
    mornings, said = await _mornings(home)
    reg = er.async_get(hass)
    watch = reg.async_get("device_tracker.galaxy_watch").device_id
    phone = reg.async_get("device_tracker.pixel_9a").device_id
    freezer.move_to(NOW.replace(hour=21))
    home.entity("sensor.galaxy_watch_charger_type", "wireless", device=watch)  # all evening
    home.entity("sensor.pixel_9a_charger_type", "ac", device=phone)
    mornings._note_sleep(dt_util.now())
    assert mornings.data.memory.get("asleep person.morgan") is None
    freezer.move_to(NOW.replace(hour=23, minute=59) + timedelta(minutes=133))  # 02:12
    hass.states.async_set("sensor.pixel_9a_charger_type", "wireless")
    mornings._note_sleep(dt_util.now())
    assert mornings.slept_minutes(_morgan(hass), dt_util.now() + timedelta(hours=7)) == 420



async def test_birthday_from_the_profile_with_age_and_a_notice_for_others(home: Home) -> None:
    from .sim import add_person
    hass = home.hass
    mornings, said = await _mornings(home)
    attrs = dict(hass.states.get("person.morgan").attributes)
    hass.states.async_set("person.morgan", "home", {**attrs, "birthday": "2002-11-27"})
    result = await mornings.async_greet(_morgan(hass))
    assert result["birthday"]
    assert "24 " in result["speech"]
    # Kim wakes up: the Announcer tells him first.
    kim = add_person(home, "kim", "Office")
    home.entity("binary_sensor.office_motion", "on", area=home.office, device_class="motion")
    from custom_components.glados.people import all_people
    person = next(p for p in all_people(hass) if p.entity_id == kim)
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Up.")):
        await mornings.async_greet(person)
    texts = " ".join(str(c.data) for c in said)
    assert "Morgan%27s%20birthday" in texts or "Morgan has completed" in texts or "Morgan%20has%20completed" in texts



def test_glados_only_when_it_matters() -> None:
    from custom_components.glados.morning import worth_a_remark
    assert worth_a_remark("Nothing timed on the calendars. Weather today: 8 degrees.", 480) == ""
    assert worth_a_remark("Weather today: 4 degrees, rain.", 480) == "the rain"
    assert "First commitment" not in worth_a_remark("First commitment: Dentist at 09:00.", 480)
    assert worth_a_remark("Weather today: 8 degrees.", 300) == "only 5 hours and 0 minutes of sleep"


def test_a_reply_that_reads_the_notes_back_is_cut() -> None:
    from custom_components.glados.voice import strip_recited
    facts = "Notes. Time: Sunday 18:52. Room: Bedroom, occupied 21 min. File: Morgan hates mushrooms."
    line = "Room: Bedroom, occupied 21 min. Still hiding from mushrooms, I see."
    assert strip_recited(line, facts) == "Still hiding from mushrooms, I see."
    assert strip_recited("File: Morgan hates mushrooms.", facts) == ""


async def test_sunrise_light_and_an_alarm_turned_off_early(home: Home, freezer) -> None:
    # The light fades on while still in bed, the alarm is turned off before it
    # rings: getting up is still the morning.
    hass = home.hass
    phone = er.async_get(hass).async_get("device_tracker.pixel_9a").device_id
    home.entity("sensor.pixel_9a_charger_type", "none", device=phone)
    mornings, said = await _mornings(home)
    hass.states.async_set("light.bedroom_main", "off")
    freezer.move_to(WAKE - timedelta(hours=7))
    hass.states.async_set("sensor.pixel_9a_charger_type", "wireless")
    hass.states.async_set("binary_sensor.bed_occupancy", "on", {"device_class": "occupancy"})
    await mornings.async_tick()
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Up.")):
        freezer.move_to(WAKE - timedelta(minutes=20))
        await mornings.async_tick()
        hass.states.async_set("light.bedroom_main", "on")  # the sunrise light, in bed
        assert await mornings.async_tick() == []
        freezer.move_to(WAKE - timedelta(minutes=5))
        assert await mornings.async_tick() == []  # still in bed
        # Up: the phone off the charger, out of bed. The alarm never rang.
        hass.states.async_set("sensor.pixel_9a_charger_type", "none")
        hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
        [greeting] = await mornings.async_tick()
    assert "Your suspension lasted" in greeting["speech"]


async def test_getting_up_is_the_morning(home: Home, freezer) -> None:
    hass = home.hass
    phone = er.async_get(hass).async_get("device_tracker.pixel_9a").device_id
    home.entity("sensor.pixel_9a_charger_type", "none", device=phone)
    mornings, said = await _mornings(home)
    hass.states.async_set("light.bedroom_main", "off")  # no light: getting up alone
    freezer.move_to(WAKE - timedelta(hours=8))
    hass.states.async_set("sensor.pixel_9a_charger_type", "wireless")
    await mornings.async_tick()
    freezer.move_to(WAKE)
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Up.")):
        await mornings.async_tick()
        hass.states.async_set("sensor.pixel_9a_charger_type", "none")
        hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
        [held] = await mornings.async_tick()
        assert not held["spoken"]  # still dark: someone may be asleep
        hass.states.async_set("light.bedroom_main", "on")
        greetings = [g for g in await mornings.async_tick() if g.get("spoken")]
    assert "suspension lasted 8 hours" in greetings[0]["speech"]


async def test_the_night_air_in_the_morning_report(home: Home, freezer) -> None:
    hass = home.hass
    phone = er.async_get(hass).async_get("device_tracker.pixel_9a").device_id
    home.entity("sensor.pixel_9a_charger_type", "none", device=phone)
    mornings, said = await _mornings(home)
    hass.states.async_set("light.bedroom_main", "off")
    freezer.move_to(WAKE - timedelta(hours=8))
    hass.states.async_set("sensor.pixel_9a_charger_type", "wireless")
    await mornings.async_tick()
    for ppm in ("1100", "1520", "1300"):  # the night: it peaks, then eases
        freezer.tick(timedelta(hours=2))
        hass.states.async_set("sensor.bedroom_co2", ppm, {"device_class": "carbon_dioxide"})
        await mornings.async_tick()
    freezer.move_to(WAKE)
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="")):
        await mornings.async_tick()
        hass.states.async_set("sensor.pixel_9a_charger_type", "none")
        hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
        hass.states.async_set("light.bedroom_main", "on")
        greetings = [g for g in await mornings.async_tick() if g.get("spoken")]
    assert "Overnight, the Bedroom reached 1520 parts per million." in greetings[0]["speech"]


async def test_two_greetings_at_once_become_one(home: Home) -> None:
    import asyncio
    mornings, said = await _mornings(home)
    hass = home.hass
    hass.states.async_set("light.bedroom_main", "on")
    slow = asyncio.Event()
    real = mornings.data.announcer.async_announce

    async def waiting(*args, **kwargs):
        await slow.wait()  # the satellite is still busy
        return await real(*args, **kwargs)
    mornings.data.announcer.async_announce = waiting
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="")):
        first = asyncio.ensure_future(mornings.async_greet(_morgan(hass)))
        await asyncio.sleep(0)
        second = await mornings.async_greet(_morgan(hass))  # another copy, same moment
        slow.set()
        await first
    assert second is None
    assert sum("Good morning" in (c.data.get("media_id", "") + c.data.get("message", "")).replace("%20", " ")
               for c in said) == 1


async def test_only_people_at_home_get_up_with_the_sleeper(home: Home, freezer) -> None:
    """A wall tablet's person, a guest and someone away never share Morgan's bed."""
    hass = home.hass
    hass.states.async_set("person.tablet", "unknown", {"friendly_name": "tablet", "user_id": "u-tab"})
    hass.states.async_set("person.guest", "unknown", {"friendly_name": "guest"})
    hass.states.async_set("person.alex", "unknown", {"friendly_name": "alex", "user_id": "u-alex",
                                                    "device_trackers": []})
    mornings, said = await _mornings(home)
    hass.states.async_set("light.bedroom_main", "off")
    hass.states.async_set("binary_sensor.bed_occupancy", "on", {"device_class": "occupancy"})
    freezer.move_to(WAKE - timedelta(hours=8))
    await mornings.async_tick()
    for who in ("tablet", "guest", "alex"):
        assert mornings.data.memory.get(f"asleep person.{who}") is None
    freezer.move_to(WAKE)
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="")):
        said_now = await mornings.async_tick()
        hass.states.async_set("binary_sensor.bed_occupancy", "off", {"device_class": "occupancy"})
        hass.states.async_set("light.bedroom_main", "on")
        said_now += await mornings.async_tick()
        freezer.tick(timedelta(minutes=3))
        said_now += await mornings.async_tick()
    assert [g["person"] for g in said_now if g.get("spoken")] == ["person.morgan"]


def _sam_in_the_bedroom(home: Home) -> None:
    """A partner in the same bedroom, with a phone that charges on its own pad."""
    from homeassistant.helpers import device_registry as dr
    hass = home.hass
    source = hass.config_entries.async_entries("test")[0].entry_id
    devices = dr.async_get(hass)
    phone = devices.async_get_or_create(
        config_entry_id=source, identifiers={("test", "sam_phone")}, name="Sam phone").id
    home.entity("device_tracker.sam_phone", "home", device=phone)
    home.entity("sensor.sam_phone_area", "Bedroom", device=phone)
    home.entity("sensor.sam_phone_next_alarm", "unavailable", device=phone, device_class="timestamp")
    home.entity("sensor.sam_phone_charger_type", "none", device=phone)
    hass.states.async_set("person.sam", "home", {
        "friendly_name": "sam", "user_id": "user-sam", "device_trackers": ["device_tracker.sam_phone"]})


async def _night_for_two(home: Home, freezer) -> Mornings:
    hass = home.hass
    phone = er.async_get(hass).async_get("device_tracker.pixel_9a").device_id
    home.entity("sensor.pixel_9a_charger_type", "none", device=phone)
    _sam_in_the_bedroom(home)
    mornings, said = await _mornings(home)
    hass.states.async_set("light.bedroom_main", "off")
    freezer.move_to(WAKE - timedelta(hours=8))
    hass.states.async_set("sensor.pixel_9a_charger_type", "wireless")
    hass.states.async_set("sensor.sam_phone_charger_type", "wireless")
    await mornings.async_tick()
    freezer.move_to(WAKE)
    return mornings, said


def _heard(said: list) -> list[str]:
    from urllib.parse import unquote
    return [unquote(c.data.get("media_id", "") + c.data.get("message", "")) for c in said
            if "beep" not in c.data.get("media_id", "")]


async def test_a_shared_bedroom_gets_one_report(home: Home, freezer) -> None:
    mornings, said = await _night_for_two(home, freezer)
    hass = home.hass
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="")):
        await mornings.async_tick()
        hass.states.async_set("sensor.pixel_9a_charger_type", "none")
        hass.states.async_set("sensor.sam_phone_charger_type", "none")
        hass.states.async_set("light.bedroom_main", "on")
        greetings = []
        for _ in range(4):
            greetings += [g for g in await mornings.async_tick() if g.get("spoken")]
            freezer.tick(timedelta(seconds=30))
    assert len(greetings) == 1
    assert sorted(greetings[0]["people"]) == ["person.morgan", "person.sam"]
    [report] = [h for h in _heard(said) if "Good morning" in h]
    assert "message=Good morning, Morgan and Sam." in report
    assert "Morgan, your suspension lasted 8 hours" in report
    assert "Sam, your suspension lasted 8 hours" in report
    assert report.count("The time is") == 1


async def test_a_later_riser_hears_only_their_night(home: Home, freezer) -> None:
    """No bed sensor: the phones on their chargers say who is still asleep."""
    er.async_get(home.hass).async_remove("binary_sensor.bed_occupancy")
    home.hass.states.async_remove("binary_sensor.bed_occupancy")
    mornings, said = await _night_for_two(home, freezer)
    hass = home.hass
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="")):
        await mornings.async_tick()
        hass.states.async_set("sensor.pixel_9a_charger_type", "none")  # Sam sleeps on
        hass.states.async_set("light.bedroom_main", "on")
        greetings = []
        for _ in range(4):
            greetings += [g for g in await mornings.async_tick() if g.get("spoken")]
            freezer.tick(timedelta(seconds=30))
        assert [g["people"] for g in greetings] == [["person.morgan"]]
        freezer.tick(timedelta(minutes=10))
        hass.states.async_set("sensor.sam_phone_charger_type", "none")
        for _ in range(6):
            greetings += [g for g in await mornings.async_tick() if g.get("spoken")]
            freezer.tick(timedelta(seconds=30))
    assert [g["people"] for g in greetings] == [["person.morgan"], ["person.sam"]]
    first, second = [h for h in _heard(said) if "Good morning" in h]
    assert "The time is" in first
    assert "suspension lasted 8 hours" in second and "The time is" not in second


async def test_a_bed_sensor_dropping_off_at_night_is_not_getting_up(home: Home, freezer) -> None:
    """Its board leaves the Wi-Fi before dawn: she waits for light instead of saying good morning."""
    hass = home.hass
    mornings, _ = await _mornings(home)
    bed = {"device_class": "occupancy"}
    hass.states.async_set("light.bedroom_main", "off")
    freezer.move_to(WAKE - timedelta(hours=8))
    hass.states.async_set("binary_sensor.bed_occupancy", "on", bed)
    await mornings.async_tick()
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Up.")):
        freezer.move_to(WAKE - timedelta(hours=1, minutes=30))
        await mornings.async_tick()
        hass.states.async_set("binary_sensor.bed_occupancy", "unavailable", bed)
        assert await mornings.async_tick() == []
        freezer.move_to(WAKE - timedelta(hours=1))
        assert await mornings.async_tick() == []
        assert mornings.data.memory.get("up person.morgan") is None
        assert mornings.data.memory.get("lying person.morgan") == "yes"
        freezer.move_to(WAKE)
        hass.states.async_set("light.bedroom_main", "on")
        said = await mornings.async_tick()
        freezer.tick(timedelta(minutes=3))
        said += await mornings.async_tick()
    assert "Your suspension lasted 8 hours" in next(g for g in said if g.get("spoken"))["speech"]


async def test_a_late_night_still_gets_its_morning(home: Home, freezer) -> None:
    """Asleep at two, lights on at ten past one: still a good morning. An afternoon
    lamp without a noted night is not one."""
    hass = home.hass
    mornings, said = await _mornings(home)
    morgan = _morgan(hass)
    freezer.move_to(NOW.replace(hour=13, minute=5))
    hass.states.async_set("light.bedroom_main", "off")
    await mornings.async_tick()
    hass.states.async_set("light.bedroom_main", "on")
    assert await mornings.async_tick() == []  # no night noted: an afternoon lamp
    freezer.move_to(NOW.replace(hour=2))
    mornings.data.memory.set(f"asleep {morgan.entity_id}", NOW.replace(hour=2).isoformat())
    freezer.move_to(NOW.replace(hour=13, minute=10))
    hass.states.async_set("light.bedroom_main", "off")
    await mornings.async_tick()
    hass.states.async_set("light.bedroom_main", "on")
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Finally.")):
        [greeting] = await mornings.async_tick()
    assert greeting["speech"].startswith("Good morning.")
    freezer.move_to(NOW.replace(hour=16, minute=30))
    hass.states.async_set("light.bedroom_main", "off")
    assert await mornings.async_tick() == []


async def test_first_light_during_a_restart(home: Home, freezer) -> None:
    """The light came on while she restarted: still the morning's first light. After a
    long time away, lights already on are not news."""
    from custom_components.glados.morning import Mornings
    hass = home.hass
    mornings, said = await _mornings(home)
    hass.states.async_set("light.bedroom_main", "off")
    await mornings.async_tick()
    fresh = Mornings(hass, mornings.data)  # she restarted
    freezer.tick(timedelta(minutes=2))
    hass.states.async_set("light.bedroom_main", "on")
    with patch("custom_components.glados.morning.async_say", AsyncMock(return_value="Oh. Awake.")):
        [greeting] = await fresh.async_tick()
    assert greeting["speech"].startswith("Good morning.")
    again = Mornings(hass, mornings.data)
    freezer.tick(timedelta(hours=2))
    hass.states.async_set("light.bedroom_main", "off")
    await mornings.async_tick()
    assert await again.async_tick() == []


async def test_asleep_without_a_bed_sensor_or_charger(home: Home, freezer) -> None:
    """A dark bedroom, the phone's screen off and no motion for 20 minutes: asleep.
    The screen on again, or motion, and she is not."""
    from homeassistant.helpers import device_registry as dr
    hass = home.hass
    mornings, _ = await _mornings(home)
    morgan = _morgan(hass)
    phone = next(d.id for d in dr.async_get(hass).devices if d.name == "Pixel 9a")
    from homeassistant.helpers import entity_registry as er
    for entity_id in [e.entity_id for e in er.async_get(hass).entities.values() if "bed" in e.entity_id
                      and e.entity_id.startswith("binary_sensor.")]:
        er.async_get(hass).async_remove(entity_id)
        hass.states.async_remove(entity_id)
    freezer.move_to(NOW.replace(hour=23))
    hass.states.async_set("sun.sun", "below_horizon")
    hass.states.async_set("light.bedroom_main", "off")
    home.entity("binary_sensor.pixel_9a_interactive", "off", device=phone)
    home.entity("binary_sensor.bedroom_motion", "off", area=home.bedroom, device_class="motion")
    assert not mornings._docked(morgan)  # only just: not yet 20 minutes
    freezer.tick(timedelta(minutes=21))
    assert mornings._docked(morgan)
    hass.states.async_set("binary_sensor.pixel_9a_interactive", "on")
    assert not mornings._docked(morgan)  # scrolling in bed is not asleep
    hass.states.async_set("binary_sensor.pixel_9a_interactive", "off")
    freezer.tick(timedelta(minutes=21))
    hass.states.async_set("light.bedroom_main", "on")
    assert not mornings._docked(morgan)  # a light on: not settled for the night
