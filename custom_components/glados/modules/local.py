"""Modules from /config/glados_modules: your own, or installed from the marketplace.

Each module is a folder `/config/glados_modules/<key>/` with:

- `glados_module.json`: {"name": ..., "what": one line, "version": ..., "requirements": [...]}
- `__init__.py`: `addon(hass)` returning an Addon (see docs/ADDONS.md), and optionally
  `available(hass)`, True when what it reads is in the house.

She loads them when she starts, next to the built-in ones, with the same switches. A
module that fails to load or to start is left out and shown as broken on her page,
with the reason; it never stops her or another module.
"""

from __future__ import annotations

import importlib.util
import json
import logging
from pathlib import Path
import re
import sys
from types import ModuleType
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util.hass_dict import HassKey

_LOGGER = logging.getLogger(__name__)

FOLDER = "glados_modules"
MANIFEST = "glados_module.json"
INSTALLED = ".installed.json"  # written by the marketplace: where it came from
KEY = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
ERRORS: HassKey[dict[str, str]] = HassKey("glados_module_errors")
LOADED: HassKey[dict[str, dict[str, Any]]] = HassKey("glados_local_modules")


def folder(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(FOLDER))


def read_manifest(path: Path) -> dict[str, Any]:
    data = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{MANIFEST} is not an object")
    installed = path / INSTALLED
    image = _image(path, str(data.get("image") or ""))
    return {**data, "key": path.name, "image_data": image,
            "source": json.loads(installed.read_text(encoding="utf-8")) if installed.exists() else None}


IMAGE_MAX = 30_000  # bytes: an icon, not a photo


def _image(path: Path, name: str) -> str:
    """The module's own icon as a data URL, shown as an image (never as live markup)."""
    import base64
    if not re.fullmatch(r"[a-z0-9_-]{1,40}\.(svg|png)", name):
        return ""
    file = path / name
    if not file.is_file() or file.stat().st_size > IMAGE_MAX:
        return ""
    kind = "image/svg+xml" if name.endswith(".svg") else "image/png"
    return f"data:{kind};base64,{base64.b64encode(file.read_bytes()).decode()}"


def scan(root: Path) -> list[tuple[Path, dict[str, Any] | None, str]]:
    """Every module folder: (path, manifest or None, the problem). Runs in the executor."""
    found = []
    if not root.is_dir():
        return found
    for path in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
        if not KEY.match(path.name):
            found.append((path, None, "the folder name may only have a-z, 0-9 and _"))
            continue
        if not (path / "__init__.py").is_file() or not (path / MANIFEST).is_file():
            found.append((path, None, f"needs __init__.py and {MANIFEST}"))
            continue
        try:
            found.append((path, read_manifest(path), ""))
        except (OSError, ValueError) as err:
            found.append((path, None, f"{MANIFEST}: {err}"))
    return found


def _version() -> str:
    return json.loads((Path(__file__).parent.parent / "manifest.json").read_text(encoding="utf-8"))["version"]


def _older(have: str, need: str) -> bool:
    def parts(v: str) -> tuple[int, ...]:
        return tuple(int(x) for x in re.findall(r"\d+", v)[:3])
    try:
        return parts(have) < parts(need)
    except ValueError:
        return False


def _import(path: Path) -> ModuleType:
    """Import the folder as glados_modules.<key>. Runs in the executor."""
    name = f"{FOLDER}.{path.name}"
    if FOLDER not in sys.modules:
        package = ModuleType(FOLDER)
        package.__path__ = [str(path.parent)]
        sys.modules[FOLDER] = package
    for loaded in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
        del sys.modules[loaded]  # a reload after an update picks up the new code
    spec = importlib.util.spec_from_file_location(
        name, path / "__init__.py", submodule_search_locations=[str(path)])
    if spec is None or spec.loader is None:
        raise ImportError("cannot be imported")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    if not callable(getattr(module, "addon", None)):
        raise ImportError("has no addon(hass) function")
    return module


async def async_load(hass: HomeAssistant, taken: set[str]) -> list[Any]:
    """The local modules as Module entries; problems go to ERRORS, never up."""
    from . import Module  # the registry imports this file; asked late

    errors = hass.data.setdefault(ERRORS, {})
    errors.clear()
    loaded = hass.data.setdefault(LOADED, {})
    loaded.clear()
    modules = []
    have = await hass.async_add_executor_job(_version)
    for path, manifest, problem in await hass.async_add_executor_job(scan, folder(hass)):
        key = path.name
        if problem:
            errors[key] = problem
            continue
        if (needed := str(manifest.get("glados") or "")) and _older(have, needed):
            errors[key] = f"needs GLaDOS {needed} or newer; update GLaDOS first"
            continue
        if key in taken:
            errors[f"{key} (in {FOLDER})"] = "has the same name as a built-in module; rename the folder"
            continue
        if requirements := [r for r in manifest.get("requirements") or [] if isinstance(r, str)]:
            try:
                from homeassistant.requirements import async_process_requirements
                await async_process_requirements(hass, f"glados module {key}", requirements)
            except Exception as err:  # noqa: BLE001
                errors[key] = f"its requirements could not be installed: {err}"
                continue
        try:
            code = await hass.async_add_executor_job(_import, path)
        except BaseException as err:  # noqa: BLE001 - someone else's code: anything can happen
            if isinstance(err, (KeyboardInterrupt, SystemExit)):
                raise
            _LOGGER.exception("GLaDOS module %s failed to load", key)
            errors[key] = f"failed to load: {err}"
            continue
        loaded[key] = manifest

        def available(hass: HomeAssistant, code: ModuleType = code, key: str = key) -> bool:
            check = getattr(code, "available", None)
            try:
                return bool(check(hass)) if callable(check) else True
            except Exception as err:  # noqa: BLE001
                hass.data.setdefault(ERRORS, {})[key] = f"available() failed: {err}"
                return False

        def addon(hass: HomeAssistant, code: ModuleType = code, key: str = key) -> Any:
            made = code.addon(hass)
            if getattr(made, "domain", key) != key:
                made = type(made)(**{**made.__dict__, "domain": key})  # one key: the folder's
            return made

        modules.append(Module(key, str(manifest.get("name") or key), str(manifest.get("what") or ""),
                              available, addon))
    return modules
