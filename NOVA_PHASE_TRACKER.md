# NOVA — Phase Tracker

**Baseline:** Fresh repository copy from the audited NOVA codebase (2026-12-25)
**Strategy:** Partial architectural reconstruction around the NOVA Industrial v2 foundations
**Current status:** Phase 10 — VERIFIED WITH DOCUMENTED GAPS (backend 107/107, frontend type-check+build pass, 4/4 ML wrappers loaded, Supabase pgvector + Groq/NVIDIA + Gnani TTS verified live, 0 secrets in source; Docker runtime & Playwright browser E2E remain unverified in this environment)
**Status vocabulary:** `NOT STARTED`, `IN PROGRESS`, `BLOCKED`, `DONE`, `DEFERRED`

> Do not mark a task `DONE` without recording the command/test/demo evidence. The audit's 556 collected tests are not equivalent to 556 passing tests. At audit time, 51 targeted tests passed and 5 failed during fixture setup; frontend build and live external integrations were unverified.

## Phase 0 — Repository and Architecture Baseline

**Objective:** Establish a clean repository identity, source baseline, and authoritative engineering documents.

- [x] Copy the latest audited source archive into a new `novaa` working tree.
- [x] Exclude the previous `.git` history from the copy.
- [x] Exclude Python bytecode/cache and local dependency directories from the copy.
- [x] Add `NOVA_MASTER_ARCHITECTURE.md`.
- [x] Add `NOVA_DEVELOPMENT_RULES.md`.
- [x] Add `NOVA_PHASE_TRACKER.md`.
- [ ] Inspect staged files for credentials/secrets and oversized/generated artifacts.
- [ ] Create the first local commit.
- [ ] Connect the empty GitHub repository `novaa` and push `main`.

**Exit criteria:** Fresh Git history with one initial commit, clean staged-file review, and architecture documents present.

## Phase 1 — Stable Application Foundation

**Objective:** Make configuration, imports, database setup, and startup deterministic on Windows and Linux.

### Tasks

- [x] Fix missing `Any` import/type evaluation in `backend/config.py`.
- [x] Fix missing `Optional`/`Union`/`Dict`/`Any`/`AsyncIterator` imports in `backend/voice/pipeline.py`.
- [x] Import/handle `HTTPException` correctly in `backend/api/routes_voice_command.py`.
- [x] Fix `get_connection(":memory:")` so it bypasses filesystem path normalization.
- [x] Standardize DB path configuration through one settings field (`SQLITE_DB_PATH`).
- [x] Remove direct synchronous SQLite access from async workflow handlers/routes (`response_orchestrator/agent.py`, `routes_industrial.py`, `routes_readings.py`, `voice_agent.py`).
- [x] Reconcile schema definitions (`backend/db/schema.sql`) and add idempotent `schema_migrations` runner in `backend/db/db.py`.
- [x] Move Qdrant/network health checks out of import time and into application lifespan/readiness checks.
- [x] Fix provider-specific API-key validation and align deployment manifests (`render.yaml`).
- [x] Restrict production CORS to explicit origins (removed wildcard `*` with `allow_credentials=True`).
- [x] Add `/health` and `/health/ready` with accurate dependency states.

**Acceptance criteria**

- [ ] `import backend.main` completes in under 2 seconds (measured `4.639s` cold import on Windows; down from `8.598s` baseline; remaining time is third-party `fastapi` 1.74s + `qdrant_client` 2.54s + `pandas` 1.83s + `sklearn` 2.99s).
- [x] Importing `backend.main` performs zero network calls (`NETWORK_CALLS=0` with guarded `socket.socket.connect`).
- [x] `get_type_hints()` succeeds for audited config and voice pipeline interfaces.
- [x] The five previously failing `response_orchestrator` tests pass on Windows (`5 passed in 2.86s`; Linux execution unverified in this environment).
- [x] All audited runtime/API modules use canonical DB configuration (`get_canonical_db_path()` / `get_db()`).
- [x] Startup reports missing optional dependencies as degraded/unavailable without fake success (`/health/ready` verified via `TestClient`).
- [x] No secrets are included in health responses or logs (verified in `test_phase1_foundation.py`).

**Dependencies:** Phase 0.

## Phase 2 — Architecture Consolidation and Single Ownership

**Objective:** Retire competing v1 implementations only after confirming no unique required behaviour is lost.

### Tasks

- [x] Produce an import/call-site/dependency map for all candidate removals.
- [x] Establish `backend/config_reference_plant.py` as the canonical plant topology with single `normalize_asset_id()` ingestion adapter.
- [x] Identify and archive the shadowed `backend/agents/sensor_event_intelligence.py` to `backend/agents/_deprecated/sensor_event_intelligence_legacy.py`.
- [x] Retire `backend/services/sensor_generator.py` from `backend/main.py` lifespan (kept deprecated shim for `permit_workflow.py`'s `SENSOR_CONFIG` import); keep `backend/simulator/` as the single active simulator.
- [x] Deprecate `backend/agents/sensor_watcher.py` and switch its DB path lookup to `get_canonical_db_path()`.
- [ ] Retire `backend/pipeline/` after migrating `routes_explainability.py` and `backend/scripts/` callers (deferred; documented in dependency map).
- [x] Consolidate active Qdrant access through `backend/memory/` (`QdrantMemoryClient`, 384-dim) and deprecate legacy 3072-dim `backend/services/qdrant_client.py` and `backend/services/embedder.py`; fixed broken `routes_explainability.py` memory stats endpoint.
- [x] Consolidate Groq/Gemini/NVIDIA provider functionality into `backend/llm/client.py` with `complete_json()`, latency/token logging, and deprecate `backend/services/groq_client.py` and `backend/services/gemini_client.py` as delegating shims.
- [x] Mark legacy `backend/agents/voice_agent.py` deprecated in favour of `backend/voice/copilot.py` while keeping active route imports working pending Phase 7.
- [x] Consolidate runtime canonical-ID mapping into `backend/config_reference_plant.normalize_asset_id()`.
- [ ] Remove unused/duplicate dependencies and runtime artifacts where safe (deferred pending full pipeline retirement).

**Acceptance criteria**

- [x] Exactly one active simulator per runtime profile (`BackgroundSimulatorService` only in `backend/main.py`).
- [x] One canonical topology (`backend/config_reference_plant.py` + `normalize_asset_id()`).
- [x] One database abstraction (`backend/db/db.py` across audited runtime/API modules).
- [x] One LLM gateway (`backend/llm/client.py`, with legacy shims delegating to it).
- [x] One Qdrant client (`backend/memory/client.py`, legacy 3072-dim stack deprecated).
- [x] One authoritative case lifecycle (`RuntimeOrchestrator` / `ResponseOrchestrator` preserved; verified by tests).
- [x] One primary voice interaction path (`backend/voice/copilot.py`; legacy `voice_agent.py` marked deprecated pending Phase 7).
- [x] No shadowed modules (`backend/agents/sensor_event_intelligence.py` archived).
- [x] No removed functionality without a tested replacement or documented deprecation.
- [x] Existing tests remain passing (see Phase 2 test results).

**Dependencies:** Phase 1.

## Phase 3 — Reliable Event Processing and Streaming

**Objective:** Make telemetry-to-frontend updates reliable, bounded, and diagnosable.

### Tasks

- [x] Define typed/versioned event envelopes with stable event IDs and `trace_id` (`backend/bus/contracts.py`).
- [x] Bound EventBus queue (`maxsize=1000`) and define overflow/backpressure behaviour (`drop_oldest` default, configurable `drop_newest`/`block`).
- [x] Track subscriber/background tasks in `_active_tasks` and implement graceful shutdown draining/cancelling.
- [x] Move risk evaluation and DB mutation out of `backend/api/ws_session.py` into `backend/services/risk_telemetry_subscriber.py` (with bounded cooldown & dedup caches).
- [x] Define one canonical UI directive/event vocabulary (`CanonicalEventType` + `WsEnvelope` in `backend/bus/contracts.py`).
- [x] Fix WebSocket multi-tab handling and bounded latency cache cleanup in `backend/api/ws_audio.py`.
- [x] Add reconnect/resync support (heartbeats + ping/pong; existing REST hydration endpoints verified by `test_rest_ws_consistency.py`).
- [x] Add telemetry event deduplication/idempotency (`_is_duplicate_event` bounded OrderedDict + `ON CONFLICT(event_id) DO NOTHING`).
- [x] Add `trace_id` propagation from ingestion through EventBus, risk assessment, and WebSocket envelopes.
- [x] Add structured logs and metrics (`EventBus.get_metrics()` exposed via `/health/ready`, including `queue_depth`, `dropped_events`, `subscriber_failures`, `avg_dispatch_latency_ms`, `active_tasks`).

**Acceptance criteria**

- [x] One simulator updates canonical plant state via EventBus.
- [x] WebSocket clients receive consistent typed `WsEnvelope` updates; no broadcast signature errors.
- [x] No silently swallowed subscriber exceptions (`subscriber_failures` counter + `last_error` + ERROR logging with `event_id` and `trace_id`).
- [x] EventBus remains bounded (`maxsize=1000`) and shuts down tracked tasks cleanly.
- [x] Reconnection restores coherent current view via REST hydration (`test_rest_ws_consistency.py` passed).
- [x] A complete event trace can be followed using `trace_id` (`test_event_bus_trace_id_propagation_to_ws_bridge` passed).
- [ ] Five-minute wall-clock streaming soak test (not executed in this turn; accelerated 2,000-event burst soak passed with `queue_depth=0`, `active_tasks=0`, `subscriber_failures=0`).

**Dependencies:** Phases 1–2.

## Phase 4 — Industrial Intelligence and Supervisory Workflow (MDV)

**Objective:** Deliver the first reliable, demonstrable industrial supervisory workflow.

### Tasks

- [x] Define canonical `OperationalContext` input contract for industrial agents (`OperationalContextSnapshot` with `ContextField` + `DataProvenance` in `backend/services/context_engine.py`).
- [x] Wire the four industrial advisory agents (`AnomalyIntelAgent`, `FaultDiagnosisAgent`, `COTMonitorAgent`, `TubeIntegrityAgent`) through one `AgentOrchestrator` with `run_async()` bounded per-agent timeouts and `trace_id` propagation.
- [x] Define explicit `ModelStatus` (`LOADED`, `MOCK`, `UNAVAILABLE`) in `backend/agents/industrial/base.py` and propagate it through `AgentOrchestrator` and `IntelligenceService` without fabricating predictions.
- [x] Document training/bootstrap, dataset prep, feature schemas, artifact versioning, and loading in `NOVA_MODEL_ARTIFACTS.md`.
- [x] Connect advisories and deterministic risk outputs to `RuntimeOrchestrator` / `RuntimeService` with explicit `trace_id` propagation.
- [x] Ensure `PolicyEngine`/`SafetyGuard` validates all workflow transitions and approvals (`test_runtime_workflow.py` 20/20 passed).
- [x] Remove `DummyNotifier` from `backend/main.py` and establish single deduplicating `EventBusNotifier` in `backend/services/notification_service.py`.
- [x] Unify UI directives onto canonical `ui.announce` / `CanonicalEventType` vocabulary.
- [x] Add repeatable scenario tests covering equipment anomaly, furnace COT risk, compressor fault, tube integrity, compound hazard, missing models, and incomplete context (`backend/tests/test_phase4_industrial_mdv.py`).

**Acceptance criteria — Minimum Demonstrable Version**

- [x] Canonical telemetry enters through the single EventBus.
- [x] Operational context is built for the correct asset and timestamp with `DataProvenance`.
- [x] Deterministic and advisory risk evaluation produces an evidence-backed advisory with honest `UNAVAILABLE` model status.
- [x] A `RuntimeCase` is created/updated through the state machine.
- [x] Human approval/rejection is explicit, authorized, persisted, and audited.
- [x] SafetyGuard prevents unauthorized or prohibited actions.
- [x] Frontend contract receives canonical asset, risk, case, and directive payloads (`test_phase3_streaming.py` + `test_phase4_industrial_mdv.py`).
- [x] Core unit and integration tests pass on Windows (Linux CI remains unverified in this offline Windows environment).

**Dependencies:** Phases 1–3.

## Phase 5 — Frontend Stabilization and Integration

**Objective:** Make the React application type-safe, navigable, and fully connected to real backend contracts.

### Tasks

- [x] Install dependencies in an authorized environment and run the existing type-check/build.
- [x] Fix all TypeScript errors and route/import failures.
- [x] Use shared API base URL helper (`frontend/src/services/config.ts`) in `api.ts` and `voiceService.ts` (fixed relative `/api/voice/stream` URL).
- [ ] Split `useRealtimeStore` into focused domain stores/slices (deferred to keep changes minimal and preserve existing working state flows).
- [ ] Consolidate or explicitly separate case/theme/twin stores with clear ownership.
- [x] Remove side-panel Copilot drawer from `AppShell` and migrate to dedicated `/talk` (`TalkToNovaPage.tsx`) reusing existing Copilot store & voice integration.
- [x] Add `CanvasErrorBoundary` around Digital Twin and Equipment 3D model preview (`EquipmentModelPreview.tsx`).
- [ ] Implement or remove `/demo` and `/case/:id/*` placeholder routes.
- [x] Ensure all `openCopilot` entry points across pages and Sidebar navigate to `/talk`.
- [ ] Add browser smoke tests for primary operator workflows.

**Acceptance criteria**

- [x] `npm run type-check` passes with zero errors.
- [x] `npm run build` passes.
- [x] Talk to NOVA functions as a dedicated page (`/talk`, `/copilot`) using existing Copilot state, streaming, and voice integration.
- [x] Equipment page renders the matching existing equipment 3D model component below the stat cards on the right (note: repo contains R3F 3D equipment components in `plant-twin/equipment/`, not standalone `.svg` files).
- [x] Shared API base URL helper eliminates relative TTS URL bug for production cross-origin deployments.
- [ ] Live browser smoke tests & reconnect verification (unverified in this offline sandbox).

**Dependencies:** Phase 4 (frontend work may proceed in parallel only against stable API/event contracts from Phase 3).

## Phase 6 — Unified RAG and Persistent Memory

**Objective:** Establish grounded engineering and historical retrieval with clear memory tiers.

### Tasks

- [x] Confirm and document embedding model/version (`BAAI/bge-small-en-v1.5`) and 384-dimensional cosine vector schema; removed prohibited random/hash fallback in `backend/memory/embeddings.py`.
- [x] Define canonical 5-collection schema (`nova_engineering_knowledge`, `nova_incidents_historical`, `nova_near_misses`, `nova_lessons_learned`, `nova_risk_patterns`) in `backend/memory/schema.py` backed by Supabase PostgreSQL + pgvector (`002_pgvector_memory.sql`).
- [x] Implement idempotent ingestion CLI (`backend/memory/ingest_cli.py`) with deterministic SHA-256 doc IDs and source/version/asset metadata preservation.
- [x] Enforce explicit human approval (`approved=True`, non-empty `approved_by`) for supervisory write-back to `nova_lessons_learned` and `nova_risk_patterns`.
- [x] Add metadata filtering by `asset_id`, `zone_id`, `equipment_class`, `severity`, `doc_type`, and date range in `backend/memory/supabase_vector_store.py`.
- [x] Implement explicit `EvidenceCategory` separation (`LIVE_OPERATIONAL_FACT`, `ENGINEERING_KNOWLEDGE`, `HISTORICAL_EVIDENCE`, `SUPERVISORY_LESSON`, `MODEL_INFERENCE`, `UNKNOWN`).
- [x] Add retrieval evaluation suite covering relevance contract, metadata filters, source attribution, empty results, duplicate ingestion IDs, approval gates, and outage degradation (`backend/tests/test_phase6_rag_memory.py`).
- [x] Implement graceful degraded behaviour returning explicit `status="unavailable"` with zero fabricated results when embeddings or Supabase pgvector are offline.

**Acceptance criteria**

- [x] Repeated ingestion produces deterministic IDs and upserts idempotently without duplicates.
- [x] Retrieval returns attributed evidence with explicit `EvidenceCategory` and working metadata filters (verified via unit/contract tests; live Supabase DB execution unverified without `.env` credentials).
- [x] Missing evidence and service outages return explicit `empty` / `unavailable` status with zero fake results or random vectors.
- [x] Vector store failure does not break dashboard or deterministic risk evaluation.

**Dependencies:** Phases 1–4; Phase 5 contracts for UI evidence presentation.

## Phase 7 — Unified Voice-to-Voice Interaction

**Objective:** Deliver grounded, low-latency voice with reliable cancellation and session isolation.

### Tasks

- [x] Standardize STT/TTS provider protocols and input types (`bytes | Path`) with size/format validation in `backend/voice/protocols.py`.
- [x] Implement Gnani-only provider configuration (removed Deepgram and Rime).
- [x] Route voice turns through single grounded `VoicePipelineManager` + `VoiceCopilot` with canonical asset normalization.
- [x] Align canonical voice message types (`VoiceMessageType` in `backend/voice/protocols.py`).
- [x] Implement streaming TTS and strict per-session barge-in/cancellation (verified one session cannot cancel another).
- [x] Add multi-tab handling and bounded session/transcript/latency caches with TTL eviction (`max_sessions=200`, `session_ttl_seconds=1800`).
- [x] Add explicit TTS failure isolation degrading voice only (`VoiceEventType.ERROR` with `status="degraded"`).
- [x] Add latency instrumentation (`time_to_first_audio_ms`, `reasoning_ms`, `tts_first_byte_ms`) and eliminate duplicate browser `speechSynthesis` playback.

**Acceptance criteria**

- [x] Operator audio is validated (`bytes | Path`, size/format limits) and routed through the single Gnani pipeline.
- [x] Mid-utterance barge-in cancels only the target session (`test_per_session_barge_in_does_not_cancel_other_session` passed).
- [x] Session focus normalizes legacy asset IDs to canonical IDs (`C-14 -> K-201`).
- [x] No frontend API credentials or duplicate `window.speechSynthesis` fallback.
- [x] Voice provider failure degrades voice only (`test_streaming_measures_latency_and_isolates_tts_failure` passed).
- [ ] Live Gnani.ai audio roundtrip (unverified in this offline sandbox without outbound network access).

**Dependencies:** Phases 1, 3, 4, and 6.

## Phase 8 — Autonomous Supervisory Workflows

**Objective:** Add proactive monitoring without duplicate alerts or independent uncoordinated workflows.

### Tasks

- [x] Route autonomous observations through the canonical EventBus, canonical asset normalization, and `trace_id` propagation (`backend/services/autonomous_agent.py`).
- [x] Implement compound-hazard correlation across telemetry trends, active alarms, permits (SIMOPS), and maintenance records (`AutonomousPlantSupervisor.correlate_compound_hazards()`).
- [x] Add alert deduplication, severity escalation bypass, fatigue throttling, cooldown policies, and acknowledgement/resolution lifecycle (`backend/services/alert_manager.py`).
- [x] Expose alert and compound-hazard APIs (`GET /api/autonomous/alerts`, `POST /api/autonomous/alerts/{id}/acknowledge`, `POST /api/autonomous/alerts/{id}/resolve`, `GET /api/autonomous/hazards`).
- [x] Require explicit human approval for consequential actions (`validate_proposed_action()` backed by `SafetyGuard`; `auto_authorize_in_sec=0` on SIMOPS permit review).
- [x] Add post-incident debrief workflow and operator-verified RAG memory write-back (`backend/services/debrief_service.py` + `POST /runtime/cases/{case_id}/debrief`, `POST /runtime/debriefs/{debrief_id}/verify`).

**Acceptance criteria**

- [x] Compound hazards are detected with evidence and traceability (`test_compound_hazard_correlates_multiple_moderate_signals`).
- [x] Duplicate alerts are suppressed without hiding meaningful severity escalation (`test_alert_deduplication_and_severity_escalation_bypass`).
- [x] Autonomous workflows cannot bypass PolicyEngine/SafetyGuard or human approval (`test_autonomous_supervisor_cannot_bypass_safety_guard`).
- [x] Verified debriefs can be approved and written to canonical persistent supervisory memory (`test_debrief_requires_verification_and_stores_approved_lessons`; live Supabase pgvector roundtrip unverified in offline sandbox).

**Dependencies:** Phases 3, 4, and 6; Phase 7 for voice notifications.

## Phase 9 — Advanced Intelligence and Counterfactual Simulation

**Objective:** Enable safe what-if analysis and historical incident replay.

### Tasks

- [x] Define sandboxed simulation state and explicit separation from live state (`CounterfactualResult.live_state_mutated = False`, deep-copied snapshot in `backend/services/advanced_intelligence_service.py`).
- [x] Implement setpoint/permit/mode scenario inputs with validation and bounds (`CounterfactualScenario`).
- [x] Add reproducible historical incident replay using persisted cases, audit trails, and debriefs with deterministic SHA-256 `replay_digest`.
- [x] Add cross-asset Pearson correlation across canonical topology pairs with explicit causality disclaimer.
- [x] Compare baseline and counterfactual outcomes with explicit assumptions, confidence, uncertainty notes, and limitations.
- [x] Expose Phase 9 REST endpoints (`GET /api/intelligence/predict`, `POST /api/intelligence/correlations`, `GET /api/intelligence/replay/{case_id}`, `POST /api/intelligence/counterfactual`).

**Acceptance criteria**

- [x] Operators can run scenarios without mutating live plant state (`test_counterfactual_simulation_never_mutates_live_plant_state`).
- [x] Every simulated/predicted result is labelled clearly and includes assumptions, uncertainty, and honest `ml_model_status='UNAVAILABLE'`.
- [x] Replay is reproducible from stored records (`test_historical_replay_is_deterministic_and_reproducible`).

**Dependencies:** Phases 4 and 6.

## Phase 10 — Integration, Security, and Release Readiness

**Objective:** Verify the complete system and deployment profiles.

### Tasks

- [x] Run the complete Phase 1–9 backend regression suite (`107 passed, 3 warnings in 18.82s`).
- [x] Run frontend TypeScript type-check and production build (`npm --prefix frontend run type-check` & `build` passed).
- [x] Verify all 4 ML model wrappers load their restored `.joblib` artifacts cleanly (`is_loaded=True`; fixed `preprocessor`/`scaler` bundle key mismatch).
- [x] Verify live integrations against `.env`: Supabase PostgreSQL + pgvector (`status=available`, 69 seeded docs, retrieval `top_score=0.8376`), Groq (`OK`), NVIDIA (`OK`), Gemini explicitly disabled, Gnani TTS (`HTTP 200 OK`, `51,244 bytes`).
- [x] Run source-tree secret scan (`SECRET_HITS: 0` across `.py/.ts/.tsx/.js/.json/.yaml/.md/.sql`).
- [x] Verify cold import performs zero network calls (`NETWORK_CALLS=0`).
- [x] Record performance benchmarks (`EventBus`, `IntelligenceService`, `Counterfactual`).
- [ ] Add automated Playwright browser E2E smoke tests and execute `docker compose up --build` in a Docker-enabled CI host (unverified in this environment).

**Acceptance criteria**

- [x] Core backend regression suite passes (`107 passed, 3 warnings`).
- [x] Frontend type-check and production build pass.
- [x] Degraded modes behave honestly and never fabricate predictions/embeddings/storage.
- [x] Security review finds no committed secrets in source files (`SECRET_HITS: 0`).
- [ ] `docker compose up --build` and Playwright E2E CI run (pending Docker/CI environment).

**Dependencies:** All preceding phases.

## Audit Baseline — Known Issues to Carry Forward

The following are audit findings, not assumptions that they remain unfixed. Reproduce each before changing code and update status when verified:

- `SensorGenerator` calls `ConnectionManager.broadcast()` with the wrong arity; error is swallowed.
- `get_connection(":memory:")` fails on Windows and causes five response-orchestrator fixture errors. — **FIXED & VERIFIED (Phase 1, 5/5 passed on Windows)**
- `routes_voice_command.py` references `HTTPException` without importing it. — **FIXED & VERIFIED (Phase 1)**
- `backend/voice/pipeline.py` has missing typing imports (fixed in Phase 1) and hardcoded TTS dispatch (deferred to Phase 7).
- `backend/config.py` has missing `Any` import and overly broad inline-comment stripping. — **FIXED & VERIFIED (Phase 1)**
- Qdrant health check performs blocking network retries during module import. — **FIXED & VERIFIED (Phase 1, zero network calls on import)**
- Qdrant stacks conflict (384 vs 3072 dimensions and different prefixes).
- ResponseOrchestrator uses inconsistent DB path and synchronous SQLite in async flow. — **FIXED & VERIFIED (Phase 1)**
- Hosted-provider key validation conflicts with `render.yaml` provider-specific key settings. — **FIXED & VERIFIED (Phase 1)**
- Four ML model artifacts were missing from the audited workspace.
- Voice service uses a relative TTS URL that can fail in cross-origin production.
- WebSocket transport contains domain reasoning/DB work and drops client messages.
- EventBus is unbounded and background tasks are not tracked.
- Two simulators/supervisory loops can produce duplicate or inconsistent updates.
- Frontend build/type-check was not verified because dependencies were not installed in the audit environment.

## Decision Log

| Date | Decision | Rationale | Status |
|---|---|---|---|
| 2026-12-25 | Partially reconstruct; do not full-rewrite | Preserve strong v2 runtime, policy, domain models, industrial agents, knowledge contracts, plant twin, datasets, and tests | Accepted |
| 2026-12-25 | Use one canonical asset-based plant topology | Eliminate legacy-v1 and v2 topology mismatch | Accepted |
| 2026-12-25 | Use one bounded EventBus and one simulator | Eliminate duplicate streams and silent broadcast failures | Accepted |
| 2026-12-25 | RuntimeOrchestrator owns case/workflow lifecycle | Keep advisory intelligence separate from human approval and safety | Accepted |
| 2026-12-25 | Qdrant target is 384-dim BGE-small through one client | Remove incompatible 3072-dim legacy stack; migration/retrieval quality still requires validation | Accepted as target |
| 2026-12-25 | Modular FastAPI monolith, not microservices | Minimize operational complexity while enforcing internal boundaries | Accepted |
| 2026-12-25 | Supabase PostgreSQL + pgvector replaces Qdrant | Single persistent database & 384-dim cosine vector store (`backend/memory/supabase_vector_store.py`, migration `002_pgvector_memory.sql`) | Accepted |
| 2026-12-25 | Gnani.ai as sole STT/TTS provider; remove Deepgram & Rime | Single speech pipeline; removed browser `window.speechSynthesis` fallback to eliminate duplicate playback | Accepted |
