"""Shared fixtures: a fake Baby Tracker behind the client."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
import copy
from typing import Any
from unittest.mock import patch

import pytest

from custom_components.hms_baby_remote.api import ServerInfo

pytest_plugins = "pytest_homeassistant_custom_component"

SERVER_ID = "baby_0123456789ab"

# A trimmed snapshot as the Baby Tracker sends it (app/ha.py), with made-up data.
SNAPSHOT: dict[str, Any] = {
    "t": "snapshot",
    "server": {"id": SERVER_ID, "name": "Baby Tracker", "version": "2026.6.0"},
    "devices": [
        {"id": "baby_tracker", "name": "Baby Tracker", "manufacturer": "Smart Home Maestro",
         "model": "Baby Tracker App", "sw_version": "2026.6.0"},
    ],
    "entities": [
        {"uid": "baby_last_feed", "component": "sensor", "name": "Last Feed",
         "device": "baby_tracker", "device_class": "timestamp",
         "state": "2026-12-05T13:00:00-05:00"},
        {"uid": "baby_feeds_today", "component": "sensor", "name": "Feeds Today",
         "device": "baby_tracker", "state": "7"},
        {"uid": "baby_sleeping", "component": "binary_sensor", "name": "Sleeping",
         "device": "baby_tracker", "device_class": "occupancy", "on": "ON", "off": "OFF",
         "state": "OFF"},
        {"uid": "baby_btn_breast", "component": "button", "name": "Breast",
         "device": "baby_tracker",
         "press": {"method": "POST", "path": "/api/event",
                   "body": {"event_type": "feed", "event_subtype": "breast"}}},
    ],
    "actions": [],
}

INFO = ServerInfo(server_id=SERVER_ID, name="Baby Tracker", version="2026.6.0",
                  features=frozenset({"ha_watch"}))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


class FakeTracker:
    """Feeds frames to the coordinator: the snapshot first, then whatever a test pushes."""

    def __init__(self) -> None:
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        # A copy, as a real socket's frame is freshly parsed JSON: the
        # coordinator updates the entity dicts it keeps.
        self.queue.put_nowait(copy.deepcopy(SNAPSHOT))
        self.posts: list[tuple[str, Any, Any]] = []
        self.hellos: list[dict[str, Any]] = []
        self.claims: list[tuple[str, str]] = []
        self.releases: list[str] = []
        self.claim_error: Exception | None = None
        self.post_error: Exception | None = None
        self.answer: Any = {"ok": True}
        # What the claim sets off elsewhere: a real tracker clears its MQTT
        # discovery, and the MQTT integration then removes its own entities.
        self.on_claim: Callable[[], None] | None = None

    async def claim(self, ha_id: str, name: str) -> None:
        if self.claim_error:
            raise self.claim_error
        self.claims.append((ha_id, name))
        if self.on_claim:
            self.on_claim()

    async def release(self, ha_id: str) -> None:
        self.releases.append(ha_id)

    async def watch(self, hello: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        self.hellos.append(hello)
        while True:
            yield await self.queue.get()

    async def post(self, path: str, body: Any = None, params: Any = None) -> Any:
        if self.post_error:
            raise self.post_error
        self.posts.append((path, body, params))
        return self.answer


@pytest.fixture
def fake_tracker():
    fake = FakeTracker()
    client = "custom_components.hms_baby_remote.api.BabyRemoteClient"
    with (
        patch(f"{client}.server_info", return_value=INFO),
        patch(f"{client}.watch", lambda self, hello: fake.watch(hello)),
        patch(f"{client}.post", lambda self, path, body=None, params=None: fake.post(path, body, params)),
        patch(f"{client}.claim", lambda self, ha_id, name: fake.claim(ha_id, name)),
        patch(f"{client}.release", lambda self, ha_id: fake.release(ha_id)),
    ):
        yield fake
