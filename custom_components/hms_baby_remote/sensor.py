"""Sensors: every `sensor` entity the tracker describes."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import BabyRemoteCoordinator
from .entity import BabyRemoteEntity, setup_component


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    setup_component(entry, async_add_entities, "sensor", BabyRemoteSensor)


def _enum(cls, value):
    try:
        return cls(value) if value else None
    except ValueError:
        return None


class BabyRemoteSensor(BabyRemoteEntity, SensorEntity):
    def __init__(self, coordinator: BabyRemoteCoordinator, uid: str) -> None:
        super().__init__(coordinator, uid)
        desc = self.desc
        self._attr_native_unit_of_measurement = desc.get("unit") or None
        self._attr_device_class = _enum(SensorDeviceClass, desc.get("device_class"))
        self._attr_state_class = _enum(SensorStateClass, desc.get("state_class"))

    @property
    def native_value(self) -> Any:
        value = self.desc.get("state")
        if value in (None, "", "unknown", "None"):
            return None
        # Home Assistant wants a datetime with a zone for a timestamp; MQTT
        # parses the text for its entities, so do we.
        if self._attr_device_class is SensorDeviceClass.TIMESTAMP:
            parsed = dt_util.parse_datetime(str(value))
            if parsed is None:
                return None
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt_util.UTC)
        if self._attr_state_class is not None or self._attr_native_unit_of_measurement:
            try:
                return float(value)
            except (TypeError, ValueError):
                return None
        return value
