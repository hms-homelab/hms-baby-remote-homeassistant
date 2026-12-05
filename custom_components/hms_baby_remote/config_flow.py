"""Config flow: a typed URL, or the add-on's own announcement (SDD-013 D5)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .api import BabyRemoteClient, BabyRemoteError, BabyRemoteUnsupported, ServerInfo, normalize_url
from .const import CONF_URL, DEFAULT_PORT, DOMAIN


class BabyRemoteConfigFlow(ConfigFlow, domain=DOMAIN):
    """One config entry per Baby Tracker."""

    VERSION = 1

    def __init__(self) -> None:
        self._url: str | None = None
        self._info: ServerInfo | None = None

    async def _probe(self, url: str) -> tuple[ServerInfo | None, str | None]:
        client = BabyRemoteClient(async_get_clientsession(self.hass), url)
        try:
            return await client.server_info(), None
        except BabyRemoteUnsupported:
            return None, "unsupported"
        except BabyRemoteError:
            return None, "cannot_connect"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A URL typed by hand (the standalone image, or the add-on's mapped port)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = normalize_url(user_input[CONF_URL])
            info, error = await self._probe(url)
            if info:
                await self.async_set_unique_id(info.server_id)
                self._abort_if_unique_id_configured(updates={CONF_URL: url})
                return self.async_create_entry(title=info.name, data={CONF_URL: url})
            errors["base"] = error or "cannot_connect"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_URL, default=f"http://homeassistant.local:{DEFAULT_PORT}"): str}
            ),
            errors=errors,
        )

    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        """The Baby Tracker add-on announced itself through the Supervisor."""
        host = discovery_info.config.get("host")
        port = discovery_info.config.get("port", DEFAULT_PORT)
        if not host:
            return self.async_abort(reason="cannot_connect")
        url = f"http://{host}:{port}"
        info, error = await self._probe(url)
        if not info:
            return self.async_abort(reason=error or "cannot_connect")
        await self.async_set_unique_id(info.server_id)
        self._abort_if_unique_id_configured(updates={CONF_URL: url})
        self._url, self._info = url, info
        self.context["title_placeholders"] = {"name": info.name}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask once before adding a tracker that was found."""
        assert self._url and self._info
        if user_input is not None:
            return self.async_create_entry(title=self._info.name, data={CONF_URL: self._url})
        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={"name": self._info.name, "url": self._url},
        )
