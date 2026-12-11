from __future__ import annotations

from datetime import datetime, timedelta

from hems.core.timeutil import UTC
from hems.runtime.price_hold import PriceHoldPolicy, PriceLevel, classify_price


def test_price_levels_use_day_range_percentiles() -> None:
    assert classify_price(10.0, 10.0, 20.0) == PriceLevel.VERY_CHEAP
    assert classify_price(13.0, 10.0, 20.0) == PriceLevel.CHEAP
    assert classify_price(15.0, 10.0, 20.0) == PriceLevel.NORMAL
    assert classify_price(17.0, 10.0, 20.0) == PriceLevel.EXPENSIVE
    assert classify_price(20.0, 10.0, 20.0) == PriceLevel.VERY_EXPENSIVE


def test_flat_day_is_normal() -> None:
    assert classify_price(10.01, 10.0, 10.02, flat_span_eur_kwh=0.03) == PriceLevel.NORMAL


def test_hold_for_plugged_in_ev_above_cheap_zone() -> None:
    policy = PriceHoldPolicy(release_after_s=45)
    now = datetime(2026, 12, 9, 12, tzinfo=UTC)
    decision = policy.update(
        now,
        ev_power_w=7000.0,
        detect_power_w=4000.0,
        stop_power_w=500.0,
        current_price=17.0,
        day_min=10.0,
        day_max=20.0,
        price_available=True,
        manual_boost=False,
        assist_active=False,
    )
    assert decision.active is True
    assert decision.grid_rewards_probable is True
    assert decision.level == PriceLevel.EXPENSIVE


def test_cheap_ev_session_does_not_hold() -> None:
    policy = PriceHoldPolicy()
    now = datetime(2026, 12, 9, 12, tzinfo=UTC)
    decision = policy.update(
        now,
        ev_power_w=7000.0,
        detect_power_w=4000.0,
        stop_power_w=500.0,
        current_price=11.0,
        day_min=10.0,
        day_max=20.0,
        price_available=True,
        manual_boost=False,
        assist_active=False,
    )
    assert decision.active is False


def test_manual_boost_holds_unless_assist_enabled() -> None:
    policy = PriceHoldPolicy()
    now = datetime(2026, 12, 9, 12, tzinfo=UTC)
    held = policy.update(
        now,
        ev_power_w=7000.0,
        detect_power_w=4000.0,
        stop_power_w=500.0,
        current_price=11.0,
        day_min=10.0,
        day_max=20.0,
        price_available=True,
        manual_boost=True,
        assist_active=False,
    )
    assisted = policy.update(
        now,
        ev_power_w=7000.0,
        detect_power_w=4000.0,
        stop_power_w=500.0,
        current_price=11.0,
        day_min=10.0,
        day_max=20.0,
        price_available=True,
        manual_boost=True,
        assist_active=True,
    )
    assert held.active is True
    assert assisted.active is False


def test_missing_price_falls_back_to_hold_and_release_has_hysteresis() -> None:
    policy = PriceHoldPolicy(release_after_s=45)
    now = datetime(2026, 12, 9, 12, tzinfo=UTC)
    active = policy.update(
        now,
        ev_power_w=7000.0,
        detect_power_w=4000.0,
        stop_power_w=500.0,
        current_price=None,
        day_min=None,
        day_max=None,
        price_available=False,
        manual_boost=False,
        assist_active=False,
    )
    assert active.active is True

    still = policy.update(
        now + timedelta(seconds=10),
        ev_power_w=0.0,
        detect_power_w=4000.0,
        stop_power_w=500.0,
        current_price=None,
        day_min=None,
        day_max=None,
        price_available=False,
        manual_boost=False,
        assist_active=False,
    )
    assert still.active is True

    released = policy.update(
        now + timedelta(seconds=56),
        ev_power_w=0.0,
        detect_power_w=4000.0,
        stop_power_w=500.0,
        current_price=None,
        day_min=None,
        day_max=None,
        price_available=False,
        manual_boost=False,
        assist_active=False,
    )
    assert released.active is False


def test_price_hold_does_not_use_short_ev_pauses() -> None:
    policy = PriceHoldPolicy(release_after_s=45)
    now = datetime(2026, 12, 9, 12, tzinfo=UTC)
    policy.update(
        now,
        ev_power_w=7000.0,
        detect_power_w=4000.0,
        stop_power_w=500.0,
        current_price=17.0,
        day_min=10.0,
        day_max=20.0,
        price_available=True,
        manual_boost=False,
        assist_active=False,
    )
    paused = policy.update(
        now + timedelta(seconds=20),
        ev_power_w=0.0,
        detect_power_w=4000.0,
        stop_power_w=500.0,
        current_price=17.0,
        day_min=10.0,
        day_max=20.0,
        price_available=True,
        manual_boost=False,
        assist_active=False,
    )
    assert paused.active is True
