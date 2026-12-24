# NOVA Architectural Assessment

**Audit Date:** 2026-12-25  
**Focus:** Root-cause analysis of systemic instability (Phase 8).

---

## 1. Why NOVA Became Unstable

NOVA's instability is **not** caused by a single bad library or a shortage of features. In fact, several individual modules (`backend/runtime/`, `backend/agents/industrial/`, `backend/policy_engine/`, `backend/knowledge/`, `frontend/src/components/plant-twin/`) show strong engineering quality.

Instability emerges from **layering three generations of architecture inside one live runtime without retiring previous generations or enforcing a single contract boundary**.

### Systemic Failure Chain

```mermaid
flowchart TD
    A["Rapid Parallel Feature Building<br/>(VIGIL v1 + NOVA v2 + Live Demo Overlay)"] --> B["No Single Source of Truth<br/>(Topology, Config, DB Path, Qdrant Schema)"]
    B --> C["5 Competing Orchestrators<br/>(EventBus/WS, ResponseOrch, AgentOrch, RuntimeOrch, AutonomousSup)"]
    B --> D["3 Incompatible LLM Clients<br/>& 3 Voice Pipelines"]
    B --> E["2 Conflicting Qdrant Stacks<br/>(384-dim vigil_ vs 3072-dim unprefixed)"]
    C --> F["Silent Failures & Race Conditions<br/>(Swallowed TypeError, sync SQLite on loop, duplicate alerts)"]
    D --> G["Inconsistent Context & Grounding<br/>(Voice hears DC-101 while Twin shows F-201A)"]
    E --> H["Broken Persistence & Memory Recall"]
    F --> I["System Perceived as Unreliable / Fragile"]
    G --> I
    H --> I
```

---

## 2. Core Systemic Problems

### 2.1 Unclear Ownership of State
- Operational state lives simultaneously in:
  - `plant_state_service` (in-memory singleton)
  - `get_factory_state()` (legacy in-memory factory state)
  - SQLite `cases`, `alarms`, `telemetry_events`, `sensor_readings`
  - `episodes` in `episode_engine`
  - `useRealtimeStore.ts` (1,106-line frontend store) + `useCaseStore.ts`
- Neither backend nor frontend has one authoritative state transition log.

### 2.2 Competing Orchestration Loops
- Two background simulators (`SensorGenerator` + `BackgroundSimulatorService`) generate conflicting synthetic streams.
- Two supervisory loops (`AutonomousPlantSupervisor` + `ws_session.on_raw_telemetry -> RiskReasonerAgent -> ResponseOrchestratorAgent`) react independently to telemetry and emit **different UI directive vocabularies** (`camera.zoom_to_bay` vs `ui.focus_zone`).

### 2.3 Missing Service & Transport Boundaries
- `backend/api/ws_session.py` executes domain reasoning (`RiskReasonerAgent`), SQLite upserts, and event publishing inside the WebSocket transport bridge.
- `QdrantMemoryClient` executes blocking HTTP retries on Python **module import**.
- `ResponseOrchestratorAgent` opens raw synchronous `sqlite3` connections inside an `async def` method.

### 2.4 Configuration & Environment Drift
- Three different conventions for DB path (`SQLITE_DB_PATH`, `SQLITE_PATH`, hardcoded `./vigil.db`).
- Multiple LLM config keys (`LLM_PROVIDER`/`LLM_MODEL`/`LLM_API_KEY` vs `GROQ_API_KEY`/`GROQ_MODEL` vs `GEMINI_API_KEY`/`GEMINI_MODEL` vs `NVIDIA_API_KEY`).
- `render.yaml` fails `backend/config.py`'s own validator because `LLM_PROVIDER=groq` is set without `LLM_API_KEY`.

### 2.5 Silent Error Swallowing
- `SensorGenerator` caught `TypeError` from wrong `ws_manager.broadcast()` arity at `logger.debug(...)`.
- `backend/main.py` wraps telemetry/DB/broadcast operations in broad `except Exception: logger.debug(...)` blocks, hiding real failures during testing.

### 2.6 Missing Execution Limits & Observability
- `EventBus` uses an unbounded `asyncio.Queue` and untracked `asyncio.create_task()`.
- In-memory caches (`_transcripts`, `_latency_marks`, `_last_risk_assessment`, `_last_announced_tier`) grow unbounded and are invisible to health endpoints.
- No correlation ID / `trace_id` propagated from telemetry event → risk assessment → agent advisory → voice alert → frontend toast.

---

## 3. What Works Well and Should Be Preserved

1. **`backend/runtime/`** — Clean `RuntimeOrchestrator` consumer pattern, explicit `RuntimeCaseState` state machine, and `SafetyGuard` zero-actuation enforcement.
2. **`backend/policy_engine/`** — Well-tested authorization and safety guard boundaries (all tests passing).
3. **`backend/models/industrial_domain.py` & `backend/operational_context/`** — Clear canonical data models for plant hierarchy, telemetry, alarms, permits, and operational cases.
4. **`backend/agents/industrial/`** — Modular ML advisory agents with structured `AgentAdvisory` output contracts (just need trained model artifacts or clean mock flags).
5. **`backend/knowledge/`** — Clean chunking, normalization, metadata filtering, and evidence attribution contracts.
6. **`frontend/src/components/plant-twin/`** — Complete R3F 3D plant digital twin architecture.
7. **Existing test suite** — 556 pytest tests already collected, providing a strong regression base once `:memory:` SQLite and import side-effects are fixed.
