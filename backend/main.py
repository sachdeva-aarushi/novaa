"""
backend/main.py — VIGIL FastAPI application entry-point.

Startup sequence
----------------
1. Read environment variables (python-dotenv loads .env if present)
2. Lifespan: init SQLite schema, log "VIGIL backend ready"
3. CORS: allow localhost:5173/5174 and VITE_ORIGIN env var
4. Mount all /api route modules
5. Mount WebSocket at /ws/session/{session_id} and /ws/audio/{case_id}
"""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import sys
from pathlib import Path

# Ensure repository root and backend directory are on sys.path regardless of execution directory
_repo_root = str(Path(__file__).resolve().parent.parent)
_backend_dir = str(Path(__file__).resolve().parent)
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

load_dotenv()  # noqa: E402 — must run before any os.environ reads

from backend.api import (
    routes_cases,
    routes_debug,
    routes_demo,
    routes_explainability,
    routes_industrial,
    routes_memory,
    routes_readings,
    routes_retrieval,
    routes_risk,
    routes_runtime,
    routes_voice,
    routes_voice_command,
    routes_autonomous,
    routes_simulator,
)
from backend.services.autonomous_agent import autonomous_supervisor
from backend.services.sensor_generator import SensorGenerator
from backend.api.ws_session import manager
from backend.api.routes_factory import router as factory_router, get_factory_state
from backend.api.ws_session import router as ws_router, start_ws_bridge
from backend.api.ws_audio import router as audio_router
from backend.bus.event_bus import bus
from backend.db.db import init_db, seed_demo_cases, get_db, get_canonical_db_path, get_db_engine_name
from backend.debug_transport import debug_transport
from backend.config import settings
from datetime import datetime, timezone
import uuid
from backend.services.plant_state_service import plant_state_service
from backend.services.episode_engine import episode_engine
from backend.models.industrial_domain import (
    ProcessTelemetry,
    Alarm,
    MaintenanceRecord,
    Permit,
    OperationalEvent,
    RiskTier,
    SensorQuality,
)

def _canonical_asset_id(raw_id: str | None, zone_id: str | None = None) -> str:
    raw = (raw_id or "").strip()
    mapping = {
        "compressor-C14": "K-201",
        "compressor-c14": "K-201",
        "C-14": "K-201",
        "gas-detector-B3-01": "F-201A",
        "gas-detector-b3-01": "F-201A",
        "F-301A": "F-201A",
        "TLE-301": "E-201",
        "K-301": "K-201",
        "C-302": "V-201",
        "P-202A": "P-201A",
        "P-202B": "P-201B",
        "T-101A": "T-201",
    }
    if raw in mapping:
        return mapping[raw]
    if raw:
        return raw
    z = (zone_id or "").strip().lower()
    if "bay1" in z or "z-01" in z:
        return "P-201A"
    if "bay2" in z or "z-02" in z:
        return "F-201A"
    if "bay3" in z or "z-03" in z:
        return "E-201"
    if "bay4" in z or "z-04" in z:
        return "K-201"
    if "bay5" in z or "z-05" in z:
        return "T-201"
    return "F-201A"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
)
logger = logging.getLogger("vigil")

# --------------------------------------------------------------------------- #
# Lifespan                                                                     #
# --------------------------------------------------------------------------- #


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # ── Startup ──────────────────────────────────────────────────────────── #
    background_tasks: list[asyncio.Task] = []
    db_path = get_canonical_db_path()
    await init_db(db_path)
    await seed_demo_cases(db_path)

    # Probe optional Qdrant dependency non-blockingly during lifespan startup
    try:
        from backend.memory.client import probe_qdrant_health
        qdrant_state = await asyncio.to_thread(probe_qdrant_health, 1.5)
        app.state.qdrant_status = qdrant_state
        if qdrant_state["status"] == "available":
            logger.info("Qdrant reachable at %s", qdrant_state["url"])
        else:
            logger.warning(
                "Qdrant is unavailable at %s — memory layer operating in degraded mode.",
                qdrant_state["url"],
            )
    except Exception as q_exc:
        logger.warning("Qdrant startup probe error: %s", q_exc)
        app.state.qdrant_status = {"status": "unavailable", "error": type(q_exc).__name__}

    app.state.db_path = db_path
    app.state.db_ready = True

    await bus.start()
    await start_ws_bridge(bus)

    # Debug transport is intentionally off unless explicitly enabled.
    if settings.ENABLE_DEBUG_TRANSPORT:
        await debug_transport.enable()
        logger.info("Debug transport enabled explicitly via ENABLE_DEBUG_TRANSPORT=true")
    else:
        logger.info("Debug transport disabled")

    # Pre-warm embedding model in background if enabled (disabled by default to prevent OOM on 512MB cloud free tier)
    if settings.ENABLE_PREWARM_EMBEDDINGS:
        try:
            from backend.memory.embeddings import embed_text
            task = asyncio.create_task(asyncio.to_thread(embed_text, "init"), name="prewarm_embeddings")
            background_tasks.append(task)
        except Exception as exc:
            logger.warning("Failed to pre-warm embeddings: %s", exc)

    # Start 5-second SensorGenerator background loop (tracked for clean shutdown)
    try:
        sensor_generator = SensorGenerator(
            db_path=db_path,
            ws_manager=manager,
        )
        sg_task = asyncio.create_task(sensor_generator.run(), name="sensor_generator_loop")
        background_tasks.append(sg_task)
        logger.info("Sensor generator online — 5s push loop active")
    except Exception as exc:
        logger.warning("Failed to start SensorGenerator: %s", exc)

    # Wire factory state updates from raw telemetry events
    async def _update_factory_state(event: dict) -> None:
        get_factory_state().apply_event(event)
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        src = event.get("source", "telemetry")
        zone_id = event.get("zone_id", "Bay3")
        meta = event.get("metadata") or {}

        # 1. Telemetry ingestion (gas_sensor, scada, synthetic_stream, telemetry, or numeric value)
        if event.get("value") is not None or src in ("gas_sensor", "scada", "telemetry", "synthetic_stream"):
            try:
                val = float(event["value"]) if event.get("value") is not None else 0.0
                unit = event.get("unit") or meta.get("unit") or ("ppm" if "gas" in src else "bar")
                tag = meta.get("tag") or event.get("equipment_id") or f"{zone_id}_{src}"
                param = meta.get("parameter") or tag
                asset_id = _canonical_asset_id(event.get("equipment_id"), zone_id)
                event_id = event.get("event_id") or f"telem_{uuid.uuid4().hex[:10]}"

                telem = ProcessTelemetry(
                    event_id=event_id,
                    timestamp=now_dt,
                    plant_id="PLANT-ETH-01",
                    unit_id="UNIT-CRACK-01",
                    asset_id=asset_id,
                    sensor_id=tag,
                    tag=tag,
                    parameter=param,
                    value=val,
                    unit=unit,
                    quality=SensorQuality.GOOD,
                    source=src,
                )
                plant_state_service.update_telemetry(telem)
                episode_engine.correlate_observation(asset_id=asset_id, telemetry=telem)

                # Persist to SQLite telemetry_events table
                try:
                    async with get_db(db_path) as db:
                        await db.execute(
                            """
                            INSERT INTO telemetry_events (event_id, timestamp, plant_id, unit_id, asset_id, sensor_id, parameter, value, unit, quality, source, provenance)
                            VALUES (?, ?, 'PLANT-ETH-01', 'UNIT-CRACK-01', ?, ?, ?, ?, ?, 'GOOD', ?, 'SIMULATOR_STREAM')
                            ON CONFLICT(event_id) DO NOTHING
                            """,
                            (event_id, now_iso, asset_id, tag, param, val, unit, src),
                        )
                except Exception as exc:
                    logger.debug("Failed to persist telemetry event: %s", exc)

                # Broadcast live telemetry update to UI WebSockets
                await manager.broadcast_all({
                    "type": "telemetry.updated",
                    "asset_id": asset_id,
                    "payload": telem.model_dump(mode="json"),
                    "ts": now_iso,
                })

                # Check if telemetry reading constitutes an alarm
                hint = event.get("severity_hint", "normal")
                is_alarm = (
                    hint in ("elevated", "critical")
                    or meta.get("alarm_state") is True
                    or (unit == "ppm" and val >= 210.0)
                    or (unit == "bar" and val >= 13.5)
                )
                if is_alarm:
                    sev = RiskTier.CRITICAL if (hint == "critical" or val >= 240.0) else RiskTier.HIGH
                    alarm_id = f"ALM-{uuid.uuid4().hex[:8]}"
                    alarm = Alarm(
                        alarm_id=alarm_id,
                        asset_id=asset_id,
                        severity=sev,
                        parameter=param,
                        value=val,
                        threshold=200.0 if "ppm" in unit else 10.0,
                        state="ACTIVE",
                        timestamp=now_dt,
                        acknowledged=False,
                        message=meta.get("note") or f"{param} anomalous excursion on {asset_id}: {val} {unit}",
                    )
                    plant_state_service.update_alarm(alarm)
                    episode_engine.correlate_observation(asset_id=asset_id, alarms=[alarm])
                    try:
                        async with get_db(db_path) as db:
                            await db.execute(
                                """
                                INSERT INTO alarms (alarm_id, asset_id, severity, parameter, value, threshold, state, timestamp)
                                VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?)
                                ON CONFLICT(alarm_id) DO UPDATE SET value = excluded.value, state = excluded.state
                                """,
                                (alarm_id, asset_id, sev.value, param, val, alarm.threshold, now_iso),
                            )
                    except Exception as a_exc:
                        logger.debug("Failed to persist alarm: %s", a_exc)

                    await manager.broadcast_all({
                        "type": "alarm.created",
                        "payload": alarm.model_dump(mode="json"),
                        "ts": now_iso,
                    })
            except Exception as t_err:
                logger.warning("Error processing telemetry event: %s", t_err)

        # 2. Maintenance event ingestion
        if src == "maintenance":
            rec_id = meta.get("record_id") or f"MNT-{uuid.uuid4().hex[:6]}"
            m_asset_id = _canonical_asset_id(meta.get("equipment_id") or event.get("equipment_id"), zone_id)
            fault = meta.get("fault_code", "DRIFT-001")
            summary = meta.get("summary", "Maintenance required on asset")
            rec = MaintenanceRecord(
                record_id=rec_id,
                asset_id=m_asset_id,
                fault_code=fault,
                logged_at=now_dt,
                summary=summary,
                status="ACTIVE",
            )
            plant_state_service.update_maintenance(rec)
            episode_engine.correlate_observation(asset_id=m_asset_id, maintenance=[rec])
            try:
                async with get_db(db_path) as db:
                    await db.execute(
                        """
                        INSERT INTO maintenance_records (record_id, equipment_id, fault_code, logged_at, summary)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(record_id) DO UPDATE SET summary = excluded.summary
                        """,
                        (rec_id, m_asset_id, fault, now_iso, summary),
                    )
            except Exception as m_exc:
                logger.debug("Failed to persist maintenance record: %s", m_exc)

            await manager.broadcast_all({
                "type": "maintenance.updated",
                "payload": rec.model_dump(mode="json"),
                "ts": now_iso,
            })

        # 3. Permit event ingestion
        if src == "permit":
            permit_id = meta.get("permit_id")
            action = meta.get("action", "activated")
            permit_type = meta.get("permit_type", "hot_work")
            holder = meta.get("holder", "Operator")
            status = "active" if action == "activated" else ("suspended" if action == "suspended" else "closed")
            p_asset_id = _canonical_asset_id(None, zone_id)
            permit_obj = Permit(
                permit_id=permit_id or f"P-{uuid.uuid4().hex[:4]}",
                permit_type=permit_type,
                zone_id=zone_id,
                holder=holder,
                status=status.upper(),
                window_start=now_dt,
                window_end=now_dt,
                asset_id=p_asset_id,
            )
            plant_state_service.update_permit(permit_obj)
            episode_engine.correlate_observation(asset_id=p_asset_id, permits=[permit_obj])

            if permit_id and action:
                try:
                    async with get_db(db_path) as db:
                        await db.execute(
                            """
                            INSERT INTO permits (permit_id, permit_type, zone_id, holder, status, window_start, window_end)
                            VALUES (?, ?, ?, ?, ?, ?, '2030-01-01T00:00:00Z')
                            ON CONFLICT(permit_id) DO UPDATE SET status = excluded.status
                            """,
                            (permit_id, permit_type, zone_id, holder, status, now_iso),
                        )
                    await bus.publish("ui.directive", {
                        "type": "permit.updated",
                        "payload": {"permit_id": permit_id, "status": status, "zone_id": zone_id}
                    })
                except Exception as exc:
                    logger.warning("Failed to persist live permit telemetry event: %s", exc)

        # 4. Shift & CCTV occupancy tracking
        if src in ("shift", "cctv"):
            headcount = meta.get("headcount")
            if headcount is not None:
                plant_state_service.update_occupancy(zone_id, int(headcount))
            try:
                plant_state_service.record_event(
                    OperationalEvent(
                        event_id=str(uuid.uuid4()),
                        timestamp=now_dt,
                        asset_id=_canonical_asset_id(None, zone_id),
                        event_type=src,
                        source=src,
                        payload=meta,
                    )
                )
            except Exception as r_err:
                logger.debug("Failed to record operational event: %s", r_err)

    await bus.subscribe("raw.telemetry", _update_factory_state)

    # Wire Rime TTS to scenario voice events
    async def _speak_from_event(event: dict) -> None:
        text = event.get("text") or event.get("payload", {}).get("text", "")
        case_id = event.get("case_id", "demo")
        if text:
            try:
                from backend.api.ws_audio import speak_to_case
                await speak_to_case(case_id, text)
            except Exception as exc:
                logger.warning("Voice event TTS failed: %s", exc)

    await bus.subscribe("voice.speak", _speak_from_event)

    # Wire Risk Reasoner to Response Orchestrator
    async def _handle_risk_assessed(event: dict) -> None:
        try:
            from backend.models.risk import RiskAssessment
            from backend.services.audit_service import get_case
            from backend.agents.response_orchestrator.agent import ResponseOrchestratorAgent
            from backend.services.notification_service import VoiceNotifier
            
            # Extract or fallback case_id
            case_id = event.get("case_id")
            if not case_id:
                case_id = "case-" + event.get("zone_id", "unknown").lower()
                event["case_id"] = case_id
                
            assessment = RiskAssessment(**event)
            case = get_case(case_id)
            if not case:
                logger.warning("No case found for %s, skipping orchestration", case_id)
                return
            
            class DummyNotifier:
                def notify(self, target: str, message: str, case_id: str) -> None:
                    logger.info("Notify %s for %s: %s", target, case_id, message)
                    
            notifier = DummyNotifier()
            orchestrator = ResponseOrchestratorAgent(notifier)
            await orchestrator.handle_assessment(assessment, case)
        except Exception as exc:
            logger.error("Response Orchestrator failed: %s", exc)

    await bus.subscribe("risk.assessed", _handle_risk_assessed)

    logger.info("Event bus started, WS bridge active, audio WS ready")
    logger.info("VIGIL backend ready  |  db=%s", db_path)

    # Start internal BackgroundSimulatorService (controlled by SIMULATOR_ENABLED)
    from backend.simulator.service import get_simulator_service
    sim_service = get_simulator_service(bus)
    await sim_service.start()

    # Start Autonomous Plant Supervisor (proactive voice alerting loop)
    await autonomous_supervisor.start()

    yield

    # ── Shutdown ─────────────────────────────────────────────────────────── #
    for task in background_tasks:
        if not task.done():
            task.cancel()
    if background_tasks:
        await asyncio.gather(*background_tasks, return_exceptions=True)

    await autonomous_supervisor.stop()
    await sim_service.stop()
    try:
        from backend.db.postgres_db import close_postgres_pool
        await close_postgres_pool()
    except Exception as exc:
        logger.warning("Error closing PostgreSQL pool: %s", exc)
    await bus.shutdown()
    logger.info("VIGIL backend shutting down")


# --------------------------------------------------------------------------- #
# App                                                                          #
# --------------------------------------------------------------------------- #

app = FastAPI(
    title="VIGIL — Compound-Risk Voice Intelligence",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS -----------------------------------------------------------------------
_allowed_origins: list[str] = settings.get_allowed_origins()

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# REST routes (/api prefix) --------------------------------------------------
_API_PREFIX = "/api"

app.include_router(routes_cases.router,      prefix=_API_PREFIX)
app.include_router(routes_runtime.router,    prefix=_API_PREFIX)
app.include_router(routes_risk.router,       prefix=_API_PREFIX)
app.include_router(routes_retrieval.router,  prefix=_API_PREFIX)
app.include_router(routes_voice.router,      prefix=_API_PREFIX)
app.include_router(routes_voice_command.router, prefix=_API_PREFIX)
app.include_router(routes_memory.router,     prefix=_API_PREFIX)
app.include_router(routes_demo.router,       prefix=_API_PREFIX)
app.include_router(routes_debug.router)      # Debug endpoints (no prefix, has own)
app.include_router(routes_explainability.router)
app.include_router(routes_readings.router)

# Factory state routes (already has /api/factory prefix) --------------------
app.include_router(factory_router)

# Canonical industrial routes ------------------------------------------------
app.include_router(routes_industrial.router)
app.include_router(routes_autonomous.router)
app.include_router(routes_simulator.router)

# WebSocket routes -----------------------------------------------------------
app.include_router(ws_router)     # /ws/session/{session_id}
app.include_router(audio_router)  # /ws/audio/{case_id}


# Health checks --------------------------------------------------------------
@app.get("/health")
async def health() -> dict:
    """Fast process liveness probe (does not expose secrets)."""
    return {
        "status": "ok",
        "version": "1.0.0",
        "env": settings.APP_ENV,
    }


@app.get("/health/ready")
async def health_ready() -> JSONResponse:
    """Readiness probe reporting accurate dependency availability (no secrets)."""
    # 1. Database check (required)
    db_status = "unavailable"
    db_error: str | None = None
    try:
        async with get_db() as db:
            await db.execute("SELECT 1")
        db_status = "available"
    except Exception as exc:
        db_error = type(exc).__name__
        logger.warning("Readiness DB check failed: %s", exc)

    # 2. Qdrant check (optional / degradable)
    qdrant_info: dict = {"status": "unavailable"}
    try:
        from backend.memory.client import probe_qdrant_health
        qdrant_info = await asyncio.to_thread(probe_qdrant_health, 1.5)
    except Exception as exc:
        qdrant_info = {"status": "unavailable", "error": type(exc).__name__}

    # 3. LLM configuration presence (booleans only, never credential values)
    key_status = settings.provider_key_status()
    llm_ready = key_status.get(settings.LLM_PROVIDER, False)

    # 4. Simulator status
    sim_status = "unavailable"
    try:
        from backend.simulator.service import get_simulator_service
        sim_status = "available" if get_simulator_service(bus)._running else "stopped"
    except Exception:
        sim_status = "unavailable"

    # 5. ML model registry status
    ml_status: dict[str, str] = {}
    try:
        from backend.ml.registry.loader import load_model_registry
        registry = load_model_registry()
        for name, entry in registry.items():
            path = Path(entry.get("artifact_path", "")) if isinstance(entry, dict) else Path("")
            ml_status[name] = "available" if path and path.exists() else "unavailable"
    except Exception:
        ml_status = {}

    deps: dict = {
        "database": {
            "status": db_status,
            "engine": get_db_engine_name(),
            **({"error": db_error} if db_error else {}),
        },
        "qdrant": {
            "status": qdrant_info.get("status", "unavailable"),
            "api_key_configured": bool(qdrant_info.get("api_key_configured", False)),
        },
        "llm": {
            "provider": settings.LLM_PROVIDER,
            "model": settings.LLM_MODEL,
            "status": "configured" if llm_ready else "unconfigured",
            "providers_configured": {
                k: v for k, v in key_status.items()
                if k in ("ollama", "groq", "google", "nvidia", "openai", "anthropic")
            },
        },
        "simulator": {
            "status": sim_status,
            "enabled": settings.SIMULATOR_ENABLED,
        },
        "ml_models": ml_status,
    }

    required_ok = db_status == "available"
    optional_degraded = (
        qdrant_info.get("status") != "available"
        or not llm_ready
        or any(v != "available" for v in ml_status.values())
    )
    overall = "not_ready" if not required_ok else ("degraded" if optional_degraded else "ready")
    http_code = 200 if required_ok else 503

    return JSONResponse(
        status_code=http_code,
        content={
            "status": overall,
            "version": "1.0.0",
            "dependencies": deps,
        },
    )


# --------------------------------------------------------------------------- #
# Dev runner                                                                   #
# --------------------------------------------------------------------------- #

if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    port = int(os.environ.get("PORT", settings.API_PORT))
    uvicorn.run(
        "backend.main:app",
        host=settings.API_HOST,
        port=port,
        reload=False,
    )
