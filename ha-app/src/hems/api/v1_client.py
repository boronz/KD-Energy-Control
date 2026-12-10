"""Kleine getypeerde client voor de versioned HEMS-API."""

from __future__ import annotations

from types import TracebackType

import httpx

from ..core.domain import RuntimeStatus
from .v1_models import (
    V1AuditResponse,
    V1BackupResponse,
    V1ControlPlaneResponse,
    V1DevicesResponse,
    V1DiagnosticsResponse,
)


class V1Client:
    """Async client met pydantic-responses voor externe integraties."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str = "",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(base_url=base_url, headers=headers, timeout=10.0)
        self._prefix = "/api/v1"

    async def __aenter__(self) -> V1Client:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _get(self, path: str) -> httpx.Response:
        response = await self._client.get(f"{self._prefix}{path}")
        response.raise_for_status()
        return response

    async def status(self) -> RuntimeStatus:
        response = await self._get("/status")
        return RuntimeStatus.model_validate(response.json())

    async def devices(self) -> V1DevicesResponse:
        response = await self._get("/devices")
        return V1DevicesResponse.model_validate(response.json())

    async def control_plane(self) -> V1ControlPlaneResponse:
        response = await self._get("/control-plane")
        return V1ControlPlaneResponse.model_validate(response.json())

    async def audit(self, limit: int = 50) -> V1AuditResponse:
        response = await self._get(f"/control-plane/audit?limit={limit}")
        return V1AuditResponse.model_validate(response.json())

    async def diagnostics(self) -> V1DiagnosticsResponse:
        response = await self._client.get("/api/system/diagnostics")
        response.raise_for_status()
        return V1DiagnosticsResponse.model_validate(response.json())

    async def backup(self) -> V1BackupResponse:
        response = await self._client.get("/api/system/backup")
        response.raise_for_status()
        return V1BackupResponse.model_validate(response.json())


__all__ = ["V1Client"]
