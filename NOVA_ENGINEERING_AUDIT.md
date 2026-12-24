# NOVA Engineering Audit

**Audit Date:** 2026-12-25  
**Scope:** Phases 2–7 (Runtime, Frontend, Backend/Orchestration, RAG/Qdrant/Memory, Voice-to-Voice, Real-Time Streaming).

---

## 1. Runtime & Functional Audit (Phase 2)

### Environment Verified
- **Python:** `3.10.11`
- **Node.js / npm:** `v24.12.0` / `11.6.2`
- **`.env` file:** Not present (`False`)
- **SQLite databases (`backend/vigil.db`, `vigil.db`):** Not present (`False`)
- **Frontend `node_modules`:** Not installed (`tsc` not recognized)

### Executed Checks & Exact Results
| Check | Command | Result | Observation |
|---|---|---|---|
| Backend import | `python -c "import sys; sys.path.insert(0,'.'); import backend.main; print('IMPORT_OK')"` | **PASS (with side-effect)** | Returned `IMPORT_OK`, but import triggered synchronous blocking Qdrant health check (`http://localhost:6333`, 3 retries + `time.sleep(1)`) — blocked in sandbox with HTTP 403. |
| Module shadowing | `import backend.agents.sensor_event_intelligence as sei` | **CONFIRMED BUG** | Loaded `sensor_event_intelligence/__init__.py` (`IS_PKG: True`); `.py` sibling is dead/unreachable. |
| Typing evaluation (`pipeline.py`) | `typing.get_type_hints(vp.VoicePipelineManager.__init__)` | **FAIL** | `NameError: name 'Optional' is not defined`. Also confirmed all 4 ML model `.joblib` artifacts missing on disk. |
| Typing evaluation (`config.py`) | `typing.get_type_hints(Settings._strip_inline_comments)` | **FAIL** | `NameError: name 'Any' is not defined`. |
| Broadcast signature | `inspect.signature(ConnectionManager.broadcast)` | **CONFIRMED BUG** | Signature is `(self, session_id: str, message: dict[str, Any]) -> None`. `SensorGenerator` calls it with 1 arg (`message`). |
| AST import check (`routes_voice_command.py`) | Check `HTTPException` in AST imports | **CONFIRMED BUG** | `HTTPException imported: False` despite `raise HTTPException(status_code=500, ...)` at line 105. |
| Test collection | `python -m pytest --collect-only -q` | **PASS** | `556 tests collected in 24.98s` (exit code 0). |
| Targeted unit tests | `pytest` on 5 agent test files + `policy_engine` | **51 passed, 5 errors** | All 5 tests in `backend/agents/response_orchestrator/test_agent.py` errored in fixture setup (`sqlite3.OperationalError: unable to open database file` on `get_connection(":memory:")`). |
| Frontend type-check | `npm --prefix frontend run type-check` | **UNVERIFIED** | `tsc` not installed (`frontend/node_modules` absent). Package installation is prohibited during audit. |

### Not Verified (Requires Environment / Authorization)
- Full FastAPI server live startup + WebSocket client integration (requires Qdrant/network/API keys or mock mode).
- Frontend Vite dev server, production build, and live browser interaction (requires `npm install` inside `frontend/`).
- Live Groq / NVIDIA / Gemini / Gnani / Deepgram / Rime API calls (no `.env` / API keys present).
- Qdrant live vector indexing and hybrid search (port 6333 blocked in sandbox).

---

## 2. Frontend Architecture Audit (Phase 3)

### Routing & Entry Points (`frontend/src/App.tsx`)
- Root `/` and `/overview` render `RiskOverview` (45.5 KB single file — oversized monolithic component).
- `AppShell` wraps `/command-center`, `/app`, `/simulation`, `/digital-twin`, `/alerts`, `/alerts/:id`, `/analytics`, `/equipment`, `/equipment/:id`, `/history`, `/history/:id`.
- **Placeholder routes**: `/demo` renders a static `"Pipeline trigger suite"` stub; `/case/:id/*` (`signals`, `retrieval`, `voice`, `confirm`, `audit`, `memory`) all render `StagePlaceholder` stubs.
- Global overlays (`PermitReviewModal`, `NovaAlertCard`) are mounted *above* `RouterProvider` in `App.tsx`, while `NovaCopilot` is mounted inside `AppShell` — meaning overlays appear on the landing page `/` even when `useGlobalWebSocket` is NOT mounted!

### State Management Fragmentation
- Three separate Zustand store locations:
  1. `frontend/src/store/useCaseStore.ts` (legacy case stepper state)
  2. `frontend/src/store/useThemeStore.ts` (theme)
  3. `frontend/src/stores/useRealtimeStore.ts` (**1,106 lines**, monolithic god-store mixing telemetry, alarms, simulator controls, copilot chat, ambient voice, toasts, and WebSocket routing!)
  4. `frontend/src/components/plant-twin/store/useTwinStore.ts` (3D twin camera/selection)

### API & WebSocket Communication
- `frontend/src/services/api.ts` cleanly uses `VITE_API_URL` (defaulting to `http://localhost:8000`).
- **Critical deployment bug**: `frontend/src/services/voiceService.ts:62` uses a **relative URL** (`/api/voice/stream?text=...`) instead of `VITE_API_URL`. Works only in Vite dev proxy (`frontend/vite.config.ts`); **404s in production** when frontend and backend are hosted on separate domains (as configured in `render.yaml`).
- Two WebSocket hooks: `useGlobalWebSocket.ts` (used by `AppShell`) and `useSessionSocket.ts` (used by `CaseLayout`). Both wrap `CaseWebSocket` (`frontend/src/services/websocket.ts`) which caps retries at 5 (`MAX_RETRIES = 5`) with no manual reconnect trigger after exhausting retries.
- **Directive mismatch risk**: `AutonomousPlantSupervisor` emits `camera.zoom_to_bay` / `permit.review`, while `ResponseOrchestratorAgent` emits `ui.focus_zone` / `ui.open_panel` / `ui.announce` / `ui.focus_permit` / `ui.propose_edit` / `ui.reset_view`.

### Rendering & Coupling
- `RiskOverview.tsx` (45 KB), `EquipmentDrawer.tsx` (38.6 KB), and `useRealtimeStore.ts` (38.9 KB) are oversized and heavily coupled.
- Error boundary exists only at the root `App.tsx`; there are no route-level or 3D Canvas error boundaries (`PlantTwinCanvas`).

---

## 3. Backend & Orchestration Audit (Phase 4)

### Request & Event Lifecycle
There is **no single request lifecycle**. Events flow through at least **five competing orchestration mechanisms**:

1. **`EventBus` + `ws_session.py` bridge** — `raw.telemetry` events trigger `_update_factory_state` in `backend/main.py` AND `on_raw_telemetry` in `backend/api/ws_session.py`. `on_raw_telemetry` directly instantiates `RiskReasonerAgent`, executes SQLite upserts, and publishes `risk.assessed`!
2. **`ResponseOrchestratorAgent`** (`backend/agents/response_orchestrator/agent.py`) — subscribed to `risk.assessed` in `backend/main.py:321`. Uses `DummyNotifier` instead of `VoiceNotifier`. Reads `SQLITE_PATH` env var instead of `SQLITE_DB_PATH`.
3. **`AgentOrchestrator`** (`backend/agents/industrial/orchestrator.py`) — runs 4 ML advisory agents (`AnomalyIntelAgent`, `FaultDiagnosisAgent`, `COTMonitorAgent`, `TubeIntegrityAgent`). Clean design, but all 4 `.joblib` model artifacts are absent.
4. **`RuntimeOrchestrator`** (`backend/runtime/orchestrator.py`) — pure workflow/HITL adapter consuming `OperationalCase` and enforcing `SafetyGuard`. Cleanest orchestration boundary in the codebase.
5. **`AutonomousPlantSupervisor`** (`backend/services/autonomous_agent.py`) — independent 3-second polling loop inspecting `plant_state_service`, broadcasting voice alerts, and firing UI directives.
6. **`backend/pipeline/runner.py`** — legacy standalone tick runner calling `gemini_client` + `qdrant_client` (3072-dim) + synchronous `tts_audit_log.txt` writes.

### Agent Inventory & Overlap
- **Specialized & coherent**: `AnomalyIntelAgent`, `FaultDiagnosisAgent`, `COTMonitorAgent`, `TubeIntegrityAgent` (each targets a distinct ML task).
- **Overlapping / conflicting**:
  - `RiskReasonerAgent` (v1 zone-based) vs. `IndustrialRiskService` / `ContextRiskBridge` (v2 asset-based).
  - `voice_agent.py` (hardcoded `DC-101`/`C-14` topology) vs. `VoiceCopilot` (canonical `F-201A` topology) vs. `VoiceInteractionAgent` (turn stack).
  - `AutonomousPlantSupervisor` (proactive loop) vs. `ResponseOrchestratorAgent` (reactive loop) — both can simultaneously emit alerts and UI directives for the same event without coordination.

---

## 4. RAG, Qdrant, and Memory Audit (Phase 5)

### Vector Dimension & Collection Conflict
| Layer | File | Client | Prefix | Vector Size | Collections |
|---|---|---|---|---|---|
| Canonical Schema | `qdrant/collections/schema.py` | `qdrant-client` | `vigil_` (via `QdrantMemoryClient`) | **384** (`BAAI/bge-small-en-v1.5`) | 11 (8 legacy + 3 `nova_*`) |
| Legacy Service | `backend/services/qdrant_client.py` | raw `httpx` | *(none)* | **3072** (Gemini `text-embedding-004`) | 2 (`incidents_historical`, `lessons_learned`) |
| Knowledge Index | `backend/knowledge/vector_index.py` | in-memory `numpy` | N/A | **384** (`BAAI/bge-small-en-v1.5`) | In-memory dict |

### Key Findings
- **Import-time blocking I/O**: `QdrantMemoryClient` executes a synchronous 3-attempt health check with `time.sleep(1)` on module import (observed during `import backend.main`).
- **Docstring/code drift**: `backend/memory/collections.py` states "8 collections", whereas `schema.py` defines 11.
- **Empty seed data**: `qdrant/seed_data/lessons_learned.jsonl` is 0 bytes.
- **Memory conflation**: No unified architectural separation between:
  1. Static industrial engineering knowledge (SOPs, manuals) — currently in `data/knowledge/demo/` + `LocalVectorIndex`.
  2. Historical incidents / episodes — split across `vigil_incidents_historical`, `incidents_historical` (3072-dim), and SQLite `episodes`.
  3. Current live operational state — in-memory `plant_state_service` + SQLite `telemetry_events` + `sensor_readings`.
  4. Active case working memory — `active_case_memory` Qdrant collection + `VoiceSessionContext` dict + `ConversationStateStack` dict.
  5. Persistent supervisory memory — split between `lessons_learned` and `nova_operational_memory`.

---

## 5. Voice-to-Voice System Audit (Phase 6)

### End-to-End Trace & Fragmentation
```text
Browser Mic -> Web Speech API / MediaRecorder -> POST /api/voice/transcribe (or /api/voice/command)
  -> Gnani Prisma v2.5 OR local faster-whisper
  -> [SPLIT]:
     Path A: POST /api/voice/query -> backend/agents/voice_agent.py (stale DC-101/C-14 context!)
     Path B: VoicePipelineManager -> backend/voice/copilot.py (canonical F-201A context)
     Path C: VoiceInteractionAgent -> turn_manager + ConversationStateStack
  -> TTS: GET/POST /api/voice/stream (relative URL bug on frontend!) OR WS /ws/audio/{case_id}
  -> Gnani Timbre v2.5 OR Rime mist-v3 -> HTML5 Audio / Web Speech API fallback
```

### Concrete Issues
1. `backend/voice/pipeline.py` is missing `typing` imports (`Optional`, `Union`, `Dict`, `Any`), raising `NameError` on `get_type_hints()`. It also hardcodes `rime_client.synthesize_stream` and `rime_client.cancel_synthesis` even when `STT_PROVIDER`/`TTS_PROVIDER` is `gnani`.
2. `backend/api/routes_voice_command.py` raises `HTTPException` at line 105 without importing it.
3. `backend/api/ws_audio.py`:
   - `_audio_connections: Dict[str, WebSocket]` allows only **one** socket per `case_id`; opening a second browser tab silently orphans the first.
   - Duplicate `except Exception` logging/error-sending block at lines 155–160.
4. `backend/api/routes_voice.py` line 198 passes a **file path string** to `transcribe_utterance(tmp_path)`, whereas `backend/agents/voice_interaction/agent.py` passes **raw `bytes`** to `self.asr_client.transcribe_utterance(interrupting_audio)`.
5. `frontend/src/services/voiceService.ts:62` uses relative `/api/voice/stream`, breaking cross-origin production deployments.
6. In-memory `_transcripts` and `_latency_marks` dicts are lost on restart and never bounded.

---

## 6. Real-Time Data & Streaming Audit (Phase 7)

### Concrete Issues
1. **Two competing telemetry generators** run on startup:
   - `SensorGenerator` (`backend/services/sensor_generator.py`) — 5s loop writing to SQLite `sensor_readings` + updating `plant_state_service`.
   - `BackgroundSimulatorService` (`backend/simulator/service.py`) — publishes `raw.telemetry` onto `EventBus`.
2. **Silent total failure of `SensorGenerator` WS broadcasts**: Calls `await self.ws_manager.broadcast({...})` (1 arg) instead of `broadcast_all({...})`, causing a `TypeError` swallowed at `DEBUG` level every 5 seconds.
3. **Unbounded `EventBus` queue**: `asyncio.Queue()` has no `maxsize` and creates untracked `asyncio.create_task()` instances per subscriber per event. High event rates or slow SQLite/LLM handlers will leak memory and starve the event loop.
4. **Blocking sync I/O inside async flows**:
   - `SensorGenerator._write_to_db` uses sync `sqlite3` via `asyncio.to_thread`.
   - `ResponseOrchestratorAgent.handle_assessment` runs sync `sqlite3.connect(db_path)` **directly on the event loop** (line 131).
   - `backend/pipeline/runner.py` writes `tts_audit_log.txt` **directly on the event loop**.
5. **No backpressure or WebSocket replay**: Clients connecting late receive only future events unless they also fire REST polling (`fetchLivePlantData`).
6. **Client WS messages ignored**: `ws_session.py:117` logs and drops all incoming JSON messages.
