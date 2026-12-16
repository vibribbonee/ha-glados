"""The music goes down while a satellite listens or speaks, then back up."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from .conftest import NOW, Home
from .sim import setup

VOLUME = 4 | 1  # VOLUME_SET | PAUSE


async def _house(home: Home, **options):
    hass = home.hass
    entry, _ = await setup(hass, options)
    calls = async_mock_service(hass, "media_player", "volume_set")
    home.entity("media_player.bedroom_speaker", "playing", area=home.bedroom,
                volume_level=0.4, supported_features=VOLUME)
    home.entity("media_player.office_radio", "playing", area=home.office,
                volume_level=0.6, supported_features=VOLUME)
    home.entity("media_player.bedroom_group", "playing", area=home.bedroom, volume_level=0.4,
                supported_features=VOLUME, group_members=["media_player.bedroom_speaker", "media_player.x"])
    return entry, calls


async def test_lowered_while_listening_then_back(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, calls = await _house(home)
    hass.states.async_set("assist_satellite.puck_3", "listening", {"supported_features": 3})
    await hass.async_block_till_done()
    [down] = calls
    assert down.data == {"entity_id": ["media_player.bedroom_speaker"], "volume_level": 0.1}
    # The speaker is at the low level now; the satellite answers, then goes idle.
    hass.states.async_set("media_player.bedroom_speaker", "playing",
                          {"volume_level": 0.1, "supported_features": VOLUME})
    hass.states.async_set("assist_satellite.puck_3", "responding", {"supported_features": 3})
    hass.states.async_set("assist_satellite.puck_3", "idle", {"supported_features": 3})
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert calls[-1].data == {"entity_id": "media_player.bedroom_speaker", "volume_level": 0.4}
    assert len(calls) == 2  # the office radio and the group were left alone


async def test_a_volume_changed_meanwhile_is_kept(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, calls = await _house(home)
    hass.states.async_set("assist_satellite.puck_3", "listening", {"supported_features": 3})
    await hass.async_block_till_done()
    hass.states.async_set("media_player.bedroom_speaker", "playing",
                          {"volume_level": 0.7, "supported_features": VOLUME})  # "louder"
    hass.states.async_set("assist_satellite.puck_3", "idle", {"supported_features": 3})
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert len(calls) == 1  # not put back to 0.4


async def test_off_at_zero(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    entry, calls = await _house(home, duck_volume=0)
    hass.states.async_set("assist_satellite.puck_3", "listening", {"supported_features": 3})
    await hass.async_block_till_done()
    assert calls == []


async def test_stale_setting_is_dropped(home: Home) -> None:
    entry, _ = await setup(home.hass, {"visitors": ["person.morgan"]})
    assert "visitors" not in entry.options


async def test_volume_back_although_the_soundbar_rounded_it(home) -> None:
    from pytest_homeassistant_custom_component.common import async_mock_service
    from custom_components.glados.ducking import Ducking
    hass = home.hass
    home.entity("media_player.soundbar", "playing", area=home.bedroom, supported_features=4,
                volume_level=0.35, friendly_name="Q-Series Soundbar")

    class Data:
        options = {"duck_volume": 2}
    ducking = Ducking(hass, Data())
    calls = async_mock_service(hass, "media_player", "volume_set")
    await ducking.async_lower(home.bedroom, "assist_satellite.puck_3")
    assert calls[-1].data["volume_level"] == 0.02
    # The soundbar reports its own step, not exactly 2%.
    hass.states.async_set("media_player.soundbar", "playing", {"volume_level": 0.04, "supported_features": 4})
    assert await ducking.async_restore(home.bedroom) == ["media_player.soundbar"]
    assert calls[-1].data["volume_level"] == 0.35


async def test_a_tv_over_arc_is_never_ducked(home) -> None:
    from pytest_homeassistant_custom_component.common import async_mock_service
    from custom_components.glados.ducking import Ducking
    hass = home.hass
    home.entity("media_player.tv", "playing", area=home.bedroom, supported_features=4, device_class="tv",
                sound_output="external_arc", volume_level=0.19, assumed_state=True)

    class Data:
        options = {"duck_volume": 2}
    calls = async_mock_service(hass, "media_player", "volume_set")
    ducking = Ducking(hass, Data())
    assert await ducking.async_lower(home.bedroom, "assist_satellite.puck_3") == []
    assert not calls
    await ducking.async_restore(home.bedroom)  # clears its safety timer


async def test_a_stuck_satellite_does_not_keep_the_music_down(home: Home, freezer) -> None:
    hass = home.hass
    freezer.move_to(NOW)
    _, calls = await _house(home)
    hass.states.async_set("assist_satellite.puck_3", "listening", {"supported_features": 3})
    await hass.async_block_till_done()
    assert len(calls) == 1
    freezer.tick(timedelta(seconds=125))  # still "listening"
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert calls[-1].data == {"entity_id": "media_player.bedroom_speaker", "volume_level": 0.4}
