"""The forecast, a web search through another agent, room-aware media control."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import Context, SupportsResponse
from homeassistant.helpers import device_registry as dr, llm
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.glados.const import DOMAIN

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from .conftest import Home


async def _api(home: Home, device_id: str | None = None, **options) -> llm.APIInstance:
    hass = home.hass
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS",
                            options={"chat_agent": "conversation.x", **options})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ctx = llm.LLMContext(platform="test", context=Context(), language="en",
                         assistant="conversation", device_id=device_id)
    return await llm.async_get_api(hass, DOMAIN, ctx)


async def _call(api, tool: str, **args) -> llm.ToolResult:
    return await api.async_call_tool(llm.ToolInput(tool_name=tool, tool_args=args))


async def test_forecast_tomorrow(home: Home) -> None:
    tomorrow = dt_util.now() + timedelta(days=1)
    async_mock_service(home.hass, "weather", "get_forecasts", supports_response=SupportsResponse.ONLY,
                       response={"weather.home": {"forecast": [
                           {"datetime": tomorrow.isoformat(), "condition": "rainy",
                            "temperature": 9.6, "templow": 3.2, "precipitation": 4}]}})
    api = await _api(home)
    result = await _call(api, "forecast", day="tomorrow")
    assert result.data["high"] == 10 and result.data["low"] == 3
    assert "umbrella" in result.data["tip"]
    assert "tomorrow" in result.data["weather"]
    assert (await _call(api, "forecast")).error  # nothing for today


async def test_search_only_with_an_agent(home: Home) -> None:
    api = await _api(home)
    assert "search_web" not in {t.name for t in api.tools}
    asked = async_mock_service(
        home.hass, "conversation", "process", supports_response=SupportsResponse.OPTIONAL,
        response={"response": {"speech": {"plain": {"speech": "It opens at nine."}}}})
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    home.hass.config_entries.async_update_entry(
        entry, options={**entry.options, "search_agent": "conversation.gemini"})
    await home.hass.async_block_till_done()
    ctx = llm.LLMContext(platform="test", context=Context(), language="en",
                         assistant="conversation", device_id=None)
    api = await llm.async_get_api(home.hass, DOMAIN, ctx)
    result = await _call(api, "search_web", question="When does the library open?")
    assert result.data == {"answer": "It opens at nine.", "found": True}
    assert asked[-1].data["agent_id"] == "conversation.gemini"
    assert "When does the library open?" in asked[-1].data["text"]


async def test_media_in_the_room_it_was_asked(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.bedroom", "playing", area=home.bedroom, supported_features=1 | 16384,
                friendly_name="Bedroom speaker")
    home.entity("media_player.office", "playing", area=home.office, supported_features=1 | 16384)
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    puck = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "puck")})
    dr.async_get(hass).async_update_device(puck.id, area_id=home.bedroom)
    api = await _api(home, device_id=puck.id)
    paused = async_mock_service(hass, "media_player", "media_pause")
    played = async_mock_service(hass, "media_player", "media_play")
    result = await _call(api, "media", action="pause")
    assert paused[-1].data["entity_id"] == "media_player.bedroom"
    assert result.data["on"] == ["Bedroom speaker"]
    hass.states.async_set("media_player.bedroom", "paused",
                          {"supported_features": 1 | 16384, "friendly_name": "Bedroom speaker"})
    await _call(api, "media", action="resume")
    assert played[-1].data["entity_id"] == "media_player.bedroom"
    assert (await _call(api, "media", action="next")).error  # no next-track support


async def test_one_player_per_speaker(home: Home) -> None:
    from custom_components.glados.tools_more import one_each
    hass = home.hass
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    speaker = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "nest")}).id
    cast = home.entity("media_player.nest_cast", "playing", device=speaker)
    ma = home.entity("media_player.nest_ma", "playing", device=speaker)
    other = home.entity("media_player.kitchen", "playing")
    group = home.entity("media_player.everywhere", "playing", group_members=[cast, other])
    assert len(one_each(hass, [cast, ma, other, group])) == 2
    assert one_each(hass, [group]) == [group]  # a group alone is the one to use


async def _with_app_phone(home: Home) -> None:
    from homeassistant.helpers import entity_registry as er
    phone = er.async_get(home.hass).async_get("device_tracker.pixel_9a").device_id
    devices = dr.async_get(home.hass)
    devices.async_update_device(
        phone, new_identifiers=devices.async_get(phone).identifiers | {("mobile_app", "pixel")})


async def test_wheres_my_phone_then_ring_it(home: Home) -> None:
    hass = home.hass
    await _with_app_phone(home)
    ring = async_mock_service(hass, "notify", "mobile_app_pixel_9a")
    api = await _api(home)
    result = await _call(api, "find", thing="my phone")
    assert result.data["thing"] == "pixel 9a" and result.data["room"] == "Bedroom"
    assert result.data["can_ring"] and not ring
    result = await _call(api, "find", thing="my phone", ring=True)
    assert result.data["rang"] and ring[-1].data["data"]["media_stream"] == "alarm_stream_max"


async def test_never_rings_from_one_sentence(home: Home) -> None:
    # A misheard wake-up asking to ring: she asks first, the yes rings it.
    hass = home.hass
    await _with_app_phone(home)
    ring = async_mock_service(hass, "notify", "mobile_app_pixel_9a")
    api = await _api(home)
    result = await _call(api, "find", thing="my phone", ring=True)
    assert result.data["ring_needs_yes"] and not ring
    result = await _call(api, "find", thing="my phone", ring=True)
    assert result.data["rang"] and len(ring) == 1


async def test_find_my_device_button_first(home: Home) -> None:
    hass = home.hass
    await _with_app_phone(home)
    from homeassistant.helpers import entity_registry as er
    phone = er.async_get(hass).async_get("device_tracker.pixel_9a").device_id
    home.entity("button.pixel_9a_play_sound", "unknown", device=phone, friendly_name="Pixel 9a Play sound")
    home.entity("button.pixel_9a_stop_sound", "unknown", device=phone, friendly_name="Pixel 9a Stop sound")
    home.entity("button.keys_play_sound", "unknown", friendly_name="keys 🔑 Play sound")
    api = await _api(home)
    pressed = async_mock_service(hass, "button", "press")  # after her own button platform
    await _call(api, "find", thing="phone", ring=True)  # asks first
    await _call(api, "find", thing="phone", ring=True)  # the yes: Find My, no app here
    assert pressed[-1].data["entity_id"] == "button.pixel_9a_play_sound"
    await _call(api, "find", thing="my keys")  # where are they: she offers to ring
    result = await _call(api, "find", thing="my keys", ring=True)
    assert result.data["thing"] == "keys" and pressed[-1].data["entity_id"] == "button.keys_play_sound"
    # A "GLaDOS ring" script beats the button.
    from homeassistant.helpers import label_registry as lr
    lr.async_get(hass).async_create("glados_ring")
    home.entity("script.ring_keys_loud", "off", labels={"glados_ring"}, friendly_name="keys")
    started = async_mock_service(hass, "script", "turn_on")
    await _call(api, "find", thing="keys")
    await _call(api, "find", thing="keys", ring=True)
    assert started[-1].data["entity_id"] == "script.ring_keys_loud"
    assert (await _call(api, "find", thing="umbrella")).error


async def test_her_labels_are_made(home: Home) -> None:
    from homeassistant.helpers import label_registry as lr
    from custom_components.glados.labels import LABELS
    await _api(home)
    reg = lr.async_get(home.hass)
    for label_id in LABELS:
        assert reg.async_get_label(label_id) or reg.async_get_label_by_name(label_id), label_id
    assert reg.async_get_label("glados_speaker").description


async def test_the_preferred_speaker(home: Home) -> None:
    from custom_components.glados.rooms import describe
    home.entity("assist_satellite.bedroom_echo", "idle", area=home.bedroom)
    assert describe(home.hass, home.bedroom, None).satellite == "assist_satellite.bedroom_echo"
    from homeassistant.helpers import label_registry as lr
    lr.async_get(home.hass).async_create("GLaDOS speaker")
    home.entity("assist_satellite.puck_3", "idle", area=home.bedroom, labels={"glados_speaker"},
                supported_features=3)
    assert describe(home.hass, home.bedroom, None).satellite == "assist_satellite.puck_3"


async def test_tv_on_hdmi_through_the_box(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.lg_tv", "on", area=home.bedroom, device_class="tv",
                app_id="com.webos.app.hdmi1", supported_features=1, friendly_name="TV")
    home.entity("remote.streamer", "on", area=home.bedroom)
    api = await _api(home)
    sent = async_mock_service(hass, "remote", "send_command")
    await _call(api, "media", action="pause")
    assert sent[-1].data == {"entity_id": "remote.streamer", "command": "MEDIA_PAUSE"}


async def test_mute_asks_which_when_two_play(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.a", "playing", area=home.bedroom, supported_features=8, friendly_name="A")
    home.entity("media_player.b", "playing", area=home.bedroom, supported_features=8, friendly_name="B")
    api = await _api(home)
    muted = async_mock_service(hass, "media_player", "volume_mute")
    result = await _call(api, "media", action="mute")
    assert sorted(result.data["which"]) == ["A", "B"] and not muted
    await _call(api, "media", action="mute", device="b")
    assert muted[-1].data == {"entity_id": "media_player.b", "is_volume_muted": True}


def test_search_answers_and_retries() -> None:
    from custom_components.glados.tools_more import _found_nothing, simplify, split_answer
    assert split_answer("2026-11-28 | Formula1.com | Antonelli won.") == {
        "answer": "Antonelli won.", "source": "Formula1.com", "date": "2026-11-28"}
    assert split_answer("It opens at nine.") == {"answer": "It opens at nine."}
    assert _found_nothing("No verified current answer.") and not _found_nothing("It opens at nine.")
    assert simplify("What time does the library in Utrecht open on Monday?") == "library in Utrecht open on Monday"


async def test_music_assistant_player_without_a_room(home: Home) -> None:
    # The Xiaomi: a Cast player in the Bedroom, and Music Assistant's own player
    # with the same name and no room. One speaker: the pause goes to Music Assistant.
    from custom_components.glados.tools_more import one_each, player_area
    hass = home.hass
    home.entity("media_player.xiaomi_cast", "playing", area=home.bedroom, supported_features=1,
                friendly_name="Xiaomi Speaker")
    home.entity("media_player.xiaomi_ma", "playing", supported_features=1, friendly_name="Xiaomi Speaker")
    assert player_area(hass, "media_player.xiaomi_ma") == home.bedroom
    assert len(one_each(hass, ["media_player.xiaomi_cast", "media_player.xiaomi_ma"])) == 1
    api = await _api(home)
    paused = async_mock_service(hass, "media_player", "media_pause")
    result = await _call(api, "media", action="pause")
    assert len(paused) == 1 and result.data["on"] == ["Xiaomi Speaker"]


async def test_next_once_per_queue(home: Home) -> None:
    hass = home.hass
    for e, name in (("media_player.st", "SoundTouch 300"), ("media_player.st_ma", "SoundTouch 300 Music Assistant"),
                    ("media_player.xiaomi", "Xiaomi Speaker")):
        home.entity(e, "playing", area=home.bedroom, supported_features=32, friendly_name=name,
                    media_title="Pokémon Center", media_artist="Junichi Masuda")
    api = await _api(home)
    skipped = async_mock_service(hass, "media_player", "media_next_track")
    await _call(api, "media", action="next")
    assert len(skipped) == 1  # one queue, one skip


async def test_mute_one_song_everywhere_without_asking(home: Home) -> None:
    hass = home.hass
    for e in ("media_player.a", "media_player.b"):
        home.entity(e, "playing", area=home.bedroom, supported_features=8, friendly_name=e[-1].upper(),
                    media_title="Same song")
    api = await _api(home)
    muted = async_mock_service(hass, "media_player", "volume_mute")
    result = await _call(api, "media", action="mute")
    assert "which" not in result.data and len(muted) == 2


async def test_volume_finds_music_assistant_in_your_room(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.xiaomi_cast", "idle", area=home.bedroom, supported_features=4,
                friendly_name="Xiaomi Speaker", volume_level=0.3)
    home.entity("media_player.xiaomi_ma", "playing", supported_features=4,
                friendly_name="Xiaomi Speaker", volume_level=0.3)
    home.entity("media_player.office", "playing", area=home.office, supported_features=4, volume_level=0.5)
    api = await _api(home)
    vol = async_mock_service(hass, "media_player", "volume_set")
    await _call(api, "set_volume", change="down")
    assert vol[-1].data == {"entity_id": "media_player.xiaomi_ma", "volume_level": 0.2}


async def test_volume_on_what_plays_not_a_made_up_idle_speaker(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.bedroom_speaker", "idle", area=home.bedroom, supported_features=4,
                friendly_name="Bedroom speaker", volume_level=0.15)
    home.entity("media_player.xiaomi", "playing", area=home.bedroom, supported_features=4,
                friendly_name="Xiaomi Speaker", volume_level=0.3)
    api = await _api(home)
    vol = async_mock_service(hass, "media_player", "volume_set")
    await _call(api, "set_volume", device="bedroom speaker", change="down")
    assert vol[-1].data["entity_id"] == "media_player.xiaomi"


async def test_previous_goes_back_a_song(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.xiaomi", "playing", area=home.bedroom, supported_features=16,
                friendly_name="Xiaomi Speaker", media_title="Pokémon Center")
    api = await _api(home)
    back = async_mock_service(hass, "media_player", "media_previous_track")
    from unittest.mock import patch
    with patch("custom_components.glados.tools_more.asyncio.sleep"):
        await _call(api, "media", action="previous")
    assert len(back) == 2  # the first only restarted the song


async def test_hear_it_again_unmutes(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.xiaomi", "playing", area=home.bedroom, supported_features=8,
                friendly_name="Xiaomi Speaker", is_volume_muted=True)
    api = await _api(home)
    muted = async_mock_service(hass, "media_player", "volume_mute")
    await _call(api, "media", action="resume")
    assert muted[-1].data == {"entity_id": "media_player.xiaomi", "is_volume_muted": False}


def test_generic_words_name_no_device() -> None:
    from custom_components.glados.audio import plain_name
    for word in ("the music", "speaker", "it", "the sound", "Music"):
        assert plain_name(word) == "", word
    assert plain_name("the TV") == "the TV" and plain_name("Xiaomi") == "Xiaomi"


async def test_volume_on_the_soundbar_while_gaming(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.soundbar", "on", area=home.bedroom, supported_features=4,
                friendly_name="Q-Series Soundbar", volume_level=0.3, source="HDMI")
    home.entity("media_player.office", "idle", area=home.office, supported_features=4, volume_level=0.5)
    api = await _api(home)
    vol = async_mock_service(hass, "media_player", "volume_set")
    await _call(api, "set_volume", change="up")
    assert vol[-1].data == {"entity_id": "media_player.soundbar", "volume_level": 0.4}
    await _call(api, "set_volume", level=25)
    assert vol[-1].data == {"entity_id": "media_player.soundbar", "volume_level": 0.25}


async def test_volume_on_an_idle_cast_soundbar_when_nothing_plays(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.q_series_soundbar", "off", area=home.bedroom, supported_features=4,
                friendly_name="Q-Series Soundbar", volume_level=0.2)
    api = await _api(home)
    vol = async_mock_service(hass, "media_player", "volume_set")
    await _call(api, "set_volume", change="up")
    assert vol[-1].data["entity_id"] == "media_player.q_series_soundbar"


async def test_what_is_playing(home: Home) -> None:
    home.entity("media_player.xiaomi", "playing", area=home.bedroom, friendly_name="Xiaomi Speaker",
                media_title="Something About Us", media_artist="Daft Punk")
    api = await _api(home)
    result = await _call(api, "media", action="what")
    assert result.data["playing"][0]["title"] == "Something About Us"
    assert result.data["playing"][0]["artist"] == "Daft Punk"


async def test_sleep_timer_for_the_music(home: Home, freezer) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed
    hass = home.hass
    home.entity("media_player.xiaomi", "playing", area=home.bedroom, supported_features=4096,
                friendly_name="Xiaomi Speaker")
    api = await _api(home)
    stopped = async_mock_service(hass, "media_player", "media_stop")
    result = await _call(api, "media", action="stop", in_minutes=30)
    assert result.data == {"will": "stop", "in_minutes": 30} and not stopped
    freezer.tick(timedelta(minutes=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert stopped[-1].data["entity_id"] == "media_player.xiaomi"


async def test_news_through_the_search_agent(home: Home) -> None:
    hass = home.hass
    api = await _api(home, search_agent="conversation.gemini")
    asked = async_mock_service(
        hass, "conversation", "process", supports_response=SupportsResponse.OPTIONAL,
        response={"response": {"speech": {"plain": {"speech": "2026-12-06 | NOS | Storm warning; elections."}}}})
    result = await _call(api, "news", country="the Netherlands")
    assert result.data["source"] == "NOS" and result.data["found"]
    assert "in the Netherlands" in asked[-1].data["text"]


async def test_a_tv_on_arc_never_turns_an_echo_up(home: Home) -> None:
    hass = home.hass
    home.entity("media_player.tv", "on", area=home.bedroom, device_class="tv", sound_output="external_arc",
                source="HW-Q990H", volume_level=0.21, supported_features=4, friendly_name="TV")
    home.entity("media_player.echo_show", "idle", area=home.bedroom, supported_features=4,
                friendly_name="Amzn Echo Show 5", volume_level=0.3)
    api = await _api(home)
    vol = async_mock_service(hass, "media_player", "volume_set")
    await _call(api, "set_volume", change="up")
    assert vol[-1].data["entity_id"] == "media_player.tv"  # its own volume, over ARC
    home.entity("media_player.q_series_soundbar_ma", "idle", area=home.bedroom, supported_features=4,
                friendly_name="Q-Series Soundbar", volume_level=0.2)
    await _call(api, "set_volume", change="up")
    assert vol[-1].data["entity_id"] == "media_player.tv"  # idle soundbar over ARC: still the TV
    home.entity("media_player.q_series_soundbar_ma", "playing", area=home.bedroom, supported_features=4,
                friendly_name="Q-Series Soundbar", volume_level=0.2)
    await _call(api, "set_volume", change="up", device="TV")
    assert vol[-1].data["entity_id"] == "media_player.q_series_soundbar_ma"  # music on the bar itself


async def test_belongings_before_leaving(home: Home) -> None:
    """Keys in another room are mentioned; the phone and the dog's tag are not."""
    from custom_components.glados.find import belongings
    hass = home.hass
    home.entity("button.keys_play_sound", "unknown", friendly_name="keys 🔑 Play sound")
    home.entity("sensor.keys_area", "Office", friendly_name="keys Area")
    home.entity("button.rex_tag_play_sound", "unknown", friendly_name="Rex tag Play sound")
    home.entity("sensor.rex_tag_area", "Office", friendly_name="Rex tag Area")
    assert belongings(hass) == ["Keys (Office)"]
    assert belongings(hass, "Bedroom") == ["Keys (Office)"]
    assert belongings(hass, "Office") == []


async def test_did_i_take_my_pills(home: Home, freezer) -> None:
    """What someone said they did, kept; asked later with other words, found."""
    api = await _api(home)
    await _call(api, "day_log", done="took my pills")
    freezer.tick(timedelta(hours=3))
    result = await _call(api, "day_log", ask="did I take my pills?")
    [told] = result.data["told_me"]
    assert told["what"] == "took my pills" and told["when"].startswith("today at")
    nothing = await _call(api, "day_log", ask="did the bins go out?")
    assert nothing.data["told_me"] == "nothing"


async def test_why_she_stayed_quiet(home: Home) -> None:
    from custom_components.glados.announce import AnnounceRequest
    api = await _api(home)
    data = home.hass.config_entries.async_entries("glados")[0].runtime_data
    data.announcer._record(AnnounceRequest(facts="The washing machine is done.", voice="announcer"),
                           {"spoken": False, "reason": "quiet_mode"})
    [held] = (await _call(api, "why_quiet")).data["held_back"]
    assert held["why"] == "quiet mode" and "washing" in held["what"]


async def test_test_chamber(home: Home) -> None:
    api = await _api(home)
    first = (await _call(api, "test_chamber")).data
    assert first["chamber"] == 1 and first["question"] and first["answer"]
    assert (await _call(api, "test_chamber", correct=True)).data["score"] == "1 out of 1"
    second = (await _call(api, "test_chamber")).data
    assert second["chamber"] == 2 and second["question"] != first["question"]
