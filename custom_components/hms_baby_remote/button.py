"""Buttons: every `button` entity the tracker describes; a press logs its event."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import BabyRemoteError
from .entity import BabyRemoteEntity, setup_component


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    setup_component(entry, async_add_entities, "button", BabyRemoteButton)


class BabyRemoteButton(BabyRemoteEntity, ButtonEntity):
    async def async_press(self) -> None:
        press = self.desc.get("press")
        if not press or not press.get("path"):
            raise HomeAssistantError("The Baby Tracker no longer offers this button")
        try:
            await self.coordinator.client.post(press["path"], press.get("body"))
        except BabyRemoteError as err:
            raise HomeAssistantError(str(err)) from err
