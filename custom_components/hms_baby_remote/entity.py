"""The base entity: built from one entity description in the tracker's snapshot."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import BabyRemoteCoordinator


def device_info(coordinator: BabyRemoteCoordinator, device_id: str | None) -> DeviceInfo | None:
    """Points an entity at its device; the devices themselves are registered by
    async_sync_devices (in __init__)."""
    if not device_id or device_id not in coordinator.snapshot.devices:
        return None
    return DeviceInfo(identifiers={(DOMAIN, device_id)})


def setup_component(
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    component: str,
    make: Callable[[BabyRemoteCoordinator, str], Entity],
) -> None:
    """Add an entity for every `component` entity the tracker describes, now and
    whenever a later snapshot describes a new one."""
    coordinator: BabyRemoteCoordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = [
            uid
            for uid, e in coordinator.snapshot.entities.items()
            if e.get("component") == component and uid not in known
        ]
        known.update(new)
        if new:
            async_add_entities(make(coordinator, uid) for uid in new)

    add_new()
    entry.async_on_unload(coordinator.async_add_snapshot_listener(add_new))


class BabyRemoteEntity(Entity):
    """Mirrors one entity the tracker describes; pushed, never polled."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, coordinator: BabyRemoteCoordinator, uid: str) -> None:
        self.coordinator = coordinator
        self._uid = uid
        desc = self.desc
        self._attr_unique_id = uid
        self._attr_name = desc.get("name")
        self._attr_icon = desc.get("icon")
        cat = desc.get("entity_category")
        self._attr_entity_category = EntityCategory(cat) if cat in ("config", "diagnostic") else None
        self._attr_device_info = device_info(coordinator, desc.get("device"))

    @property
    def desc(self) -> dict[str, Any]:
        return self.coordinator.snapshot.entities.get(self._uid, {})

    @property
    def available(self) -> bool:
        return self.coordinator.connected and self._uid in self.coordinator.snapshot.entities

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            self.coordinator.async_add_entity_listener(self._uid, self.async_write_ha_state)
        )
