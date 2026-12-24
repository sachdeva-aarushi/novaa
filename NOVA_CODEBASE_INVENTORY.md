# NOVA Codebase Inventory

**Audit Date:** 2026-12-25  
**Repository Root:** `c:\Users\Aarushi Sachdeva\Desktop\nova`  
**Total Non-Ignored Files Indexed:** ~520 files (excluding `.git`, `node_modules`, `__pycache__`, `.venv`, `dist`, `build`)  
**Scope:** Full read-only discovery of backend, frontend, agents, ML training, Qdrant, data corpus, infrastructure, and documentation.

---

## 1. Executive Summary of Inventory

NOVA contains **multiple overlapping evolutionary generations** inside a single repository:
1. **Legacy VIGIL v1** — zone-based (`Z-01`..`Z-05` / `Bay1`..`Bay5`), `vigil_` Qdrant prefix, `vigil.db` SQLite, `ResponseOrchestratorAgent`, `RiskReasonerAgent`, `backend/pipeline/*`, `backend/agents/voice_agent.py`.
2. **NOVA Industrial v2** — canonical asset-based (`F-201A`, `E-201`, `K-201`, `V-201`, `P-201A`, `T-201`), `plant_state_service`, `episode_engine`, `backend/runtime/*`, `backend/operational_context/*`, `backend/knowledge/*`, `backend/agents/industrial/*`, `backend/simulator/*`.
3. **Live Ambient Supervisor Overlay** — `AutonomousPlantSupervisor` (`backend/services/autonomous_agent.py`), `SensorGenerator` (`backend/services/sensor_generator.py`), Gnani/Deepgram/Rime voice clients, and `NovaCopilot` / `PermitReviewModal` / `NovaAlertCard`.

These generations **coexist side-by-side without clean boundaries**, causing duplicate implementations, conflicting schemas, shadowed modules, and inconsistent plant topologies.

---

## 2. Subsystem Status Matrix

| Subsystem | Primary Files / Packages | Actual Implementation Status | Generation | Notes |
|---|---|---|---|---|
| **Backend Entrypoint** | `main.py`, `backend/main.py` | **Functional (with defects)** | Mixed v1/v2 | Imports cleanly; starts EventBus, WS bridge, `SensorGenerator`, `BackgroundSimulatorService`, `AutonomousPlantSupervisor`. Contains unused imports, CORS `*` with `allow_credentials=True`, and `DummyNotifier`. |
| **Configuration** | `backend/config.py`, `.env.example` | **Defective** | Mixed | Missing `Any` import in `backend/config.py` (`NameError` on `get_type_hints`). `Settings` strips `#` from *all* string fields. `SIMULATOR_ENABLED` missing from `Settings`. No `.env` file present in repo. |
| **Event Bus** | `backend/bus/event_bus.py` | **Functional (unbounded)** | v1/v2 | Single `asyncio.Queue()` with no `maxsize`, fire-and-forget `asyncio.create_task()` with no task tracking on shutdown. |
| **API Layer** | `backend/api/routes_*.py` (15 routers) | **Mixed / bloated** | Mixed v1/v2 | Includes overlapping routers: `routes_cases.py`, `routes_runtime.py`, `routes_industrial.py`, `routes_factory.py`, `routes_risk.py`, `routes_voice.py`, `routes_voice_command.py`, `routes_memory.py`, `routes_retrieval.py`, `routes_demo.py`, `routes_debug.py`, `routes_simulator.py`, `routes_autonomous.py`, `routes_explainability.py`, `routes_readings.py`. |
| **WebSockets** | `backend/api/ws_session.py`, `backend/api/ws_audio.py` | **Partially broken** | Mixed | `ws_session.py` executes domain risk reasoning + SQLite writes inside the WS bridge and ignores all client messages. `ws_audio.py` keeps only 1 socket per `case_id` and has duplicate error-handling code. |
| **Database (SQLite)** | `backend/db/db.py`, `backend/db/schema.sql`, `backend/db/migrations/001_sensor_readings.sql` | **Conflicting / Windows bug** | v1/v2 | Inline `SCHEMA_SQL` claims single source of truth while `schema.sql` & migrations also exist. `get_connection(":memory:")` crashes on Windows. Env var split between `SQLITE_DB_PATH` and `SQLITE_PATH`. |
| **Database (PostgreSQL)** | `backend/db/postgres_db.py`, `backend/scripts/seed_postgres.py` | **Optional / parallel** | v2 | Requires `asyncpg` (not in `requirements.txt`). Closed on shutdown in `backend/main.py` but not initialized in startup lifespan. |
| **Sensor Simulation & Ingestion** | `backend/services/sensor_generator.py`, `backend/simulator/*`, `backend/agents/sensor_watcher.py` | **Duplicated / WS broken** | v1/v2 | Two separate simulators run concurrently (`SensorGenerator` 5s loop + `BackgroundSimulatorService`). `SensorGenerator` calls `ws_manager.broadcast(msg)` (wrong arity; silently swallowed). |
| **Industrial Agents (ML)** | `backend/agents/industrial/` (`anomaly_agent.py`, `fault_agent.py`, `cot_agent.py`, `tube_agent.py`, `orchestrator.py`) | **Implemented (models missing)** | v2 | Well-structured advisory agents, but all 4 ML model artifacts (`artifacts/models/*/v1.1.0/model.joblib`) are missing on disk. |
| **Legacy Case Agents** | `backend/agents/risk_reasoner/`, `backend/agents/response_orchestrator/`, `backend/agents/operational_context/` | **Partially passing** | v1 | `risk_reasoner` & `operational_context` pass unit tests. `response_orchestrator` fails 5/5 tests at setup due to Windows `:memory:` SQLite bug; uses hardcoded `SQLITE_PATH`. |
| **Sensor Event Intelligence** | `backend/agents/sensor_event_intelligence/` + `backend/agents/sensor_event_intelligence.py` | **Shadowed collision** | v1 | The `.py` file (9.3 KB) is **completely shadowed** by the package directory of the same name. Dead code. |
| **Autonomous Supervisor** | `backend/services/autonomous_agent.py` | **Active background loop** | v2+ | Runs every 3s in lifespan; calls `plant_state_service`, broadcasts alerts, emits `camera.zoom_to_bay` / `permit.review` UI directives. |
| **Legacy Pipeline** | `backend/pipeline/` (8 files: `runner.py`, `watcher.py`, `responder.py`, `memory_agent.py`, etc.) | **Abandoned / parallel** | v1 | Writes to `tts_audit_log.txt` synchronously; uses `backend/services/qdrant_client.py` (3072-dim!) and `gemini_client.py`. |
| **Runtime Orchestrator** | `backend/runtime/` (`models.py`, `orchestrator.py`, `service.py`, `state_machine.py`) | **Implemented** | v2 | Cleanest workflow/HITL state-machine design in repo; enforces `SafetyGuard` zero-actuation rule. |
| **LLM Clients** | `backend/llm/client.py`, `backend/services/groq_client.py`, `backend/services/gemini_client.py` | **Fragmented (3 clients)** | Mixed | Three incompatible clients with different env vars, retry policies, and model defaults. `gemini_client.classify()` returns inconsistent types (dict vs 2-tuple). |
| **Qdrant & Memory** | `qdrant/collections/schema.py`, `backend/memory/*`, `backend/services/qdrant_client.py` | **Conflicting schemas** | Mixed | `schema.py` defines 11 collections at **384 dims** with `vigil_` prefix. `backend/services/qdrant_client.py` defines 2 collections at **3072 dims** with no prefix. `qdrant/seed_data/lessons_learned.jsonl` is 0 bytes. |
| **RAG / Knowledge** | `backend/knowledge/*`, `data/knowledge/demo/` (25 markdown docs) | **Implemented (in-memory)** | v2 | `LocalVectorIndex` uses numpy cosine similarity in-memory with `BAAI/bge-small-en-v1.5`. Separate from Qdrant `MemoryStore`. |
| **Voice Stack** | `backend/voice/*`, `backend/agents/voice_agent.py`, `backend/agents/voice_interaction/*` | **Fragmented (3 layers)** | Mixed | Competing Gnani, Deepgram, Rime, and local `faster-whisper` integrations. `backend/voice/pipeline.py` missing typing imports (`Optional`, etc.). `routes_voice_command.py` missing `HTTPException` import. |
| **ML Training & Data** | `ml_training/*`, `data/raw/tep/` (44 files), `data/raw/furnace_cot/` | **Data present, models absent** | v2 | Raw TEP and furnace Excel datasets exist; trained `.joblib` artifacts do not exist in `artifacts/models/`. |
| **Frontend App** | `frontend/src/*` (React 18, Vite 5, R3F 3D twin, Zustand) | **Unverified build** | Mixed | `frontend/node_modules` not installed; `tsc --noEmit` cannot execute without authorization to install packages. Static review reveals dual stores (`store/` + `stores/`), relative TTS URL (`/api/voice/stream`), and placeholder `/case/:id/*` and `/demo` routes. |
| **Tests** | `backend/**/test_*.py`, `backend/tests/**` | **556 tests collected** | Mixed | Collection succeeded in 24.98s. Core agent/policy run: 51 passed, 5 errors (Windows `:memory:` bug). |
| **Infrastructure** | `Dockerfile`, `docker-compose.yml`, `render.yaml`, `Makefile` | **Config drift** | Mixed | `render.yaml` sets `LLM_PROVIDER=groq` without `LLM_API_KEY`, causing `Settings` validation failure if `LLM_API_KEY` is omitted. |

---

## 3. Abandoned, Duplicate, and Dead Code Register

1. **`backend/agents/sensor_event_intelligence.py`** (9,341 bytes) — completely shadowed by package `backend/agents/sensor_event_intelligence/`. Unreachable via Python import.
2. **Duplicate agent/voice stacks**:
   - `backend/agents/voice_agent.py` (uses obsolete `DC-101` / `C-14` / `PRV-201` plant topology) vs.
   - `backend/voice/copilot.py` (uses canonical `F-201A` / `E-201` / `K-201` topology) vs.
   - `backend/agents/voice_interaction/` (older turn-stack agent).
3. **Duplicate LLM clients**:
   - `backend/llm/client.py` (multi-provider)
   - `backend/services/groq_client.py` (Groq + NVIDIA fallback)
   - `backend/services/gemini_client.py` (Gemini REST with inconsistent return type)
4. **Duplicate Qdrant clients**:
   - `backend/memory/client.py` (`qdrant-client` SDK, 384-dim, `vigil_` prefix)
   - `backend/services/qdrant_client.py` (raw `httpx`, 3072-dim, no prefix)
   - `backend/knowledge/vector_index.py` (in-memory numpy index)
5. **Duplicate Frontend state directories**:
   - `frontend/src/store/` (`useCaseStore.ts`, `useThemeStore.ts`)
   - `frontend/src/stores/` (`useRealtimeStore.ts` — 1,106 lines!)
   - `frontend/src/components/plant-twin/store/useTwinStore.ts`
6. **Duplicate / abandoned pipeline**:
   - `backend/pipeline/` (8 files writing to `tts_audit_log.txt`)
   - `backend/agents/sensor_watcher.py` (standalone SQLite poller)
7. **Empty seed file**:
   - `qdrant/seed_data/lessons_learned.jsonl` (0 bytes)
8. **Unused imports / dead defaults**:
   - `backend/main.py` line 326: imports `VoiceNotifier`, uses `DummyNotifier`.
   - `backend/api/routes_voice_command.py` lines 57-73: `default_salutation`, `default_summary`, `default_highlights`, `default_spoken` defined and never used.
   - `frontend/src/App.tsx`: `DemoControl` (`/demo`) and `StagePlaceholder` (`/case/:id/*`) are static placeholders.
   - `frontend/src/pages/PlantTwinPage.tsx` (466 bytes) alongside `frontend/src/pages/DigitalTwinPage.tsx` (387 bytes).
   - `backend/_dev_fixtures/` inside `backend/` source tree.

---

## 4. Naming & Plant Topology Drift

| Artifact | Legacy "VIGIL" Topology | Canonical "NOVA" Topology |
|---|---|---|
| Branding | `vigil_`, `vigil.db`, `vigil-frontend`, `HowVigilReasons.tsx`, FastAPI title `"VIGIL"` | `NOVA`, `NovaCopilot.tsx`, `NovaAlertCard.tsx`, `nova_operational_memory` |
| Furnace / Bay 2 | `F-301A` / `F-101` / `HE-201` / `PRV-201` | `F-201A` |
| Compressor / Bay 3-4 | `compressor-C14` / `C-14` / `K-301` | `K-201` |
| Column / Bay 1 | `DC-101` / `C-302` | `V-201` |
| Exchanger | `TLE-301` / `E-102` | `E-201` |
| Pumps | `P-202A`, `P-202B`, `P-104A` | `P-201A`, `P-201B` |
| Tank | `T-101A`, `TK-401` | `T-201` |

`backend/main.py` contains a manual `_canonical_asset_id()` shim translating between these incompatible naming schemes on every incoming telemetry event, while `backend/agents/voice_agent.py` still injects the old `DC-101`/`C-14`/`PRV-201` registry directly into LLM prompts.
