"""What kind of day it is: asides for routine notices, notes for her remarks."""

from __future__ import annotations

from datetime import datetime
import random
from unittest.mock import AsyncMock, patch

from custom_components.glados.announce import AnnounceRequest, Announcer
from custom_components.glados.const import DEFAULTS
from custom_components.glados.context import DayContext
from custom_components.glados.setpieces import FRESH

from pytest_homeassistant_custom_component.common import async_mock_service

from .conftest import Home
from .test_announce import FULL


def test_fresh_works_through_a_pool() -> None:
    pool = ("a", "b", "c")
    first = [FRESH.choice(pool) for _ in range(3)]
    assert sorted(first) == ["a", "b", "c"]  # no repeat before all had a turn


def test_asides_fit_the_day() -> None:
    sunday = DayContext(weekday="Sunday", weekend=True, part="afternoon")
    assert "Weekend" in sunday.aside(random.Random(1)) or "weekend" in sunday.aside(random.Random(2))
    party = DayContext(weekday="Saturday", weekend=True, part="evening", holidays=["Sinterklaasavond"])
    asides = {party.aside(random.Random(i)) for i in range(20)}
    assert any("Sinterklaasavond" in a for a in asides)
    assert DayContext(weekday="Tuesday", part="afternoon").aside() == ""
    notes = DayContext(weekday="Sunday", weekend=True, part="morning", headline="X happened.",
                       next_event=("Dentist", datetime(2026, 12, 6, 14, 0))).notes()
    assert "Dentist at 14:00" in notes and "News: X happened." in notes


async def test_routine_notice_gets_an_aside_and_a_fresh_remark(home: Home, monkeypatch) -> None:
    monkeypatch.setattr("custom_components.glados.announce.ASIDE_CHANCE", 1)
    monkeypatch.setattr("custom_components.glados.announce.FRESH_REMARK", 1)
    async_mock_service(home.hass, "assist_satellite", "announce")
    announcer = Announcer(home.hass, {**DEFAULTS, **FULL})
    day = DayContext(weekday="Sunday", weekend=True, part="afternoon")
    announcer.day = AsyncMock()
    announcer.day.async_get = AsyncMock(return_value=day)
    with patch("custom_components.glados.announce.async_say", AsyncMock(return_value="Sundays suit you.")):
        result = await announcer.async_announce(AnnounceRequest(
            facts="Notice. The air in the Bedroom is stale.", voice="announcer",
            glados_line="Breathe.", satellite="assist_satellite.puck_3", wake=False,
            ignore_schedule=True, awake=True))
    assert "eekend" in result["speech"] or "Oxygen" in result["speech"]
    assert result["after"] == "Sundays suit you."
