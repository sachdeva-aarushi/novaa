# NOVA — Autonomous Industrial Supervisory System

![NOVA Banner](assets/banner.png)

NOVA is an advisory-only, human-governed industrial supervisory system designed for high-risk petrochemical operations. It combines deterministic process safety rules, specialized industrial agents, machine-learning forecasting and diagnostics, grounded retrieval-augmented memory, bidirectional voice interaction, and an interactive 3D digital plant twin inside a single modular FastAPI monolith and React frontend.

> **Important scope note:** NOVA operates strictly in **read-only / advisory mode**. It has zero direct PLC, DCS, SIS, ESD, or valve actuation capability. All telemetry in this repository is simulated benchmark data, and the `TubeTemperaturePredictor` artifact is trained on physics-informed synthetic data rather than measured plant instrumentation.

## 1. The Industrial Problem

Control-room operators in ethylene steam-cracking and petrochemical complexes face fragmented telemetry, alarm fatigue, simultaneous-operations (SIMOPS) conflicts, and manual correlation across P&IDs, maintenance logs, permits, and historical incidents. Moderate individual deviations across coupled assets (for example, drifting furnace coil outlet temperature alongside minor gas elevation and an active hot-work permit) frequently compound into severe operational hazards before isolated threshold alarms expose the combined risk.

## 2. Solution and Core Capabilities

NOVA consolidates plant monitoring, correlation, diagnosis, retrieval, communication, and human approval into one traceable supervisory loop:

- **Canonical plant topology:** Single authoritative asset registry (`backend/config_reference_plant.py`) covering `F-201A`, `E-201`, `K-201`, `V-201`, `P-201A`, `P-201B`, `T-201`, and safety utilities, with a single legacy-ID normalization adapter (`normalize_asset_id()`).
- **Bounded real-time telemetry pipeline:** One internal physics simulator feeds typed, versioned event envelopes (`trace_id`, `event_id`, `schema_version`) through a bounded `EventBus` (`maxsize=1000`, drop-oldest overflow policy, tracked tasks, graceful shutdown) to `PlantStateService` and thin WebSocket transports.
- **Specialized industrial multi-agent intelligence:** `AnomalyIntelAgent`, `FaultDiagnosisAgent`, `COTMonitorAgent`, and `TubeIntegrityAgent` run under one `AgentOrchestrator` with bounded timeouts and honest `ModelStatus` reporting (`LOADED`, `MOCK`, `UNAVAILABLE`).
- **Deterministic safety boundary:** `PolicyEngine` and `SafetyGuard` validate every proposed action and block prohibited control commands (`plc_write`, `dcs_write`, `sis_command`, `esd_command`, `setpoint_change`, `override_interlock`, `force_output`). LLMs explain findings and never override safety rules or human authorization.
- **Autonomous supervision and alert hygiene:** `AutonomousPlantSupervisor` and `AlertManager` correlate compound hazards across telemetry, alarms, permits, and maintenance records while enforcing deduplication, cooldowns, fatigue throttling, and **severity-escalation bypass** (escalating alerts are never suppressed).
- **Unified RAG and persistent memory:** Supabase PostgreSQL + `pgvector` with `BAAI/bge-small-en-v1.5` (384-dim cosine similarity) across five canonical collections, strict provenance separation, and human-approval gating for supervisory lessons.
- **Single voice-to-voice pipeline:** Gnani.ai-only STT and TTS gateway (`backend/voice/pipeline.py`) with audio validation, bounded TTL session caches, strict per-session barge-in cancellation, TTS failure isolation, and latency instrumentation. No duplicate browser `window.speechSynthesis` fallback exists.
- **Predictive analytics, replay, and counterfactual sandbox:** OLS trend projections (with R² and widening bounds), cross-asset Pearson correlations (with explicit causality disclaimers), deterministic SHA-256 historical case replay, and isolated deep-copy counterfactual simulations that never mutate live plant state.

## 3. System Architecture

```mermaid
flowchart TD
    Sim["BackgroundSimulatorService (5-Bay Reference Plant)"] --> Bus["Typed EventBus (maxsize=1000, trace_id)"]
    Bus --> State["PlantStateService (Canonical Live State)"]
    State --> Ep["EpisodeEngine (7-Stage Correlation)"]
    Ep --> Ctx["OperationalContextBuilder"]
    RAG["Supabase PostgreSQL + pgvector (384-dim bge-small)"] --> Ctx
    ML["4 Restored ML Wrappers (.joblib)"] --> Orch["Industrial AgentOrchestrator"]
    Ctx --> Orch
    Orch --> Risk["Deterministic Risk Engine"]
    Risk --> Sup["AutonomousPlantSupervisor + AlertManager"]
    Risk --> RT["RuntimeOrchestrator / RuntimeService"]
    RT --> Policy["PolicyEngine + SafetyGuard (Read-Only Boundary)"]
    Policy --> HITL["Human Approval / Rejection + Audit Log"]
    HITL --> Debrief["Post-Incident Debrief (Operator Verification Gate)"]
    Debrief -->|Approved Only| RAG
    Bus --> WS["Thin WebSocket Transport"]
    WS --> UI["React Monochrome UI + 3D Digital Twin + Talk to NOVA"]
    Voice["Gnani.ai STT/TTS Unified Voice Gateway"] <--> UI
```

## 4. ML Model Inventory and Data Provenance

All four model artifacts are stored under `artifacts/models/<model>/v1.1.0/model.joblib`, with evaluation JSONs under `artifacts/evaluation/<model>/v1.1.0/metrics.json`. All four backend wrappers (`FurnaceCOTPredictor`, `ProcessAnomalyDetector`, `ProcessFaultClassifier`, `TubeTemperaturePredictor`) were verified to load cleanly (`is_loaded=True`).

| Model | Version | Algorithm | Dataset & Provenance | Actual Evaluation Metrics | Status |
|---|---|---|---|---|---|
| `FurnaceCOTPredictor` | `v1.1.0` | XGBoost Regression | `data/raw/furnace_cot/ethylene_furnace_30015_samples.xlsx` (30,015 samples; SHA-256 matched) | MAE `1.7161 °C`, RMSE `2.1371 °C`, R² `0.9970` | `REAL_DATASET_TRAINED` |
| `ProcessAnomalyDetector` | `v1.1.0` | PCA + Isolation Forest | `data/raw/tep/d00..d20 + d00_te..d20_te` (Tennessee Eastman Process benchmark) | ROC-AUC `0.8362`, PR-AUC `0.9539`, Precision `0.9752`, Recall `0.5111`, F1 `0.6707`, PCA var `0.9023` | `REAL_DATASET_TRAINED` |
| `ProcessFaultClassifier` | `v1.1.0` | XGBoost Multiclass (21 classes) | `data/raw/tep/d00..d20 + d00_te..d20_te` (1 run/class raw set) | Accuracy `0.6415`, Macro F1 `0.7016`, Weighted F1 `0.6561` | `REAL_DATASET_TRAINED` |
| `TubeTemperaturePredictor` | `v1.1.0` | XGBoost Regression | `data/raw/tube_temperature/nova_synthetic_tmt_training.csv` (10,000 rows, `SYNTHETIC_PHYSICS_INSPIRED_NOT_MEASURED`) | MAE `5.3403 °C`, RMSE `6.5211 °C`, R² `0.4865`, P95 abs err `12.6007 °C`, `TMT <= COT` violations `0/1500` | `SYNTHETIC_DATA_TRAINED` (not industrially validated) |

## 5. Data, Memory, LLM, and Voice Stack

- **Database & Vector Store:** Supabase PostgreSQL + `pgvector` (`asyncpg` pool) is the primary persistent store, replacing Qdrant and production SQLite. Local SQLite (`:memory:` / file) is retained only for isolated offline unit tests.
  - Seeded topology: `1` plant, `2` units, `10` assets, `23` sensors, `5` permits.
  - Seeded vector memory (`nova_memory_documents`, 384-dim `BAAI/bge-small-en-v1.5`, cosine distance): `69` idempotent records across `nova_engineering_knowledge` (`39`), `nova_incidents_historical` (`18`), `nova_near_misses` (`6`), and `nova_risk_patterns` (`6`), explicitly tagged with `provenance` (`demo_knowledge_doc` / `demo_seed_data`).
  - `nova_lessons_learned` receives records only after explicit operator verification (`approved=True`, non-empty `approved_by`).
- **LLM Gateway (`backend/llm/client.py`):** **Groq** (primary) and **NVIDIA** (secondary) verified live. **Google Gemini** is disabled and raises an explicit `LLMClientError`. Local Ollama remains supported when configured.
- **Speech Gateway (`backend/voice/`):** **Gnani.ai** is the sole STT and TTS provider. Deepgram, Rime, and browser `window.speechSynthesis` fallbacks have been removed.

## 6. Frontend Interface

Built with React, TypeScript, Vite, Tailwind CSS, Zustand, and React Three Fiber:

- Preserved homepage overview and interactive 3D factory/equipment digital twin components.
- Unified monochrome glassmorphic/neumorphic command-center aesthetic across operational pages with a floating top-left hamburger menu and uniform black KPI cards.
- **Dedicated Talk to NOVA page (`/talk`):** Reuses the existing Copilot state, streaming responses, operational context, and unified Gnani voice pipeline.
- **Equipment page (`/equipment`):** Displays the matching existing 3D equipment model component alongside live asset statistics.
- **Digital Twin (`/digital-twin`), Command Center, Alerts, Cases, Approvals, Analytics, and Settings.**

## 7. Key API Endpoints

| Area | Endpoints |
|---|---|
| Health & Readiness | `GET /health`, `GET /health/ready` |
| Runtime & HITL Cases | `GET /runtime/cases`, `POST /runtime/cases/register`, `GET /runtime/cases/{case_id}`, `POST /runtime/cases/{case_id}/transition`, `POST /runtime/cases/{case_id}/select-action`, `POST /runtime/cases/{case_id}/decision`, `POST /runtime/cases/{case_id}/resolve`, `POST /runtime/cases/{case_id}/close` |
| Autonomous Supervision & Alerts | `GET /api/autonomous/status`, `POST /api/autonomous/toggle`, `GET /api/autonomous/alerts`, `POST /api/autonomous/alerts/{alert_id}/acknowledge`, `POST /api/autonomous/alerts/{alert_id}/resolve`, `GET /api/autonomous/hazards` |
| Post-Incident Debrief | `POST /runtime/cases/{case_id}/debrief`, `POST /runtime/debriefs/{debrief_id}/verify`, `GET /runtime/debriefs` |
| Phase 9 Advanced Intelligence | `GET /api/intelligence/predict`, `POST /api/intelligence/correlations`, `GET /api/intelligence/replay/{case_id}`, `POST /api/intelligence/counterfactual` |
| Realtime WebSockets | `/ws/session/{session_id}`, `/ws/audio/{case_id}` |

## 8. Repository Structure

```text
novaa-1/
  artifacts/
    evaluation/          # JSON evaluation metrics for all 4 v1.1.0 models
    models/              # Restored .joblib model bundles (all 4 wrappers load)
  assets/                # Project banner
  backend/
    agents/              # Specialized industrial advisory agents & orchestrator
    api/                 # FastAPI REST routers & thin WebSocket handlers
    bus/                 # Typed EventEnvelope, WsEnvelope, bounded EventBus
    db/                  # Supabase PostgreSQL + pgvector migrations & SQLite test helper
    llm/                 # Unified LLM gateway (Groq, NVIDIA, Ollama; Gemini disabled)
    memory/              # Canonical Supabase pgvector store, schema, embeddings, CLI
    ml/                  # Model registry, feature extractor, 4 verified wrappers
    operational_context/ # OperationalCase and context contracts
    policy_engine/       # Deterministic authorization, escalation, SafetyGuard
    runtime/             # RuntimeOrchestrator, RuntimeService, state machine
    scripts/             # Supabase seeder & reproducible ML training scripts
    services/            # AlertManager, AutonomousPlantSupervisor, DebriefService,
                         # AdvancedIntelligenceService, EpisodeEngine, PlantStateService
    simulator/           # Single authoritative 5-bay reference plant simulator
    tests/               # Phase 1-9 & runtime workflow automated test suite
    voice/               # Gnani-only STT/TTS pipeline, protocols, barge-in handling
  data/
    curated/             # Canonical CSVs built from raw datasets
    knowledge/demo/      # 25 engineering & safety markdown documents
    raw/                 # Furnace COT Excel, TEP .dat files, synthetic TMT CSV
    seed_memory/         # 8 JSONL memory seed files (migrated from legacy qdrant/)
  docs/                  # Architecture, Supabase, ML, voice, and safety docs
  frontend/              # React + TypeScript + Vite + R3F monochrome UI
  ml_training/           # Modular training pipelines & curated dataset gates
  NOVA_MASTER_ARCHITECTURE.md
  NOVA_DEVELOPMENT_RULES.md
  NOVA_PHASE_TRACKER.md
  docker-compose.yml
  Dockerfile
  render.yaml
  requirements.txt
```

## 9. Local Setup and Execution

### Prerequisites

- Python 3.10+
- Node.js 18+ and npm
- Supabase PostgreSQL project with `pgvector` enabled
- API keys for Groq (and optionally NVIDIA) and Gnani.ai

### Configure Environment

Copy `.env.example` to `.env` and populate your backend-only credentials (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

Required variables: `DATABASE_URL` / `SUPABASE_URL`, `GROQ_API_KEY`, `NVIDIA_API_KEY`, `GNANI_API_KEY`, `GNANI_API_BASE_URL`, `VECTOR_STORE_PROVIDER=supabase`, `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5`, `VECTOR_DIMENSIONS=384`.

### Install and Run

```powershell
# Backend
pip install -r requirements.txt
python backend/scripts/seed_supabase_full.py
uvicorn backend.main:app --reload --port 8000

# Frontend
npm --prefix frontend install
npm --prefix frontend run dev
```

### Reproducible ML Training

```powershell
python backend/scripts/train_ml_from_raw.py
python backend/scripts/train_tube_temp_from_synthetic.py
```

## 10. Verification Status and Benchmarks

| Check | Command / Scope | Verified Result |
|---|---|---|
| Backend regression suite | `pytest` across Phases 1–9, `test_autonomous_supervisor.py`, `test_runtime_workflow.py` | `107 passed, 3 warnings` (exit `0`) |
| Frontend type-check | `npm --prefix frontend run type-check` | Pass (`0` errors) |
| Frontend production build | `npm --prefix frontend run build` | Pass (`3718` modules transformed) |
| Cold backend import | `import backend.main` (with 4 `.joblib` artifacts) | `10.803 s`, `NETWORK_CALLS=0` |
| EventBus throughput | 1,000 events (`maxsize=1000`) | `262.8 ms`, `seen=1000`, `dropped=0` |
| IntelligenceService latency | `intelligence_service.run("F-201A")` | `0.88 ms` (no RAG/history calls) |
| Counterfactual sandbox | `run_counterfactual("F-201A", +15°C)` | `0.22 ms`, `live_mutated=False` |
| Live Supabase pgvector | `retrieve_evidence("hot work gas monitoring permit")` | `status=ok`, `hits=3`, `top_score=0.8376` (`OISD-STD-137`) |
| Live LLM providers | `groq` / `nvidia` / `google` | `groq=OK`, `nvidia=OK`, `google=disabled` |
| Live Gnani TTS | `POST /api/v1/tts/inference` | `HTTP 200 OK`, `51,244 bytes` |
| Secret scan | Regex scan across source files (excluding `.env`) | `0` hits |

## 11. Security and Advisory Boundaries

- Zero actuation: NOVA never writes to PLCs, DCS, SIS, ESD, valves, or setpoints.
- Consequential workflow transitions require `PolicyEngine` validation, `SafetyGuard` clearance, and explicit human operator approval recorded in the audit log.
- Unverified LLM explanations are never automatically promoted into `nova_lessons_learned`; human verification is mandatory.
- Secrets remain strictly backend-only; production CORS restricts allowed origins explicitly.

## 12. Hackathon Alignment

NOVA demonstrates multidisciplinary systems engineering combining process safety engineering, agentic AI orchestration, statistical and ML forecasting, grounded vector retrieval, bidirectional voice UX, and 3D spatial visualization. Every architectural choice prioritizes real-world operator trust: deterministic safety boundaries, honest model provenance, bounded queues, deduplicated escalation-aware alerts, and auditable human-in-the-loop decisions.

## 13. Known Limitations and Verification Gaps

- **No live SCADA/DCS/CCTV integration:** All live telemetry originates from the built-in reference plant simulator.
- **Synthetic TMT model:** `TubeTemperaturePredictor` is `SYNTHETIC_DATA_TRAINED` and is not certified or validated against real furnace pyrometry.
- **Docker Compose runtime:** `docker-compose.yml` and `Dockerfile` are retained for container deployment, but `docker` CLI was not installed on the verification host; `docker compose up --build` must be run on a Docker-enabled CI/staging runner.
- **Automated browser E2E tests:** Playwright smoke tests for `/digital-twin`, `/equipment`, `/talk`, and approval flows remain to be executed in a browser-enabled CI environment.
- **Legacy compatibility shims:** Deprecated `backend/services/qdrant_client.py`, `backend/memory/client.py`, and `backend/pipeline/memory_agent.py` remain only for legacy route/test imports and emit the 3 pytest deprecation warnings.
- **Supabase backup/restore drill:** Perform a staging backup/restore verification prior to any production cutover.

## 14. Documentation

Authoritative engineering references are kept at the repository root:

- [NOVA_MASTER_ARCHITECTURE.md](NOVA_MASTER_ARCHITECTURE.md)
- [NOVA_DEVELOPMENT_RULES.md](NOVA_DEVELOPMENT_RULES.md)
- [NOVA_PHASE_TRACKER.md](NOVA_PHASE_TRACKER.md)

Detailed subsystem documentation lives under [`docs/`](docs/), including [`docs/SUPABASE_ARCHITECTURE.md`](docs/SUPABASE_ARCHITECTURE.md) and [`docs/NOVA_MODEL_ARTIFACTS.md`](docs/NOVA_MODEL_ARTIFACTS.md).
