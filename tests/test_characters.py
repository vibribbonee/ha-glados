"""Without GLaDOS, without the Announcer, or with a personality of your own."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.core import HomeAssistant

from custom_components.glados.announce import AnnounceRequest, Announcer, unannounce
from custom_components.glados.const import DEFAULTS
from custom_components.glados.prompts import character, persona, voice

from pytest_homeassistant_custom_component.common import async_mock_service

from .conftest import Home
from .test_announce import FULL


def test_which_character() -> None:
    assert character({}) == ("glados", "")
    assert character({"character": "plain"})[0] == "plain"
    assert character({"character": "custom", "custom_character": " A butler. "}) == ("custom", "A butler.")
    assert character({"character": "custom"})[0] == "plain"  # nothing described yet


async def test_prompts_follow_the_character(hass: HomeAssistant) -> None:
    assert "Glad-oss" in persona(hass)
    plain = persona(hass, "Enkhuizen", {"character": "plain"})
    assert "Glad-oss" not in plain and "neurotoxin" not in plain and "Enkhuizen" in plain
    butler = voice(hass, {"character": "custom", "custom_character": "A polite English butler."})
    assert "A polite English butler." in butler and "Glad-oss" not in butler


def test_unannounce() -> None:
    assert unannounce("Attention. The bedroom contains 1500 parts per million. Thank you.") == (
        "The bedroom contains 1500 parts per million.")
    assert unannounce("Notice: Leave now.") == "Leave now."


def _say(*args, **kwargs):
    return f"[{kwargs.get('task', '')[:12]}] {args[2]}"


async def test_no_announcer(home: Home) -> None:
    calls = async_mock_service(home.hass, "assist_satellite", "announce")
    announcer = Announcer(home.hass, {**DEFAULTS, **FULL, "announcer": False})
    req = AnnounceRequest(facts="Attention. Time to leave. Thank you.", voice="announcer",
                          glados_line="Run.", satellite="assist_satellite.puck_3", wake=True)
    await announcer.async_announce(req)
    said = [c.data.get("message") for c in calls if c.data.get("message")]
    assert said == ["Time to leave.", "Run."]  # her own voice, no facility format
    assert not any("media_id" in c.data and "tts" in c.data["media_id"] for c in calls)
    # One turn, one chime pair: no chime-out between the fact and her remark.
    beeps = [c for c in calls if c.data.get("media_id") == FULL["beep_out"]]
    assert len(beeps) == 1


async def test_plain_drops_the_jokes(home: Home) -> None:
    calls = async_mock_service(home.hass, "assist_satellite", "announce")
    announcer = Announcer(home.hass, {**DEFAULTS, **FULL, "character": "plain"})
    with patch("custom_components.glados.announce.async_say", side_effect=_say):
        await announcer.async_announce(AnnounceRequest(
            facts="Attention. Open a window.", voice="announcer", glados_line="Or suffocate.",
            satellite="assist_satellite.puck_3", wake=True))
        texts = [c.data.get("message") for c in calls if c.data.get("message")]
        assert "Or suffocate." not in " ".join(texts)  # her remark is left out
        calls.clear()
        # A fixed GLaDOS line is rewritten plainly.
        await announcer.async_announce(AnnounceRequest(
            facts="x", voice="glados", glados_line="The soldering iron has been on for an hour. Bold.",
            satellite="assist_satellite.puck_3", wake=True))
        [line] = [c.data["message"] for c in calls if c.data.get("message")]
        assert line.startswith("[This line wa]") and "soldering iron" in line


async def _async(value):
    return value
