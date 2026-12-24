# NOVA — Development Rules

These rules apply to every contributor and coding agent working in the `novaa` repository. They exist to prevent the architectural drift, duplicated implementations, hidden failures, and unverified integrations identified in the 2026-12-25 audit.

## 1. Before Changing Code

1. Read `NOVA_MASTER_ARCHITECTURE.md` and the relevant phase in `NOVA_PHASE_TRACKER.md`.
2. Inspect the existing implementation and tests before proposing or creating a new module.
3. Identify the current owner, interface, callers, event contracts, and tests for the capability being changed.
4. State the intended change, affected files, risks, and verification commands before making broad changes.
5. Do not implement multiple unrelated phases in one change set.

## 2. Single Source of Truth

- Do not create a second implementation of an existing capability without an approved architecture decision.
- Plant topology and canonical asset identifiers come from `backend/config_reference_plant.py` (or its formally approved successor).
- Database configuration comes from the central settings object and one DB abstraction. Do not read alternate environment variables in individual agents.
- Qdrant schema, collection names, embedding model, and dimensions are declared in one place and accessed through one client.
- LLM provider configuration and calls go through `backend/llm/client.py`.
- STT/TTS provider calls go through the interfaces in `backend/voice/`.
- The frontend uses one API base URL helper and typed API/WS contracts.
- Never duplicate a topology, schema, provider key, event name, or UI directive as a local hardcoded constant.

## 3. Agent and Orchestration Rules

- Specialized agents are advisory components with typed input/output contracts. They do not own global application state.
- Industrial `AgentOrchestrator` may coordinate specialized ML/advisory agents, but it must not approve or execute operational actions.
- `RuntimeOrchestrator` owns case/workflow lifecycle and state transitions.
- `PolicyEngine`/`SafetyGuard` owns deterministic safety and authorization checks. LLM output cannot override it.
- Voice, REST, WebSocket, simulator, and autonomous monitoring are adapters/entry points; none may implement a parallel case lifecycle.
- Do not call one agent directly from another unless that dependency is explicitly part of the architecture and represented by a typed interface. Prefer context and orchestration services.
- Do not let WebSocket route handlers perform domain reasoning or direct DB workflows.
- No direct plant actuation. Any consequential action must be proposed, policy-checked, explicitly approved by an authorized human, and audited.

## 4. State and Database Rules

- Every state domain has one authoritative owner, as specified in the master architecture.
- The frontend is a projection of server state, not a competing source of plant truth.
- All persistent writes go through the shared DB/repository abstraction and transaction boundaries.
- Never open ad-hoc SQLite connections from agents or route handlers.
- Never perform blocking synchronous database or network I/O directly on the async event loop.
- `:memory:` must work in tests and must not be treated as a filesystem path.
- Use migrations as the authoritative schema evolution mechanism. Do not maintain divergent inline and standalone schemas.
- Use timezone-aware UTC timestamps and stable IDs for persisted events and state transitions.
- Test rollback, duplicate delivery/idempotency, and concurrent updates where applicable.

## 5. EventBus and Background Task Rules

- All operational events must use typed/versioned contracts.
- Event payloads must include a stable event ID, timestamp, source, and `trace_id` where the event is part of a workflow.
- EventBus queues must be bounded; queue capacity and overflow behaviour must be explicit.
- Every created background task must be tracked, supervised, and cancelled/drained during shutdown.
- Do not use untracked `asyncio.create_task()` for durable application work.
- Do not swallow exceptions. Catch expected exceptions narrowly; log unexpected failures at `ERROR` with event/trace context and expose health impact where appropriate.
- Avoid duplicate simulator or supervisory loops. There must be one active simulator per runtime profile and one coordinated supervisory workflow.
- Define delivery semantics (at-most-once/at-least-once), idempotency, and replay/resync behaviour for each event stream.

## 6. LLM and RAG Rules

- All LLM calls go through the unified gateway with bounded timeout, bounded retries, and explicit provider/model selection.
- Never expose provider keys to the browser, commit credentials, or print secrets in logs.
- Validate structured model output against a schema before using it.
- Treat model output as untrusted input. It cannot directly authorize actions or mutate state.
- Do not silently substitute a different provider/model. Provider failover must be configured, logged, and observable.
- Qdrant access goes through the canonical memory client; do not introduce raw HTTP clients or alternate embedding dimensions.
- Do not use random/hash-generated vectors as a fallback for real embeddings.
- Every indexed chunk must preserve provenance and metadata. Every grounded response must distinguish evidence from inference and live state.
- Ingestion must be idempotent, version-aware, and testable. Do not seed persistent memory with invented operational lessons.
- Current plant state belongs in the relational/state layer, not vector memory.
- Test retrieval relevance, metadata filtering, citations/provenance, empty results, and service-unavailable behaviour.

## 7. Voice Rules

- Use one voice pipeline and provider protocols; do not add another parallel voice route or client.
- Define and enforce a single input contract for audio (`bytes` or `Path`) at the provider boundary.
- Provider selection must follow validated configuration; do not hardcode Rime/Gnani/Deepgram calls inside orchestration logic.
- Support cancellation/barge-in with session-scoped state; one user's interruption must not cancel another session.
- Bound transcript, latency, and session caches with TTL/size limits.
- Ground answers in current plant state, case context, and attributed retrieval evidence.
- Voice provider failures must degrade voice only and must not break telemetry, dashboard, or deterministic safety behaviour.
- Browser voice URLs must use the shared configured API base URL.

## 8. Frontend Rules

- Use typed API response, request, event, and directive contracts shared with backend definitions where practical.
- Keep components focused; avoid large god-components and god-stores.
- Split state by domain and keep server-owned data distinguishable from ephemeral UI state.
- WebSocket hooks handle transport/reconnect/resync, not business logic.
- Every UI control must call a real endpoint or event contract. If not implemented, render it disabled or label it clearly as unavailable; do not fake success.
- Do not leave placeholder routes in the production navigation.
- Use route-level error boundaries and a boundary around the 3D Canvas.
- Use configured CORS/API origins; do not rely on the development proxy in production.
- Run type-check and production build after frontend changes.

## 9. Security Rules

- Never commit `.env`, credentials, access tokens, private keys, or real user data.
- `.env.example` must contain placeholders only.
- Rotate any credential found in source, history, logs, or a browser bundle; deleting it from the current file is not sufficient.
- Restrict production CORS to explicit trusted origins.
- Validate authentication and authorization server-side for REST and WebSocket operations.
- Enforce request/audio/file size limits and validate file content, not just extension.
- Do not expose internal exception messages, stack traces, filesystem paths, or secrets to clients.
- Before every push, inspect staged files and run a secret scan.

## 10. Testing and Definition of Done

Every change must include appropriate tests. A task is not complete because the code compiles or an agent says it is done.

### Required test layers

- **Unit:** Pure logic, state transitions, validation, and failure paths.
- **Contract:** API schemas, event envelopes, provider protocols, DB repositories, and UI directives.
- **Integration:** Actual component-to-component path with controlled dependencies.
- **End-to-end:** Critical user/operator journey through backend and frontend.
- **Degraded mode:** Missing/unavailable DB, Qdrant, LLM, voice provider, or ML artifacts.
- **Security:** Secret scan, auth, CORS, input validation, and authorization bypass attempts.

### Definition of done

A change is complete only when:

1. It follows the master architecture and has no duplicate ownership.
2. Relevant tests pass and new behaviour is covered by tests.
3. Failure modes are explicit; no fake success or silent exception swallowing exists.
4. Logs and trace IDs make the path diagnosable.
5. Documentation/config examples are updated.
6. No secrets or generated runtime artifacts are staged.
7. The phase tracker is updated with evidence, not optimistic status.

## 11. Coding-Agent Operating Protocol

Every coding agent must:

1. Read the master architecture, development rules, and current phase scope.
2. Work only within the assigned task and declared files unless a dependency requires a change; report that dependency before expanding scope.
3. Preserve public interfaces or provide migration steps and update all callers/tests.
4. Never delete or replace a subsystem solely because it appears unused; search imports, tests, scripts, runtime wiring, and docs first.
5. Never fabricate test results. Report exact commands, exit codes, and skipped/unverified checks.
6. Never claim an external service works without a live or properly mocked integration test.
7. Return a concise completion report: files changed, design decisions, tests run/results, remaining risks, and next dependency.
8. Stop and report if requirements conflict with safety invariants or the master architecture.

## 12. Change Management

- Prefer small, reviewable commits grouped by one coherent objective.
- Use descriptive commit messages (for example `fix(db): support in-memory sqlite connections`).
- Do not combine mass deletion, schema migration, provider replacement, and UI redesign into one unreviewable commit.
- Architectural changes require updating this document and `NOVA_MASTER_ARCHITECTURE.md` in the same change set.
- Mark decisions as proposed/accepted/deprecated and record rationale when they materially change state ownership or public contracts.
