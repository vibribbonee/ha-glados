"""Modules from /config/glados_modules: loaded next to the built-in ones; a broken one
is left out and listed, never stopping her."""

from __future__ import annotations

import json
from pathlib import Path

from homeassistant.core import Context
from homeassistant.helpers import llm

from custom_components.glados.addon import addon_enabled
from custom_components.glados.modules import is_module
from custom_components.glados.panel import overview

from .conftest import Home
from .sim import setup

GOOD = '''
from homeassistant.helpers import llm
import probatio as p
from custom_components.glados.addon import Addon, GladosTool


class Letterbox(GladosTool):
    name = "letterbox"
    description = "Is there post?"
    parameters = p.Schema({})

    async def run(self, hass, args, llm_context):
        return llm.ToolResult(data={"post": True})


def available(hass):
    return True


def addon(hass):
    return Addon(domain="anything", name="Letterbox", tools=lambda data: [Letterbox(data)],
                 prompt=lambda hass: "For post, use the letterbox tool.")
'''


def _write(root: Path, key: str, code: str, manifest: dict | None = None) -> None:
    path = root / "glados_modules" / key
    path.mkdir(parents=True, exist_ok=True)
    (path / "__init__.py").write_text(code)
    (path / "glados_module.json").write_text(json.dumps(manifest or {"name": key.title(), "version": "1.0"}))


async def test_local_modules(home: Home, tmp_path: Path) -> None:
    hass = home.hass
    hass.config.config_dir = str(tmp_path)
    root = tmp_path
    _write(root, "letterbox", GOOD, {"name": "Letterbox", "what": "Says when there is post.", "version": "1.2"})
    _write(root, "broken", "raise RuntimeError('oops')")
    (root / "glados_modules" / "Bad-Name").mkdir()
    await setup(hass, {})
    ctx = llm.LLMContext(platform="t", context=Context(), language="en", assistant="c", device_id=None)
    api = await llm.async_get_api(hass, "glados", ctx)
    assert "letterbox" in {t.name for t in api.tools} and "letterbox tool" in api.api_prompt
    assert is_module(hass, "letterbox") and addon_enabled(hass, "letterbox")
    seen = {m["domain"]: m for m in overview(hass)["modules"]}
    assert seen["letterbox"]["kind"] == "installed" and seen["letterbox"]["version"] == "1.2"
    assert "oops" in seen["broken"]["broken"]
    assert "Bad-Name" in seen
    assert hass.states.get("switch.glados_module_letterbox") is not None


def _tarball(key: str, version: str, evil: bool = False) -> bytes:
    import io
    import tarfile
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        files = {f"me-mods-abc/glados_modules/{key}/__init__.py": GOOD.encode(),
                 f"me-mods-abc/glados_modules/{key}/glados_module.json":
                     json.dumps({"name": "Letterbox", "version": version}).encode(),
                 "me-mods-abc/README.md": b"not part of the module"}
        if evil:
            files[f"me-mods-abc/glados_modules/{key}/../../escape.txt"] = b"no"
        for name, blob in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(blob)
            tar.addfile(info, io.BytesIO(blob))
    return out.getvalue()


async def test_the_marketplace(home: Home, tmp_path: Path, aioclient_mock) -> None:
    from custom_components.glados.modules import market
    hass = home.hass
    hass.config.config_dir = str(tmp_path)
    entry, _ = await setup(hass, {})
    memory = entry.runtime_data.memory
    memory.set(market.SOURCES, "[]")  # only the repository this test serves
    aioclient_mock.get(market.INDEX_URL, text=json.dumps({"repositories": ["me/mods"]}))
    aioclient_mock.get("https://api.github.com/repos/me/mods", text=json.dumps({"archived": False}))
    aioclient_mock.get("https://api.github.com/repos/me/mods/releases/latest", text=json.dumps({"tag_name": "v1.0"}))
    aioclient_mock.get("https://api.github.com/repos/me/mods/contents/glados_modules?ref=v1.0",
                       text=json.dumps([{"name": "letterbox", "type": "dir"}, {"name": "x.md", "type": "file"}]))
    aioclient_mock.get("https://raw.githubusercontent.com/me/mods/v1.0/glados_modules/letterbox/glados_module.json",
                       text=json.dumps({"name": "Letterbox", "what": "Post.", "version": "1.0"}))
    aioclient_mock.get("https://codeload.github.com/me/mods/tar.gz/v1.0", content=_tarball("letterbox", "1.0"))
    seen = await market.async_catalog(hass, memory)
    assert [(o["key"], o["version"], o["installed"]) for o in seen["offers"]] == [("letterbox", "1.0", "")]
    source = await market.async_install(hass, "me/mods", "letterbox", "v1.0")
    assert source["repo"] == "me/mods" and len(source["sha256"]) == 64
    installed = tmp_path / "glados_modules" / "letterbox"
    assert (installed / "__init__.py").exists() and not (tmp_path / "glados_modules" / "README.md").exists()
    seen = await market.async_catalog(hass, memory)
    assert seen["offers"][0]["installed"] == "v1.0" and seen["installed"][0]["repo"] == "me/mods"
    await market.async_remove(hass, "letterbox")
    assert not installed.exists()
    # Nothing outside the module's folder, ever.
    aioclient_mock.get("https://codeload.github.com/me/mods/tar.gz/v6.6", content=_tarball("letterbox", "6.6", evil=True))
    import pytest
    with pytest.raises(market.MarketError):
        await market.async_install(hass, "me/mods", "letterbox", "v6.6")
    assert not (tmp_path / "escape.txt").exists() and not installed.exists()


async def test_retired_and_too_new(home: Home, tmp_path: Path, aioclient_mock) -> None:
    """An archived repository, a module its author retired, and one that needs a newer
    GLaDOS: all marked, so the page keeps them out of Available and Update all."""
    from custom_components.glados.modules import market
    hass = home.hass
    hass.config.config_dir = str(tmp_path)
    entry, _ = await setup(hass, {})
    memory = entry.runtime_data.memory
    memory.set(market.SOURCES, json.dumps(["me/old"]))
    aioclient_mock.get(market.INDEX_URL, text=json.dumps({"repositories": ["me/mods"]}))
    for repo, archived in (("me/mods", False), ("me/old", True)):
        aioclient_mock.get(f"https://api.github.com/repos/{repo}", text=json.dumps({"archived": archived}))
        aioclient_mock.get(f"https://api.github.com/repos/{repo}/releases/latest", text=json.dumps({"tag_name": "v1"}))
    aioclient_mock.get("https://api.github.com/repos/me/mods/contents/glados_modules?ref=v1",
                       text=json.dumps([{"name": "aaa", "type": "dir"}, {"name": "bbb", "type": "dir"}]))
    aioclient_mock.get("https://api.github.com/repos/me/old/contents/glados_modules?ref=v1",
                       text=json.dumps([{"name": "ccc", "type": "dir"}]))
    raw = "https://raw.githubusercontent.com/{}/v1/glados_modules/{}/glados_module.json"
    aioclient_mock.get(raw.format("me/mods", "aaa"), text=json.dumps(
        {"name": "A", "retired": "Use B instead.", "replaced_by": "bbb"}))
    aioclient_mock.get(raw.format("me/mods", "bbb"), text=json.dumps({"name": "B", "glados": "99.0.0"}))
    aioclient_mock.get(raw.format("me/old", "ccc"), text=json.dumps({"name": "C"}))
    seen = {o["key"]: o for o in (await market.async_catalog(hass, memory))["offers"]}
    assert seen["aaa"]["retired"] == "Use B instead." and seen["aaa"]["replaced_by"] == "bbb"
    assert seen["bbb"]["needs_glados"] == "99.0.0" and not seen["bbb"]["retired"]
    assert "archived" in seen["ccc"]["retired"]


def test_repository_names() -> None:
    from custom_components.glados.modules.market import MarketError, repo_name
    import pytest
    assert repo_name("https://github.com/me/mods.git") == "me/mods"
    assert repo_name(" me/mods ") == "me/mods"
    with pytest.raises(MarketError):
        repo_name("../../etc")


async def test_moved_modules_noticed(home: Home, tmp_path: Path) -> None:
    from homeassistant.helpers import issue_registry as ir
    from custom_components.glados.modules.moved import check
    hass = home.hass
    hass.config.config_dir = str(tmp_path)
    await setup(hass, {})
    assert check(hass, {}) == []  # a house without them: nothing
    assert check(hass, {"departure_sensors": ["sensor.x"]}) == ["trains"]
    assert ir.async_get(hass).async_get_issue("glados", "module_moved_trains")
    _write(tmp_path, "trains", GOOD)
    from custom_components.glados.modules.local import async_load
    await async_load(hass, set())
    assert check(hass, {"departure_sensors": ["sensor.x"]}) == []  # installed: the notice goes
    assert not ir.async_get(hass).async_get_issue("glados", "module_moved_trains")


def test_the_glados_modules_are_added_by_default() -> None:
    from custom_components.glados.modules import market

    class Memory(dict):
        def set(self, key, value):
            self[key] = value

    memory = Memory()
    assert market.sources(memory) == ["vibribbonee/glados-modules"]  # a new install
    market.remove_source(memory, "vibribbonee/glados-modules")
    assert market.sources(memory) == [] and "vibribbonee/glados-modules" in market.forgotten(memory)
    market.add_source(memory, "vibribbonee/glados-modules")
    assert market.sources(memory) == ["vibribbonee/glados-modules"] and not market.forgotten(memory)


async def test_a_module_shows_the_integrations_this_house_has(home) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from custom_components.glados.modules.market import described, found_here
    hass = home.hass
    MockConfigEntry(domain="hvcgroep").add_to_hass(hass)
    uses = described({"uses": [{"domain": "hvcgroep", "name": "HVC Groep"}, "afvalwijzer", "Bad Domain!"]})["uses"]
    assert [u["domain"] for u in uses] == ["hvcgroep", "afvalwijzer"]
    assert found_here(hass, uses) == ["HVC Groep"]


LATE = '''
from custom_components.glados.addon import Addon


def available(hass):
    return (s := hass.states.get("sensor.parcel")) is not None and s.state != "unknown"


def start(hass, data):
    hass.data["late_started"] = hass.data.get("late_started", 0) + 1
    return lambda: hass.data.__setitem__("late_stopped", True)


def addon(hass):
    return Addon(domain="late", name="Late", start=start)
'''


async def test_a_module_whose_sensor_comes_late(home: Home, tmp_path: Path, freezer) -> None:
    """After a restart a sensor can come minutes or hours later than she does."""
    from datetime import timedelta

    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    hass = home.hass
    hass.config.config_dir = str(tmp_path)
    _write(tmp_path, "late", LATE)
    _write(tmp_path, "later", LATE.replace("late", "later").replace("Late", "Later").replace("sensor.parcel", "sensor.bin"))

    async def minute() -> None:
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()

    hass.set_state(CoreState.starting)
    hass.states.async_set("sensor.parcel", "unknown")
    entry, _ = await setup(hass, {})
    assert hass.states.get("switch.glados_module_late") is None
    # One is there once Home Assistant has started, the other only later.
    hass.states.async_set("sensor.parcel", "1")
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert hass.states.get("switch.glados_module_late").state == "on"
    assert hass.data["late_started"] == 1 and "later_started" not in hass.data
    await minute()
    assert "later_started" not in hass.data
    hass.states.async_set("sensor.bin", "tomorrow")
    await minute()
    await minute()
    assert hass.states.get("switch.glados_module_later").state == "on"
    assert hass.data["later_started"] == 1 and hass.data["late_started"] == 1  # each once
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass.data["late_stopped"] and hass.data["later_stopped"]
