"""
backend/api/routes_industrial.py — Canonical Industrial REST API Endpoints.

Provides strongly-typed REST routes for:
- Plant, Unit, Asset, Sensor topology
- Real-time telemetry ingestion and querying
- Alarms, Maintenance, Permits, and Occupancy tracking
- Aggregated Plant State inspection
- Pluggable ML Model status and inference
- Deterministic Industrial Risk evaluation
- Operational Episode lifecycle inspection
- Semantic memory search and grounded Copilot querying
- Audit trail log inspection
"""
from __future__ import annotations

import logging
import uuid
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.config_reference_plant import (
    REFERENCE_ASSETS,
    REFERENCE_PLANT,
    REFERENCE_UNITS,
    get_reference_plant_summary,
)
from backend.db.db import get_connection
from backend.ml.features.extractor import FeatureExtractor
from backend.ml.inference.pipeline import ml_pipeline
from backend.ml.registry.registry import model_registry
from backend.models.evidence import EvidencePackage, HistoricalMatch
from backend.models.industrial_domain import (
    Alarm,
    IndustrialRiskAssessment,
    MaintenanceRecord,
    MLAssessment,
    OccupancyRecord,
    OperatingMode,
    OperationalEpisode,
    Permit,
    PlantState,
    ProcessTelemetry,
    RiskTier,
)
from backend.services.episode_engine import episode_engine
from backend.services.industrial_risk_service import industrial_risk_engine
from backend.services.plant_state_service import plant_state_service

logger = logging.getLogger("nova.api.industrial")

router = APIRouter(tags=["industrial"])


# ──────────────────────────────────────────────────────────────────────────────
# Topology: Plants, Units, Assets, Sensors
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/plants")
@router.get("/api/plants")
async def get_plants() -> List[Dict[str, Any]]:
    return [REFERENCE_PLANT.model_dump()]


@router.get("/units")
@router.get("/api/units")
async def get_units() -> List[Dict[str, Any]]:
    return [u.model_dump() for u in REFERENCE_UNITS]


@router.get("/assets")
@router.get("/api/assets")
async def get_assets() -> List[Dict[str, Any]]:
    return REFERENCE_ASSETS


@router.get("/sensors")
@router.get("/api/sensors")
async def get_sensors() -> List[Dict[str, Any]]:
    summary = get_reference_plant_summary()
    return summary.get("sensors", [])


# ──────────────────────────────────────────────────────────────────────────────
# Telemetry
# ──────────────────────────────────────────────────────────────────────────────

@router.post("/telemetry")
@router.post("/api/telemetry")
async def ingest_telemetry(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Ingest canonical telemetry reading into PlantState and Episode correlation."""
    try:
        telem = ProcessTelemetry(**payload)
        plant_state_service.update_telemetry(telem)
        episode_engine.correlate_observation(asset_id=telem.asset_id, telemetry=telem)
        return {"status": "ingested", "event_id": telem.event_id, "asset_id": telem.asset_id}
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid telemetry payload: {exc}")


@router.get("/telemetry")
@router.get("/api/telemetry")
async def get_telemetry(asset_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retrieve recent telemetry observations."""
    state = plant_state_service.get_current_state()
    readings = list(state.telemetry.values())
    if asset_id:
        readings = [r for r in readings if r.asset_id == asset_id]
    return [r.model_dump() for r in readings]


@router.get("/telemetry/timeseries")
@router.get("/api/telemetry/timeseries")
async def get_telemetry_timeseries(
    asset_id: str = Query(default="F-201A"),
    limit: int = Query(default=30, ge=1, le=100),
) -> List[Dict[str, Any]]:
    """Retrieve historical time-series observations for an asset."""
    from backend.db.db import get_db
    entries = []
    try:
        async with get_db() as db:
            cur = await db.execute(
                """
                SELECT id, ts, zone_id, sensor_type, value, unit, is_anomaly
                FROM sensor_readings
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cur.fetchall()
            for r in rows:
                entries.append(dict(r))
    except Exception as exc:
        logger.warning("Telemetry timeseries query fallback: %s", exc)
    return entries


# ──────────────────────────────────────────────────────────────────────────────
# Alarms, Maintenance, Permits, Occupancy
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/alarms")
@router.get("/api/alarms")
async def get_alarms() -> List[Dict[str, Any]]:
    state = plant_state_service.get_current_state()
    return [a.model_dump() for a in state.active_alarms]


@router.post("/alarms")
@router.post("/api/alarms")
async def create_alarm(payload: Dict[str, Any]) -> Dict[str, Any]:
    alarm = plant_state_service.update_alarm(payload)
    episode_engine.correlate_observation(asset_id=alarm.asset_id, alarms=[alarm])
    return {"status": "created", "alarm_id": alarm.alarm_id}


@router.post("/alarms/{alarm_id}/acknowledge")
@router.post("/api/alarms/{alarm_id}/acknowledge")
async def acknowledge_alarm(alarm_id: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    state = plant_state_service.get_current_state()
    target_alarm = None
    for a in state.active_alarms:
        if a.alarm_id == alarm_id:
            target_alarm = a
            break
    if not target_alarm:
        raise HTTPException(status_code=404, detail=f"Alarm '{alarm_id}' not found among active alarms.")

    data = target_alarm.model_dump()
    data["state"] = "ACKNOWLEDGED"
    data["acknowledged"] = True
    updated = plant_state_service.update_alarm(data)

    actor = (payload or {}).get("actor", "OPERATOR")
    notes = (payload or {}).get("notes")
    try:
        from backend.services.audit_service import write_audit_entry
        write_audit_entry(
            case_id="ALARM",
            action="ALARM_ACKNOWLEDGE",
            actor=actor,
            payload={"alarm_id": alarm_id, "tag": updated.tag, "notes": notes},
            step="OPERATIONAL",
        )
    except Exception as exc:
        logger.warning("Failed to record alarm acknowledgement audit: %s", exc)

    return updated.model_dump()



@router.get("/maintenance")
@router.get("/api/maintenance")
async def get_maintenance() -> List[Dict[str, Any]]:
    state = plant_state_service.get_current_state()
    return [m.model_dump() for m in state.active_maintenance]


@router.post("/maintenance")
@router.post("/api/maintenance")
async def create_maintenance(payload: Dict[str, Any]) -> Dict[str, Any]:
    record = plant_state_service.update_maintenance(payload)
    episode_engine.correlate_observation(asset_id=record.asset_id, maintenance=[record])
    return {"status": "registered", "record_id": record.record_id}


@router.get("/permits")
@router.get("/api/permits")
async def get_permits() -> List[Dict[str, Any]]:
    state = plant_state_service.get_current_state()
    return [p.model_dump() if hasattr(p, "model_dump") else p for p in state.active_permits]


@router.post("/permits")
@router.post("/api/permits")
async def create_permit(payload: Dict[str, Any]) -> Dict[str, Any]:
    permit = plant_state_service.update_permit(payload)
    asset_id = getattr(permit, "asset_id", None) or payload.get("asset_id", "F-201A")
    permit_obj = Permit(**payload) if isinstance(payload, dict) else permit
    episode_engine.correlate_observation(asset_id=asset_id, permits=[permit_obj])
    return {"status": "registered", "permit_id": payload.get("permit_id")}


@router.get("/occupancy")
@router.get("/api/occupancy")
async def get_occupancy() -> Dict[str, int]:
    state = plant_state_service.get_current_state()
    return state.occupancy


# ──────────────────────────────────────────────────────────────────────────────
# Plant State
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/plant-state")
@router.get("/api/plant-state")
async def get_plant_state() -> Dict[str, Any]:
    """Retrieve full authoritative snapshot of current industrial plant state."""
    state = plant_state_service.get_current_state()
    return state.model_dump()


# ──────────────────────────────────────────────────────────────────────────────
# ML Subsystem & Pipeline
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/ml/status")
@router.get("/api/ml/status")
async def get_ml_status() -> Dict[str, Any]:
    """Inspect registered ML models, versions, and weight availability."""
    models = model_registry.list_models()
    return {
        "total_registered_models": len(models),
        "catalog": [
            {
                "name": m.name,
                "version": m.version,
                "model_type": m.model_type,
                "algorithm": m.algorithm,
                "status": m.status,
                "is_artifact_available": model_registry.is_artifact_available(
                    m.name.lower() if m.name.lower() in model_registry._models else m.model_type
                ),
            }
            for m in models
        ],
    }


@router.post("/ml/inference")
@router.post("/api/ml/inference")
async def run_ml_inference(payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Execute the pluggable MLPipeline across all 4 industrial model contracts."""
    data = payload or {}
    asset_id = data.get("asset_id", "F-201A")
    telemetry = data.get("telemetry", {})

    # If telemetry is not supplied, pull from live PlantState
    if not telemetry:
        state = plant_state_service.get_current_state()
        results = ml_pipeline.run_pipeline(input_data=state, asset_id=asset_id)
    else:
        results = ml_pipeline.run_pipeline(input_data=telemetry, asset_id=asset_id)

    # Correlate ML results into active episode
    episode_engine.correlate_observation(asset_id=asset_id, ml_assessments=results)

    return {
        "asset_id": asset_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "assessments": {k: v.model_dump() for k, v in results.items()},
    }


# ──────────────────────────────────────────────────────────────────────────────
# Risk Engine
# ──────────────────────────────────────────────────────────────────────────────

async def _persist_risk_snapshot(assessment: IndustrialRiskAssessment, episode_id: Optional[str] = None) -> None:
    try:
        from backend.db.db import get_db
        import json
        async with get_db() as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO risk_assessments (
                    assessment_id, asset_id, episode_id, timestamp, risk_score, risk_tier, factors_json, policy_version, advisory_only
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assessment.assessment_id,
                    assessment.asset_id,
                    episode_id,
                    assessment.timestamp.isoformat(),
                    assessment.risk_score,
                    assessment.risk_tier.value,
                    json.dumps(assessment.factors),
                    assessment.policy_version,
                    1 if assessment.advisory_only else 0,
                ),
            )
            await db.commit()
    except Exception as exc:
        logger.warning("Failed to persist risk snapshot to DB: %s", exc)


@router.get("/risk")
@router.get("/api/risk")
async def get_risk(asset_id: str = Query(default="F-201A")) -> Dict[str, Any]:
    """Evaluate deterministic multi-factor industrial risk for specified asset."""
    state = plant_state_service.get_current_state()
    ml_results = ml_pipeline.run_pipeline(input_data=state, asset_id=asset_id)
    assessment = industrial_risk_engine.evaluate_plant_state(
        plant_state=state,
        ml_assessments=ml_results,
        target_asset_id=asset_id,
    )
    episode = episode_engine.correlate_observation(asset_id=asset_id, risk=assessment)
    await _persist_risk_snapshot(assessment, episode.episode_id if episode else None)
    return assessment.model_dump()


class RiskEvaluationRequest(BaseModel):
    asset_id: str = "F-201A"
    process_anomaly_score: float = 0.0
    equipment_condition_score: float = 0.0
    alarm_severity: str = "LOW"
    has_active_permit: bool = False
    is_simops: bool = False
    personnel_count_in_zone: int = 0
    asset_criticality: str = "MEDIUM"


@router.post("/risk/evaluate")
@router.post("/api/risk/evaluate")
async def evaluate_risk(req: RiskEvaluationRequest) -> Dict[str, Any]:
    assessment = industrial_risk_engine.evaluate_asset_risk(
        asset_id=req.asset_id,
        process_anomaly_score=req.process_anomaly_score,
        equipment_condition_score=req.equipment_condition_score,
        alarm_severity=req.alarm_severity,
        has_active_permit=req.has_active_permit,
        is_simops=req.is_simops,
        personnel_count_in_zone=req.personnel_count_in_zone,
        asset_criticality=req.asset_criticality,
    )
    episode = episode_engine.correlate_observation(asset_id=req.asset_id, risk=assessment)
    await _persist_risk_snapshot(assessment, episode.episode_id if episode else None)
    return assessment.model_dump()


@router.get("/risk/history")
@router.get("/api/risk/history")
async def get_risk_history(
    asset_id: str = Query(default="F-201A"),
    limit: int = Query(default=30, ge=1, le=100),
) -> List[Dict[str, Any]]:
    """Retrieve historical deterministic risk assessment snapshots for specified asset."""
    from backend.db.db import get_db
    import json
    try:
        async with get_db() as db:
            async with db.execute(
                """
                SELECT assessment_id, asset_id, episode_id, timestamp, risk_score, risk_tier, factors_json, policy_version, advisory_only
                FROM risk_assessments
                WHERE asset_id = ?
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (asset_id, limit),
            ) as cursor:
                rows = await cursor.fetchall()
                if not rows:
                    return []
                results = []
                for row in rows:
                    try:
                        factors = json.loads(row["factors_json"]) if row["factors_json"] else {}
                    except Exception:
                        factors = {}
                    results.append({
                        "assessment_id": row["assessment_id"],
                        "asset_id": row["asset_id"],
                        "episode_id": row["episode_id"],
                        "timestamp": row["timestamp"],
                        "risk_score": float(row["risk_score"]),
                        "risk_tier": row["risk_tier"],
                        "factors": factors,
                        "policy_version": row["policy_version"],
                        "advisory_only": bool(row["advisory_only"]),
                    })
                return results
    except Exception as exc:
        logger.warning("Failed to query risk history: %s", exc)
        return []


# ──────────────────────────────────────────────────────────────────────────────
# Operational Episodes
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/episodes")
@router.get("/api/episodes")
async def get_episodes() -> List[Dict[str, Any]]:
    episodes = episode_engine.list_active_episodes()
    if not episodes:
        state = plant_state_service.get_current_state()
        risk = industrial_risk_engine.evaluate_plant_state(state, target_asset_id="F-201A")
        ep = episode_engine.correlate_observation(
            asset_id="F-201A",
            alarms=state.active_alarms,
            permits=state.active_permits,
            maintenance=state.active_maintenance,
            risk=risk,
        )
        episodes = [ep]
    return [ep.model_dump() for ep in episodes]


@router.get("/episodes/{episode_id}")
@router.get("/api/episodes/{episode_id}")
async def get_episode_by_id(episode_id: str) -> Dict[str, Any]:
    ep = episode_engine.get_episode(episode_id)
    if not ep:
        raise HTTPException(status_code=404, detail=f"Episode {episode_id} not found.")
    return ep.model_dump()


# ──────────────────────────────────────────────────────────────────────────────
# Semantic Memory & Copilot
# ──────────────────────────────────────────────────────────────────────────────

class MemorySearchRequest(BaseModel):
    query: str
    collection: str = "nova_operational_memory"
    top_k: int = 5


@router.post("/memory/search")
@router.post("/api/memory/search")
async def search_memory(req: MemorySearchRequest) -> Dict[str, Any]:
    try:
        from backend.memory.collections import MemoryStore
        store = MemoryStore()
        coll = req.collection if req.collection and req.collection != "nova_operational_memory" else "incidents_historical"
        results = store.search(collection_name=coll, query_text=req.query, top_k=req.top_k)
        if results:
            return {"query": req.query, "collection": coll, "matches": results}
    except Exception as exc:
        logger.warning("Memory search store query failed, falling back to seed incidents: %s", exc)

    try:
        from backend.memory.seed_qdrant import INCIDENTS_HISTORICAL
        query_words = [w.lower() for w in req.query.split() if len(w) > 2]
        scored_matches = []
        for inc in INCIDENTS_HISTORICAL:
            payload = inc.get("payload", {})
            title = str(inc.get("title", ""))
            desc = str(inc.get("description", ""))
            zone = str(payload.get("zone_id", ""))
            equip = str(payload.get("equipment_id", ""))
            factors = " ".join(str(f) for f in payload.get("contributing_factors", []))
            full_text = f"{title} {desc} {zone} {equip} {factors}".lower()

            match_count = sum(1 for w in query_words if w in full_text)
            score = round(min(0.98, 0.72 + 0.08 * match_count), 2) if match_count > 0 else 0.65
            scored_matches.append({
                "id": str(inc.get("id", "")),
                "score": score,
                "title": title,
                "description": desc,
                "payload": payload,
            })
        scored_matches.sort(key=lambda x: x["score"], reverse=True)
        return {"query": req.query, "collection": "incidents_historical", "matches": scored_matches[:req.top_k]}
    except Exception as exc:
        return {"query": req.query, "collection": req.collection, "matches": [], "error": str(exc)}


class CopilotQueryRequest(BaseModel):
    prompt: str
    asset_id: str = "F-201A"


# ──────────────────────────────────────────────────────────────────────────────
# Operational Scope Guardrail (rejects small-talk & off-topic prompts fast)
# ──────────────────────────────────────────────────────────────────────────────

_INDUSTRIAL_KEYWORDS = (
    "plant", "unit", "bay", "asset", "equipment", "telemetry", "sensor", "reading",
    "alarm", "alert", "risk", "hazard", "anomaly", "fault", "trip", "shutdown",
    "furnace", "f-201", "f201", "cot", "tube", "tmt", "coke", "burner", "radiant",
    "exchanger", "e-201", "e201", "tle", "quench", "compressor", "k-201", "k201",
    "c-14", "c-101", "vessel", "v-201", "v201", "pump", "p-201", "p201", "tank",
    "t-201", "t201", "valve", "flare", "fuel", "gas", "lel", "h2s", "ppm",
    "temp", "temperature", "pressure", "flow", "level", "vibration", "bearing",
    "permit", "ptw", "hot work", "simops", "loto", "isolation", "maintenance",
    "sop", "procedure", "oisd", "dgms", "safety", "interlock", "case", "incident",
    "near miss", "debrief", "lesson", "episode", "mitigation", "action", "status",
    "health", "diagnos", "correlat", "predict", "trend", "replay", "counterfactual",
    "audit", "approve", "reject", "shift", "handover", "throughput", "pressure",
)

_SMALL_TALK_EXACT = {
    "hi", "hii", "hiii", "hello", "hey", "heya", "yo", "sup", "hola",
    "good morning", "good afternoon", "good evening", "good night",
    "thanks", "thank you", "thx", "ok", "okay", "bye", "goodbye",
    "how are you", "what's up", "whats up", "test", "testing", "ping",
}

_SCOPE_REFUSAL_TEXT = (
    "I only answer questions about NOVA plant operations, live telemetry, equipment health, "
    "alarms, permits, risk assessments, safety procedures, and incident history."
)


def _is_in_operational_scope(prompt: str) -> bool:
    p = (prompt or "").strip().lower().strip("?!.,;:")
    if not p:
        return False
    if p in _SMALL_TALK_EXACT:
        return False
    return any(kw in p for kw in _INDUSTRIAL_KEYWORDS)


@router.post("/copilot/query")
@router.post("/api/copilot/query")
async def query_copilot(req: CopilotQueryRequest) -> Dict[str, Any]:
    """Execute grounded industrial copilot inquiry backed by EvidencePackage."""
    prompt_clean = (req.prompt or "").strip()
    if not prompt_clean:
        raise HTTPException(status_code=400, detail="Prompt cannot be empty.")

    # Strict guardrail: block greetings, small-talk, and off-topic queries before RAG/LLM
    if not _is_in_operational_scope(prompt_clean):
        return {
            "response": _SCOPE_REFUSAL_TEXT,
            "spoken_text": _SCOPE_REFUSAL_TEXT,
            "evidence_package": None,
            "recommended_actions": [],
            "recommendation": None,
            "llm_provider": "scope_guardrail",
            "rag_hits": 0,
            "out_of_scope": True,
            "advisory_only": True,
        }

    state = plant_state_service.get_current_state()
    ml_results = ml_pipeline.run_pipeline(input_data=state, asset_id=req.asset_id)
    risk_assessment = industrial_risk_engine.evaluate_plant_state(state, ml_results, target_asset_id=req.asset_id)

    # Assemble comprehensive EvidencePackage
    evidence_package = EvidencePackage(
        package_id=f"EPKG-{uuid.uuid4().hex[:8]}",
        timestamp=datetime.now(timezone.utc),
        plant_id=state.plant_id,
        unit_id=state.unit_id,
        asset_id=req.asset_id,
        plant_state=state.model_dump(),
        ml_assessments={k: v.model_dump() for k, v in ml_results.items()},
        risk_assessment=risk_assessment.model_dump(),
        active_alarms=[a.model_dump() for a in state.active_alarms],
        maintenance_records=[m.model_dump() for m in state.active_maintenance],
        permits=[p.model_dump() if hasattr(p, "model_dump") else p for p in state.active_permits],
        occupancy=state.occupancy,
        provenance={"system": "NOVA", "role": "READ_ONLY_ADVISORY", "policy_version": "1.0"},
    )

    # Assemble relevant telemetry and alarms for this asset
    raw_telem = state.telemetry or {}
    asset_telem = {
        k: {"value": v.value, "unit": getattr(v, "unit", ""), "parameter": getattr(v, "parameter", k)} if hasattr(v, "value") else v
        for k, v in raw_telem.items() if req.asset_id.lower() in k.lower() or "201" in k
    }
    if not asset_telem:
        asset_telem = {
            k: {"value": v.value, "unit": getattr(v, "unit", ""), "parameter": getattr(v, "parameter", k)} if hasattr(v, "value") else v
            for k, v in list(raw_telem.items())[:6]
        }

    asset_alarms = [a.model_dump() for a in state.active_alarms if a.asset_id == req.asset_id or "201" in getattr(a, "parameter", "")]
    if not asset_alarms:
        asset_alarms = [a.model_dump() for a in state.active_alarms[:3]]

    # 1. Dynamic LLM Reasoning Call (Groq primary, NVIDIA secondary) grounded in Supabase pgvector RAG
    explanation = ""
    spoken_text = ""
    groq_actions = list(risk_assessment.recommended_actions)
    primary_action = groq_actions[0] if groq_actions else f"Verify process parameters for {req.asset_id}"
    rationale = f"Evaluated under {risk_assessment.risk_tier.value} risk conditions."
    confidence = 0.0
    llm_provider_used: Optional[str] = None
    rag_hits_count = 0

    if req.prompt and req.prompt.strip():
        from backend.llm.client import complete_json as chat_json
        from backend.agents.voice_agent import clean_spoken_output

        # Gather Supabase pgvector RAG context (engineering knowledge + historical incidents)
        rag_sections: List[str] = []
        try:
            from backend.memory.supabase_vector_store import retrieve_evidence
            from backend.memory.schema import MemoryCollection, RetrievalFilter

            for col in (MemoryCollection.INCIDENTS_HISTORICAL, MemoryCollection.ENGINEERING_KNOWLEDGE):
                ret = await retrieve_evidence(
                    req.prompt,
                    RetrievalFilter(collection=col, limit=3),
                )
                if ret.status == "ok" and ret.results:
                    rag_hits_count += len(ret.results)
                    for hit in ret.results:
                        label = hit.title or hit.source or hit.doc_id
                        rag_sections.append(
                            f"- [{col.value}] {label} (score={hit.score:.2f}): {hit.content[:400]}"
                        )
        except Exception as rag_err:
            logger.warning("Supabase pgvector retrieval in copilot query failed: %s", rag_err)

        rag_context = "\n".join(rag_sections)

        system_prompt = (
            "You are NOVA, a strict, read-only industrial supervisory copilot for a petrochemical plant. "
            "STRICT GUARDRAILS:\n"
            "1. ONLY answer questions directly related to plant operations, telemetry, equipment health, alarms, permits, risk assessments, safety procedures, or historical incidents.\n"
            "2. If the user asks about anything unrelated (trivia, coding, weather, jokes, personal chat, general knowledge, recipes, stories, etc.), REFUSE strictly by setting 'response' and 'spoken_text' to: "
            f"\"{_SCOPE_REFUSAL_TEXT}\", 'recommended_actions': [], 'primary_action': '', 'confidence_percent': 0.\n"
            "3. Base every operational claim ONLY on the live telemetry, alarms, ML diagnostics, and retrieved records provided below. NEVER fabricate readings or incidents.\n"
            "4. NEVER include unnecessary filler, greetings, markdown symbols, or speculative off-topic commentary.\n"
            "5. If an ML model is marked SYNTHETIC_DATA_TRAINED or unavailable, state that concisely.\n"
            "6. NEVER use markdown symbols (*, _, #, `) or bullet points in 'spoken_text'.\n"
            "7. Return EXACT JSON with keys:\n"
            "   'response' (string: concise, direct technical answer or strict refusal),\n"
            "   'spoken_text' (string: natural 1-2 sentence spoken version),\n"
            "   'primary_action' (string: single most urgent advisory action, or empty string if refused),\n"
            "   'rationale' (string: brief reason for the action),\n"
            "   'recommended_actions' (list of 1-2 strings, or empty list if refused),\n"
            "   'confidence_percent' (number 0-100)"
        )

        # Compact live summary (keeps prompt small and fast for Groq/NVIDIA)
        compact_telem = {
            k: v for k, v in list(asset_telem.items())[:12]
        }
        compact_ml = {
            k: {
                "status": getattr(v, "status", None),
                "prediction": getattr(v, "prediction", None),
                "confidence": getattr(v, "confidence", None),
                "summary": str(getattr(v, "summary", ""))[:160],
            }
            for k, v in ml_results.items()
        }
        all_alarms_payload = [
            {
                "id": a.alarm_id,
                "asset": a.asset_id,
                "severity": a.severity.value if hasattr(a.severity, "value") else str(a.severity),
                "param": a.parameter,
                "value": a.value,
                "threshold": a.threshold,
            }
            for a in state.active_alarms[:8]
        ]
        user_prompt = (
            f"Operator Inquiry: {prompt_clean}\n"
            f"Target Asset: {req.asset_id}\n"
            f"Operating Mode: {state.operating_mode.value}\n"
            f"Evaluated Risk Score: {risk_assessment.risk_score:.2f} ({risk_assessment.risk_tier.value})\n"
            f"Risk Factors: {json.dumps(risk_assessment.factors[:5] if isinstance(risk_assessment.factors, list) else risk_assessment.factors, default=str)}\n"
            f"Live Telemetry (sample): {json.dumps(compact_telem, default=str)}\n"
            f"Active Alarms ({len(state.active_alarms)} total): {json.dumps(all_alarms_payload, default=str)}\n"
            f"Active Permits: {len(state.active_permits)}\n"
            f"ML Diagnostics: {json.dumps(compact_ml, default=str)}\n"
            f"Retrieved Knowledge & Incidents:\n{rag_context if rag_context else 'None'}\n"
        )

        last_err: Optional[Exception] = None
        for prov in ("groq", "nvidia"):
            try:
                llm_res = await chat_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    timeout_seconds=12.0,
                    provider=prov,
                )
                if isinstance(llm_res, dict) and llm_res.get("response"):
                    llm_provider_used = prov
                    explanation = str(llm_res.get("response", "")).strip()
                    raw_spoken = llm_res.get("spoken_text") or explanation
                    spoken_text = clean_spoken_output(str(raw_spoken))
                    if llm_res.get("recommended_actions"):
                        groq_actions = [str(a) for a in llm_res["recommended_actions"]]
                    if llm_res.get("primary_action"):
                        primary_action = str(llm_res["primary_action"]).strip()
                    if llm_res.get("rationale"):
                        rationale = str(llm_res["rationale"]).strip()
                    if isinstance(llm_res.get("confidence_percent"), (int, float)):
                        confidence = float(llm_res["confidence_percent"])
                    break
            except Exception as exc:
                last_err = exc
                logger.warning("Copilot LLM provider '%s' failed: %s", prov, exc)

        if not explanation:
            raise HTTPException(
                status_code=503,
                detail=f"LLM reasoning unavailable (tried groq, nvidia): {last_err}",
            )

    if not explanation:
        raise HTTPException(status_code=400, detail="Prompt cannot be empty.")

    if not spoken_text:
        spoken_text = explanation

    recommendation_card = (
        {
            "actionTitle": primary_action,
            "rationale": rationale,
            "targetEquipmentTag": req.asset_id,
            "confidencePercent": round(confidence),
            "evidenceCount": rag_hits_count + len(state.active_alarms),
            "correlatedSignalsCount": len(asset_telem),
            "approved": False,
        }
        if groq_actions and primary_action and confidence > 0
        else None
    )

    return {
        "response": explanation,
        "spoken_text": spoken_text,
        "evidence_package": evidence_package.model_dump(),
        "recommended_actions": groq_actions,
        "recommendation": recommendation_card,
        "llm_provider": llm_provider_used,
        "rag_hits": rag_hits_count,
        "advisory_only": True,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Audit Trail
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/audit")
@router.get("/api/audit")
async def get_audit_trail(limit: int = 50) -> List[Dict[str, Any]]:
    """Retrieve immutable audit log entries."""
    entries = []
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            rows = cursor.execute(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            for r in rows:
                entries.append(dict(r))
    except Exception as exc:
        logger.warning("Failed to query audit_log: %s", exc)
    return entries
