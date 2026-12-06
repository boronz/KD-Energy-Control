"""Zigbee2MQTT-payloads vertalen naar HEMS-waarden."""

from __future__ import annotations

import json
from typing import Any


def state_topic(base_topic: str, friendly_name: str) -> str:
    return f"{base_topic.rstrip('/')}/{friendly_name.strip()}"


def availability_topic(base_topic: str, friendly_name: str) -> str:
    return f"{state_topic(base_topic, friendly_name)}/availability"


def parse_payload(raw: bytes | str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        data = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def number(data: dict[str, Any], key: str, default: float | None = None) -> float | None:
    value = data.get(key)
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def switch_on(data: dict[str, Any], field: str = "state") -> bool | None:
    value = data.get(field)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if value is None:
        return None
    return str(value).strip().upper() in {"ON", "OPEN", "TRUE", "1"}


def availability_online(topic: str, payload: bytes | str) -> bool:
    text = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else str(payload)
    return text.strip().lower() == "online" and topic != ""
