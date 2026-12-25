"""
backend/api/routes_advanced_intelligence.py — Phase 9 REST Endpoints.

Exposes:
  - GET  /api/intelligence/predict          → Trend prediction (labelled PREDICTION)
  - POST /api/intelligence/correlations     → Cross-asset correlation analysis
  - GET  /api/intelligence/replay/{case_id} → Deterministic historical replay
  - POST /api/intelligence/counterfactual   → Sandboxed what-if simulation (read-only)
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.services.advanced_intelligence_service import (
    CounterfactualScenario,
    advanced_intelligence_service,
)

router = APIRouter(prefix="/api/intelligence", tags=["advanced-intelligence"])


class CorrelationSeriesPoint(BaseModel):
    timestamp: datetime
    value: float


class CorrelationRequest(BaseModel):
    asset_series: Dict[str, List[CorrelationSeriesPoint]] = Field(default_factory=dict)
    parameter_labels: Dict[str, str] = Field(default_factory=dict)


@router.get("/predict")
async def predict_asset_trend(
    asset_id: str = Query(..., description="Canonical asset ID, e.g. F-201A"),
    parameter: str = Query(..., description="Parameter or sensor tag, e.g. COT"),
    unit: str = Query(default=""),
) -> Dict[str, Any]:
    """Return OLS trend prediction built from persisted or live readings."""
    pred = advanced_intelligence_service.predict_trend(
        asset_id=asset_id,
        parameter=parameter,
        unit=unit,
    )
    return pred.model_dump(mode="json")


@router.post("/correlations")
async def compute_correlations(payload: CorrelationRequest) -> Dict[str, Any]:
    """Analyze pairwise statistical correlations across canonical plant assets."""
    converted: Dict[str, List[Tuple[datetime, float]]] = {
        asset: [(p.timestamp, p.value) for p in pts]
        for asset, pts in payload.asset_series.items()
    }
    results = advanced_intelligence_service.analyze_cross_asset_correlations(
        converted, parameter_labels=payload.parameter_labels
    )
    return {"correlations": [r.model_dump(mode="json") for r in results]}


@router.get("/replay/{case_id}")
async def replay_case(case_id: str) -> Dict[str, Any]:
    """Return deterministic, reproducible historical replay for a runtime case."""
    replay = advanced_intelligence_service.replay_incident(case_id)
    if replay.status == "not_found":
        raise HTTPException(status_code=404, detail=f"No replay records found for case '{case_id}'.")
    return replay.model_dump(mode="json")


@router.post("/counterfactual")
async def run_counterfactual_simulation(scenario: CounterfactualScenario) -> Dict[str, Any]:
    """Run an isolated counterfactual what-if simulation without mutating live state."""
    result = advanced_intelligence_service.run_counterfactual(scenario)
    return result.model_dump(mode="json")
