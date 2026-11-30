"""Her brain out of the box: an Ollama model made for her, and the setup flow."""

from __future__ import annotations

import json

import aiohttp
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.glados.brain import (
    BASE,
    MODEL,
    PARAMETERS,
    async_build_model,
    async_find_server,
    her_model,
    normal_url,
)
from custom_components.glados.const import DOMAIN

URL = "http://192.168.1.20:11434"


def test_addresses() -> None:
    assert normal_url("192.168.1.20") == URL
    assert normal_url("http://192.168.1.20:11434/") == URL
    assert normal_url(" ollama.local:8080 ") == "http://ollama.local:8080"


def test_her_model_is_kept() -> None:
    assert her_model(["qwen3:8b", "glados-qwen3:backup", "glados-qwen3:latest"]) == "glados-qwen3:latest"
    assert her_model(["qwen3:8b"]) is None


async def test_builds_her_model(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{URL}/api/tags", json={"models": [{"name": "llama3.1:8b"}]})
    aioclient_mock.post(f"{URL}/api/pull", text="\n".join(json.dumps(x) for x in (
        {"status": "pulling", "total": 100, "completed": 50},
        {"status": "pulling", "total": 100, "completed": 100}, {"status": "success"})))
    aioclient_mock.post(f"{URL}/api/create", text=json.dumps({"status": "success"}))
    seen: list[float] = []
    assert await async_build_model(hass, URL, seen.append) == f"{MODEL}:latest"
    assert seen == [0.5, 1.0]
    create = [c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/api/create")][0]
    assert create[2]["from"] == BASE and create[2]["parameters"] == PARAMETERS
    assert PARAMETERS["num_predict"] and PARAMETERS["presence_penalty"]  # never loops


async def test_finds_nothing_quietly(hass: HomeAssistant, aioclient_mock) -> None:
    from custom_components.glados.brain import CANDIDATES
    for url in CANDIDATES:
        aioclient_mock.get(f"{url}/api/tags", exc=aiohttp.ClientError())
    assert await async_find_server(hass) is None


async def test_local_flow(hass: HomeAssistant, aioclient_mock) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    aioclient_mock.get(f"{URL}/api/tags", json={"models": []})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    from custom_components.glados.brain import CANDIDATES
    for url in CANDIDATES:
        aioclient_mock.get(f"{url}/api/tags", exc=aiohttp.ClientError())
    aioclient_mock.get("http://nowhere:11434/api/tags", exc=aiohttp.ClientError())
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "local"})
    assert result["step_id"] == "local"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"url": "http://nowhere"})
    assert result["errors"] == {"url": "cannot_connect"}

    async def made(hass, url, progress):
        assert url == URL
        return "conversation.glados_brain"

    with patch("custom_components.glados.config_flow.async_set_up_brain", made):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"url": "192.168.1.20", "home_town": "Enkhuizen"})
        await hass.async_block_till_done()  # the progress bar finishes the flow by itself
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert entry.options["chat_agent"] == "conversation.glados_brain"
    assert entry.options["home_town"] == "Enkhuizen"
