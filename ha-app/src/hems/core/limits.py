"""Effectieve netlimiet.

De aansluiting van de netbeheerder (``config.grid``) is de enige bron voor de
netlimiet. De veiligheidsregelaar gebruikt de per-fase waarde; de planner
gebruikt de totale waarde als bovengrens.
"""

from __future__ import annotations

from typing import Any


def effective_grid_limit_a(config: Any) -> float:
    """Per-fase netlimiet van de aansluiting, minus de veiligheidsmarge."""
    return max(1.0, float(config.grid.fuse_a) - float(config.grid.safety_margin_a))


def effective_grid_limit_w(config: Any) -> float:
    return effective_grid_limit_a(config) * max(1, int(config.grid.phases)) * max(1.0, float(config.grid.voltage_v))


def planning_limit_a(config: Any) -> float:
    """Planningslimiet per fase (standaard fuse_a - 1 A buffer)."""

    fuse = max(1.0, float(config.grid.fuse_a))
    configured = config.grid.plan_limit_a
    if configured is not None:
        return max(1.0, min(fuse, float(configured)))
    return max(1.0, fuse - 1.0)


def planning_limit_w(config: Any) -> float:
    return planning_limit_a(config) * max(1, int(config.grid.phases)) * max(1.0, float(config.grid.voltage_v))
