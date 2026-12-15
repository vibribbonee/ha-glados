"""A whole year in the house, through the real heartbeat, to see what goes wrong.

Not part of the quick suite: run with GLADOS_YEAR=365 (or a number of days).
The world: seasons and weather, sunrise and sunset, daylight saving, workdays
with an alarm, lazy weekends, evenings out, a summer holiday away, a housemate
on another rhythm, stale air and a window that gets opened, birthdays and
holidays on the calendar, and Home Assistant restarting now and then.

Every day is checked for what a person living there would notice: a greeting
missed or said twice, talk at night while someone sleeps, CO2 nagging with the
window open, the same line again within the hour, a "tomorrow" that is the wrong
day, and any feature failing. The full log goes to $GLADOS_YEAR_REPORT.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import math
import os
import random
import re
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.glados.const import DOMAIN

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from .conftest import Home
from .sim import add_person

DAYS = int(os.environ.get("GLADOS_YEAR", "0"))
REPORT = os.environ.get("GLADOS_YEAR_REPORT", "")
TZ = dt_util.get_time_zone("Europe/Amsterdam")
START = datetime(2026, 1, 5, 4, 0, tzinfo=TZ) + timedelta(days=int(os.environ.get("GLADOS_YEAR_FROM", "0")))
BIRTHDAY = date(2000, 3, 14)
HOLIDAYS = {date(2026, 4, 27): "Koningsdag", date(2026, 12, 5): "Sinterklaasavond",
            date(2026, 12, 25): "Eerste Kerstdag", date(2026, 12, 31): "Oudejaarsavond"}

pytestmark = pytest.mark.skipif(DAYS <= 0, reason="the year runs only with GLADOS_YEAR set")


def outside(day: date, rng: random.Random) -> tuple[float, str]:
    """Temperature and condition: 3 C in January, 18 C in July, Dutch weather."""
    doy = day.timetuple().tm_yday
    temp = 10.5 - 7.5 * math.cos(2 * math.pi * (doy - 15) / 365) + rng.gauss(0, 2.5)
    wet = 0.45 - 0.15 * math.cos(2 * math.pi * (doy - 15) / 365)
    cond = rng.choices(["rainy", "cloudy", "partlycloudy", "sunny", "pouring", "snowy"],
                       [wet, 0.25, 0.2, 0.25 * (1 - wet), wet / 4, 0.05 if temp < 2 else 0])[0]
    return round(temp, 1), cond


def sun(day: date) -> tuple[float, float]:
    """Sunrise and sunset, local hours, roughly for the Netherlands."""
    doy = day.timetuple().tm_yday
    length = 12.3 - 4.4 * math.cos(2 * math.pi * (doy + 10) / 365)
    noon = 13.7 if datetime(day.year, day.month, day.day, 12, tzinfo=TZ).dst() else 12.7
    return noon - length / 2, noon + length / 2


class Life:
    """What Morgan (and Alex) do on a given day."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng

    def plan(self, day: date) -> dict:
        r = self.rng
        weekend = day.weekday() >= 5
        holiday = date(day.year, 7, 20) <= day <= date(day.year, 8, 2)
        if holiday:
            return {"away_all_day": True}
        wake = (r.uniform(9.0, 11.5) if weekend else 7.25 + r.uniform(-0.1, 0.3))
        alarm = None if weekend else 7.25
        if not weekend and r.random() < 0.3:
            alarm = None  # woke before the alarm and turned it off: a real thing
            wake = 7.0
        sunrise_light = alarm is not None and r.random() < 0.5
        bed = r.uniform(23.5, 26.0)  # past midnight counts as 24+
        out = None
        if not weekend:
            out = (8.25, 17.5 + r.uniform(0, 1))
        if r.random() < 0.15:
            out = (19.5, 23.0)  # an evening out
        return {"wake": wake, "alarm": alarm, "sunrise_light": sunrise_light, "bed": bed,
                "out": out, "weekend": weekend}


def at(day: date, hours: float) -> datetime:
    base = datetime(day.year, day.month, day.day, tzinfo=TZ)
    return base + timedelta(hours=hours)


async def test_a_year(home: Home, freezer, caplog) -> None:  # noqa: C901 - a year is long
    hass: HomeAssistant = home.hass
    rng = random.Random(42)
    freezer.move_to(START)
    hass.states.async_set("person.morgan", "home", {
        **hass.states.get("person.morgan").attributes, "birthday": BIRTHDAY.isoformat()})
    add_person(home, "alex", "Office")
    phone = er.async_get(hass).async_get("device_tracker.pixel_9a").device_id
    home.entity("sensor.pixel_9a_charger_type", "none", device=phone)
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="GLaDOS", options={
        "chat_agent": "conversation.x", "announcer_voice": "tts.p:a", "co2_alerts": "announcer",
        "usual_bedtime": "00:30:00", "welcome_light": 20})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    said = async_mock_service(hass, "assist_satellite", "announce")
    pushes = async_mock_service(hass, "notify", "send_message")
    for domain, name in (("homeassistant", "turn_on"), ("homeassistant", "turn_off"),
                         ("light", "turn_on"), ("light", "turn_off"), ("todo", "update_item"),
                         ("input_datetime", "set_datetime"), ("climate", "set_hvac_mode"),
                         ("media_player", "volume_set")):
        async_mock_service(hass, domain, name)
    async_mock_service(hass, "assist_satellite", "ask_question",
                       supports_response=SupportsResponse.ONLY, response={"id": "no"})
    hass.states.async_set("calendar.personal", "off")

    events: list[dict] = []
    day = START.date()
    for n in range(DAYS + 2):
        d = day + timedelta(days=n)
        if d in HOLIDAYS:
            events.append({"start": d.isoformat(), "end": (d + timedelta(days=1)).isoformat(),
                           "summary": HOLIDAYS[d]})
        if (d.month, d.day) == (BIRTHDAY.month, BIRTHDAY.day):
            events.append({"start": d.isoformat(), "end": (d + timedelta(days=1)).isoformat(),
                           "summary": "Morgan's birthday"})
        if d.weekday() < 5 and rng.random() < 0.08:
            h = rng.choice([9, 11, 14, 16, 19])
            events.append({"start": at(d, h).isoformat(), "end": at(d, h + 1).isoformat(),
                           "summary": rng.choice(["Dentist", "Exam", "Call with mum", "Gym"])})

    async def calendar(call: ServiceCall):
        start = dt_util.parse_datetime(str(call.data.get("start_date_time"))) or dt_util.now()
        end = dt_util.parse_datetime(str(call.data.get("end_date_time"))) or start + timedelta(days=1)
        found = []
        for ev in events:
            s = (datetime.combine(date.fromisoformat(ev["start"]), datetime.min.time(), TZ)
                 if len(ev["start"]) == 10 else dt_util.parse_datetime(ev["start"]))
            if (len(ev["start"]) == 10 and start.date() <= s.date() < max(end.date(), start.date() + timedelta(days=1))) \
                    or (len(ev["start"]) != 10 and start <= s < end):
                found.append(ev)
        return {"calendar.personal": {"events": found}}

    hass.services.async_register("calendar", "get_events", calendar,
                                 supports_response=SupportsResponse.ONLY)
    weather: dict[date, tuple[float, str]] = {}

    async def forecast(call: ServiceCall):
        today = dt_util.now().date()
        days = [today + timedelta(days=i) for i in range(3)]
        return {"weather.home": {"forecast": [
            {"datetime": at(d, 12).isoformat(), "temperature": weather.setdefault(d, outside(d, rng))[0] + 3,
             "templow": weather[d][0] - 3, "condition": weather[d][1], "precipitation": 3 if "rain" in weather[d][1] else 0}
            for d in days]}}

    hass.services.async_register("weather", "get_forecasts", forecast,
                                 supports_response=SupportsResponse.ONLY)

    life = Life(rng)
    heart = entry.runtime_data.heartbeat
    log: list[tuple[datetime, str, str]] = []  # (when, where, text)
    window_times: set[datetime] = set()
    got_up: list[datetime] = []  # each time out of bed: "stationary" counts from there
    quiet: list[tuple[datetime, str, str]] = []
    away_days: set[date] = set()
    quiet_seen: set = set()
    problems: list[str] = []
    co2 = 600.0
    window_open_until: datetime | None = None
    seen = 0
    restarts = 0

    def say_since() -> None:
        nonlocal seen
        for c in said[seen:]:
            text = c.data.get("message") or c.data.get("media_id", "")
            if "message=" in text:
                text = re.sub(r"%20", " ", text.split("message=")[1].split("&")[0])
                text = re.sub(r"%[0-9A-F]{2}", "", text)
            if "beep" not in text:
                log.append((dt_util.now(), str(c.data.get("entity_id")), text))
        seen = len(said)

    with patch("custom_components.glados.voice.conversation.async_converse",
               AsyncMock(side_effect=Exception("no model in the simulation"))):
        for n in range(DAYS):
            d = START.date() + timedelta(days=n)
            p = life.plan(d)
            if p.get("away_all_day"):
                away_days.add(d)
            weather[d] = outside(d, rng)
            rise, setting = sun(d)
            t = at(d, 4)
            end = at(d, 28)
            lying = True
            while t < end:
                h = (t - at(d, 0)).total_seconds() / 3600
                away = p.get("away_all_day") or (p.get("out") and p["out"][0] <= h < p["out"][1])
                awake = not p.get("away_all_day") and p["wake"] <= h < p["bed"] if "wake" in p else False
                hass.states.async_set("sun.sun", "above_horizon" if rise <= (h % 24) < setting else "below_horizon")
                temp, cond = weather[d]
                hass.states.async_set("weather.home", cond, {"temperature": temp})
                attrs = hass.states.get("person.morgan").attributes
                hass.states.async_set("person.morgan", "not_home" if away else "home", attrs)
                hass.states.async_set("sensor.morgan_phone_area", "" if away else "Bedroom")
                hass.states.async_set("binary_sensor.bedroom_presence", "off" if away else "on",
                                      {"device_class": "presence"})
                # Alex: up 10:00 to 02:00, mostly in the office.
                hass.states.async_set("person.alex", "home",
                                      hass.states.get("person.alex").attributes)
                # The phone alarm, the sunrise light, the bed and the charger.
                alarm = p.get("alarm")
                hass.states.async_set("sensor.pixel_9a_next_alarm",
                                      at(d, alarm).isoformat() if alarm and h < alarm + 0.1 else "unavailable",
                                      {"device_class": "timestamp"})
                in_bed = not away and not awake and not p.get("away_all_day")
                if in_bed != lying:
                    if lying:
                        got_up.append(t)
                    lying = in_bed
                hass.states.async_set("binary_sensor.bed_occupancy", "on" if in_bed else "off",
                                      {"device_class": "occupancy"})
                hass.states.async_set("sensor.pixel_9a_charger_type", "wireless" if in_bed else "none")
                dark = not (rise <= (h % 24) < setting)
                sunrise = p.get("sunrise_light") and alarm and alarm - 0.33 <= h < p["wake"]
                hass.states.async_set("light.bedroom_main",
                                      "on" if (awake and not away and dark) or sunrise else "off")
                # The air: worse with someone in and the window shut.
                window = window_open_until is not None and t < window_open_until
                if window:
                    window_times.add(t)
                if window_open_until is not None and t >= window_open_until:
                    window_open_until = None
                step_h = (STEP if not (away or (in_bed and 2 < h % 24 < 6)) else SLOW).total_seconds() / 3600
                co2 += (-600 if window else (90 if not away and not p.get("away_all_day") else -60)) * step_h
                co2 = max(450.0, min(2200.0, co2))
                hass.states.async_set("sensor.bedroom_co2", str(round(co2)), {"device_class": "carbon_dioxide"})
                hass.states.async_set("binary_sensor.bedroom_window", "on" if window else "off",
                                      {"device_class": "window", "friendly_name": "Bedroom window"})
                hass.states.async_set("sensor.bedroom_temperature", str(round(19 - (2.5 if window else 0), 1)),
                                      {"device_class": "temperature"})
                freezer.move_to(t)
                async_fire_time_changed(hass, t)
                await hass.async_block_till_done()
                before = len(log)
                say_since()
                for item in list(entry.runtime_data.announcer.history)[:3]:
                    if not item.get("spoken") and item.get("at") and item["at"] not in quiet_seen:
                        quiet_seen.add(item["at"])
                        quiet.append((dt_util.now(), item.get("reason", ""), str(item.get("what", ""))[:70]))
                for when, _, text in log[before:]:
                    if ("carbon dioxide" in text.lower() or "parts per million" in text.lower()) and awake \
                            and window_open_until is None and rng.random() < 0.6:
                        window_open_until = when + timedelta(minutes=rng.choice([20, 40, 90]))
                # Home Assistant restarts now and then.
                if rng.random() < 1 / (30 * 24 * 12) * 2:
                    restarts += 1
                    assert await hass.config_entries.async_reload(entry.entry_id)
                    await hass.async_block_till_done()
                    heart = entry.runtime_data.heartbeat
                t += STEP if not (away or (in_bed and 2 < h % 24 < 6)) else SLOW
            if heart.errors:
                problems.append(f"{d}: feature errors {heart.errors}")

    # The checks ----------------------------------------------------------------
    by_day: dict[date, list[tuple[datetime, str, str]]] = defaultdict(list)
    for when, where, text in log:
        by_day[(when - timedelta(hours=4)).date()].append((when, where, text))
    stats = Counter()
    for n in range(DAYS):
        d = START.date() + timedelta(days=n)
        p = Life(random.Random()).plan(d)  # only for the shape of the day, not the draws
        entries = by_day.get(d, [])
        greetings = [e for e in entries if e[2].startswith(("Good morning", "Happy birthday"))]
        stats["greetings"] += len(greetings)
        if not greetings and d not in away_days:
            problems.append(f"{d} {d:%a}: no good morning at all")
        if len(greetings) > 1:
            problems.append(f"{d}: {len(greetings)} greetings: " + " | ".join(g[0].strftime('%H:%M') for g in greetings))
        last: dict[str, datetime] = {}
        for when, where, text in entries:
            key = where + re.sub(r"\d+", "#", text)[:80]
            if key in last and when - last[key] < timedelta(minutes=60):
                problems.append(f"{when:%Y-%m-%d %H:%M}: said again within the hour: {text[:90]}")
            last[key] = when
            if 2 <= when.hour < 6 and not any(w in text for w in ("alarm", "Alarm", "Smoke", "leak")):
                problems.append(f"{when:%Y-%m-%d %H:%M}: talking in the night: {text[:90]}")
            if "remains closed" in text and when in window_times:
                problems.append(f"{when:%Y-%m-%d %H:%M}: says the window is closed while it is open")
            up = max((u for u in got_up if u <= when), default=None)
            if ((st := re.search(r"stationary in the \w+ for (\d+) hours", text))
                    and (up is None or int(st.group(1)) > (when - up).total_seconds() / 3600 + 0.5)):
                # More hours than since getting out of bed: the night was counted.
                problems.append(f"{when:%Y-%m-%d %H:%M}: sleep counted as sitting: {text[:80]}")
            m = re.search(r"Tomorrow is \w+ (\d+) (\w+)", text)
            if m:
                expect = (when + timedelta(days=0 if when.hour < 5 else 1))
                if int(m.group(1)) != expect.day:
                    problems.append(f"{when:%Y-%m-%d %H:%M}: wrong tomorrow: {text[:80]}")
            for kind in ("Good morning", "carbon dioxide", "parts per million", "Bedtime", "Last call",
                         "window", "Welcome", "Reminder", "birthday", "Notice", "Attention"):
                if kind.lower() in text.lower():
                    stats[kind] += 1
    errors = [r for r in caplog.records if r.levelname in ("ERROR", "CRITICAL") and "glados" in r.name]
    for r in errors[:30]:
        problems.append(f"log error: {r.name}: {r.getMessage()[:150]}")
    if REPORT:
        with open(REPORT, "w") as f:
            f.write(f"Days: {DAYS}, restarts: {restarts}, said: {len(log)}, pushes: {len(pushes)}\n")
            f.write(f"Counts: {dict(stats)}\n\nPROBLEMS ({len(problems)}):\n")
            f.write("\n".join(problems) + "\n\nQUIET:\n")
            for when, reason, what in quiet:
                f.write(f"{when:%Y-%m-%d %a %H:%M} [{reason}] {what}\n")
            f.write("\n\nEVERYTHING SAID:\n")
            for when, where, text in log:
                f.write(f"{when:%Y-%m-%d %a %H:%M} {where.split('.')[-1][:12]:12} {text}\n")
    assert not problems, f"{len(problems)} problems; first: {problems[:15]}"


STEP = timedelta(minutes=2)
SLOW = timedelta(minutes=10)
