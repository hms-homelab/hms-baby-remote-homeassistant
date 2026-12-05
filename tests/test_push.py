"""Entities come from the snapshot, states from pushed frames, buttons log events."""

from __future__ import annotations

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.loader import async_get_integration
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events

from custom_components.hms_baby_remote.api import BabyRemoteError
from custom_components.hms_baby_remote.const import DOMAIN, EVENT_ALERT, EVENT_LOGGED

from .conftest import SERVER_ID, SNAPSHOT


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=SERVER_ID, data={"url": "http://x:8099"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _eid(hass: HomeAssistant, platform: str, uid: str) -> str:
    eid = er.async_get(hass).async_get_entity_id(platform, DOMAIN, uid)
    assert eid, uid
    return eid


async def test_snapshot_creates_entities_and_the_device(hass: HomeAssistant, fake_tracker) -> None:
    entry = await _setup(hass)
    assert hass.states.get(_eid(hass, "sensor", "baby_feeds_today")).state == "7"
    assert hass.states.get(_eid(hass, "sensor", "baby_last_feed")).state == "2026-12-05T18:00:00+00:00"
    sleeping = hass.states.get(_eid(hass, "binary_sensor", "baby_sleeping"))
    assert sleeping.state == STATE_OFF and sleeping.attributes["device_class"] == "occupancy"
    assert hass.states.get(_eid(hass, "button", "baby_btn_breast"))
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "baby_tracker"), entry.entry_id)
    assert device and device.manufacturer == "Smart Home Maestro" and device.sw_version == "2026.6.0"


async def test_pushed_state_frames_update_entities(hass: HomeAssistant, fake_tracker) -> None:
    await _setup(hass)
    fake_tracker.queue.put_nowait({"t": "state", "uid": "baby_feeds_today", "state": "8"})
    fake_tracker.queue.put_nowait({"t": "state", "uid": "baby_sleeping", "state": "ON"})
    fake_tracker.queue.put_nowait({"t": "state", "uid": "baby_last_feed", "state": None})
    fake_tracker.queue.put_nowait({"t": "state", "uid": "nobody", "state": "1"})
    await hass.async_block_till_done()
    assert hass.states.get(_eid(hass, "sensor", "baby_feeds_today")).state == "8"
    assert hass.states.get(_eid(hass, "binary_sensor", "baby_sleeping")).state == STATE_ON
    assert hass.states.get(_eid(hass, "sensor", "baby_last_feed")).state == "unknown"


async def test_events_and_alerts_become_home_assistant_events(hass: HomeAssistant, fake_tracker) -> None:
    logged = async_capture_events(hass, EVENT_LOGGED)
    alerts = async_capture_events(hass, EVENT_ALERT)
    await _setup(hass)
    fake_tracker.queue.put_nowait({"t": "event", "data": {"id": 9, "event_type": "feed",
                                                         "event_subtype": "breast", "source": "api"}})
    fake_tracker.queue.put_nowait({"t": "alert", "data": {"kind": "fever", "title": "Fever",
                                                         "message": "38.6 °C"}})
    await hass.async_block_till_done()
    assert logged[0].data == {"id": 9, "event_type": "feed", "event_subtype": "breast", "source": "api"}
    assert alerts[0].data["kind"] == "fever"


async def test_new_entity_in_a_later_snapshot_is_added(hass: HomeAssistant, fake_tracker) -> None:
    await _setup(hass)
    later = {**SNAPSHOT, "entities": SNAPSHOT["entities"] + [
        {"uid": "baby_summary", "component": "sensor", "name": "Daily Summary",
         "device": "baby_tracker", "icon": "mdi:robot-happy-outline", "state": "A calm day."},
    ]}
    fake_tracker.queue.put_nowait(later)
    await hass.async_block_till_done()
    summary = hass.states.get(_eid(hass, "sensor", "baby_summary"))
    assert summary.state == "A calm day." and summary.attributes["icon"] == "mdi:robot-happy-outline"


async def test_button_logs_its_event(hass: HomeAssistant, fake_tracker) -> None:
    await _setup(hass)
    eid = _eid(hass, "button", "baby_btn_breast")
    await hass.services.async_call("button", "press", {"entity_id": eid}, blocking=True)
    assert fake_tracker.posts == [("/api/event", {"event_type": "feed", "event_subtype": "breast"}, None)]


async def test_button_error_is_shown(hass: HomeAssistant, fake_tracker) -> None:
    await _setup(hass)
    fake_tracker.post_error = BabyRemoteError("down")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "button", "press", {"entity_id": _eid(hass, "button", "baby_btn_breast")}, blocking=True
        )


async def test_a_dropped_link_makes_entities_unavailable(hass: HomeAssistant, fake_tracker) -> None:
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    coordinator.connected = False
    coordinator._notify_all()
    await hass.async_block_till_done()
    assert hass.states.get(_eid(hass, "sensor", "baby_feeds_today")).state == STATE_UNAVAILABLE


async def test_hello_names_this_home_assistant(hass: HomeAssistant, fake_tracker) -> None:
    await _setup(hass)
    from homeassistant.helpers.instance_id import async_get as async_get_instance_id
    version = (await async_get_integration(hass, DOMAIN)).version
    assert fake_tracker.hellos == [{"ha_id": await async_get_instance_id(hass), "version": str(version)}]


async def test_unload(hass: HomeAssistant, fake_tracker) -> None:
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
