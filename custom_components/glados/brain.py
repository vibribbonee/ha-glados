"""Her brain out of the box: a local Ollama model, made and wired up for you.

At setup, "Set up a local brain" does what used to be six manual steps:

1. finds an Ollama server: one Home Assistant already knows, else this machine
   or homeassistant.local; or the address you type;
2. builds the "glados" model on it from Qwen3 8B (a one-time download of
   about 5 GB) with the settings she was tuned with: a cap on reply length and
   a penalty on repeating herself, so she never falls into a loop;
3. adds the Ollama integration for that server if it isn't there;
4. adds a GLaDOS agent to it, with Assist and her own tools switched on;
5. picks that agent as her brain.

A server that already has a model whose name starts with "glados" keeps it.
Her personality is not in the model: GLaDOS sends it with every request, so any
model works and nothing here is needed for a cloud agent.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
import logging
from types import MappingProxyType
from typing import Any

import aiohttp

from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

OLLAMA = "ollama"
MODEL = "glados"
BASE = "qwen3:8b"
BASE_SIZE_GB = 5.2
# What she was tuned with (docs/MODELS.md): short, varied, never looping.
PARAMETERS = {
    "num_ctx": 12288,
    "num_predict": 300,
    "temperature": 0.55,
    "top_k": 20,
    "top_p": 0.9,
    "repeat_penalty": 1.12,
    "repeat_last_n": 512,
    "presence_penalty": 1.0,
}
CANDIDATES = ("http://localhost:11434", "http://127.0.0.1:11434",
              "http://homeassistant.local:11434")
AGENT_TITLE = "GLaDOS brain"
QUICK = aiohttp.ClientTimeout(total=4)


def normal_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if url and "://" not in url:
        url = f"http://{url}"
    if url and url.count(":") == 1:  # no port given
        url += ":11434"
    return url


def ollama_entries(hass: HomeAssistant) -> list[ConfigEntry]:
    return hass.config_entries.async_entries(OLLAMA)


async def async_models(hass: HomeAssistant, url: str) -> list[str] | None:
    """The models on that server, or None when nothing answers there."""
    try:
        async with async_get_clientsession(hass).get(f"{url}/api/tags", timeout=QUICK) as r:
            if r.status != 200:
                return None
            return [m.get("name") or m.get("model") for m in (await r.json()).get("models", [])]
    except (aiohttp.ClientError, TimeoutError, ValueError):
        return None


async def async_find_server(hass: HomeAssistant) -> str | None:
    """The first Ollama server that answers: known ones first."""
    known = [normal_url(str(e.data.get("url", ""))) for e in ollama_entries(hass)]
    for url in dict.fromkeys([*known, *CANDIDATES]):
        if url and await async_models(hass, url) is not None:
            return url
    return None


def her_model(models: list[str]) -> str | None:
    """A model already made for her on this server."""
    mine = sorted(m for m in models if m.split(":")[0].startswith(MODEL))
    return next((m for m in mine if m.endswith(":latest")), mine[0] if mine else None)


async def _stream(hass: HomeAssistant, url: str, path: str, body: dict[str, Any],
                  progress: Callable[[float], None] | None) -> None:
    timeout = aiohttp.ClientTimeout(total=None, sock_read=600)
    async with async_get_clientsession(hass).post(f"{url}{path}", json=body, timeout=timeout) as r:
        if r.status != 200:
            raise RuntimeError(f"Ollama {path}: {r.status} {await r.text()}")
        async for raw in r.content:
            if not raw.strip():
                continue
            line = json.loads(raw)
            if line.get("error"):
                raise RuntimeError(f"Ollama {path}: {line['error']}")
            if progress and line.get("total"):
                progress(min(1.0, float(line.get("completed") or 0) / float(line["total"])))


async def async_build_model(hass: HomeAssistant, url: str,
                            progress: Callable[[float], None] | None = None) -> str:
    """Download the base model if needed, then make "glados" from it."""
    models = await async_models(hass, url) or []
    if found := her_model(models):
        return found
    if not any(m in (BASE, f"{BASE}:latest") for m in models):
        await _stream(hass, url, "/api/pull", {"model": BASE, "stream": True}, progress)
    await _stream(hass, url, "/api/create",
                  {"model": MODEL, "from": BASE, "parameters": PARAMETERS, "stream": True}, None)
    return f"{MODEL}:latest"


async def async_ollama_entry(hass: HomeAssistant, url: str) -> ConfigEntry:
    """The Ollama integration for that server: the existing one, else a new one."""
    for entry in ollama_entries(hass):
        if normal_url(str(entry.data.get("url", ""))) == url:
            return entry
    result = await hass.config_entries.flow.async_init(
        OLLAMA, context={"source": SOURCE_USER}, data={"url": url})
    entry = result.get("result")
    if not isinstance(entry, ConfigEntry):
        raise RuntimeError(f"Could not add Ollama at {url}: {result.get('reason') or result.get('errors')}")
    return entry


async def async_agent(hass: HomeAssistant, entry: ConfigEntry, model: str) -> str:
    """A conversation agent on that Ollama entry running her model, with her tools."""
    for sub in entry.subentries.values():
        if sub.subentry_type == "conversation" and sub.data.get("model") == model:
            found = sub
            break
    else:
        found = ConfigSubentry(
            data=MappingProxyType({
                "model": model,
                "prompt": "",
                "llm_hass_api": ["assist", DOMAIN],
                "num_ctx": PARAMETERS["num_ctx"],
                "max_history": 20,
                "keep_alive": -1,
                "think": False,
            }),
            subentry_type="conversation", title=AGENT_TITLE, unique_id=None)
        hass.config_entries.async_add_subentry(entry, found)
    reg = er.async_get(hass)
    for _ in range(120):  # Ollama reloads to add the entity
        if entity_id := reg.async_get_entity_id("conversation", OLLAMA, found.subentry_id):
            return entity_id
        await asyncio.sleep(0.5)
    raise RuntimeError("The Ollama agent did not appear")


async def async_set_up_brain(hass: HomeAssistant, url: str,
                             progress: Callable[[float], None] | None = None) -> str:
    """All of it: the model, the integration, the agent. Returns the agent's entity id."""
    model = await async_build_model(hass, url, progress)
    entry = await async_ollama_entry(hass, url)
    return await async_agent(hass, entry, model)
