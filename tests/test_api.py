"""The HTTP client against a mocked Baby Tracker (no fake client)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.hms_baby_remote.api import (
    BabyRemoteBrokerAway,
    BabyRemoteClient,
    BabyRemoteError,
    BabyRemoteOwnedElsewhere,
    BabyRemoteUnsupported,
    normalize_url,
)

URL = "http://tracker.test:8099"


def _client(hass: HomeAssistant) -> BabyRemoteClient:
    return BabyRemoteClient(async_get_clientsession(hass), URL)


def test_normalize_url() -> None:
    assert normalize_url("tracker.test:8099/") == "http://tracker.test:8099"
    assert normalize_url(" https://tracker.test ") == "https://tracker.test"


async def test_server_info(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{URL}/api/config", json={
        "server_id": "baby_0123456789ab", "version": "2026.6.0", "features": ["ha_watch"]})
    info = await _client(hass).server_info()
    assert info.server_id == "baby_0123456789ab"
    assert info.version == "2026.6.0"
    assert info.features == frozenset({"ha_watch"})


async def test_a_tracker_without_the_route_is_too_old(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{URL}/api/config", json={"default_tab": "baby"})  # 2026.5.4 and before
    with pytest.raises(BabyRemoteUnsupported):
        await _client(hass).server_info()


async def test_an_error_status_is_an_error(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{URL}/api/config", status=500, text="boom")
    with pytest.raises(BabyRemoteError):
        await _client(hass).server_info()


async def test_not_json_is_an_error(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{URL}/api/config", text="<html>")
    with pytest.raises(BabyRemoteError):
        await _client(hass).server_info()


async def test_claim_ok(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.put(f"{URL}/api/ha/owner", json={"owner": {"ha_id": "ha-1", "name": "Home"}})
    await _client(hass).claim("ha-1", "Home")
    assert aioclient_mock.mock_calls[0][2] == {"ha_id": "ha-1", "name": "Home"}


async def test_claim_owned_elsewhere(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.put(f"{URL}/api/ha/owner", status=409, json={"error": "Already set up in Cabin", "owner": "Cabin"})
    with pytest.raises(BabyRemoteOwnedElsewhere) as err:
        await _client(hass).claim("ha-2", "Home")
    assert err.value.owner == "Cabin"


async def test_claim_broker_away(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.put(f"{URL}/api/ha/owner", status=503, json={"error": "broker away"})
    with pytest.raises(BabyRemoteBrokerAway):
        await _client(hass).claim("ha-1", "Home")


async def test_claim_other_error(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.put(f"{URL}/api/ha/owner", status=422, json={"detail": "bad"})
    with pytest.raises(BabyRemoteError):
        await _client(hass).claim("", "Home")


async def test_release(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.delete(f"{URL}/api/ha/owner", json={"owner": None})
    await _client(hass).release("ha-1")
    assert aioclient_mock.mock_calls[0][2] == {"ha_id": "ha-1"}


async def test_post_reads_the_answer(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/event", json={"id": 9, "event_type": "feed"})
    assert await _client(hass).post("/api/event", {"event_type": "feed"}) == {"id": 9, "event_type": "feed"}


async def test_post_error_carries_the_reason(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/summary", status=429, json={"ok": False, "error": "cap"})
    with pytest.raises(BabyRemoteError, match="cap"):
        await _client(hass).post("/api/summary")
