"""
backend/tests/test_phase9_advanced_intelligence.py — Phase 9 Integration Tests.

Covers:
  1. Trend prediction from real supplied/persisted series (OLS slope, R^2, bounds,
     explicit is_prediction=True, honest ml_model_status='UNAVAILABLE').
  2. Insufficient data returns INSUFFICIENT quality instead of fabricated projections.
  3. Cross-asset Pearson correlation across canonical topology pairs with
     causality disclaimer.
  4. Reproducible historical incident replay with deterministic SHA-256 digest.
  5. Sandboxed counterfactual simulation executes on isolated snapshot copy and
     NEVER mutates live PlantStateService.
  6. Phase 9 REST endpoints (/api/intelligence/predict, /correlations, /replay, /counterfactual).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from backend.main import app
from backend.models.industrial_domain import ProcessTelemetry, SensorQuality
from backend.services.advanced_intelligence_service import (
    AdvancedIntelligenceService,
    CounterfactualScenario,
)
from backend.services.debrief_service import debrief_service
from backend.services.plant_state_service import plant_state_service


def test_trend_prediction_computes_ols_and_uncertainty():
    svc = AdvancedIntelligenceService()
    t0 = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    series = [(t0 + timedelta(minutes=i), 840.0 + 1.5 * i) for i in range(12)]

    pred = svc.predict_trend(
        asset_id="F-201A",
        parameter="COT",
        series=series,
        unit="C",
        horizons_minutes=(1, 5, 15),
    )
    assert pred.is_prediction is True
    assert "NOT OBSERVED FACT" in pred.label
    assert pred.ml_model_status == "UNAVAILABLE"
    assert pred.data_quality == "GOOD"
    assert pred.slope_per_minute == pytest.approx(1.5, abs=0.01)
    assert pred.r_squared == pytest.approx(1.0, abs=0.001)
    assert len(pred.projections) == 3
    assert pred.projections[0].projected_value == pytest.approx(858.0, abs=0.1)
    assert pred.projections[2].upper_bound >= pred.projections[2].projected_value


def test_trend_prediction_reports_insufficient_data_honestly():
    svc = AdvancedIntelligenceService()
    pred = svc.predict_trend(asset_id="F-201A", parameter="COT", series=[])
    assert pred.data_quality == "INSUFFICIENT"
    assert pred.confidence == 0.0
    assert pred.projections == []


def test_cross_asset_correlation_and_causality_disclaimer():
    svc = AdvancedIntelligenceService()
    t0 = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    f_series = [(t0 + timedelta(minutes=i), 840.0 + 2.0 * i) for i in range(10)]
    e_series = [(t0 + timedelta(minutes=i), 380.0 + 1.2 * i) for i in range(10)]

    results = svc.analyze_cross_asset_correlations(
        {"F-201A": f_series, "E-201": e_series},
        parameter_labels={"F-201A": "COT", "E-201": "outlet_temp"},
    )
    pair = next(r for r in results if r.asset_a == "F-201A" and r.asset_b == "E-201")
    assert pair.pearson_r == pytest.approx(1.0, abs=0.001)
    assert pair.strength == "STRONG"
    assert pair.direction == "POSITIVE"
    assert "does not imply causality" in pair.causality_note.lower()

    missing = next(r for r in results if r.asset_a == "K-201" and r.asset_b == "V-201")
    assert missing.strength == "INSUFFICIENT_DATA"
    assert missing.pearson_r is None


def test_historical_replay_is_deterministic_and_reproducible():
    svc = AdvancedIntelligenceService()
    case_id = "CASE-P9-REPLAY-01"
    debrief_service.create_draft(
        case_id=case_id,
        equipment_id="F-201A",
        operator_findings="Elevated COT observed alongside burner fouling.",
        proposed_lessons=["Inspect burner tips on COT drift > 8C."],
        actor="op_replay",
    )

    r1 = svc.replay_incident(case_id)
    r2 = svc.replay_incident(case_id)
    assert r1.status == "ok"
    assert r1.reproducible is True
    assert r1.replay_digest == r2.replay_digest
    assert r1.lessons_count >= 1
    assert any(ev.event_kind == "debrief" for ev in r1.timeline)


def test_counterfactual_simulation_never_mutates_live_plant_state():
    plant_state_service.reset_state()
    now_dt = datetime.now(timezone.utc)
    plant_state_service.update_telemetry(
        ProcessTelemetry(
            event_id="p9_live_cot",
            timestamp=now_dt,
            plant_id="PLANT-ETH-01",
            unit_id="UNIT-CRACK-01",
            asset_id="F-201A",
            sensor_id="TI-201",
            tag="TI-201",
            parameter="COT",
            value=842.0,
            unit="C",
            quality=SensorQuality.GOOD,
            source="test_p9",
        )
    )
    before_val = next(
        pt.value for pt in plant_state_service.get_current_state().telemetry.values() if pt.tag == "TI-201"
    )

    svc = AdvancedIntelligenceService()
    result = svc.run_counterfactual(
        CounterfactualScenario(
            asset_id="F-201A",
            scenario_name="High COT + Active Permit",
            cot_delta_c=32.0,
            permit_active=True,
            feed_rate_pct=115.0,
        )
    )
    after_val = next(
        pt.value for pt in plant_state_service.get_current_state().telemetry.values() if pt.tag == "TI-201"
    )

    assert after_val == before_val  # Live plant state completely untouched
    assert result.is_simulated is True
    assert result.live_state_mutated is False
    assert "SIMULATED COUNTERFACTUAL" in result.label
    assert result.counterfactual_outcome["risk_score"] > result.baseline_outcome["risk_score"]
    assert len(result.assumptions) > 0
    assert len(result.limitations) > 0


@pytest.mark.asyncio
async def test_phase9_api_endpoints():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        r_pred = await client.get("/api/intelligence/predict", params={"asset_id": "F-201A", "parameter": "COT"})
        assert r_pred.status_code == 200
        assert r_pred.json()["is_prediction"] is True

        r_cf = await client.post(
            "/api/intelligence/counterfactual",
            json={"asset_id": "F-201A", "scenario_name": "API What-If", "cot_delta_c": 15.0},
        )
        assert r_cf.status_code == 200
        body = r_cf.json()
        assert body["is_simulated"] is True
        assert body["live_state_mutated"] is False

        r_404 = await client.get("/api/intelligence/replay/NONEXISTENT-CASE-999")
        assert r_404.status_code == 404
