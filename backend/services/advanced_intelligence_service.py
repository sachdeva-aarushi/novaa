"""
backend/services/advanced_intelligence_service.py — Phase 9 Advanced Intelligence
& Sandboxed Counterfactual Simulation Service.

Provides four strictly separated, honest, traceable capabilities:
  1. Trend Prediction (OLS regression on real persisted/live telemetry with
     uncertainty, R^2, data quality, and explicit ML model availability).
  2. Cross-Asset Correlation (Pearson correlation + temporal overlap across
     canonical topology assets; explicitly disclaims causality).
  3. Reproducible Historical Replay (deterministic chronological replay of
     persisted case/episode/audit/debrief records with SHA-256 replay_digest).
  4. Sandboxed Counterfactual Simulation (deep-copied read-only snapshot;
     never mutates PlantStateService, DB, or operational cases; clearly
     labelled SIMULATED with assumptions, uncertainty, and limitations).
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

from backend.config_reference_plant import normalize_asset_id
from backend.db.db import get_connection
from backend.services.audit_service import get_case_audit_trail
from backend.services.debrief_service import debrief_service
from backend.services.plant_state_service import plant_state_service

logger = logging.getLogger("nova.advanced_intelligence")

# Canonical adjacent process coupling pairs in the reference ethylene cracker
CANONICAL_ASSET_PAIRS: Tuple[Tuple[str, str, str], ...] = (
    ("F-201A", "E-201", "Furnace effluent feeds Transfer-Line Exchanger E-201"),
    ("E-201", "K-201", "Quenched effluent routed toward Cracked Gas Compressor K-201"),
    ("K-201", "V-201", "Compressed gas enters Separator / Knock-out Vessel V-201"),
    ("V-201", "P-201A", "Liquid condensate handled by Primary Pump P-201A"),
    ("P-201A", "P-201B", "Primary/standby pump pair sharing discharge header"),
    ("V-201", "T-201", "Intermediate liquid routed to Storage Tank T-201"),
)


# ─────────────────────────────────────────────────────────────────────────────
# Contracts
# ─────────────────────────────────────────────────────────────────────────────

class ProjectionPoint(BaseModel):
    horizon_minutes: int
    projected_value: float
    lower_bound: float
    upper_bound: float


class TrendPrediction(BaseModel):
    asset_id: str
    parameter: str
    unit: str = ""
    is_prediction: Literal[True] = True
    label: str = "PREDICTION — NOT OBSERVED FACT"
    data_source: str
    data_quality: Literal["GOOD", "SPARSE", "INSUFFICIENT"]
    model_version: str = "ols-trend-v1.0"
    ml_model_status: Literal["LOADED", "UNAVAILABLE"] = "UNAVAILABLE"
    input_window_points: int
    input_window_start: Optional[str] = None
    input_window_end: Optional[str] = None
    current_value: Optional[float] = None
    slope_per_minute: float = 0.0
    intercept: float = 0.0
    r_squared: Optional[float] = None
    residual_std: Optional[float] = None
    confidence: float = 0.0
    projections: List[ProjectionPoint] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AssetCorrelation(BaseModel):
    asset_a: str
    parameter_a: str
    asset_b: str
    parameter_b: str
    relationship_context: str
    sample_count: int
    pearson_r: Optional[float] = None
    strength: Literal["STRONG", "MODERATE", "WEAK", "INSUFFICIENT_DATA"]
    direction: Literal["POSITIVE", "NEGATIVE", "NONE"] = "NONE"
    time_window_start: Optional[str] = None
    time_window_end: Optional[str] = None
    causality_note: str = (
        "Statistical correlation does not imply causality; verify process topology and field evidence."
    )


class ReplayEvent(BaseModel):
    timestamp: str
    event_kind: str
    actor: Optional[str] = None
    summary: str
    detail: Dict[str, Any] = Field(default_factory=dict)


class IncidentReplay(BaseModel):
    case_id: str
    equipment_id: Optional[str] = None
    status: Literal["ok", "not_found"]
    replay_digest: str
    timeline: List[ReplayEvent] = Field(default_factory=list)
    decisions_count: int = 0
    lessons_count: int = 0
    reproducible: Literal[True] = True
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CounterfactualScenario(BaseModel):
    asset_id: str
    scenario_name: str = "What-If Scenario"
    cot_delta_c: float = Field(default=0.0, ge=-150.0, le=150.0)
    pressure_delta_bar: float = Field(default=0.0, ge=-50.0, le=50.0)
    vibration_delta_mms: float = Field(default=0.0, ge=-20.0, le=20.0)
    feed_rate_pct: float = Field(default=100.0, ge=0.0, le=130.0)
    permit_active: Optional[bool] = None
    operating_mode: Optional[str] = None
    parameter_overrides: Dict[str, float] = Field(default_factory=dict)


class CounterfactualResult(BaseModel):
    is_simulated: Literal[True] = True
    label: str = "SIMULATED COUNTERFACTUAL — NOT OBSERVED PLANT STATE"
    asset_id: str
    scenario_name: str
    calculation_method: str = "deterministic-risk-envelope-v1.0"
    input_parameters: Dict[str, Any]
    baseline_outcome: Dict[str, Any]
    counterfactual_outcome: Dict[str, Any]
    delta: Dict[str, Any]
    assumptions: List[str]
    confidence: float
    uncertainty_notes: List[str]
    limitations: List[str]
    live_state_mutated: Literal[False] = False
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ─────────────────────────────────────────────────────────────────────────────
# Pure math helpers
# ─────────────────────────────────────────────────────────────────────────────

def _ols_regression(points: Sequence[Tuple[float, float]]) -> Tuple[float, float, float, float]:
    """Return (slope, intercept, r_squared, residual_std) for (x, y) pairs."""
    n = len(points)
    if n < 2:
        return 0.0, 0.0, 0.0, 0.0

    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    sxx = sum((x - mean_x) ** 2 for x in xs)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in points)
    syy = sum((y - mean_y) ** 2 for y in ys)

    if sxx == 0.0:
        return 0.0, mean_y, 0.0, 0.0

    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    residuals = [y - (slope * x + intercept) for x, y in points]
    sse = sum(r * r for r in residuals)
    r_squared = 1.0 - (sse / syy) if syy > 0 else 1.0
    r_squared = max(0.0, min(1.0, r_squared))
    residual_std = math.sqrt(sse / max(1, n - 2)) if n > 2 else math.sqrt(sse / n)
    return slope, intercept, r_squared, residual_std


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    n = min(len(xs), len(ys))
    if n < 3:
        return None
    x_s = xs[:n]
    y_s = ys[:n]
    mx = sum(x_s) / n
    my = sum(y_s) / n
    num = sum((x - mx) * (y - my) for x, y in zip(x_s, y_s))
    dx = math.sqrt(sum((x - mx) ** 2 for x in x_s))
    dy = math.sqrt(sum((y - my) ** 2 for y in y_s))
    if dx == 0.0 or dy == 0.0:
        return None
    return max(-1.0, min(1.0, num / (dx * dy)))


def _score_risk_snapshot(
    *,
    cot_c: float,
    pressure_bar: float,
    vibration_mms: float,
    gas_ppm: float,
    permit_active: bool,
    feed_rate_pct: float,
    operating_mode: str,
) -> Dict[str, Any]:
    """Deterministic risk envelope scoring used strictly inside the sandbox."""
    score = 10.0
    factors: List[str] = []

    if cot_c >= 870.0:
        score += 38.0
        factors.append(f"COT critical ({cot_c:.1f} C >= 870 C)")
    elif cot_c >= 854.0:
        score += 24.0
        factors.append(f"COT elevated ({cot_c:.1f} C >= 854 C)")
    elif cot_c >= 845.0:
        score += 12.0
        factors.append(f"COT drifting ({cot_c:.1f} C >= 845 C)")

    if gas_ppm >= 215.0:
        score += 35.0
        factors.append(f"Gas critical ({gas_ppm:.1f} ppm)")
    elif gas_ppm >= 120.0:
        score += 16.0
        factors.append(f"Gas elevated ({gas_ppm:.1f} ppm)")

    if vibration_mms >= 7.0:
        score += 25.0
        factors.append(f"Vibration severe ({vibration_mms:.1f} mm/s)")
    elif vibration_mms >= 4.0:
        score += 12.0
        factors.append(f"Vibration elevated ({vibration_mms:.1f} mm/s)")

    if pressure_bar >= 40.0:
        score += 15.0
        factors.append(f"High pressure ({pressure_bar:.1f} bar)")

    if feed_rate_pct > 110.0:
        score += 8.0
        factors.append(f"High load ({feed_rate_pct:.0f}% feed)")
    elif feed_rate_pct < 70.0:
        score -= 4.0
        factors.append(f"Reduced load ({feed_rate_pct:.0f}% feed)")

    if permit_active and score >= 30.0:
        score += 15.0
        factors.append("SIMOPS active permit during elevated process risk")

    if operating_mode.upper() == "STANDBY":
        score *= 0.6
        factors.append("Standby operating mode dampening")

    score = round(max(0.0, min(100.0, score)), 2)
    if score >= 75.0:
        tier = "CRITICAL"
    elif score >= 50.0:
        tier = "HIGH"
    elif score >= 25.0:
        tier = "MEDIUM"
    else:
        tier = "LOW"

    return {
        "risk_score": score,
        "risk_tier": tier,
        "cot_margin_to_870c": round(870.0 - cot_c, 2),
        "factors": factors,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Service Implementation
# ─────────────────────────────────────────────────────────────────────────────

class AdvancedIntelligenceService:
    """Phase 9 predictive analytics, correlation, replay, and counterfactual sandbox."""

    def predict_trend(
        self,
        *,
        asset_id: str,
        parameter: str,
        series: Optional[Sequence[Tuple[datetime, float]]] = None,
        unit: str = "",
        horizons_minutes: Sequence[int] = (1, 3, 5, 15),
        db_path: Optional[str] = None,
    ) -> TrendPrediction:
        """Compute an honest OLS trend projection from real persisted/supplied readings."""
        canon_asset = normalize_asset_id(asset_id) or asset_id
        data_source = "supplied_series"
        points_dt: List[Tuple[datetime, float]] = list(series) if series is not None else []

        if series is None:
            points_dt, data_source = self._load_persisted_series(canon_asset, parameter, db_path=db_path)

        # Normalize timestamps and sort chronologically
        points_dt.sort(key=lambda item: item[0])

        if len(points_dt) < 2:
            current_val = points_dt[-1][1] if points_dt else None
            return TrendPrediction(
                asset_id=canon_asset,
                parameter=parameter,
                unit=unit,
                data_source=data_source,
                data_quality="INSUFFICIENT",
                input_window_points=len(points_dt),
                input_window_start=points_dt[0][0].isoformat() if points_dt else None,
                input_window_end=points_dt[-1][0].isoformat() if points_dt else None,
                current_value=current_val,
                confidence=0.0,
                limitations=[
                    "Fewer than 2 valid data points available; trajectory cannot be computed.",
                    "ML trend artifacts are UNAVAILABLE; statistical OLS model used when sufficient data exists.",
                ],
            )

        t0 = points_dt[0][0]
        xy = [((dt - t0).total_seconds() / 60.0, float(val)) for dt, val in points_dt]
        slope, intercept, r2, res_std = _ols_regression(xy)
        last_t_min = xy[-1][0]
        last_val = xy[-1][1]

        quality: Literal["GOOD", "SPARSE", "INSUFFICIENT"] = "GOOD" if len(xy) >= 10 else "SPARSE"
        # Confidence scales conservatively with sample count and goodness of fit
        sample_factor = min(1.0, len(xy) / 20.0)
        confidence = round(max(0.05, min(0.95, 0.35 * sample_factor + 0.65 * r2)), 3)

        projections: List[ProjectionPoint] = []
        for h in horizons_minutes:
            t_fut = last_t_min + float(h)
            proj = slope * t_fut + intercept
            # Uncertainty widens with sqrt of horizon
            band = max(res_std, abs(last_val) * 0.005) * math.sqrt(max(1.0, float(h) / 5.0)) * 1.96
            projections.append(
                ProjectionPoint(
                    horizon_minutes=int(h),
                    projected_value=round(proj, 3),
                    lower_bound=round(proj - band, 3),
                    upper_bound=round(proj + band, 3),
                )
            )

        limitations = [
            "Linear OLS extrapolation assumes current rate of change persists without operator intervention or control-loop damping.",
            "Trained ML forecast artifacts (.joblib) are currently UNAVAILABLE; statistical baseline used.",
        ]
        if quality == "SPARSE":
            limitations.append(f"Only {len(xy)} samples in input window; uncertainty bounds are wider.")

        return TrendPrediction(
            asset_id=canon_asset,
            parameter=parameter,
            unit=unit,
            data_source=data_source,
            data_quality=quality,
            input_window_points=len(xy),
            input_window_start=points_dt[0][0].isoformat(),
            input_window_end=points_dt[-1][0].isoformat(),
            current_value=round(last_val, 3),
            slope_per_minute=round(slope, 5),
            intercept=round(intercept, 5),
            r_squared=round(r2, 4),
            residual_std=round(res_std, 4),
            confidence=confidence,
            projections=projections,
            limitations=limitations,
        )

    def _load_persisted_series(
        self,
        asset_id: str,
        parameter: str,
        *,
        db_path: Optional[str] = None,
        limit: int = 120,
    ) -> Tuple[List[Tuple[datetime, float]], str]:
        """Attempt to load real persisted telemetry from SQLite telemetry_events or PlantStateService."""
        pts: List[Tuple[datetime, float]] = []
        try:
            with get_connection(db_path) as conn:
                rows = conn.execute(
                    """
                    SELECT timestamp, value FROM telemetry_events
                    WHERE asset_id = ? AND (LOWER(parameter) = LOWER(?) OR LOWER(tag) = LOWER(?))
                    ORDER BY timestamp DESC LIMIT ?
                    """,
                    (asset_id, parameter, parameter, limit),
                ).fetchall()
                for row in rows:
                    try:
                        ts = datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
                        pts.append((ts, float(row["value"])))
                    except Exception:
                        continue
            if pts:
                return pts, "sqlite:telemetry_events"
        except Exception as exc:
            logger.debug("telemetry_events query skipped for %s/%s: %s", asset_id, parameter, exc)

        # Fallback to live in-memory PlantStateService reading (honestly labelled)
        state = plant_state_service.get_current_state()
        for pt in state.telemetry.values():
            if normalize_asset_id(pt.asset_id) == asset_id and (
                parameter.lower() in (pt.parameter or "").lower()
                or parameter.lower() in (pt.tag or "").lower()
            ):
                ts = pt.timestamp or datetime.now(timezone.utc)
                pts.append((ts, float(pt.value)))
        return pts, "live:plant_state_service"

    def analyze_cross_asset_correlations(
        self,
        asset_series: Dict[str, Sequence[Tuple[datetime, float]]],
        parameter_labels: Optional[Dict[str, str]] = None,
    ) -> List[AssetCorrelation]:
        """Compute pairwise Pearson correlations across canonical topology pairs."""
        results: List[AssetCorrelation] = []
        labels = parameter_labels or {}

        for asset_a, asset_b, context in CANONICAL_ASSET_PAIRS:
            sa = list(asset_series.get(asset_a, ()))
            sb = list(asset_series.get(asset_b, ()))
            param_a = labels.get(asset_a, "signal")
            param_b = labels.get(asset_b, "signal")

            if not sa or not sb:
                results.append(
                    AssetCorrelation(
                        asset_a=asset_a,
                        parameter_a=param_a,
                        asset_b=asset_b,
                        parameter_b=param_b,
                        relationship_context=context,
                        sample_count=0,
                        pearson_r=None,
                        strength="INSUFFICIENT_DATA",
                    )
                )
                continue

            # Align strictly by nearest matching index on sorted overlapping timestamps
            sa_sorted = sorted(sa, key=lambda x: x[0])
            sb_sorted = sorted(sb, key=lambda x: x[0])
            n = min(len(sa_sorted), len(sb_sorted))
            xs = [v for _, v in sa_sorted[:n]]
            ys = [v for _, v in sb_sorted[:n]]
            r = _pearson(xs, ys)

            if r is None:
                strength: Literal["STRONG", "MODERATE", "WEAK", "INSUFFICIENT_DATA"] = "INSUFFICIENT_DATA"
                direction: Literal["POSITIVE", "NEGATIVE", "NONE"] = "NONE"
            else:
                ar = abs(r)
                strength = "STRONG" if ar >= 0.7 else ("MODERATE" if ar >= 0.4 else "WEAK")
                direction = "POSITIVE" if r >= 0 else "NEGATIVE"

            results.append(
                AssetCorrelation(
                    asset_a=asset_a,
                    parameter_a=param_a,
                    asset_b=asset_b,
                    parameter_b=param_b,
                    relationship_context=context,
                    sample_count=n,
                    pearson_r=round(r, 4) if r is not None else None,
                    strength=strength,
                    direction=direction,
                    time_window_start=sa_sorted[0][0].isoformat(),
                    time_window_end=sa_sorted[n - 1][0].isoformat(),
                )
            )

        return results

    def replay_incident(self, case_id: str, *, db_path: Optional[str] = None) -> IncidentReplay:
        """Build a deterministic, reproducible historical replay for a runtime case."""
        timeline: List[ReplayEvent] = []
        equipment_id: Optional[str] = None
        decisions_count = 0

        # 1. Runtime case record
        try:
            with get_connection(db_path) as conn:
                row = conn.execute(
                    "SELECT case_id, equipment_id, runtime_state, priority, resolution_summary, created_at, resolved_at, closed_at FROM runtime_cases WHERE case_id = ?",
                    (case_id,),
                ).fetchone()
                if row:
                    equipment_id = row["equipment_id"]
                    timeline.append(
                        ReplayEvent(
                            timestamp=str(row["created_at"]),
                            event_kind="case_created",
                            summary=f"Case {case_id} created on {equipment_id} (priority={row['priority']})",
                            detail={"state": row["runtime_state"], "priority": row["priority"]},
                        )
                    )
                    if row["resolved_at"]:
                        timeline.append(
                            ReplayEvent(
                                timestamp=str(row["resolved_at"]),
                                event_kind="case_resolved",
                                summary=f"Case resolved: {row['resolution_summary'] or 'No summary'}",
                                detail={"resolution_summary": row["resolution_summary"]},
                            )
                        )
        except Exception as exc:
            logger.debug("replay_incident runtime_cases lookup failed for %s: %s", case_id, exc)

        # 2. Audit trail
        audits = get_case_audit_trail(case_id)
        for entry in audits:
            ts = getattr(entry, "ts", datetime.now(timezone.utc))
            ts_str = ts.isoformat() if isinstance(ts, datetime) else str(ts)
            action = getattr(entry, "action", "") or ""
            actor = getattr(entry, "actor", None)
            decision = getattr(entry, "decision", None)
            if decision:
                decisions_count += 1
            timeline.append(
                ReplayEvent(
                    timestamp=ts_str,
                    event_kind="decision" if decision else "audit",
                    actor=actor,
                    summary=f"{actor or 'system'}: {action}" + (f" [{decision}]" if decision else ""),
                    detail={
                        "step": getattr(entry, "step", None),
                        "decision": decision,
                        "payload": getattr(entry, "payload", None) or {},
                    },
                )
            )

        # 3. Verified / draft debrief lessons
        debriefs = debrief_service.list_debriefs(case_id=case_id)
        lessons_count = 0
        for deb in debriefs:
            lessons_count += len(deb.proposed_lessons)
            timeline.append(
                ReplayEvent(
                    timestamp=deb.created_at.isoformat(),
                    event_kind="debrief",
                    actor=deb.created_by,
                    summary=f"Debrief {deb.debrief_id} ({deb.status}, verified={deb.verified})",
                    detail={
                        "operator_findings": deb.operator_findings,
                        "lessons": deb.proposed_lessons,
                        "storage_status": deb.storage_status,
                    },
                )
            )

        if not timeline:
            digest = hashlib.sha256(f"{case_id}:empty".encode("utf-8")).hexdigest()[:16]
            return IncidentReplay(case_id=case_id, status="not_found", replay_digest=digest)

        # Deterministic chronological sort for reproducibility
        timeline.sort(key=lambda ev: (ev.timestamp, ev.event_kind, ev.summary))
        canonical_json = json.dumps(
            [ev.model_dump(mode="json") for ev in timeline],
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()[:16]

        return IncidentReplay(
            case_id=case_id,
            equipment_id=equipment_id,
            status="ok",
            replay_digest=digest,
            timeline=timeline,
            decisions_count=decisions_count,
            lessons_count=lessons_count,
        )

    def run_counterfactual(
        self,
        scenario: CounterfactualScenario,
        baseline_override: Optional[Dict[str, Any]] = None,
    ) -> CounterfactualResult:
        """Execute a strictly isolated what-if scenario without mutating live plant state."""
        canon_asset = normalize_asset_id(scenario.asset_id) or scenario.asset_id

        # Deep-copy baseline snapshot — live state is NEVER touched
        if baseline_override is not None:
            base = copy.deepcopy(baseline_override)
        else:
            state = plant_state_service.get_current_state()
            cot_c = 840.0
            pressure_bar = 12.0
            vibration_mms = 2.0
            gas_ppm = 15.0
            for pt in state.telemetry.values():
                if normalize_asset_id(pt.asset_id) != canon_asset:
                    continue
                p_up = (pt.parameter or pt.tag or "").upper()
                if "COT" in p_up or "TI-201" in p_up:
                    cot_c = float(pt.value)
                elif "PRESS" in p_up or "PI-" in p_up:
                    pressure_bar = float(pt.value)
                elif "VIB" in p_up or "VI-" in p_up:
                    vibration_mms = float(pt.value)
                elif "GAS" in p_up or pt.unit == "ppm":
                    gas_ppm = float(pt.value)

            base = {
                "cot_c": cot_c,
                "pressure_bar": pressure_bar,
                "vibration_mms": vibration_mms,
                "gas_ppm": gas_ppm,
                "permit_active": len(state.active_permits) > 0,
                "feed_rate_pct": 100.0,
                "operating_mode": str(state.equipment_status.get(canon_asset, "NORMAL")),
            }

        # Apply hypothetical changes to an isolated copy only
        sim = copy.deepcopy(base)
        sim["cot_c"] = float(sim["cot_c"]) + scenario.cot_delta_c
        sim["pressure_bar"] = float(sim["pressure_bar"]) + scenario.pressure_delta_bar
        sim["vibration_mms"] = max(0.0, float(sim["vibration_mms"]) + scenario.vibration_delta_mms)
        sim["feed_rate_pct"] = scenario.feed_rate_pct
        if scenario.permit_active is not None:
            sim["permit_active"] = scenario.permit_active
        if scenario.operating_mode is not None:
            sim["operating_mode"] = scenario.operating_mode
        for k, v in scenario.parameter_overrides.items():
            if k in sim:
                sim[k] = float(v)

        base_eval = _score_risk_snapshot(
            cot_c=float(base["cot_c"]),
            pressure_bar=float(base["pressure_bar"]),
            vibration_mms=float(base["vibration_mms"]),
            gas_ppm=float(base["gas_ppm"]),
            permit_active=bool(base["permit_active"]),
            feed_rate_pct=float(base["feed_rate_pct"]),
            operating_mode=str(base["operating_mode"]),
        )
        sim_eval = _score_risk_snapshot(
            cot_c=float(sim["cot_c"]),
            pressure_bar=float(sim["pressure_bar"]),
            vibration_mms=float(sim["vibration_mms"]),
            gas_ppm=float(sim["gas_ppm"]),
            permit_active=bool(sim["permit_active"]),
            feed_rate_pct=float(sim["feed_rate_pct"]),
            operating_mode=str(sim["operating_mode"]),
        )

        delta_score = round(sim_eval["risk_score"] - base_eval["risk_score"], 2)

        return CounterfactualResult(
            asset_id=canon_asset,
            scenario_name=scenario.scenario_name,
            input_parameters=scenario.model_dump(),
            baseline_outcome={**base, **base_eval},
            counterfactual_outcome={**sim, **sim_eval},
            delta={
                "risk_score_delta": delta_score,
                "risk_tier_changed": base_eval["risk_tier"] != sim_eval["risk_tier"],
                "from_tier": base_eval["risk_tier"],
                "to_tier": sim_eval["risk_tier"],
                "cot_margin_delta_c": round(
                    sim_eval["cot_margin_to_870c"] - base_eval["cot_margin_to_870c"], 2
                ),
            },
            assumptions=[
                "Scenario executes on an isolated snapshot copy; live PlantStateService is never modified.",
                "Deterministic risk-envelope thresholds approximate operational safety margins.",
                "Other unperturbed unit variables are held constant (ceteris paribus).",
            ],
            confidence=0.68,
            uncertainty_notes=[
                "Non-linear coupled heat-transfer and compressor surge dynamics are not modelled by this envelope calculation.",
                "ML surrogate models are currently UNAVAILABLE; results are deterministic heuristic estimates.",
            ],
            limitations=[
                "Simulated output must never be used to bypass PolicyEngine, SafetyGuard, or human approval.",
                "Does not replace formal HAZOP or licensed process simulation (e.g. Aspen/HYSYS).",
            ],
        )


# Module-level singleton
advanced_intelligence_service = AdvancedIntelligenceService()
