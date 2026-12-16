"""Her page stays in the sidebar through a reload, so an open page isn't sent to the
default dashboard; a new version replaces it, and switching it off removes it."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.components import frontend

from custom_components.glados import panel


async def test_page_survives_a_reload(hass) -> None:
    hass.http = SimpleNamespace(async_register_static_paths=AsyncMock())
    hass.config.components.add("frontend")
    panels = hass.data.setdefault(frontend.DATA_PANELS, {})
    added = []

    async def register(hass, **kw):
        added.append(kw["config"]["version"])
        panels[panel.URL_PATH] = SimpleNamespace(config={**kw["config"], "_panel_custom": {}})

    removed = []

    def remove(hass, path, **kw):
        removed.append(path)
        panels.pop(path, None)

    with patch("homeassistant.components.panel_custom.async_register_panel", register), \
            patch.object(frontend, "async_remove_panel", remove):
        assert await panel.async_setup_panel(hass, {})
        assert await panel.async_setup_panel(hass, {})  # a reload
        assert len(added) == 1 and not removed  # never gone, so the page stays where it is
        panels[panel.URL_PATH].config["version"] = "0.0.1"  # an update
        assert await panel.async_setup_panel(hass, {})
        assert len(added) == 2 and removed == [panel.URL_PATH]
        panel.async_remove_panel(hass)
        assert panel.URL_PATH not in panels
