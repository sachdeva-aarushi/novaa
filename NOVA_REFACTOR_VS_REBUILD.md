# NOVA Refactor vs Rebuild Decision

**Audit Date:** 2026-12-25

---

## 1. Subsystem-by-Subsystem Classification

| Subsystem | Classification | Rationale |
|---|---|---|
| `backend/runtime/` (`orchestrator`, `service`, `state_machine`, `models`) | **RETAIN** | Cleanest boundary in repo; pure consumer pattern with explicit HITL state machine and `SafetyGuard`. |
| `backend/policy_engine/` | **RETAIN** | Focused, deterministic safety guard & authorization rules; unit tests pass. |
| `backend/models/industrial_domain.py` & `backend/operational_context/` | **RETAIN** | Solid canonical industrial domain models. |
| `backend/agents/industrial/` | **RETAIN** | Clean advisory agent interfaces (`Anomaly`, `Fault`, `COT`, `Tube`). Just needs model artifacts trained/documented. |
| `backend/knowledge/` & `data/knowledge/demo/` | **REFACTOR** | Good chunking/evidence contracts; unify its index with Qdrant 384-dim `nova_engineering_knowledge` instead of separate in-memory dict. |
| `backend/simulator/` | **REFACTOR** | Keep as the *single* telemetry simulator; retire `SensorGenerator`. |
| `backend/main.py` & `backend/config.py` | **REFACTOR** | Fix missing `Any` import, provider key validation, CORS config, remove `DummyNotifier`, move Qdrant check into lifespan. |
| `backend/bus/event_bus.py` | **REFACTOR** | Good core design; add `maxsize`, task tracking, and `trace_id` propagation. |
| `backend/db/db.py` | **REFACTOR** | Fix `:memory:` Windows path bug, unify `SQLITE_DB_PATH`, retire duplicate `schema.sql` drift. |
| `backend/api/ws_session.py` & `backend/api/ws_audio.py` | **REFACTOR** | Strip domain risk reasoning out of `ws_session.py`; fix multi-tab tracking and duplicate `except` in `ws_audio.py`. |
| `backend/memory/` & `qdrant/collections/schema.py` | **REFACTOR** | Remove import-time blocking health check; unify collection naming & 384-dim schema; populate `lessons_learned.jsonl`. |
| `backend/llm/client.py` | **REFACTOR** | Retain as the *single* LLM gateway; fold Groq/NVIDIA fallback into it. |
| `backend/voice/` (`copilot.py`, `pipeline.py`, clients) | **REFACTOR** | Fix missing `typing` imports; dispatch TTS dynamically; standardize `STTProvider`/`TTSProvider` interfaces. |
| `backend/services/autonomous_agent.py` | **REFACTOR** | Keep proactive alerting, but route through `RuntimeOrchestrator` / single UI directive schema instead of running an uncoordinated loop. |
| `frontend/src/components/plant-twin/` | **RETAIN** | Complete, well-structured R3F 3D twin. |
| `frontend/src/services/api.ts` & `websocket.ts` | **REFACTOR** | Mostly sound; add `getApiBaseUrl()` shared with `voiceService.ts`, manual reconnect, and unified WS envelope types. |
| `frontend/src/stores/useRealtimeStore.ts` | **REFACTOR** | Split 1,106-line god-store into focused domain slices (`plantStore`, `alertStore`, `copilotStore`, `voiceStore`). |
| `frontend/src/services/voiceService.ts` | **REFACTOR** | Fix relative `/api/voice/stream` URL; unify with WS audio barge-in protocol. |
| `frontend/src/App.tsx` | **REFACTOR** | Remove/wire placeholder routes (`/demo`, `/case/:id/*`), move global overlays inside connected layout, add route-level ErrorBoundaries. |
| `backend/services/qdrant_client.py` | **REMOVE** | Conflicting 3072-dim raw `httpx` Qdrant client. |
| `backend/services/gemini_client.py` | **REMOVE** | Redundant client with dict-vs-tuple return bug; consolidate into `backend/llm/client.py`. |
| `backend/services/groq_client.py` | **REMOVE** | Redundant after folding multi-model failover into `backend/llm/client.py`. |
| `backend/services/sensor_generator.py` | **REMOVE** | Redundant simulator with broken `broadcast()` call; replaced by `backend/simulator/`. |
| `backend/agents/sensor_event_intelligence.py` | **REMOVE** | Completely shadowed dead `.py` file. |
| `backend/agents/voice_agent.py` | **REMOVE** | Legacy v1 agent with stale hardcoded `DC-101`/`C-14` plant topology; replaced by `backend/voice/copilot.py`. |
| `backend/agents/sensor_watcher.py` | **REMOVE** | Legacy SQLite poller superseded by `EventBus` + `PlantStateService`. |
| `backend/pipeline/` (8 files) | **REMOVE** | Abandoned v1 pipeline writing synchronously to `tts_audit_log.txt`. |

---

## 2. Overall Recommendation

**Recommendation: B — Partially Reconstruct the Architecture** (consolidate around the v2 core, retire v1 duplicates, do **not** start over from scratch).

### Evidence Supporting Option B
- Starting over (Option D) would throw away high-value, already-tested assets: `backend/runtime/`, `backend/policy_engine/`, `backend/agents/industrial/`, `backend/operational_context/`, `backend/knowledge/`, the 3D `plant-twin/`, raw TEP/furnace datasets, and 556 collected tests.
- Continuing as-is (Option A) keeps compounding silent failures, split topologies (`DC-101` vs `F-201A`), 3072-vs-384 Qdrant conflicts, and competing orchestrators.
- Partial reconstruction preserves the best v2 foundations while removing ~20 redundant files and unifying config, event flow, Qdrant, LLM, and voice behind single interfaces.
