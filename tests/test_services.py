"""Services call the tracker's own routes."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hms_baby_remote.api import BabyRemoteError
from custom_components.hms_baby_remote.const import DOMAIN

from .conftest import SERVER_ID


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=SERVER_ID, data={"url": "http://x:8099"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.parametrize(
    ("service", "data", "expected"),
    [
        ("log_event", {"event_type": "temperature", "value": 37.2, "value_unit": "°C",
                       "note": "", "logged_at": "2026-12-05 08:00:00"},
         ("/api/event", {"event_type": "temperature", "value": 37.2, "value_unit": "°C",
                         "logged_at": "2026-12-05T08:00:00"}, None)),
        ("log_event", {"event_type": "feed", "event_subtype": "bottle"},
         ("/api/event", {"event_type": "feed", "event_subtype": "bottle"}, None)),
        ("add_note", {"message": "Slept well"}, ("/api/note", {"message": "Slept well"}, None)),
        ("generate_summary", {}, ("/api/summary", None, None)),
        ("reminder_log", {"reminder_id": 2}, ("/api/reminders/2/log", None, None)),
        ("reminder_snooze", {"reminder_id": 2}, ("/api/reminders/2/snooze", None, {"minutes": 15})),
        ("supply_adjust", {"supply_id": 4, "delta": -2}, ("/api/supplies/4/adjust", {"delta": -2.0}, None)),
        ("supply_adjust", {"supply_id": 4, "set": 30}, ("/api/supplies/4/adjust", {"set": 30.0}, None)),
        ("supply_refill", {"supply_id": 4}, ("/api/supplies/4/refill", {}, None)),
        ("supply_refill", {"supply_id": 4, "quantity": 80}, ("/api/supplies/4/refill", {"quantity": 80.0}, None)),
        ("checklist_reset", {}, ("/api/checklist/reset", None, None)),
    ],
)
async def test_service_calls_its_route(hass: HomeAssistant, fake_tracker, service, data, expected) -> None:
    await _setup(hass)
    await hass.services.async_call(DOMAIN, service, data, blocking=True)
    assert fake_tracker.posts == [expected]


async def test_a_service_can_return_the_answer(hass: HomeAssistant, fake_tracker) -> None:
    await _setup(hass)
    fake_tracker.answer = {"ok": True, "summary": {"text": "A calm day."}}
    result = await hass.services.async_call(DOMAIN, "generate_summary", {}, blocking=True, return_response=True)
    assert result["summary"]["text"] == "A calm day."
    fake_tracker.answer = [1, 2]
    assert await hass.services.async_call(
        DOMAIN, "checklist_reset", {}, blocking=True, return_response=True
    ) == {"result": [1, 2]}


async def test_adjust_needs_delta_or_set(hass: HomeAssistant, fake_tracker) -> None:
    await _setup(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "supply_adjust", {"supply_id": 4}, blocking=True)


async def test_a_named_entry(hass: HomeAssistant, fake_tracker) -> None:
    entry = await _setup(hass)
    await hass.services.async_call(DOMAIN, "checklist_reset", {"config_entry_id": entry.entry_id}, blocking=True)
    assert fake_tracker.posts == [("/api/checklist/reset", None, None)]
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "checklist_reset", {"config_entry_id": "nope"}, blocking=True)


async def test_no_tracker_set_up(hass: HomeAssistant) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, DOMAIN, {})
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "checklist_reset", {}, blocking=True)


async def test_tracker_error_is_shown(hass: HomeAssistant, fake_tracker) -> None:
    await _setup(hass)
    fake_tracker.post_error = BabyRemoteError("answered 429: cap")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "generate_summary", {}, blocking=True)
