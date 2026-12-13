"""Tests voor de thermische beveiligingscurve en de planningslimiet."""

from __future__ import annotations

import pytest

from hems.config import DEFAULT_CONFIG
from hems.core.limits import effective_grid_limit_a, planning_limit_a, planning_limit_w
from hems.core.protection import (
    CURVES,
    allowed_current_a,
    ambient_factor,
    curve,
    effective_nominal_a,
    trip_time_s,
)


def _config():
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.grid.phases = 3
    config.grid.voltage_v = 230.0
    config.grid.plan_limit_a = None
    config.grid.protection_curve = "B"
    config.grid.ambient_c = 25.0
    return config


def test_default_plan_limit_is_fuse_minus_one_amp() -> None:
    config = _config()
    assert planning_limit_a(config) == 24.0
    assert planning_limit_w(config) == pytest.approx(24.0 * 3 * 230.0)
    # De verouderde veiligheidsmarge beïnvloedt de planning niet meer.
    config.grid.safety_margin_a = 5.0
    assert planning_limit_a(config) == 24.0


def test_plan_limit_is_configurable_and_validated() -> None:
    config = _config()
    config.grid.plan_limit_a = 25.0
    assert planning_limit_a(config) == 25.0
    config.grid.plan_limit_a = 22.0
    assert planning_limit_a(config) == 22.0
    with pytest.raises(ValueError):
        config.grid.plan_limit_a = 26.0
        config.model_validate(config.model_dump())
    with pytest.raises(ValueError):
        config.grid.ambient_c = 70.0
        config.model_validate(config.model_dump())


def test_ambient_derating() -> None:
    assert ambient_factor(25.0) == pytest.approx(1.03)
    assert ambient_factor(30.0) == pytest.approx(1.00)
    assert ambient_factor(40.0) == pytest.approx(0.91)
    # Buiten de tabel wordt geklemd.
    assert ambient_factor(-20.0) == pytest.approx(1.12)
    assert ambient_factor(80.0) == pytest.approx(0.78)
    assert effective_nominal_a(_config()) == pytest.approx(25.0 * 1.03)


def test_curves_and_trip_times() -> None:
    assert set(CURVES) == {"B", "C", "D", "gG"}
    assert curve("onbekend").name == "B"
    config = _config()
    # Onder de niet-trippende drempel (1,13 x In bij 25 °C = 29,1 A).
    assert trip_time_s(config, 25.0) is None
    assert trip_time_s(config, 29.0) is None
    # Duidelijk thermisch gebied: eindige, aflopende trip tijd.
    t_30 = trip_time_s(config, 30.0)
    t_35 = trip_time_s(config, 35.0)
    t_40 = trip_time_s(config, 40.0)
    assert t_30 is not None and t_35 is not None and t_40 is not None
    assert t_30 > t_35 > t_40 > 0.0
    # B trippt eerder dan gG bij dezelfde stroom (gG is trager).
    config.grid.protection_curve = "gG"
    assert trip_time_s(config, 35.0) > t_35
    config.grid.protection_curve = "B"
    # Ver boven de curve: direct.
    assert trip_time_s(config, 150.0) == 0.0


def test_allowed_current_is_monotonic_in_duration() -> None:
    config = _config()
    short = allowed_current_a(config, 10.0)
    medium = allowed_current_a(config, 600.0)
    long = allowed_current_a(config, 7200.0)
    assert short > medium > long > 24.0


def test_effective_safety_limit_keeps_using_safety_margin() -> None:
    config = _config()
    config.grid.safety_margin_a = 1.0
    assert effective_grid_limit_a(config) == 24.0
    config.grid.safety_margin_a = 0.0
    assert effective_grid_limit_a(config) == 25.0
