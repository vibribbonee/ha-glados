"""Devices that quietly stopped working: one push, in the daytime."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.glados.const import DEFAULTS
from custom_components.glados.health import DeviceHealth
from custom_components.glados.memory import GladosMemory

from .conftest import NOW, Home


def _health(home: Home, **options):
    data = SimpleNamespace(memory=GladosMemory(home.hass), options={**DEFAULTS, **options})
    return DeviceHealth(home.hass, data), async_mock_service(home.hass, "notify", "send_message")


async def test_offline_is_pushed_once(home: Home, freezer) -> None:
    health, pushes = _health(home)
    home.entity("binary_sensor.kitchen_smoke", "off", device_class="smoke", friendly_name="Kitchen smoke")

    async def wait(**time) -> None:
        freezer.tick(timedelta(**time))
        await health.async_tick()

    await wait(minutes=6)
    home.hass.states.async_set("binary_sensor.kitchen_smoke", "unavailable",
                               {"device_class": "smoke", "friendly_name": "Kitchen smoke"})
    home.hass.states.async_set("assist_satellite.office_puck", "unavailable", {"friendly_name": "Puck"})
    await wait(minutes=6)
    assert not pushes  # a blink
    await wait(minutes=61)
    assert len(pushes) == 1
    assert "Kitchen smoke" in pushes[0].data["message"] and "Puck (Office)" in pushes[0].data["message"]
    assert pushes[0].data["entity_id"] == ["notify.pixel_9a"]
    await wait(hours=3)
    assert len(pushes) == 1
    # Back, and gone again: news again.
    home.hass.states.async_set("binary_sensor.kitchen_smoke", "off", {"device_class": "smoke"})
    await wait(minutes=6)
    home.hass.states.async_set("binary_sensor.kitchen_smoke", "unavailable", {"device_class": "smoke"})
    await wait(minutes=6)
    await wait(minutes=61)
    assert len(pushes) == 2


async def test_not_at_night(home: Home, freezer) -> None:
    freezer.move_to(NOW.replace(hour=2))
    health, pushes = _health(home)
    home.hass.states.async_set("assist_satellite.puck_3", "unavailable")
    for _ in range(3):
        freezer.tick(timedelta(hours=1))
        await health.async_tick()
    assert not pushes
    freezer.move_to(NOW.replace(hour=10))
    await health.async_tick()
    assert len(pushes) == 1  # kept for the morning


async def test_keeps_dropping_off(home: Home, freezer) -> None:
    health, pushes = _health(home)
    for _ in range(6):
        for state in ("unavailable", "idle"):
            home.hass.states.async_set("assist_satellite.puck_3", state, {"friendly_name": "Puck 3"})
            freezer.tick(timedelta(minutes=6))
            await health.async_tick()
    assert len(pushes) == 1 and "dropping off" in pushes[0].data["message"]


async def test_a_frozen_sensor(home: Home, freezer) -> None:
    health, pushes = _health(home)
    home.entity("sensor.bedroom_target_temperature", "19", area=home.bedroom, device_class="temperature")
    for day in range(9):
        home.hass.states.async_set("sensor.bedroom_co2", str(700 + day), {"device_class": "carbon_dioxide"})
        freezer.tick(timedelta(days=1))
        await health.async_tick()
    assert len(pushes) == 1
    message = pushes[0].data["message"]
    assert "17.9" in message and "19" not in message.replace("17.9", "") and "70" not in message


async def test_off(home: Home, freezer) -> None:
    health, pushes = _health(home, device_health=False)
    home.hass.states.async_set("assist_satellite.puck_3", "unavailable")
    for _ in range(3):
        freezer.tick(timedelta(hours=2))
        await health.async_tick()
    assert not pushes
