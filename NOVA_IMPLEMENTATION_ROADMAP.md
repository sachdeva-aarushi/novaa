# NOVA Implementation Roadmap

**Audit Date:** 2026-12-25  
**Approach:** Dependency-ordered stabilization first, advanced autonomy last.

---

## Minimum Demonstrable Version (MDV) Milestone

Achieved at the end of **Phase 4** (before full Qdrant/voice polish):
- Clean backend startup with zero blocking import I/O and validated config.
- Single simulator streaming canonical `F-201A`/`E-201`/`K-201` telemetry through bounded `EventBus` to 3D Digital Twin via WebSocket.
- Deterministic + advisory risk evaluation producing an `OperationalCase` with evidence-backed advisory and HITL approval enforced by `SafetyGuard`.
- All core unit and integration tests passing on Windows and Linux.

---

## Phased Plan

### Phase 1: Stable Application Foundation
- **Objective:** Eliminate import-time crashes, config contradictions, and Windows SQLite test failures.
- **Components:** `backend/config.py`, `backend/db/db.py`, `backend/main.py`, `backend/memory/client.py`, `render.yaml`, `backend/api/routes_voice_command.py`, `backend/voice/pipeline.py`.
- **Changes:** Fix `Any` / `Optional` / `HTTPException` imports; fix `get_connection(":memory:")`; move Qdrant health check to lifespan; unify `SQLITE_DB_PATH`; fix `Settings` hosted-provider key validation; tighten CORS; add `/health/ready`.
- **Acceptance Criteria:** `import backend.main` takes < 2s with zero network calls; `response_orchestrator` 5/5 tests pass; `get_type_hints()` succeeds across `config.py` and `voice/pipeline.py`.
- **Risk:** Environment variables in existing developer `.env` files may need updating.

### Phase 2: Consolidate Dead Code & Single Source of Truth
- **Objective:** Remove competing v1 duplicates so only one path exists per capability.
- **Components:** Remove `sensor_event_intelligence.py`, `sensor_generator.py`, `sensor_watcher.py`, `backend/pipeline/`, `backend/services/qdrant_client.py`, `gemini_client.py`, `groq_client.py` (after folding failover into `backend/llm/client.py`), and `backend/agents/voice_agent.py`.
- **Acceptance Criteria:** Single canonical plant topology (`config_reference_plant.py`), single DB module, single LLM gateway, single simulator, zero shadowed modules.
- **Risk:** Check any remaining test/script imports before deletion.

### Phase 3: Reliable Real-Time Streaming & Transport Boundaries
- **Objective:** Make telemetry → event bus → WebSocket → frontend reliable under load.
- **Components:** `backend/bus/event_bus.py`, `backend/simulator/`, `backend/api/ws_session.py`, `backend/api/ws_audio.py`.
- **Changes:** Bound `EventBus` queue (`maxsize`), track tasks on shutdown, add `trace_id`, move risk assessment out of `ws_session.py` into a dedicated subscriber, fix multi-tab `ws_audio.py` sockets, eliminate duplicate `except` block.
- **Acceptance Criteria:** Sustained simulator stream updates frontend WS clients with zero dropped `TypeError`s and clean graceful shutdown.

### Phase 4: Core Industrial Intelligence & Orchestration (MDV)
- **Objective:** Connect single `OperationalContext` → ML advisory agents → `RuntimeOrchestrator` → HITL approval.
- **Components:** `backend/agents/industrial/`, `backend/ml/runtime/`, `backend/runtime/`, `backend/services/autonomous_agent.py`.
- **Changes:** Document/run ML training pipeline to generate `artifacts/models/*/v1.1.0/model.joblib` (or clearly surface `MOCK/UNAVAILABLE` status in UI). Unify UI directive schema (`camera.zoom_to_bay`, `permit.review`, etc.) between backend and frontend. Remove `DummyNotifier`.
- **Acceptance Criteria:** End-to-end scenario injection triggers risk assessment, creates `RuntimeCase`, emits one coherent directive set, and enforces `SafetyGuard` on human approval/rejection.

### Phase 5: Frontend Stabilization & Integration
- **Objective:** Run, type-check, and modularize the React frontend.
- **Components:** `frontend/src/services/voiceService.ts`, `frontend/src/stores/useRealtimeStore.ts`, `frontend/src/App.tsx`, `frontend/src/services/api.ts`.
- **Changes:** Authorize `npm install` in `frontend/`, fix `tsc` errors, replace relative `/api/voice/stream` with `VITE_API_URL`, split `useRealtimeStore.ts` into domain slices, add route-level ErrorBoundaries, clean up `/demo` and `/case/:id/*` placeholders.
- **Acceptance Criteria:** `npm run type-check` and `npm run build` pass with 0 errors; all buttons/controls map to live backend endpoints.

### Phase 6: Unified RAG & Five-Tier Persistent Memory
- **Objective:** Standardize Qdrant on 384-dim `bge-small-en-v1.5` and separate memory tiers cleanly.
- **Components:** `qdrant/collections/schema.py`, `backend/memory/`, `backend/knowledge/`.
- **Changes:** Wire `nova_engineering_knowledge`, `nova_incidents_historical`, `nova_near_misses`, `nova_lessons_learned`, `nova_risk_patterns`. Populate `lessons_learned.jsonl`. Add idempotent ingestion CLI.
- **Acceptance Criteria:** Hybrid search returns grounded, source-attributed chunks with metadata filtering and graceful degradation when Qdrant is offline.

### Phase 7: Unified Voice-to-Voice Interaction
- **Objective:** Natural, low-latency, grounded bidirectional voice with working barge-in.
- **Components:** `backend/voice/copilot.py`, `backend/voice/pipeline.py`, `backend/api/routes_voice.py`, `frontend/src/services/voiceService.ts`.
- **Changes:** Standardize `STTProvider` / `TTSProvider` protocols (`bytes | Path`), ground `VoiceCopilot` strictly in live `PlantStateService` + `OperationalCase` + RAG, wire dynamic TTS provider selection, add multi-tab barge-in handling and bounded session TTL.
- **Acceptance Criteria:** Operator can speak, interrupt mid-utterance, and receive grounded answers referencing canonical plant assets (`F-201A`, etc.) with measured TTFB latency.

### Phase 8: Autonomous Supervisory Workflows
- **Objective:** Proactive continuous monitoring with alert deduplication, fatigue throttling, and closed-loop post-incident learning write-back.
- **Acceptance Criteria:** Autonomous supervisor detects compound hazards across telemetry + alarms + permits without duplicate alerts, requests human approval before any action, and writes verified debriefs to `nova_lessons_learned`.

### Phase 9: Advanced Intelligence & Counterfactual Simulation
- **Objective:** What-if risk simulation, historical incident replay, and cross-asset causal correlation.
- **Acceptance Criteria:** Operators can simulate setpoint/permit changes safely in sandboxed state without mutating live plant state.

### Phase 10: Integration Testing & Demo Readiness
- **Objective:** Full CI verification (unit + integration + Playwright smoke test + Docker Compose startup).
- **Acceptance Criteria:** Full 556+ test suite passes in CI; `docker compose up --build` starts cleanly with `/health/ready` green.
