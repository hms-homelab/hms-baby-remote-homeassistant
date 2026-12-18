"""D4: the integration takes the tracker over from MQTT discovery, keeping its entity ids."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.instance_id import async_get as async_get_instance_id
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hms_baby_remote.api import (
    BabyRemoteBrokerAway,
    BabyRemoteError,
    BabyRemoteOwnedElsewhere,
)
from custom_components.hms_baby_remote.const import DOMAIN

from .conftest import SERVER_ID

FEEDS = "baby_feeds_today"


def _entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=SERVER_ID, data={"url": "http://x:8099"})
    entry.add_to_hass(hass)
    return entry


async def test_setup_claims_the_tracker(hass: HomeAssistant, fake_tracker) -> None:
    hass.config.location_name = "Home"
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert fake_tracker.claims == [(await async_get_instance_id(hass), "Home")]


async def test_mqtt_entities_are_taken_over_with_their_entity_ids(hass: HomeAssistant, fake_tracker) -> None:
    registry = er.async_get(hass)
    # As MQTT discovery left them: same unique ids, their own entity ids, one device.
    mqtt_entry = MockConfigEntry(domain="mqtt")
    mqtt_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=mqtt_entry.entry_id, identifiers={("mqtt", "baby_tracker")}
    )
    registry.async_get_or_create("sensor", "mqtt", FEEDS, suggested_object_id="baby_tracker_feeds_today",
                                 device_id=device.id, config_entry=mqtt_entry)
    registry.async_get_or_create("button", "mqtt", "baby_btn_breast",
                                 suggested_object_id="baby_tracker_breast",
                                 device_id=device.id, config_entry=mqtt_entry)
    removed_by_us: list[str] = []
    real_remove = registry.async_remove

    def mqtt_lets_go() -> None:
        # The MQTT integration removing its own entities once discovery is cleared.
        for ent in er.async_entries_for_config_entry(registry, mqtt_entry.entry_id):
            real_remove(ent.entity_id)

    fake_tracker.on_claim = mqtt_lets_go
    entry = _entry(hass)
    with patch.object(registry, "async_remove", side_effect=lambda e: removed_by_us.append(e)):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert removed_by_us == [], "only the MQTT integration removes MQTT's entries"
    assert registry.async_get_entity_id("sensor", "mqtt", FEEDS) is None
    assert registry.async_get_entity_id("sensor", DOMAIN, FEEDS) == "sensor.baby_tracker_feeds_today"
    assert registry.async_get_entity_id("button", DOMAIN, "baby_btn_breast") == "button.baby_tracker_breast"
    assert hass.states.get("sensor.baby_tracker_feeds_today").state == "7"
    # the MQTT device is the MQTT integration's to remove, not ours
    assert dr.async_get(hass).async_get(device.id) is not None


async def test_mqtt_letting_go_late_is_waited_for(hass: HomeAssistant, fake_tracker) -> None:
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", "mqtt", FEEDS, suggested_object_id="baby_tracker_feeds_today")

    async def later() -> None:
        await asyncio.sleep(0.05)
        registry.async_remove("sensor.baby_tracker_feeds_today")

    fake_tracker.on_claim = lambda: hass.async_create_task(later())
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("sensor", DOMAIN, FEEDS) == "sensor.baby_tracker_feeds_today"


def _live_mqtt_entity(hass: HomeAssistant, object_id: str) -> str:
    """An MQTT entity as a running Home Assistant has it: registered AND with a
    state, which goes only once the registry's removal event reaches it."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_or_create("sensor", "mqtt", FEEDS, suggested_object_id=object_id).entity_id
    hass.states.async_set(entity_id, "6")

    async def remove_later() -> None:
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        hass.states.async_remove(entity_id)

    @callback
    def on_registry(event) -> None:
        if event.data["action"] == "remove" and event.data["entity_id"] == entity_id:
            hass.async_create_task(remove_later())

    hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, on_registry)
    return entity_id


async def test_a_live_mqtt_entity_keeps_its_entity_id(hass: HomeAssistant, fake_tracker) -> None:
    entity_id = _live_mqtt_entity(hass, "baby_tracker_feeds_today")
    fake_tracker.on_claim = lambda: er.async_get(hass).async_remove(entity_id)
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, FEEDS) == entity_id
    assert hass.states.get("sensor.baby_tracker_feeds_today_2") is None
    assert hass.states.get(entity_id).state == "7"


async def test_an_mqtt_state_that_never_goes_leaves_ours_its_own_id(
    hass: HomeAssistant, fake_tracker, caplog
) -> None:
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", "mqtt", FEEDS, suggested_object_id="baby_tracker_feeds_today")
    hass.states.async_set("sensor.baby_tracker_feeds_today", "6")
    entry = _entry(hass)
    with patch("custom_components.hms_baby_remote.MQTT_HANDOVER_WAIT", 0.05):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert registry.async_get_entity_id("sensor", DOMAIN, FEEDS) == "sensor.baby_tracker_feeds_today_2"
    assert "sensor.baby_tracker_feeds_today" in caplog.text
    # left as MQTT has it
    assert registry.async_get_entity_id("sensor", "mqtt", FEEDS) == "sensor.baby_tracker_feeds_today"


async def test_another_home_assistant_owns_it(hass: HomeAssistant, fake_tracker) -> None:
    fake_tracker.claim_error = BabyRemoteOwnedElsewhere("Cabin", "Already set up in Cabin")
    entry = _entry(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_broker_away_retries_later(hass: HomeAssistant, fake_tracker) -> None:
    fake_tracker.claim_error = BabyRemoteBrokerAway("The MQTT broker is not reachable.")
    entry = _entry(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_no_snapshot_retries_later(hass: HomeAssistant) -> None:
    async def never(self, hello):
        await asyncio.sleep(3600)
        yield {}

    with (
        patch("custom_components.hms_baby_remote.api.BabyRemoteClient.watch", never),
        patch("custom_components.hms_baby_remote.coordinator.BabyRemoteCoordinator.async_start",
              side_effect=BabyRemoteError("no snapshot")),
    ):
        entry = _entry(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_removing_the_integration_gives_the_tracker_back(hass: HomeAssistant, fake_tracker) -> None:
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert fake_tracker.releases == [await async_get_instance_id(hass)]


async def test_mqtt_gets_the_entity_ids_back_on_removal(hass: HomeAssistant, fake_tracker) -> None:
    """Found on a real Home Assistant (2026-12-05): the tracker republishes MQTT
    discovery the moment it is released, while Home Assistant still holds this
    integration's registry entries, so the first MQTT entities came back as
    sensor.baby_tracker_feeds_today_2 and lost their history."""
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", "mqtt", FEEDS, suggested_object_id="baby_tracker_feeds_today")
    fake_tracker.on_claim = lambda: registry.async_remove("sensor.baby_tracker_feeds_today")
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("sensor", DOMAIN, FEEDS) == "sensor.baby_tracker_feeds_today"

    async def release_and_rediscover(ha_id):
        # what MQTT discovery does when the tracker republishes its configs
        registry.async_get_or_create("sensor", "mqtt", FEEDS, suggested_object_id="baby_tracker_feeds_today")

    fake_tracker.release = release_and_rediscover
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("sensor", "mqtt", FEEDS) == "sensor.baby_tracker_feeds_today"


async def test_a_failed_release_is_logged(hass: HomeAssistant, fake_tracker, caplog) -> None:
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    async def fail(ha_id):
        raise BabyRemoteError("down")

    fake_tracker.release = fail
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert "Could not give the Baby Tracker back to MQTT" in caplog.text
