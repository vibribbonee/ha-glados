"""The polite announcer."""

from __future__ import annotations

import re

from unittest.mock import AsyncMock, patch

from custom_components.glados.announce import (
    AnnounceRequest,
    Announcer,
    announcer_media_id,
)

from pytest_homeassistant_custom_component.common import async_mock_service

from .conftest import Home


FULL = {
    "chat_agent": "conversation.chat",
    "voice_agent": "conversation.voice",
    "announcer_voice": "tts.piper_2:announcer",
    "beep_in": "media-source://media_source/local/beep-in.mp3",
    "beep_out": "media-source://media_source/local/beep-out.mp3",
    "speaking_schedule": "schedule.glados_may_speak_up",
}


def _announcer(home: Home, options: dict | None = None) -> tuple[Announcer, list]:
    calls = async_mock_service(home.hass, "assist_satellite", "announce")
    return Announcer(home.hass, FULL if options is None else options), calls


async def test_media_id_for_the_announcer_voice() -> None:
    assert announcer_media_id("tts.piper_2:announcer", "Departure time. Leave now.") == (
        "media-source://tts/tts.piper_2?message=Departure%20time.%20Leave%20now."
        "&language=en_US&voice=announcer"
    )


async def test_announcer_reads_facts_with_beeps(home: Home) -> None:
    announcer, calls = _announcer(home)
    result = await announcer.async_announce(
        AnnounceRequest(facts="Departure in fifteen minutes.", voice="announcer")
    )
    assert result == {"spoken": True, "reason": "", "speech": "Departure in fifteen minutes.",
                      "after": "", "area": home.bedroom}
    first, last = calls[0].data, calls[-1].data
    assert first["entity_id"] == "assist_satellite.puck_3"
    assert first["media_id"].startswith("media-source://tts/tts.piper_2?message=Departure")
    assert first["preannounce"] is True
    assert first["preannounce_media_id"] == FULL["beep_in"]
    assert last == {"entity_id": "assist_satellite.puck_3",
                    "media_id": FULL["beep_out"], "preannounce": False}


async def test_a_missing_announcer_voice_falls_back(home: Home) -> None:
    """Its speech engine is off (a server down): the satellite's own voice reads it."""
    home.hass.states.async_set("tts.piper_2", "unavailable")
    announcer, calls = _announcer(home)
    result = await announcer.async_announce(
        AnnounceRequest(facts="Departure in fifteen minutes.", voice="announcer"))
    assert result["spoken"] is True
    assert calls[0].data["message"] == "Departure in fifteen minutes."
    assert "media_id" not in calls[0].data


async def test_own_chime_gets_no_beeps(home: Home) -> None:
    home.entity("assist_satellite.puck_3", "idle", area=home.bedroom,
                labels={"glados_own_chime"}, supported_features=3)
    announcer, calls = _announcer(home)
    await announcer.async_announce(AnnounceRequest(facts="Hello.", voice="announcer"))
    assert len(calls) == 1
    assert calls[0].data["preannounce"] is False


async def test_glados_voice_rewrites_and_chimes_in(home: Home) -> None:
    announcer, calls = _announcer(home)
    with patch(
        "custom_components.glados.announce.async_say",
        AsyncMock(side_effect=["Oh. You're here.", "How thrilling."]),
    ) as say:
        result = await announcer.async_announce(AnnounceRequest(facts="Morgan is home."))
        assert result["speech"] == "Oh. You're here."
        assert "The person in the room is morgan." in say.call_args.kwargs["task"]
        await announcer.async_announce(
            AnnounceRequest(facts="Warning.", voice="announcer", glados_after="Agree.")
        )
    spoken = [c.data.get("message") for c in calls if c.data.get("message")]
    assert spoken == ["Oh. You're here.", "How thrilling."]


async def test_quiet_rules(home: Home) -> None:
    hass = home.hass
    announcer, calls = _announcer(home)
    hass.states.async_set("sun.sun", "below_horizon")  # night: a dark bedroom is dark

    hass.states.async_set("schedule.glados_may_speak_up", "off")
    result = await announcer.async_announce(AnnounceRequest(facts="x", voice="announcer"))
    assert result["reason"] == "outside speaking hours"
    result = await announcer.async_announce(
        AnnounceRequest(facts="x", voice="announcer", ignore_schedule=True)
    )
    assert result["spoken"]

    # A dark bedroom stays quiet even when the schedule is ignored.
    hass.states.async_set("light.bedroom_main", "off")
    result = await announcer.async_announce(
        AnnounceRequest(facts="x", voice="announcer", ignore_schedule=True)
    )
    assert result == {"spoken": False, "reason": "the bedroom is dark, people may be asleep",
                      "speech": "", "after": "", "area": home.bedroom}


async def test_no_free_satellite(home: Home) -> None:
    hass = home.hass
    hass.states.async_set("assist_satellite.puck_3", "responding")
    hass.states.async_set("assist_satellite.office_puck", "listening")
    announcer, calls = _announcer(home)
    result = await announcer.async_announce(AnnounceRequest(facts="x", voice="announcer"))
    assert result["reason"] == "no free voice satellite"
    assert calls == []


async def test_uses_another_room_only_when_allowed(home: Home) -> None:
    home.hass.states.async_set("assist_satellite.puck_3", "responding")
    announcer, calls = _announcer(home)
    result = await announcer.async_announce(
        AnnounceRequest(facts="x", voice="announcer", anywhere=False)
    )
    assert result["reason"] == "no free voice satellite"
    result = await announcer.async_announce(AnnounceRequest(facts="x", voice="announcer"))
    assert result["spoken"]
    assert calls[0].data["entity_id"] == "assist_satellite.office_puck"


async def test_bare_install_uses_her_own_voice_and_no_beeps(home: Home) -> None:
    # No Announcer voice, no beeps, no schedule: the satellite reads the notice.
    home.hass.states.async_set("schedule.glados_may_speak_up", "off")
    announcer, calls = _announcer(home, {})
    result = await announcer.async_announce(
        AnnounceRequest(facts="Departure in fifteen minutes.", voice="announcer")
    )
    assert result["spoken"]
    assert [c.data for c in calls] == [
        {"entity_id": "assist_satellite.puck_3",
         "message": "Departure in fifteen minutes.", "preannounce": False}
    ]


async def test_the_test_announcement(home: Home) -> None:
    # A fixed set piece: the Announcer, then GLaDOS, on the chosen satellite.
    announcer, calls = _announcer(home)
    result = await announcer.async_test("assist_satellite.puck_3", co2=1500)
    assert result["spoken"]
    assert "1500%20parts%20per%20million" in calls[0].data["media_id"]
    assert "Please%20open%20a%20window" in calls[0].data["media_id"]
    # Each its own turn: in, Announcer, out, in, GLaDOS, out.
    beeps = FULL.get("beep_out")
    order = [c.data.get("message") or c.data.get("media_id") for c in calls]
    if beeps:
        assert order[1] == beeps and order[3] == beeps
        assert calls[2].data["preannounce"] and calls[2].data["message"] == result["after"]
    assert result["after"] in order and result["after"]
    assert {c.data["entity_id"] for c in calls} == {"assist_satellite.puck_3"}
    # Without a pretend reading, the bedroom's real 1240 is stale air.
    announcer, calls = _announcer(home)
    await announcer.async_test("assist_satellite.puck_3")
    assert "stale%2C%20at%201240" in calls[0].data["media_id"]


def test_glados_backs_up_a_real_warning() -> None:
    from custom_components.glados.setpieces import _GLADOS, co2_announcement, co2_level
    assert [co2_level(x) for x in (700, 1200, 1500)] == ["fine", "stale", "critical"]
    # When the warning is real, she never talks them out of it, and she leaves
    # the instruction to the Announcer.
    for level in ("critical", "stale"):
        for line in _GLADOS[level]:
            assert not re.search(r"ignore|nothing to worry|you're fine|open the", line.lower()), line
    announcer, _ = co2_announcement("Bedroom", 1499.6)
    assert "1500 parts per million" in announcer


async def test_chatter_waits_while_someone_sleeps(home: Home) -> None:
    from homeassistant.util import dt as dt_util
    from custom_components.glados.memory import GladosMemory
    hass = home.hass
    async_mock_service(hass, "assist_satellite", "announce")
    memory = GladosMemory(hass)
    await memory.async_load()
    hass.states.async_set("person.alex", "home", {"friendly_name": "alex", "user_id": "user-alex", "device_trackers": []})
    memory.set("asleep person.alex", dt_util.now().isoformat())
    announcer = Announcer(hass, FULL, memory)
    remark = AnnounceRequest(facts="Idle.", voice="glados", glados_line="Idle.", area=home.office,
                             ignore_schedule=True, chatter=True)
    result = await announcer.async_announce(remark)
    assert not result["spoken"] and result["reason"] == "Alex is asleep"
    # What matters is still said.
    reminder = AnnounceRequest(facts="Reminder: bins.", voice="announcer", area=home.office,
                               ignore_schedule=True)
    assert (await announcer.async_announce(reminder))["reason"] != "Alex is asleep"
    # Up: the talk is back.
    memory.set("up person.alex", dt_util.now().isoformat())
    assert (await announcer.async_announce(remark))["reason"] != "Alex is asleep"


async def test_in_bed_with_the_light_on(home: Home) -> None:
    from .sim import add_person
    hass = home.hass
    announcer, _ = _announcer(home)
    hass.states.async_set("binary_sensor.bed_occupancy", "on", {"device_class": "occupancy"})
    hass.states.async_set("light.bedroom_main", "on")
    req = AnnounceRequest(facts="Bedtime soon.", voice="announcer", area=home.bedroom,
                          ignore_schedule=True, awake=True)
    assert (await announcer.async_announce(req))["reason"] != "someone is in bed"  # reading, awake
    add_person(home, "alex", "Bedroom")  # two in the room: one may be asleep
    assert (await announcer.async_announce(req))["reason"] == "someone is in bed"


async def test_a_satellite_that_answers_at_once_is_given_time_to_speak(monkeypatch) -> None:
    """An Echo says 'done' as it starts: the next line waits until this one is said."""
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from custom_components.glados import announce as mod

    monkeypatch.setattr(mod, "WORDS_PER_SECOND", 2.5)
    calls = SimpleNamespace(async_call=AsyncMock())
    hass = SimpleNamespace(services=calls, states=SimpleNamespace(get=lambda _: None))
    announcer = mod.Announcer.__new__(mod.Announcer)
    announcer.hass, announcer._talking_until = hass, {}
    slept: list[float] = []

    async def sleep(seconds):
        slept.append(seconds)
    monkeypatch.setattr(mod.asyncio, "sleep", sleep)
    line = mod.announcer_media_id("tts.piper:announcer", " ".join(["word"] * 25))
    await announcer._play("assist_satellite.echo", media_id=line, preannounce=True)
    await announcer._play("assist_satellite.echo", message="Next.", preannounce=False)
    assert len(slept) == 1 and 10.5 < slept[0] <= 11.5  # 25 words and the chime
    await announcer._play("assist_satellite.other", media_id="media-source://beep.mp3")
    await announcer._play("assist_satellite.other", message="Hi.")
    assert len(slept) == 1  # a sound without words: no wait
    assert asyncio  # used above


async def test_the_announcer_keeps_his_voice_when_its_server_is_off(home: Home, monkeypatch) -> None:
    """The same voice on another engine reads it; an engine without it is passed over."""
    import sys
    from types import SimpleNamespace

    from custom_components.glados.announce import working_voice

    def engine(*voices):
        return SimpleNamespace(
            supported_languages=["de_DE", "en_GB"],
            async_get_supported_voices=lambda language: [SimpleNamespace(voice_id=v) for v in voices])

    engines = {"tts.p": engine("glados"), "tts.piper": engine("glados", "announcer")}
    # The real one needs an audio library the test setup does not have.
    helper = SimpleNamespace(get_engine_instance=lambda hass, name: engines.get(name))
    monkeypatch.setitem(sys.modules, "homeassistant.components.tts", SimpleNamespace(helper=helper, __path__=[]))
    monkeypatch.setitem(sys.modules, "homeassistant.components.tts.helper", helper)
    home.hass.config.components.add("tts")
    assert working_voice(home.hass, "tts.piper_2:announcer") == "tts.piper_2:announcer"
    home.hass.states.async_set("tts.piper_2", "unavailable")
    assert working_voice(home.hass, "tts.piper_2:announcer") == "tts.piper:announcer:en_GB"
    assert working_voice(home.hass, "tts.piper_2:someone") == ""

    announcer, calls = _announcer(home)
    await announcer.async_announce(AnnounceRequest(
        facts="Notice. The central core is currently unavailable.", voice="announcer"))
    assert calls[0].data["media_id"].startswith("media-source://tts/tts.piper?message=Notice")

    # The smoke alarm must not be lost with the server either.
    from custom_components.glados.safety import Safety
    safety = Safety.__new__(Safety)
    safety.hass, safety.data = home.hass, SimpleNamespace(options=FULL)
    calls.clear()
    await safety._everywhere("Smoke in the kitchen.", announcer=True)
    await home.hass.async_block_till_done()
    assert calls[0].data["media_id"].startswith("media-source://tts/tts.piper?message=Smoke")


async def test_quiet_while_the_tv_is_on(home: Home) -> None:
    """A picked entity on: no optional remarks in its room; what matters still comes."""
    from .sim import setup
    hass = home.hass
    home.entity("media_player.bedroom_tv", "on", area=home.bedroom, friendly_name="Bedroom TV")
    entry, _ = await setup(hass, {"quiet_while": ["media_player.bedroom_tv"]})
    announcer = entry.runtime_data.announcer
    remark = await announcer.async_announce(AnnounceRequest(facts="A remark.", area=home.bedroom,
                                                            anywhere=False, chatter=True, ignore_schedule=True))
    assert not remark["spoken"] and remark["reason"] == "Bedroom TV is on"
    hass.states.async_set("media_player.bedroom_tv", "off")
    from custom_components.glados.rooms import describe
    assert describe(hass, home.bedroom).busy == []


async def test_important_comes_through_a_film_but_not_sleep(home: Home) -> None:
    """The doorbell during a film or with the TV picked in "fewer remarks while": said.
    In a dark bedroom: still quiet."""
    from .sim import setup
    hass = home.hass
    home.entity("media_player.office_tv", "playing", area=home.office,
                friendly_name="Office TV", media_content_type="movie")
    entry, _ = await setup(hass, {"quiet_while": ["media_player.office_tv"]})
    announcer = entry.runtime_data.announcer
    plain = await announcer.async_announce(AnnounceRequest(facts="Ding.", area=home.office, anywhere=False))
    assert not plain["spoken"] and plain["reason"] == "a video is playing"
    with patch.object(announcer, "_play", AsyncMock()):
        rung = await announcer.async_announce(AnnounceRequest(facts="Ding.", area=home.office,
                                                              anywhere=False, important=True))
    assert rung["reason"] != "a video is playing" and "Office TV" not in rung["reason"]


async def test_only_what_matters_while_working_follows_the_person(home: Home) -> None:
    """A Focus sensor on someone's phone: where that person is, only important things."""
    from .sim import setup
    hass = home.hass
    home.entity("calendar.work_meetings", "on", area=home.office, friendly_name="Work meetings")
    entry, _ = await setup(hass, {"focus_while": ["calendar.work_meetings"]})
    announcer = entry.runtime_data.announcer
    notice = await announcer.async_announce(AnnounceRequest(facts="The bins.", area=home.office, anywhere=False))
    assert not notice["spoken"] and notice["reason"] == "Work meetings is on: only what's important"
    with patch.object(announcer, "_play", AsyncMock()):
        bell = await announcer.async_announce(AnnounceRequest(facts="Ding.", area=home.office,
                                                              anywhere=False, important=True))
    assert "only what's important" not in bell["reason"]


async def test_a_phone_focus_counts_where_its_owner_is(home: Home) -> None:
    from custom_components.glados.registry import device_of
    from custom_components.glados.rooms import _on_here
    hass = home.hass
    phone = device_of(hass, "device_tracker.pixel_9a")
    home.entity("binary_sensor.pixel_9a_focus", "on", device=phone)
    # Morgan is in the bedroom (Bermuda): the Focus counts there, not in the office.
    assert _on_here(hass, ["binary_sensor.pixel_9a_focus"], home.bedroom) == ["binary_sensor.pixel_9a_focus"]
    assert _on_here(hass, ["binary_sensor.pixel_9a_focus"], home.office) == []
    hass.states.async_set("binary_sensor.pixel_9a_focus", "off")
    assert _on_here(hass, ["binary_sensor.pixel_9a_focus"], home.bedroom) == []
