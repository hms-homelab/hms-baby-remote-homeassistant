"""The config flow: typed URL, too-old tracker, unreachable tracker, add-on discovery."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from custom_components.hms_baby_remote.api import BabyRemoteError, BabyRemoteUnsupported
from custom_components.hms_baby_remote.const import DOMAIN

from .conftest import INFO, SERVER_ID

PROBE = "custom_components.hms_baby_remote.api.BabyRemoteClient.server_info"
SETUP = "custom_components.hms_baby_remote.async_setup_entry"

ADDON = HassioServiceInfo(
    config={"host": "5029f57b-baby-tracker", "port": 8099, "addon": "Baby Tracker"},
    name="Baby Tracker", slug="5029f57b_baby_tracker", uuid="1234",
)


async def test_user_url_creates_entry(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch(PROBE, return_value=INFO), patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"url": "192.0.2.20:8099/"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"url": "http://192.0.2.20:8099"}
    assert result["result"].unique_id == SERVER_ID


async def test_user_url_too_old(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(PROBE, side_effect=BabyRemoteUnsupported("old")):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"url": "http://192.0.2.20:8099"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unsupported"}


async def test_user_url_unreachable(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(PROBE, side_effect=BabyRemoteError("down")):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"url": "http://192.0.2.20:8099"})
    assert result["errors"] == {"base": "cannot_connect"}


async def test_addon_discovery_asks_then_creates(hass: HomeAssistant) -> None:
    with patch(PROBE, return_value=INFO):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_HASSIO}, data=ADDON
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"url": "http://5029f57b-baby-tracker:8099"}


async def test_addon_discovery_of_an_old_tracker_aborts(hass: HomeAssistant) -> None:
    with patch(PROBE, side_effect=BabyRemoteUnsupported("old")):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_HASSIO}, data=ADDON
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unsupported"


async def test_addon_discovery_without_a_host_aborts(hass: HomeAssistant) -> None:
    info = HassioServiceInfo(config={"port": 8099}, name="Baby Tracker", slug="x", uuid="1")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_HASSIO}, data=info
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"
