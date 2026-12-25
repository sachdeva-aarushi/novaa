# NOVA — Master Architecture

**Repository:** `novaa`
**Architecture status:** Target architecture / implementation baseline
**Baseline source:** Read-only codebase audit dated 2026-12-25
**Decision:** Partially reconstruct around the NOVA Industrial v2 foundations; do not rewrite from scratch.

> This document defines the intended architecture and ownership boundaries. It does not claim that every described component is already implemented or verified. Current implementation status and work remaining are tracked in `NOVA_PHASE_TRACKER.md`.

## 1. Product and Engineering Objective

NOVA is an industrial supervisory system that ingests plant telemetry and operational inputs, builds a coherent view of plant conditions, uses deterministic and specialized advisory intelligence to identify risks, and guides operators through evidence-backed workflows. It is supervisory: it must not directly actuate plant equipment. Consequential actions remain subject to policy checks and explicit human approval.

The engineering objective is a reliable, observable, grounded system—not the largest possible collection of agents or integrations. Prefer a modular FastAPI monolith with explicit internal contracts over premature microservices.

## 2. Architectural Decisions

1. **One canonical plant topology.** Use the asset-based NOVA topology defined by `backend/config_reference_plant.py` (including `F-201A`, `E-201`, `K-201`, `V-201`, `P-201A`, and `T-201`). Legacy identifiers must be translated only at an explicit ingestion adapter boundary, never embedded in agent prompts or UI logic.
2. **One event flow.** Telemetry and operational inputs enter through typed events and the EventBus. State mutation and downstream processing happen in registered consumers, not in transport handlers.
3. **One owner per state domain.** Backend services own authoritative state; the frontend maintains projections and interaction state, not competing plant truth.
4. **One supervisory workflow boundary.** `RuntimeOrchestrator` and its service/state machine own case lifecycle and human-in-the-loop decisions. Specialized agents provide typed advisory outputs; they do not independently trigger operational actions.
5. **Deterministic safety.** `PolicyEngine`/`SafetyGuard` remain independent of LLM output. LLMs may explain, summarize, classify, and propose; they cannot override policy or approve actions.
6. **One LLM gateway and one voice gateway.** Provider-specific details remain behind interfaces in `backend/llm/` and `backend/voice/`.
7. **Separate operational state from semantic memory.** Live plant truth belongs in `PlantStateService` and relational persistence, not Qdrant.
8. **Bounded execution.** Queues, retries, caches, sessions, and background tasks require explicit limits and shutdown behaviour.
9. **Explicit degraded states.** Missing models or unavailable external services must be visible as `unavailable`/`degraded`; never return fabricated success data.
10. **Test the integrated path early.** Unit tests are necessary but not sufficient; each phase must prove its acceptance path end to end.

## 3. System Context and High-Level Flow

```mermaid
flowchart LR
  SIM[Single Plant Simulator] --> BUS[Typed Bounded EventBus]
  EXT[Future SCADA / OPC-UA Adapters] --> BUS
  BUS --> STATE[PlantStateService + EpisodeEngine]
  STATE --> DB[(SQLite dev / PostgreSQL prod)]
  STATE --> CTX[Operational Context Builder]
  CTX --> INTEL[Industrial Intelligence]
  INTEL --> MEM[(Qdrant Knowledge and History)]
  INTEL --> SUP[RuntimeOrchestrator + PolicyEngine]
  SUP --> DB
  SUP --> BUS
  BUS --> WS[Thin WebSocket Transport]
  API[REST API] <--> STATE
  API <--> SUP
  VOICE[Voice Gateway / VoiceCopilot] <--> SUP
  VOICE <--> WS
  WS <--> UI[React + Domain Zustand Stores]
  API <--> UI
  UI --> TWIN[3D Plant Twin]
  UI --> COPILOT[Copilot and Alerts]
```

### 3.1 Canonical telemetry lifecycle

1. A simulator or external adapter emits a validated telemetry event with canonical asset ID, timestamp, source, and `trace_id`.
2. The EventBus validates/dispatches the event using bounded queue capacity and registered consumers.
3. `PlantStateService` updates the authoritative in-memory snapshot and persists the event/readings through the shared database abstraction.
4. `EpisodeEngine` correlates relevant telemetry, alarms, and permits into operational episodes.
5. `OperationalContextBuilder` assembles a time-consistent context for the affected asset/case, including relevant alarms, permits, operating mode, and recent history.
6. Industrial advisory agents and deterministic risk logic evaluate the context. Outputs use typed `AgentAdvisory`/domain contracts and include evidence, confidence, model status, and `trace_id`.
7. `RuntimeOrchestrator` evaluates whether a case/workflow should be created or updated. `PolicyEngine` validates allowed transitions and permissions. Any consequential action requires human approval.
8. The backend persists the case transition and audit record, then publishes a typed event/directive.
9. Thin WebSocket transport forwards the event to connected clients. The frontend updates its server-truth projection and renders the twin, case, alert, or copilot view.
10. The same `trace_id` can be followed from ingestion through advisory, case, audit, voice notification, and UI event.

Transport layers must not execute risk reasoning, mutate domain state directly, or own database workflows.

## 4. Backend Boundaries and Responsibilities

| Boundary | Intended owner | Responsibilities | Must not do |
|---|---|---|---|
| Configuration | `backend/config.py` | Parse and validate settings, provider-specific credentials, origins, DB and service settings | Perform network I/O or expose secrets |
| API / transport | `backend/api/` | REST and WebSocket validation, authentication/authorization handoff, serialization | Own business workflows or risk reasoning |
| Event processing | `backend/bus/event_bus.py` | Typed publish/subscribe, bounded queue, backpressure, task lifecycle | Hide subscriber failures or grow without limits |
| Plant state | `PlantStateService` | Canonical live snapshot and telemetry/alarms state transitions | Accept unvalidated competing writes from UI or agents |
| Episodes | `EpisodeEngine` | Correlate telemetry, alarms, permits, and time windows | Become a second plant-state store |
| Context | `OperationalContextBuilder` / `backend/operational_context/` | Build relevant, timestamped operational context | Invent missing facts or silently mix assets |
| Industrial intelligence | `backend/agents/industrial/` and deterministic risk services | Specialized anomaly, fault, COT, tube-integrity, and risk advisories | Execute plant actions or own case lifecycle |
| Supervisory workflow | `backend/runtime/` | Case lifecycle, workflow orchestration, approvals, timeout/cancellation | Bypass policy or treat LLM output as authorization |
| Safety and policy | `backend/policy_engine/` | Deterministic authorization, safety constraints, zero-actuation boundary | Depend on an LLM for safety decisions |
| LLM access | `backend/llm/client.py` | Provider selection, timeouts, bounded retries, structured output validation | Be called directly from arbitrary route/component code |
| Voice | `backend/voice/` | STT, grounded copilot turn, TTS streaming, cancellation/barge-in | Maintain a separate plant truth or bypass supervisor/policy |
| Persistence | `backend/db/` | Shared connection/session lifecycle, schema, migrations, transactions | Let individual agents open ad-hoc connections |
| Semantic memory | `backend/memory/` + `qdrant/` | Vector collections, retrieval, ingestion, metadata and evidence | Store live mutable plant state as vector truth |

### 4.1 Orchestrator roles

The word “orchestrator” must not mean that several unrelated components all own the same workflow.

- **Industrial `AgentOrchestrator`:** Coordinates the specialized ML advisory agents and aggregates their typed outputs. It does not approve or execute actions.
- **`RuntimeOrchestrator`:** Owns operational workflow/case progression, state transitions, human approval, and interaction with `PolicyEngine`/`SafetyGuard`.
- **EventBus:** Is a transport/event-distribution mechanism, not an agent planner.
- **Autonomous supervision:** May detect conditions and request workflow evaluation, but must submit findings through the same canonical event/supervisory path. It must not independently emit a competing alert/action vocabulary.
- **VoiceCopilot:** Is an interaction adapter. It can request information or a workflow through the same supervisor; it is not a parallel orchestration system.

## 5. State Ownership and Persistence

| State domain | Single authoritative owner | Backing store | Mutation rule |
|---|---|---|---|
| Plant topology | `config_reference_plant.py` | Versioned code/config and seed data | Canonical IDs; changes reviewed and migrated |
| Live telemetry and alarms | `PlantStateService` | In-memory current snapshot + relational telemetry/alarms tables | Mutated by validated event handlers only |
| Operational episodes | `EpisodeEngine` | Relational `episodes` records | Derived from telemetry/alarms/permits with provenance |
| Cases and HITL decisions | `RuntimeService` + `RuntimeOrchestrator` | `runtime_cases` and audit log | State-machine transitions only; policy enforced |
| Equipment/KPI facts | Domain services | Relational DB / authoritative source | Timestamped and source-attributed |
| Active voice session | `VoicePipelineManager` | Bounded in-memory session cache with TTL | Keyed by session ID; isolated per session |
| Frontend view state | Domain-split Zustand stores | Browser memory | Hydrated from REST and updated by typed server events |

### Database policy

- Use one database module and one canonical schema/migration path.
- Standardize on `SQLITE_DB_PATH` (or a single typed setting exposed by configuration); do not read `SQLITE_PATH` independently in agents.
- Support SQLite for local development/tests and PostgreSQL for production through a shared repository/session abstraction.
- `:memory:` must be a supported explicit test configuration and must not be passed through filesystem path normalization.
- Do not mix synchronous SQLite calls directly into async event-loop handlers. Use the selected async DB layer or an explicit thread boundary where appropriate.
- Database initialization and external dependency checks belong in FastAPI lifespan/startup, not module import.
- Migrations are authoritative. Avoid drift between inline schema strings, standalone SQL, and runtime-created tables.

## 6. Industrial Intelligence and Safety

### Specialized advisory agents

Preserve the existing industrial agent responsibilities:

- Anomaly intelligence
- Fault diagnosis
- Furnace COT monitoring
- Tube integrity

Each agent must accept a typed context, return a typed advisory, identify its model/version/status, attach supporting evidence, and expose explicit `unavailable` or `mock` status when trained artifacts are absent. No missing model may silently produce a plausible real prediction.

### Supervisory workflow

The supervisor receives advisories and operational context, then decides whether to create/update a `RuntimeCase`, request additional evidence, or present an informational advisory. It must be deterministic where workflow/safety decisions are concerned.

### Safety invariants

- NOVA is advisory/supervisory and must not directly actuate plant equipment.
- No LLM output can authorize an action, change a safety constraint, or bypass a state machine.
- Human approval must be explicit, attributable, persisted, and tied to the exact proposed action/context.
- Authorization is checked server-side on every protected operation.
- All proposals, approvals, rejections, and execution outcomes are auditable.
- Simulation/what-if operations must run against isolated state and must never mutate live plant state.

## 7. RAG and Five-Tier Memory (Supabase PostgreSQL + pgvector)

> **Architecture Update (2026-12-25):** Qdrant is retired in favour of **Supabase PostgreSQL + pgvector** (`backend/memory/supabase_vector_store.py`, migration `backend/db/migrations/002_pgvector_memory.sql`). **Gnani.ai** is the sole STT/TTS provider (Deepgram and Rime removed).

All vector memory collections are stored in `nova_memory_documents` using `BAAI/bge-small-en-v1.5`, 384-dimensional vectors, HNSW cosine distance index. This is the target schema ready for Phase 6 RAG unification; live Supabase connectivity requires `SUPABASE_URL` and `DATABASE_URL` in `.env`.

| Tier | Data | Target collections / owner | Rules |
|---|---|---|---|
| 1. Engineering knowledge | SOPs, manuals, P&IDs, datasheets, alarm limits | `nova_engineering_knowledge` | Versioned, source-attributed, mostly read-only after ingestion |
| 2. Historical episodes | Verified incidents and near misses | `nova_incidents_historical`, `nova_near_misses` | Filter by asset, area, severity, date, event type; preserve provenance |
| 3. Current operational state | Live telemetry, alarms, permits, active conditions | PlantStateService + relational DB | Never use Qdrant as current operational truth |
| 4. Working memory | Active case context and voice session context | Bounded in-process objects with TTL | Session/case scoped; clear expiration and size limits |
| 5. Supervisory memory | Approved lessons and verified risk patterns | `nova_lessons_learned`, `nova_risk_patterns` | Write-back only after review/approval; retain source and approval metadata |

### Retrieval requirements

- Ingestion must be idempotent and support re-indexing/versioning.
- Every retrieved chunk must retain document/source ID, title, page/section where available, version/date, asset applicability, and chunk ID.
- Metadata filters must prevent cross-asset or incompatible document retrieval.
- Answers must distinguish retrieved evidence, live operational facts, model inference, and unknown information.
- Empty collections or unavailable Qdrant must produce a clear degraded state, not fabricated context.
- Add retrieval evaluation cases for relevance, asset filtering, citation correctness, and no-answer behaviour before treating RAG as production-ready.

## 8. LLM and Voice Architecture

### LLM gateway

`backend/llm/client.py` is the single application-facing gateway. Provider-specific keys are read by provider (for example `GROQ_API_KEY` for Groq and `GEMINI_API_KEY` for Google), with a common typed request/response interface. It must provide bounded timeouts/retries, structured output validation, cancellation support where available, and deterministic error/degraded results. Provider failover must be explicit and observable, not silently change behaviour.

### Voice gateway

One voice pipeline owns the flow:

`Audio input -> STTProvider -> VoiceCopilot -> Runtime/Context services -> TTSProvider -> streamed audio`

- STT accepts a documented common input (`bytes` or `Path`) through a provider protocol.
- TTS supports streaming and cancellation through a provider protocol.
- Provider selection is driven by validated configuration, not hardcoded client calls.
- Voice answers are grounded in live `PlantStateService`, relevant `OperationalCase`, and retrieved evidence.
- Voice sessions are isolated by `session_id`, bounded by TTL, and safe across multiple browser tabs.
- Barge-in cancels the correct session's active synthesis without affecting other users/sessions.
- Browser clients must use the configured API base URL; no production cross-origin relative URL assumptions.
- Voice may degrade independently. A TTS provider failure must not take down telemetry, the dashboard, or deterministic risk evaluation.

## 9. Frontend Architecture

The frontend remains React + Vite + React Three Fiber. Preserve the existing plant-twin implementation unless a concrete defect requires a targeted change.

- Use one typed API client and one shared API base URL helper.
- Define a versioned/typed WebSocket envelope with event type, payload, timestamp, and `trace_id`.
- Keep WebSocket transport thin; it forwards validated server events and handles connection lifecycle only.
- Split the large realtime store into domain stores/slices (at minimum plant, cases, alerts, copilot, voice, and UI/twin state where needed).
- Server truth comes from REST hydration and backend events; frontend stores are projections, not independent domain authorities.
- Move global overlays inside the authenticated/connected application layout so they do not render without their required data connection.
- Remove placeholder routes or implement them end-to-end; do not leave controls that appear functional but are stubs.
- Add route-level and 3D Canvas error boundaries.
- Every visible control must map to a real API/event contract or be clearly marked disabled/unavailable.

## 10. Event, WebSocket, and Observability Contracts

- EventBus queue is bounded (initial target: `maxsize=1000`, subject to load testing); overflow policy is explicit and measured.
- Subscriber tasks are tracked, exceptions are logged with event context, and shutdown drains/cancels tasks gracefully.
- Every event carries a stable event ID and `trace_id`; timestamps are timezone-aware UTC.
- Events are versioned and typed. Avoid multiple directive vocabularies for the same operation.
- WebSocket transport supports reconnect/resync; clients can hydrate from REST after reconnect rather than relying on unbounded replay buffers.
- No silent `except Exception` on transport, persistence, or safety paths. Catch expected exceptions narrowly and log unexpected failures at an appropriate level.
- Health endpoints distinguish liveness from readiness. Readiness reports DB, Qdrant, LLM configuration/key presence (never key values), simulator, and ML artifact availability.
- Metrics/logs should include queue depth, dropped events, subscriber failures, event processing latency, active WS/voice sessions, provider latency, and model status.

## 11. Security and Configuration

- Secrets exist only in environment/secret manager and server-side runtime; never in frontend source, committed config, logs, or example values that resemble live credentials.
- Rotate any credential previously exposed in source or build output before deployment.
- `.env.example` contains placeholders only. `.env*` is ignored except `.env.example`.
- Restrict CORS to configured trusted origins in production; never combine wildcard origins with credentialed access.
- Validate provider-specific credentials and fail startup with actionable, non-secret error messages.
- Validate file uploads (type, size, content), audio payload limits, WebSocket authentication, and rate limits.
- Keep authorization server-side; do not rely on frontend visibility or client-provided role claims.

## 12. Deployment and Degraded Operation

- Local development: SQLite and local/mock adapters where explicitly configured.
- Production: PostgreSQL and explicitly configured external services.
- Qdrant, LLM, voice, and ML model availability are independent health dimensions. A failure in one optional capability should degrade only dependent features where safe.
- `/health` reports process liveness; `/health/ready` reports readiness/dependency state.
- Docker Compose must start the documented local profile consistently. Render/other deployment manifests must match the same validated configuration contract.
- No fake data with HTTP 200 to conceal unavailable services.

## 13. Verification Gates

A feature is not complete until applicable checks pass:

1. Static/type checks and linting.
2. Unit tests for domain logic and error cases.
3. Contract tests for API, event, DB, and provider interfaces.
4. Integration tests for the actual connected path.
5. Failure/degraded-mode tests for missing DB/Qdrant/LLM/model/provider.
6. Security checks for secrets, CORS, auth, and input limits.
7. Observable evidence: logs/trace IDs and a reproducible test/demo scenario.

The first end-to-end path to stabilize is:

`simulator -> typed EventBus -> PlantStateService -> OperationalContextBuilder -> industrial advisory/risk -> RuntimeOrchestrator + PolicyEngine -> persistence/audit -> WebSocket -> frontend plant twin/case/alert`.

Only after this path is reliable should RAG and voice be integrated into the same supervisory context, followed by autonomous workflows and counterfactual simulation.
