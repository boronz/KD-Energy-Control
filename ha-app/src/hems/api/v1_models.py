"""Response-modellen voor de versioned API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class V1DevicesResponse(BaseModel):
    devices: list[dict[str, Any]] = Field(default_factory=list)
    registry: list[dict[str, Any]] = Field(default_factory=list)
    adapters: dict[str, str] = Field(default_factory=dict)


class V1ControlPlaneResponse(BaseModel):
    feature_enabled: bool = False
    authorities: dict[str, dict[str, Any]] = Field(default_factory=dict)
    history: list[dict[str, Any]] = Field(default_factory=list)
    incidents: list[dict[str, Any]] = Field(default_factory=list)
    observed: int = 0


class V1AuditResponse(BaseModel):
    events: list[dict[str, Any]] = Field(default_factory=list)


__all__ = [
    "V1AuditResponse",
    "V1BackupResponse",
    "V1ControlPlaneResponse",
    "V1DevicesResponse",
    "V1DiagnosticsResponse",
]


class V1DiagnosticsResponse(BaseModel):
    version: str
    uptime_s: float
    mode: str
    safe_mode: bool
    database: bool
    optimizer: dict[str, Any] = Field(default_factory=dict)
    adapters: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    data_health: dict[str, Any] = Field(default_factory=dict)
    control_plane: dict[str, Any] = Field(default_factory=dict)
    features: dict[str, Any] = Field(default_factory=dict)


class V1BackupResponse(BaseModel):
    created_at: str
    version: str
    config: dict[str, Any] = Field(default_factory=dict)
    manifest: dict[str, Any] = Field(default_factory=dict)
