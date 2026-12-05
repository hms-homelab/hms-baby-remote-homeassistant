"""Services: what the Baby Tracker's web page can do, for automations and scripts.

Each one calls a route the tracker already serves. With one tracker set up
`config_entry_id` can be left out.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import BabyRemoteError
from .const import DOMAIN

ATTR_ENTRY = "config_entry_id"

BASE = {vol.Optional(ATTR_ENTRY): cv.string}


def _schema(fields: dict) -> vol.Schema:
    return vol.Schema({**BASE, **fields})


def _route(call: ServiceCall) -> tuple[str, dict[str, Any] | None, dict[str, Any] | None]:
    """The tracker route, body and query a service call becomes."""
    d = call.data
    name = call.service
    if name == "log_event":
        body = {"event_type": d["event_type"]}
        for key in ("event_subtype", "note", "value", "value_unit"):
            if d.get(key) not in (None, ""):
                body[key] = d[key]
        if d.get("logged_at"):
            body["logged_at"] = d["logged_at"].isoformat()
        return "/api/event", body, None
    if name == "add_note":
        return "/api/note", {"message": d["message"]}, None
    if name == "generate_summary":
        return "/api/summary", None, None
    if name == "reminder_log":
        return f"/api/reminders/{d['reminder_id']}/log", None, None
    if name == "reminder_snooze":
        return f"/api/reminders/{d['reminder_id']}/snooze", None, {"minutes": d["minutes"]}
    if name == "supply_adjust":
        if (d.get("delta") is None) == (d.get("set") is None):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="delta_or_set"
            )
        body = {"delta": d["delta"]} if d.get("delta") is not None else {"set": d["set"]}
        return f"/api/supplies/{d['supply_id']}/adjust", body, None
    if name == "supply_refill":
        body = {"quantity": d["quantity"]} if d.get("quantity") is not None else {}
        return f"/api/supplies/{d['supply_id']}/refill", body, None
    return "/api/checklist/reset", None, None  # checklist_reset


SCHEMAS: dict[str, vol.Schema] = {
    "log_event": _schema({
        vol.Required("event_type"): cv.string,
        vol.Optional("event_subtype"): cv.string,
        vol.Optional("note"): cv.string,
        vol.Optional("logged_at"): cv.datetime,
        vol.Optional("value"): vol.Coerce(float),
        vol.Optional("value_unit"): cv.string,
    }),
    "add_note": _schema({vol.Required("message"): cv.string}),
    "generate_summary": _schema({}),
    "reminder_log": _schema({vol.Required("reminder_id"): cv.positive_int}),
    "reminder_snooze": _schema({
        vol.Required("reminder_id"): cv.positive_int,
        vol.Optional("minutes", default=15): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440)),
    }),
    "supply_adjust": _schema({
        vol.Required("supply_id"): cv.positive_int,
        vol.Optional("delta"): vol.Coerce(float),
        vol.Optional("set"): vol.Coerce(float),
    }),
    "supply_refill": _schema({
        vol.Required("supply_id"): cv.positive_int,
        vol.Optional("quantity"): vol.Coerce(float),
    }),
    "checklist_reset": _schema({}),
}


def _coordinator(hass: HomeAssistant, call: ServiceCall):
    entries = [
        e for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
    ]
    wanted = call.data.get(ATTR_ENTRY)
    if wanted:
        entries = [e for e in entries if e.entry_id == wanted]
    if len(entries) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_tracker" if not entries else "which_tracker",
        )
    return entries[0].runtime_data


async def _handle(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(hass, call)
    path, body, params = _route(call)
    try:
        result = await coordinator.client.post(path, body, params)
    except BabyRemoteError as err:
        raise HomeAssistantError(str(err)) from err
    if call.return_response:
        return result if isinstance(result, dict) else {"result": result}
    return None


@callback
def async_register_services(hass: HomeAssistant) -> None:
    async def handler(call: ServiceCall) -> ServiceResponse:
        return await _handle(hass, call)

    for name, schema in SCHEMAS.items():
        hass.services.async_register(
            DOMAIN, name, handler, schema=schema, supports_response=SupportsResponse.OPTIONAL
        )
