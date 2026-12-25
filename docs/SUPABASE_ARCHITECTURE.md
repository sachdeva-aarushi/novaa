# NOVA — Supabase PostgreSQL + pgvector Architecture

**Status:** Target persistent database and vector memory architecture (configured prior to Phase 6 RAG unification).

## 1. Infrastructure Stack

- **Database:** Supabase PostgreSQL (accessed asynchronously via `asyncpg` connection pool in `backend/db/postgres_db.py`).
- **Vector Storage:** `pgvector` extension enabled on Supabase PostgreSQL.
- **Embedding Model:** `BAAI/bge-small-en-v1.5` (`VECTOR_DIMENSIONS=384`, cosine distance `<=>`).
- **Index Type:** HNSW (`vector_cosine_ops`) on `nova_memory_documents.embedding`.
- **Local Dev / Isolated Tests:** SQLite (`backend/db/db.py`, including `:memory:`) remains supported for fast isolated unit tests without network calls.

## 2. Schema & Migrations

Version-controlled SQL migrations live in `backend/db/migrations/`:

- `001_sensor_readings.sql` — sensor readings & pending permits (SQLite legacy schema).
- `002_pgvector_memory.sql` — enables `vector` extension and creates `nova_memory_documents` with 384-dim `embedding` column and HNSW cosine index.

### Core Tables (`backend/db/postgres_db.py`)

- Topology: `plants`, `units`, `assets`, `sensors`
- Live operations: `telemetry_events`, `alarms`, `permits`, `maintenance_records`, `sensor_readings`
- Supervisory & intelligence: `cases`, `runtime_cases`, `operational_episodes`, `risk_assessments`
- Vector memory: `nova_memory_documents` (`doc_id`, `collection`, `title`, `content`, `asset_id`, `zone_id`, `equipment_class`, `severity`, `source`, `doc_version`, `metadata_json`, `embedding vector(384)`)

## 3. Runtime Module

`backend/memory/supabase_vector_store.py` provides:

- `probe_vector_store_health(timeout=3.0)` — non-secret liveness probe checking DB connectivity and `pgvector` extension existence.
- `upsert_document(...)` — idempotent 384-dim document upsert.
- `search_similar(...)` — metadata-filtered cosine-similarity search via `<=>`.

Zero network calls occur at module import time. When `DATABASE_URL` is absent or unreachable, `/health/ready` reports `vector_store.status` as `unconfigured` or `unavailable` honestly.

## 4. Required Environment Variables

```env
SUPABASE_URL=https://your-project-ref.supabase.co
SUPABASE_PUBLISHABLE_KEY=replace_with_supabase_publishable_key
SUPABASE_SECRET_KEY=replace_with_supabase_secret_key
DATABASE_URL=postgresql://postgres.your-project-ref:replace_with_password@aws-0-region.pooler.supabase.com:5432/postgres
DATABASE_POOL_SIZE=5
DATABASE_MAX_OVERFLOW=5
DATABASE_SSL_MODE=require
VECTOR_STORE_PROVIDER=supabase
VECTOR_DIMENSIONS=384
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
```

> **Security Note:** Never commit real credentials in `.env.example`, documentation, or frontend code.
