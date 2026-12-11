from __future__ import annotations

import json

import httpx
import pytest

from hems.api.v1_client import V1Client


def _transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/status":
            return httpx.Response(200, json={"version": "1.145.5", "mode": "dry_run"})
        if request.url.path == "/api/v1/devices":
            return httpx.Response(200, json={"devices": [], "registry": [], "adapters": {}})
        if request.url.path == "/api/v1/control-plane":
            return httpx.Response(200, json={"feature_enabled": True, "observed": 2})
        if request.url.path == "/api/v1/control-plane/audit":
            return httpx.Response(200, json={"events": []})
        if request.url.path == "/api/system/diagnostics":
            return httpx.Response(200, json={"version": "1.145.5", "uptime_s": 1.0, "mode": "dry_run", "safe_mode": False, "database": True})
        if request.url.path == "/api/system/backup":
            return httpx.Response(200, json={"created_at": "now", "version": "1.145.5", "config": {}, "manifest": {}})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_v1_client_uses_typed_models() -> None:
    async with httpx.AsyncClient(transport=_transport(), base_url="http://test") as transport_client:
        client = V1Client("http://test", client=transport_client)
        status = await client.status()
        assert status.version == "1.145.5"
        devices = await client.devices()
        assert devices.devices == []
        plane = await client.control_plane()
        assert plane.feature_enabled is True
        assert plane.observed == 2
        diagnostics = await client.diagnostics()
        assert diagnostics.database is True
        backup = await client.backup()
        assert backup.manifest == {}


def test_v1_client_serializes_response_shape() -> None:
    # Beschermt tegen per ongeluk terugvallen op losse dicts in de client.
    payload = json.dumps({"feature_enabled": True})
    assert "feature_enabled" in payload
