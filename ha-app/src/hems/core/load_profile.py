"""Vast baseloadprofiel voor de planner zolang externe voorspelling ontbreekt."""

from __future__ import annotations

import math
from datetime import datetime


def default_profile_w(local: datetime) -> float:
    """Realistisch Nederlands huishoudprofiel zonder historie of forecast."""
    hour = local.hour + local.minute / 60.0
    base = 180.0
    morning = 650.0 * math.exp(-((hour - 7.5) ** 2) / 2.0)
    evening = 850.0 * math.exp(-((hour - 19.0) ** 2) / 3.2)
    night_boost = 120.0 if local.weekday() >= 5 else 0.0
    return base + morning + evening + night_boost


__all__ = ["default_profile_w"]
