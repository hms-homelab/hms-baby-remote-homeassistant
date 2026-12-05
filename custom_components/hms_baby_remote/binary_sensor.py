"""Binary sensors: every `binary_sensor` entity the tracker describes."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import BabyRemoteCoordinator
from .entity import BabyRemoteEntity, setup_component


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    setup_component(entry, async_add_entities, "binary_sensor", BabyRemoteBinarySensor)


class BabyRemoteBinarySensor(BabyRemoteEntity, BinarySensorEntity):
    def __init__(self, coordinator: BabyRemoteCoordinator, uid: str) -> None:
        super().__init__(coordinator, uid)
        try:
            self._attr_device_class = BinarySensorDeviceClass(self.desc.get("device_class"))
        except ValueError:
            self._attr_device_class = None

    @property
    def is_on(self) -> bool | None:
        state = self.desc.get("state")
        if state is None:
            return None
        if str(state) == str(self.desc.get("on", "ON")):
            return True
        if str(state) == str(self.desc.get("off", "OFF")):
            return False
        return None
