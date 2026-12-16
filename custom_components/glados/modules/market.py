"""The module marketplace: modules from GitHub repositories, installed from her page.

Where modules are listed:
- the GLaDOS repository's own `modules.json` ({"repositories": ["owner/repo", ...]}),
  which anyone can add their repository to with a pull request;
- repositories added on her page by their GitHub name.

A repository holds one or more modules as `glados_modules/<key>/` folders, each with a
`glados_module.json` and an `__init__.py` (docs/ADDONS.md). Its newest release is
offered (its newest commit when it has no releases), pinned: an update is shown,
never installed by itself.

Only an administrator installs, after a warning: a module is code that runs with full
access to Home Assistant. Installing downloads that one release from GitHub, unpacks
only the module's own folder into /config/glados_modules/<key>/, notes where it came
from, and restarts GLaDOS. Remove deletes the folder.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import io
import json
import logging
from pathlib import Path, PurePosixPath
import re
import shutil
import tarfile
import tempfile
import time
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .local import FOLDER, INSTALLED, KEY, MANIFEST, _older, _version, folder, scan

_LOGGER = logging.getLogger(__name__)

INDEX_URL = "https://raw.githubusercontent.com/vibribbonee/ha-glados/main/modules.json"
API = "https://api.github.com/repos/{repo}"
RAW = "https://raw.githubusercontent.com/{repo}/{ref}/{path}"
TARBALL = "https://codeload.github.com/{repo}/tar.gz/{ref}"
SOURCES = "market sources"  # memory: the repositories added on her page
CACHE: HassKey[dict[str, Any]] = HassKey("glados_market_cache")
CACHE_FOR = 6 * 3600  # seconds; GitHub allows 60 unsigned requests an hour
MAX_DOWNLOAD = 20 * 1024 * 1024
TIMEOUT = aiohttp.ClientTimeout(total=30)
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class MarketError(Exception):
    """Something the page can show as it is."""


@dataclass
class Offer:
    repo: str
    key: str
    name: str
    what: str
    version: str
    ref: str  # the release tag, or the commit
    installed: str = ""  # the ref installed now, "" when not
    local: bool = False  # in the folder but not from this repository
    icon: str = ""  # mdi:...
    image: str = ""  # a picture's address: the module's own icon.svg
    needs: list[str] | None = None  # what the house needs, in plain words
    setup: str = ""  # how to set it up, plain text with line breaks
    uses: list[dict[str, str]] | None = None  # integrations it can use: {"domain", "name"}
    retired: str = ""  # why it's no longer offered: the repository archived, or the module retired
    replaced_by: str = ""  # the key of the module that takes over, when the author says so
    needs_glados: str = ""  # the GLaDOS version it needs, when newer than this one


def _need(item: Any) -> dict[str, str] | None:
    """A need: plain words, or {"name", "url" (https), "repository" (owner/repo, for the Marketplace button)}."""
    if isinstance(item, str):
        return {"name": item[:200], "url": "", "repository": ""}
    if not isinstance(item, dict) or not isinstance(item.get("name"), str):
        return None
    url = str(item.get("url") or "")
    repo = str(item.get("repository") or "")
    return {"name": item["name"][:200], "url": url if url.startswith("https://") else "",
            "repository": repo if _REPO.match(repo) else ""}


def _image_url(repo: str, ref: str, key: str, manifest: dict[str, Any]) -> str:
    name = str(manifest.get("image") or "")
    if not re.fullmatch(r"[a-z0-9_-]{1,40}\.(svg|png)", name):
        return ""
    return RAW.format(repo=repo, ref=ref, path=f"{FOLDER}/{key}/{name}")


def described(manifest: dict[str, Any]) -> dict[str, Any]:
    """Icon, needs and setup from a module's manifest, checked."""
    icon = str(manifest.get("icon") or "")
    needs = manifest.get("needs") or []
    return {"icon": icon if re.fullmatch(r"mdi:[a-z0-9-]{1,60}", icon) else "",
            "image": str(manifest.get("image_data") or ""),
            "needs": [n for n in map(_need, needs if isinstance(needs, list) else []) if n][:10],
            "setup": str(manifest.get("setup") or "")[:4000],
            "uses": _uses(manifest.get("uses"))}


def _uses(items: Any) -> list[dict[str, str]]:
    """Integrations a module can use: domains, or {"domain", "name"}."""
    found = []
    for item in items if isinstance(items, list) else []:
        domain = item.get("domain") if isinstance(item, dict) else item
        if isinstance(domain, str) and re.fullmatch(r"[a-z0-9_]{1,64}", domain):
            name = str(item.get("name") or domain) if isinstance(item, dict) else domain
            found.append({"domain": domain, "name": name[:60]})
    return found[:40]


def found_here(hass: Any, uses: list[dict[str, str]] | None) -> list[str]:
    """The names of the integrations it can use that this house has."""
    from homeassistant.helpers import entity_registry as er
    platforms = {e.platform for e in er.async_get(hass).entities.values()}
    return [u["name"] for u in uses or []
            if hass.config_entries.async_entries(u["domain"]) or u["domain"] in platforms]


def repo_name(text: str) -> str:
    """'owner/repo' from that, or from a GitHub address."""
    text = text.strip().removesuffix(".git").rstrip("/")
    text = re.sub(r"^(https?://)?(www\.)?github\.com/", "", text)
    if not _REPO.match(text):
        raise MarketError("Give a GitHub repository as owner/name, or its address.")
    return text


DEFAULT_SOURCES = ["vibribbonee/glados-modules"]  # added on a new install; removable like any
FORGOTTEN = "market forgotten"  # repositories removed on her page: kept out of the default list too


def sources(memory: Any) -> list[str]:
    """The repositories added on her page. A new install starts with the GLaDOS modules."""
    stored = memory.get(SOURCES)
    return list(DEFAULT_SOURCES) if stored is None else list(json.loads(stored or "[]"))


def forgotten(memory: Any) -> set[str]:
    return set(json.loads(memory.get(FORGOTTEN) or "[]"))


def add_source(memory: Any, repo: str) -> list[str]:
    found = sources(memory)
    if (repo := repo_name(repo)) not in found:
        found.append(repo)
        memory.set(SOURCES, json.dumps(found))
    memory.set(FORGOTTEN, json.dumps(sorted(forgotten(memory) - {repo})))
    return found


def remove_source(memory: Any, repo: str) -> list[str]:
    found = [r for r in sources(memory) if r != repo]
    memory.set(SOURCES, json.dumps(found))
    memory.set(FORGOTTEN, json.dumps(sorted(forgotten(memory) | {repo})))
    return found


async def _json(session: aiohttp.ClientSession, url: str) -> Any:
    async with session.get(url, timeout=TIMEOUT, headers={"Accept": "application/vnd.github+json"}) as resp:
        if resp.status == 404:
            return None
        if resp.status == 403:
            raise MarketError("GitHub asks to wait a while (too many requests). Try again later.")
        if resp.status >= 400:
            raise MarketError(f"GitHub answered {resp.status} for {url}")
        return json.loads(await resp.text())


async def _ref(session: aiohttp.ClientSession, repo: str, info: dict[str, Any]) -> str:
    """The newest release's tag, else the newest commit of the default branch."""
    release = await _json(session, API.format(repo=repo) + "/releases/latest")
    if release and release.get("tag_name"):
        return str(release["tag_name"])
    commit = await _json(session, API.format(repo=repo) + f"/commits/{info.get('default_branch', 'main')}")
    if not commit or not commit.get("sha"):
        raise MarketError(f"{repo} has no commits.")
    return str(commit["sha"])


async def _offers(session: aiohttp.ClientSession, repo: str, have: str = "") -> list[Offer]:
    info = await _json(session, API.format(repo=repo))
    if not info:
        raise MarketError(f"{repo} was not found on GitHub.")
    # An owner retires a whole repository by archiving it on GitHub; one module, by
    # "retired" (and "replaced_by") in its manifest. Installed ones keep working.
    archived = "its repository was archived by the owner" if info.get("archived") else ""
    ref = await _ref(session, repo, info)
    listing = await _json(session, API.format(repo=repo) + f"/contents/{FOLDER}?ref={ref}")
    if not isinstance(listing, list):
        raise MarketError(f"{repo} has no {FOLDER} folder.")
    offers = []
    for item in listing:
        key = str(item.get("name") or "")
        if item.get("type") != "dir" or not KEY.match(key):
            continue
        manifest = await _json(session, RAW.format(repo=repo, ref=ref, path=f"{FOLDER}/{key}/{MANIFEST}"))
        if not isinstance(manifest, dict):
            continue
        needed = str(manifest.get("glados") or "")
        retired = archived or (str(manifest.get("retired") or "").strip()[:300] if manifest.get("retired") else "")
        if manifest.get("retired") is True:
            retired = "the author retired it"
        offers.append(Offer(repo, key, str(manifest.get("name") or key), str(manifest.get("what") or ""),
                            str(manifest.get("version") or ref[:7]), ref, **{**described(manifest),
                            "image": _image_url(repo, ref, key, manifest)},
                            retired=retired, replaced_by=str(manifest.get("replaced_by") or "")[:60],
                            needs_glados=needed if have and needed and _older(have, needed) else ""))
    return offers


async def async_catalog(hass: HomeAssistant, memory: Any, refresh: bool = False) -> dict[str, Any]:
    """What can be installed, and what is: {offers, installed, problems, sources}."""
    cache = hass.data.setdefault(CACHE, {})
    session = async_get_clientsession(hass)
    problems: dict[str, str] = {}
    if refresh or time.monotonic() - cache.get("at", -CACHE_FOR) >= CACHE_FOR:
        listed: list[str] = []
        try:
            index = await _json(session, INDEX_URL)
            listed = [r for r in (index or {}).get("repositories", []) if isinstance(r, str) and _REPO.match(r)]
        except (MarketError, aiohttp.ClientError, TimeoutError, ValueError) as err:
            problems["the default list"] = str(err) or "not reachable"
        offers: list[Offer] = []
        gone = forgotten(memory)
        have = await hass.async_add_executor_job(_version)
        for repo in dict.fromkeys(sources(memory) + [r for r in listed if r not in gone]):
            try:
                offers += await _offers(session, repo, have)
            except (MarketError, aiohttp.ClientError, TimeoutError, ValueError) as err:
                problems[repo] = str(err) or "not reachable"
        cache.update(at=time.monotonic(), offers=offers, problems=problems, listed=listed)
    installed = {path.name: manifest for path, manifest, _ in
                 await hass.async_add_executor_job(scan, folder(hass)) if manifest}
    offers = []
    for offer in cache.get("offers", []):
        mine = installed.get(offer.key)
        source = (mine or {}).get("source") or {}
        offers.append(asdict(Offer(**{**asdict(offer),
                                      "installed": source.get("ref", "") if source.get("repo") == offer.repo else "",
                                      "local": bool(mine) and source.get("repo") != offer.repo})))
    return {
        "offers": offers,
        "installed": [{"key": k, "name": m.get("name") or k, "version": str(m.get("version") or ""),
                       "repo": (m.get("source") or {}).get("repo", ""), "ref": (m.get("source") or {}).get("ref", "")}
                      for k, m in installed.items()],
        "problems": {**cache.get("problems", {}), **problems},
        "sources": sources(memory),
        "listed": cache.get("listed", []),
        "checked": dt_util.now().isoformat() if cache.get("at") else "",
    }


def _unpack(blob: bytes, key: str, target: Path, source: dict[str, Any]) -> None:
    """Only glados_modules/<key>/ from the archive, safely, into target. Executor."""
    wanted = PurePosixPath(FOLDER, key)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staging = Path(temp) / key
        staging.mkdir()
        found = 0
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as archive:
            for member in archive.getmembers():
                parts = PurePosixPath(member.name).parts
                inside = PurePosixPath(*parts[1:]) if len(parts) > 1 else PurePosixPath()
                if inside == wanted or wanted not in inside.parents:
                    continue
                relative = inside.relative_to(wanted)
                if ".." in relative.parts or relative.is_absolute():
                    raise MarketError("The archive has a path that leaves the module's folder.")
                destination = staging / relative
                if member.isdir():
                    destination.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    handle = archive.extractfile(member)
                    destination.write_bytes(handle.read() if handle else b"")
                    found += 1
                # links, devices and the like are skipped
        if not (staging / "__init__.py").is_file() or not (staging / MANIFEST).is_file():
            raise MarketError(f"The module has no __init__.py or {MANIFEST}.")
        (staging / INSTALLED).write_text(json.dumps(source, indent=2), encoding="utf-8")
        final = target / key
        if final.exists():
            shutil.rmtree(final)
        shutil.move(str(staging), str(final))


async def async_install(hass: HomeAssistant, repo: str, key: str, ref: str) -> dict[str, Any]:
    """Download that release and put the module in place. Returns where it came from."""
    repo = repo_name(repo)
    if not KEY.match(key):
        raise MarketError("That is not a module name.")
    from . import MODULE_KEYS
    if key in MODULE_KEYS:
        raise MarketError(f"{key} is built into GLaDOS already.")
    session = async_get_clientsession(hass)
    try:
        async with session.get(TARBALL.format(repo=repo, ref=ref), timeout=TIMEOUT) as resp:
            if resp.status >= 400:
                raise MarketError(f"GitHub answered {resp.status} for the download.")
            blob = b""
            async for chunk in resp.content.iter_chunked(65536):
                blob += chunk
                if len(blob) > MAX_DOWNLOAD:
                    raise MarketError("The download is larger than 20 MB.")
    except (aiohttp.ClientError, TimeoutError) as err:
        raise MarketError(f"The download failed: {err}") from err
    source = {"repo": repo, "ref": ref, "sha256": hashlib.sha256(blob).hexdigest(),
              "installed": dt_util.now().isoformat()}
    root = folder(hass)
    await hass.async_add_executor_job(lambda: root.mkdir(parents=True, exist_ok=True))
    try:
        await hass.async_add_executor_job(_unpack, blob, key, root, source)
    except (tarfile.TarError, OSError) as err:
        raise MarketError(f"The download could not be unpacked: {err}") from err
    _LOGGER.warning("GLaDOS module %s installed from %s at %s", key, repo, ref)
    return source


async def async_remove(hass: HomeAssistant, key: str) -> None:
    if not KEY.match(key):
        raise MarketError("That is not a module name.")
    path = folder(hass) / key
    if not await hass.async_add_executor_job(path.is_dir):
        raise MarketError(f"{key} is not installed.")
    await hass.async_add_executor_job(shutil.rmtree, path)
    _LOGGER.warning("GLaDOS module %s removed", key)
