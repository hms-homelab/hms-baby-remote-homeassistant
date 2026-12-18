"""HMS Baby Remote: a Baby Tracker's entities, buttons, events and services, pushed (SDD-013)."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.instance_id import async_get as async_get_instance_id
from homeassistant.helpers.typing import ConfigType

from .api import BabyRemoteBrokerAway, BabyRemoteClient, BabyRemoteError, BabyRemoteOwnedElsewhere
from .const import CONF_URL, DOMAIN
from .coordinator import BabyRemoteCoordinator
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# How long a taken-over MQTT entity gets to drop its state (seconds).
MQTT_HANDOVER_WAIT = 30.0

type BabyRemoteConfigEntry = ConfigEntry[BabyRemoteCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """The services, once for the integration (they name the tracker they act on)."""
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: BabyRemoteConfigEntry) -> bool:
    client = BabyRemoteClient(async_get_clientsession(hass), entry.data[CONF_URL])
    coordinator = BabyRemoteCoordinator(hass, client)
    try:
        await coordinator.async_start()
    except BabyRemoteError as err:
        raise ConfigEntryNotReady(str(err)) from err

    # D4: the integration replaces MQTT discovery for this tracker. The MQTT
    # entity ids are read BEFORE the claim (the claim makes the MQTT
    # integration remove them), then taken over, so history stays on the same
    # entities.
    mqtt_ids = mqtt_entity_ids(hass, coordinator)
    try:
        await client.claim(await async_get_instance_id(hass), hass.config.location_name or "Home Assistant")
    except BabyRemoteOwnedElsewhere as err:
        await coordinator.async_stop()
        raise ConfigEntryError(str(err)) from err
    except BabyRemoteError as err:  # the broker is away, or the tracker is
        await coordinator.async_stop()
        raise ConfigEntryNotReady(str(err)) from err
    await adopt_mqtt_entities(hass, entry, coordinator, mqtt_ids)

    entry.runtime_data = coordinator

    @callback
    def sync_devices() -> None:
        async_sync_devices(hass, entry, coordinator)

    sync_devices()
    entry.async_on_unload(coordinator.async_add_snapshot_listener(sync_devices))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BabyRemoteConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Removing the integration gives the tracker back to MQTT discovery.

    The entity ids are freed first. Home Assistant drops this entry's registry
    entries only after this hook returns, while the tracker republishes MQTT
    discovery the moment it is released, so MQTT would otherwise find every id
    still taken and register `_2` entities with no history.
    """
    registry = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(registry, entry.entry_id):
        registry.async_remove(ent.entity_id)
    client = BabyRemoteClient(async_get_clientsession(hass), entry.data[CONF_URL])
    try:
        await client.release(await async_get_instance_id(hass))
    except BabyRemoteError as err:
        _LOGGER.warning(
            "Could not give the Baby Tracker back to MQTT (%s). Restart the Baby Tracker "
            "once it is reachable, or call DELETE /api/ha/owner on it.", err
        )


@callback
def mqtt_entity_ids(hass: HomeAssistant, coordinator: BabyRemoteCoordinator) -> dict[str, str]:
    """unique_id -> entity_id of the MQTT entities the tracker describes."""
    registry = er.async_get(hass)
    found: dict[str, str] = {}
    for uid, ent in coordinator.snapshot.entities.items():
        domain = ent.get("component")
        if not domain:
            continue
        entity_id = registry.async_get_entity_id(domain, "mqtt", uid)
        if entity_id:
            found[uid] = entity_id
    return found


@callback
def mqtt_still_there(hass: HomeAssistant, mqtt_ids: dict[str, str]) -> set[str]:
    """The MQTT entities that still hold their registry entry or a state."""
    registry = er.async_get(hass)
    left: set[str] = set()
    for uid, entity_id in mqtt_ids.items():
        domain = entity_id.split(".", 1)[0]
        if registry.async_get_entity_id(domain, "mqtt", uid) or hass.states.get(entity_id) is not None:
            left.add(entity_id)
    return left


async def wait_mqtt_gone(hass: HomeAssistant, mqtt_ids: dict[str, str], limit: float) -> set[str]:
    """Wait until the MQTT integration has removed these entities by itself.

    Only reads: the claim makes the tracker clear its MQTT discovery, and the
    MQTT integration then removes its own registry entries and states. Returns
    the entity ids still there when the time is up.
    """
    if not mqtt_still_there(hass, mqtt_ids):
        return set()
    gone = asyncio.Event()

    @callback
    def check(_event: Event) -> None:
        if not mqtt_still_there(hass, mqtt_ids):
            gone.set()

    unsub_states = async_track_state_change_event(hass, list(mqtt_ids.values()), check)
    unsub_registry = hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, check)
    try:
        async with asyncio.timeout(limit):
            await gone.wait()
    except TimeoutError:
        pass
    finally:
        unsub_states()
        unsub_registry()
    return mqtt_still_there(hass, mqtt_ids)


async def adopt_mqtt_entities(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: BabyRemoteCoordinator, mqtt_ids: dict[str, str]
) -> None:
    """Register ours under the MQTT entities' ids, once MQTT has let them go.

    Recorder history and long-term statistics are keyed by entity id, so the
    history continues on the same entities. Nothing of the MQTT integration's
    is removed here (HACS review, hacs/default#15723): the claim makes the
    MQTT integration remove its own entities and device, and this waits for
    that. An id still taken after the wait falls back to a new id.
    """
    registry = er.async_get(hass)
    stuck = await wait_mqtt_gone(hass, mqtt_ids, MQTT_HANDOVER_WAIT) if mqtt_ids else set()
    if stuck:
        _LOGGER.warning(
            "These MQTT entities did not go away, so their HMS Baby Remote entities get new "
            "entity ids and start a new history: %s", ", ".join(sorted(stuck))
        )
    for uid, entity_id in mqtt_ids.items():
        domain, object_id = entity_id.split(".", 1)
        if registry.async_get_entity_id(domain, DOMAIN, uid):
            continue
        registry.async_get_or_create(
            domain, DOMAIN, uid, suggested_object_id=object_id, config_entry=entry
        )


@callback
def async_sync_devices(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: BabyRemoteCoordinator
) -> None:
    """Register the tracker's devices."""
    registry = dr.async_get(hass)
    for dev in coordinator.snapshot.devices.values():
        registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, dev["id"])},
            name=dev.get("name"),
            manufacturer=dev.get("manufacturer"),
            model=dev.get("model"),
            sw_version=dev.get("sw_version"),
        )
