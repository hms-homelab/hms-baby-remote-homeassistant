"""A small client for one Baby Tracker's HTTP API and its push route."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
import json
import time
from typing import Any

import aiohttp

from .const import PING_INTERVAL_S, PONG_TIMEOUT_S, REQUIRED_FEATURE, WATCH_PATH


class BabyRemoteError(Exception):
    """The Baby Tracker could not be reached or answered something unusable."""


class BabyRemoteUnsupported(BabyRemoteError):
    """The Baby Tracker answered, but is too old for this integration."""


class BabyRemoteOwnedElsewhere(BabyRemoteError):
    """Another Home Assistant's integration owns this tracker."""

    def __init__(self, owner: str, message: str) -> None:
        super().__init__(message or f"owned by {owner}")
        self.owner = owner


class BabyRemoteBrokerAway(BabyRemoteError):
    """MQTT is set up in the Baby Tracker but its broker is away, so the MQTT
    entities cannot be removed yet; taking over now would leave two of each."""


@dataclass(frozen=True)
class ServerInfo:
    """What the config flow needs to know about a Baby Tracker."""

    server_id: str
    name: str
    version: str
    features: frozenset[str]


def normalize_url(url: str) -> str:
    """A typed URL with its scheme, without a trailing slash."""
    url = url.strip()
    if "://" not in url:
        url = f"http://{url}"
    return url.rstrip("/")


class BabyRemoteClient:
    """Talks to one Baby Tracker. The session belongs to Home Assistant."""

    def __init__(self, session: aiohttp.ClientSession, url: str) -> None:
        self._session = session
        self.url = normalize_url(url)

    async def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None, ok: tuple[int, ...] = (200,),
    ) -> tuple[int, Any]:
        try:
            async with self._session.request(
                method, f"{self.url}{path}", json=body, params=params,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                text = await resp.text()
                data = json.loads(text) if text else {}
        except (aiohttp.ClientError, TimeoutError, json.JSONDecodeError) as err:
            raise BabyRemoteError(f"{method} {path}: {err}") from err
        if resp.status not in ok:
            detail = data.get("error") if isinstance(data, dict) else None
            raise BabyRemoteError(f"{method} {path} answered {resp.status}: {detail or text[:200]}")
        return resp.status, data

    async def server_info(self) -> ServerInfo:
        """Who this tracker is, and whether it serves the push route."""
        _, config = await self._request("GET", "/api/config")
        features = frozenset(config.get("features") or [])
        server_id = str(config.get("server_id") or "").strip()
        info = ServerInfo(
            server_id=server_id,
            name="Baby Tracker",
            version=str(config.get("version") or ""),
            features=features,
        )
        if REQUIRED_FEATURE not in features or not server_id:
            raise BabyRemoteUnsupported(
                f"Baby Tracker {info.version or '(unknown)'} does not list '{REQUIRED_FEATURE}'"
            )
        return info

    async def claim(self, ha_id: str, name: str) -> None:
        """Take the tracker over from MQTT discovery (SDD-013 D4).

        Raises BabyRemoteOwnedElsewhere when another Home Assistant owns it,
        BabyRemoteBrokerAway when the tracker cannot remove the MQTT entities yet.
        """
        status, body = await self._request(
            "PUT", "/api/ha/owner", {"ha_id": ha_id, "name": name}, ok=(200, 409, 503)
        )
        if status == 409:
            owner = body.get("owner") or ""
            raise BabyRemoteOwnedElsewhere(owner, body.get("error") or "")
        if status == 503:
            raise BabyRemoteBrokerAway(body.get("error") or "")

    async def release(self, ha_id: str) -> None:
        """Give the tracker back to MQTT discovery."""
        await self._request("DELETE", "/api/ha/owner", {"ha_id": ha_id})

    async def post(
        self, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        """One of the tracker's action routes (log an event, a note, a summary, ...)."""
        _, data = await self._request("POST", path, body or {}, params)
        return data

    async def watch(self, hello: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        """The push route: a snapshot frame first, then one frame per change.

        Sends `hello` on connect, then a ping every PING_INTERVAL_S that the
        tracker answers with a pong. Pongs are consumed here; every other frame
        is yielded. Ends when the tracker closes the socket, the link drops, or
        a ping goes unanswered for PONG_TIMEOUT_S; the coordinator then
        reconnects and reads a fresh snapshot.
        """
        ws_url = self.url.replace("http://", "ws://", 1).replace("https://", "wss://", 1)
        try:
            async with self._session.ws_connect(f"{ws_url}{WATCH_PATH}") as ws:
                await ws.send_json({"t": "hello", **hello})
                state = {"seq": 0, "answered": time.monotonic()}

                async def pinger() -> None:
                    while not ws.closed:
                        await asyncio.sleep(PING_INTERVAL_S)
                        if time.monotonic() - state["answered"] > PONG_TIMEOUT_S:
                            await ws.close()
                            return
                        state["seq"] += 1
                        await ws.send_json({"t": "ping", "seq": state["seq"]})

                ping_task = asyncio.create_task(pinger())
                try:
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            try:
                                frame = json.loads(msg.data)
                            except json.JSONDecodeError:
                                continue
                            if not isinstance(frame, dict):
                                continue
                            if frame.get("t") == "pong":
                                state["answered"] = time.monotonic()
                                continue
                            yield frame
                        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
                finally:
                    ping_task.cancel()
        except aiohttp.ClientError as err:
            raise BabyRemoteError(f"watch: {err}") from err
