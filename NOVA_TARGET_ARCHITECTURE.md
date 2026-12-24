# NOVA Target Architecture

**Audit Date:** 2026-12-25  
**Design Principle:** The *smallest reliable architecture* that delivers a coherent autonomous industrial supervisory system. No unnecessary microservices. Keep a modular FastAPI monolith with clean internal boundaries, explicit state ownership, and a single canonical event flow.

---

## 1. High-Level Architecture Diagram

```mermaid
flowchart LR
    subgraph Sources["Telemetry & Plant Inputs"]
        SIM["Single Plant Simulator<br/>(backend/simulator)"]
        EXT["Future SCADA / OPC-UA<br/>Adapter"]
    end

    subgraph Core["NOVA Backend (Modular FastAPI Monolith)"]
        BUS["Bounded EventBus<br/>(typed events + trace_id)"]
        STATE["Authoritative PlantState<br/>+ EpisodeEngine"]
        CTX["OperationalContextBuilder"]
        INTEL["Industrial Intelligence<br/>(ML Advisory Agents + Risk Engine)"]
        ORCH["Single Supervisory Orchestrator<br/>(RuntimeOrchestrator + Policy/SafetyGuard)"]
        VOICE["Unified Voice Gateway<br/>(STT -> Copilot -> TTS + Barge-In)"]
        API["REST API (/api/v1)"]
        WS["Thin WS Transport<br/>(/ws/session + /ws/audio)"]
    end

    subgraph Data["Persistence & Memory"]
        SQL["SQLite (dev) / Postgres (prod)<br/>Single DB Module & Schema"]
        QD["Qdrant (384-dim, bge-small-en-v1.5)<br/>Separated Collections"]
    end

    subgraph UI["Frontend (React + Vite + R3F)"]
        STORE["Domain-Split Zustand Stores<br/>(plant, cases, ui, voice)"]
        TWIN["3D Digital Twin"]
        COPILOT["NovaCopilot & Alert Overlay"]
    end

    SIM --> BUS
    EXT --> BUS
    BUS --> STATE
    STATE --> SQL
    STATE --> CTX
    CTX --> INTEL
    INTEL --> QD
    INTEL --> ORCH
    ORCH --> SQL
    ORCH --> BUS
    BUS --> WS
    VOICE <--> ORCH
    VOICE <--> WS
    API <--> STATE
    API <--> ORCH
    WS <--> STORE
    API <--> STORE
    STORE --> TWIN
    STORE --> COPILOT
```

---

## 2. Explicit State Ownership

| State Type | Single Owner | Backing Store | Mutation Rule |
|---|---|---|---|
| **Plant Topology** | `config_reference_plant.py` | Code + DB seed | Immutable reference tags (`F-201A`, `E-201`, `K-201`, `V-201`, `P-201A`, `T-201`) |
| **Live Telemetry & Alarms** | `PlantStateService` | In-memory snapshot + SQLite/Postgres `telemetry_events`/`alarms` | Updated only via `telemetry.ingested` / `alarm.*` handlers |
| **Operational Episodes** | `EpisodeEngine` | SQLite/Postgres `episodes` | Correlated from telemetry/alarms/permits |
| **Cases & HITL Decisions** | `RuntimeService` + `RuntimeOrchestrator` | SQLite/Postgres `runtime_cases` + `audit_log` | State machine transitions validated by `SafetyGuard` |
| **Active Voice Session** | `VoicePipelineManager` | Bounded in-memory session cache (TTL) | Keyed by `session_id`; never mixes plant state |
| **Frontend View State** | Split Zustand stores | Browser memory | Server-truth pushed via WS + hydrated via REST |

---

## 3. Five-Tier Memory Architecture (Qdrant + SQL)

All vector collections standardize on **384-dim `BAAI/bge-small-en-v1.5`**, Cosine distance, managed solely through `QdrantMemoryClient` (no raw `httpx` client, no 3072-dim mismatch):

1. **Industrial Engineering Knowledge** (`nova_engineering_knowledge`) — static SOPs, P&ID specs, alarm limits, datasheets (read-only after ingestion).
2. **Historical Operational Episodes** (`nova_incidents_historical`, `nova_near_misses`) — verified past incidents & near-misses with equipment/zone/severity metadata filters.
3. **Current Operational State** — *NOT in Qdrant*; stored in `PlantStateService` + SQLite/Postgres time-series tables.
4. **Agent Working Memory** — short-lived in-process `OperationalCase` / `VoiceSessionContext` (TTL-bounded, no unbounded dicts).
5. **Persistent Supervisory Memory** (`nova_lessons_learned`, `nova_risk_patterns`) — operator-approved post-incident debriefs and verified compound-risk patterns.

---

## 4. Unified LLM & Voice Boundaries

- **Single LLM Gateway (`backend/llm/client.py`)**:
  - Supports `groq`, `ollama`, `openai`, `anthropic`, `google` via one `complete()` / `complete_json()` interface.
  - Reads provider-specific key cleanly (`GROQ_API_KEY` for `groq`, `GEMINI_API_KEY` for `google`, etc.).
  - Enforces timeout, bounded retries, structured JSON validation, and deterministic fallback.
- **Single Voice Interface (`backend/voice/`)**:
  - `STTProvider` protocol (`GnaniSTTClient` | `DeepgramSTTClient` | local `faster-whisper`) accepting `bytes | Path`.
  - `TTSProvider` protocol (`GnaniTTSClient` | `RimeTTSClient`) with true streaming cancellation.
  - Single grounded `VoiceCopilot` reading live `PlantStateService` + `OperationalCase` + RAG evidence (no hardcoded `DC-101` strings!).
  - Frontend `voiceService.ts` always resolves URLs from `VITE_API_URL` helper.
  - `ws_audio.py` tracks `dict[str, set[WebSocket]]` to support multi-tab sessions.

---

## 5. Observability & Execution Limits

- Bounded `EventBus` (`maxsize=1000`, drop-oldest/warn metrics, tracked task set drained on shutdown).
- `trace_id` generated at telemetry ingestion and passed through risk assessment, advisory, audit log, and WS envelope.
- `/health` extended to `/health/ready` reporting SQLite/Postgres, Qdrant, LLM provider key presence, simulator status, and ML model artifact availability (`loaded` vs `mock/unavailable`).
- Zero silent `except Exception: logger.debug(...)` on transport or persistence paths.
