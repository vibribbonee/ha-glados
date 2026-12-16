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
