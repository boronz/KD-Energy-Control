"""Scenariotests voor het nieuwe grootboek-kostenmodel.

Accu-energie wordt in de toerekening gewaardeerd tegen de **vermeden kosten**
(de importprijs op het gebruiksmoment); het systeemsaldo sluit de toerekening
aan op de meterrekening. De EV-declaratie gebruikt daarentegen de **werkelijke
inkoopprijs** van de accu-inhoud (fiscaal vereist).

Scenario's:
  S1  goedkoop nachtladen → dure avondontlading naar de warmtepomp
  S2  inkoopprijsregistratie over laad-/ontlaadintervallen
  S3  EV-declaratie met accu-energie (werkelijke inkoop, niet vermeden kosten)
  S4  balans: meterkosten = toerekening + systeemsaldo
  S5  oude configuraties met vervallen grootboekvelden blijven laden
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from hems.config import DEFAULT_CONFIG, config_from_dict
from hems.core.domain import (
    AssetKind,
    AssetState,
    EvSession,
    MeterReading,
    PriceSeries,
    PriceSlot,
)
from hems.core.ledger import EvCostService, IntervalFlows, LedgerRecorder, LedgerStore, allocate
from hems.core.ledger.allocation import AllocationRule
from hems.core.timeutil import UTC
from hems.storage.database import Database


def make_store(tmp_path) -> LedgerStore:
    return LedgerStore(Database(f"sqlite:///{tmp_path / 'ledger-cost.db'}"))


def make_config() -> DEFAULT_CONFIG.__class__:
    return DEFAULT_CONFIG.model_copy(deep=True)


def _price_series(start: datetime, import_price: float) -> PriceSeries:
    return PriceSeries(
        slots=[
            PriceSlot(
                start=start + timedelta(minutes=15 * i),
                end=start + timedelta(minutes=15 * (i + 1)),
                import_eur_kwh=import_price,
                export_eur_kwh=0.05,
            )
            for i in range(4)
        ]
    )


def _meter(start: datetime, end: datetime, import_kwh: float) -> list[MeterReading]:
    return [
        MeterReading(ts=start, power_import_w=0.0, import_energy_kwh=0.0, export_energy_kwh=0.0, source="test"),
        MeterReading(ts=end, power_import_w=0.0, import_energy_kwh=import_kwh, export_energy_kwh=0.0, source="test"),
    ]


def _record_interval(
    store: LedgerStore,
    recorder: LedgerRecorder,
    start: datetime,
    *,
    import_kwh: float,
    import_price: float,
    battery_power_w: float,
    soc_start: float,
    soc_end: float,
    hp_power_w: float = 0.0,
) -> None:
    end = start + timedelta(minutes=15)
    store.save_prices(_price_series(start, import_price))
    for reading in _meter(start, end, import_kwh):
        store.add_meter_reading(reading)
    states = [
        AssetState(asset_id="battery", kind=AssetKind.BATTERY, ts=start, power_w=battery_power_w, soc_pct=soc_start),
        AssetState(asset_id="battery", kind=AssetKind.BATTERY, ts=end, power_w=battery_power_w, soc_pct=soc_end),
    ]
    if hp_power_w:
        states.extend(
            [
                AssetState(asset_id="heat_pump", kind=AssetKind.HEAT_PUMP, ts=start, power_w=hp_power_w),
                AssetState(asset_id="heat_pump", kind=AssetKind.HEAT_PUMP, ts=end, power_w=hp_power_w),
            ]
        )
    store.add_asset_states(states)
    # De recorder backfillt eventuele tussenliggende kwartieren; alleen het
    # doelinterval wordt hieronder gecontroleerd.
    assert recorder.finalize(now=end + timedelta(minutes=1)) >= 1


def test_s1_avoided_cost_for_battery_energy() -> None:
    """Ontladen tijdens een duur moment telt tegen de vermeden importprijs."""
    start = datetime(2027, 1, 1, 18, 0, tzinfo=UTC)
    flows = IntervalFlows(
        start=start,
        end=start + timedelta(minutes=15),
        grid_import_kwh=0.0,
        grid_export_kwh=0.0,
        solar_kwh=0.0,
        battery_charge_kwh=0.0,
        battery_discharge_kwh=1.0,
        loads={"heat_pump": 1.0},
        import_price_eur_kwh=0.35,
        export_price_eur_kwh=0.05,
    )
    _, allocations = allocate(flows, AllocationRule.PROPORTIONAL, pv_cost_eur_kwh=0.0)
    hp = next(item for item in allocations if item.asset_id == "heat_pump")
    assert hp.battery_kwh == pytest.approx(1.0)
    assert hp.cost_eur == pytest.approx(0.35)


def test_s2_recorder_tracks_battery_purchase_price(tmp_path) -> None:
    config = make_config()
    store = make_store(tmp_path)
    recorder = LedgerRecorder(store, config)
    # Nacht: 1 kWh netladen op 10 ct, SoC 40 -> 50.
    night = datetime(2027, 1, 1, 2, 0, tzinfo=UTC)
    _record_interval(
        store, recorder, night,
        import_kwh=1.0, import_price=0.10,
        battery_power_w=4000.0, soc_start=40.0, soc_end=50.0,
    )
    night_interval = store.energy_intervals(night, night + timedelta(minutes=15))[0]
    assert float(night_interval["battery_purchase_eur_kwh"]) == pytest.approx(0.10)

    # Avond: 1 kWh ontladen naar de warmtepomp op 35 ct, SoC 50 -> 40.
    evening = night + timedelta(hours=16)
    _record_interval(
        store, recorder, evening,
        import_kwh=0.0, import_price=0.35,
        battery_power_w=-4000.0, soc_start=50.0, soc_end=40.0,
        hp_power_w=4000.0,
    )
    evening_interval = store.energy_intervals(evening, evening + timedelta(minutes=15))[0]
    # Ontladen verandert de gemiddelde inkoopprijs niet.
    assert float(evening_interval["battery_purchase_eur_kwh"]) == pytest.approx(0.10)
    allocations = store.allocations_between(evening, evening + timedelta(minutes=15))
    hp = next(row for row in allocations if row["asset_id"] == "heat_pump")
    # Toerekening: vermeden kosten (35 ct), niet de inkoopprijs (10 ct).
    assert float(hp["cost_eur"]) == pytest.approx(0.35)


def test_s3_ev_declaration_uses_purchase_price(tmp_path) -> None:
    config = make_config()
    store = make_store(tmp_path)
    recorder = LedgerRecorder(store, config)
    night = datetime(2027, 1, 1, 2, 0, tzinfo=UTC)
    _record_interval(
        store, recorder, night,
        import_kwh=1.0, import_price=0.10,
        battery_power_w=4000.0, soc_start=40.0, soc_end=50.0,
    )
    evening = night + timedelta(hours=16)
    _record_interval(
        store, recorder, evening,
        import_kwh=0.0, import_price=0.35,
        battery_power_w=-4000.0, soc_start=50.0, soc_end=40.0,
        hp_power_w=4000.0,
    )
    session = EvSession(
        session_id="s-accu",
        asset_id="heat_pump",
        started_at=evening,
        ended_at=evening + timedelta(minutes=15),
        energy_kwh=0.0,
        meter_source="ev_session",
    )
    store.upsert_ev_session(session)
    service = EvCostService(store, config)
    result = service.finalize_session("s-accu")
    assert result is not None
    # Energie zonder MID-meter wordt uit de toerekening gehaald (1 kWh accu).
    assert result.cost.energy_kwh == pytest.approx(1.0)
    assert result.cost.battery_kwh == pytest.approx(1.0)
    # Fiscale kostprijs = werkelijke inkoop (10 ct), niet de vermeden kosten.
    assert result.cost.energy_cost_eur == pytest.approx(0.10)
    assert result.cost.detail["allocated_kwh"] == pytest.approx(1.0)


def test_s4_balance_meter_equals_allocation_plus_system(tmp_path) -> None:
    config = make_config()
    store = make_store(tmp_path)
    recorder = LedgerRecorder(store, config)
    night = datetime(2027, 1, 1, 2, 0, tzinfo=UTC)
    _record_interval(
        store, recorder, night,
        import_kwh=1.0, import_price=0.10,
        battery_power_w=4000.0, soc_start=40.0, soc_end=50.0,
    )
    evening = night + timedelta(hours=16)
    _record_interval(
        store, recorder, evening,
        import_kwh=0.0, import_price=0.35,
        battery_power_w=-4000.0, soc_start=50.0, soc_end=40.0,
        hp_power_w=4000.0,
    )
    # Alleen het avondkwartier: de warmtepomp kreeg 35 ct vermeden kosten en
    # de meter zag geen import.
    summary = store.summary(evening, evening + timedelta(minutes=15))
    assert summary.total_eur == pytest.approx(0.0)
    assert summary.per_asset.get("heat_pump") == pytest.approx(0.35)
    # Systeemsaldo sluit de boeken: 0,00 - 0,35 = -0,35 (accu-voordeel).
    assert summary.system_eur == pytest.approx(-0.35)
    assert summary.total_eur == pytest.approx(summary.system_eur + sum(summary.per_asset.values()))


def test_s5_legacy_ledger_config_fields_are_dropped() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["ledger"]["battery_marginal_cost_eur_kwh"] = 0.02
    data["ledger"]["energy_tax_refund_export"] = True
    config = config_from_dict(data)
    ledger = config.ledger.model_dump()
    assert "battery_marginal_cost_eur_kwh" not in ledger
    assert "energy_tax_refund_export" not in ledger
