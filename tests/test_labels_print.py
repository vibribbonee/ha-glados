"""Label printing: text, today's date, the date with text under it."""

from __future__ import annotations

from datetime import date

from homeassistant.config_entries import ConfigEntryState

from custom_components.glados.labels_print import label_text

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from .conftest import Home
from .test_tools_more import _api, _call


def test_the_date_goes_first() -> None:
    day = date(2026, 12, 6)
    assert label_text("Spices") == "Spices"
    assert label_text(date=True, today=day) == "06-12-2026"
    assert label_text("Soup", True, today=day) == "06-12-2026\nSoup"


async def test_print_and_ask_which(home: Home) -> None:
    hass = home.hass
    ql = MockConfigEntry(domain="brother_label_printer", title="QL-710W at 192.168.0.167", entry_id="ql")
    ql.add_to_hass(hass)
    ql.mock_state(hass, ConfigEntryState.LOADED)
    api = await _api(home)
    printed = async_mock_service(hass, "brother_label_printer", "print_label")
    result = await _call(api, "print_label", text="Soup", date=True)
    assert printed[-1].data["config_entry_id"] == "ql"
    assert printed[-1].data["text"].endswith("\nSoup") and result.data["on"].startswith("QL-710W")
    pt = MockConfigEntry(domain="brother_label_printer", title="PT-E550W at 192.168.0.175", entry_id="pt")
    pt.add_to_hass(hass)
    pt.mock_state(hass, ConfigEntryState.LOADED)
    result = await _call(api, "print_label", text="Spices")
    assert len(result.data["which"]) == 2
    await _call(api, "print_label", text="Spices", printer="the PT tape printer")
    assert printed[-1].data["config_entry_id"] == "pt"
    ql.mock_state(hass, ConfigEntryState.NOT_LOADED)
    pt.mock_state(hass, ConfigEntryState.NOT_LOADED)
