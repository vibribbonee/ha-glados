"""Her incident log: numbered entries, and a callback to an old one."""

from __future__ import annotations

from datetime import timedelta
import random

from custom_components.glados.incidents import record, summary

from .conftest import NOW, Home
from .sim import setup


async def test_an_old_habit_gets_a_callback(home: Home) -> None:
    entry, _ = await setup(home.hass, {})
    memory = entry.runtime_data.memory
    always = random.Random(0)
    always.random = lambda: 0.0
    assert record(memory, "fiddling switch.heater", NOW, always) == ""  # the first time
    assert record(memory, "fiddling switch.heater", NOW + timedelta(days=2), always) == ""  # this week's
    line = record(memory, "fiddling switch.heater", NOW + timedelta(days=20), always)
    assert line.startswith(" Entry 3 in your file. You did this on")
    assert "3 times" in summary(memory)


async def test_her_anniversary(home: Home, freezer) -> None:
    from custom_components.glados.household import Household
    entry, _ = await setup(home.hass, {})
    freezer.move_to(NOW.replace(month=10, day=10, hour=12))
    facts = list(Household(home.hass, entry.runtime_data)._year(NOW.replace(month=10, day=10, hour=12)))
    assert any(f.key == "first_test" and f.fields["years"] == NOW.year - 2007 for f in facts)


async def test_weekly_test_results(home: Home) -> None:
    """Sunday evening, a week of days kept: the Announcer's results with sleep."""
    import json
    from datetime import datetime
    from custom_components.glados.household import DAYS_KEY, Household
    entry, _ = await setup(home.hass, {})
    data = entry.runtime_data
    sunday = datetime(2026, 12, 13, 19, 0, tzinfo=NOW.tzinfo)
    data.memory.set(DAYS_KEY, json.dumps([
        {"date": (sunday.date() - timedelta(days=d)).isoformat(), "empty": 60, "spoke": 3, "held": 1}
        for d in range(1, 7)]))
    report = Household(home.hass, data).week(sunday)
    assert report and "test results" in report[0]
    assert "{" not in report[1]  # every field filled in
    assert Household(home.hass, data).week(sunday - timedelta(days=1)) is None  # Saturday


async def test_a_grudge_fades(home: Home) -> None:
    from custom_components.glados.incidents import mood_line
    entry, _ = await setup(home.hass, {})
    memory = entry.runtime_data.memory
    for minutes in (0, 10, 20):
        record(memory, "fiddling switch.heater", NOW + timedelta(minutes=minutes))
    assert "put out about the heater" in mood_line(home.hass, memory, NOW + timedelta(hours=1))
    assert mood_line(home.hass, memory, NOW + timedelta(days=3)) == ""
