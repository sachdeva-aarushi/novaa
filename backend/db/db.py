"""backend/db/db.py — SQLite connection factory and schema initialiser."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

import aiosqlite

logger = logging.getLogger(__name__)

DB_DIR = Path(__file__).parent.parent
DEFAULT_DB_PATH = DB_DIR / "vigil.db"

# Single source of truth for the schema — kept inline rather than a separate
# schema.sql file so there's exactly one place to look. All statements are
# idempotent (CREATE TABLE IF NOT EXISTS), safe to run on every startup.
#
# NOTE: `cases` matches the canonical schema agreed across the team
# (models/case.py, services/case_state_machine.py, services/audit_service.py):
# case_id, zone_id, state, tier, compound_score, created_at, resolved_at.
# Do not add columns here (e.g. risk_tier, authorized, updated_at) without
# updating models/case.py and every service that reads/writes Case first —
# a mismatch here is a runtime bug, not just a style choice.
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    zone_id TEXT NOT NULL,
    state TEXT NOT NULL,
    tier TEXT,
    compound_score REAL,
    created_at TEXT,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id TEXT UNIQUE,
    case_id TEXT REFERENCES cases(case_id),
    step TEXT,
    action TEXT,
    actor TEXT,
    decision TEXT,
    payload TEXT,
    ts TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS permits (
    permit_id TEXT PRIMARY KEY,
    permit_type TEXT,
    zone_id TEXT,
    holder TEXT,
    status TEXT,
    window_start TEXT,
    window_end TEXT
);

CREATE TABLE IF NOT EXISTS maintenance_records (
    record_id TEXT PRIMARY KEY,
    equipment_id TEXT,
    fault_code TEXT,
    logged_at TEXT,
    summary TEXT
);

CREATE TABLE IF NOT EXISTS shifts (
    shift_id TEXT PRIMARY KEY,
    zone_id TEXT,
    starts_at TEXT,
    ends_at TEXT
);

CREATE TABLE IF NOT EXISTS zones (
    zone_id TEXT PRIMARY KEY,
    name TEXT,
    aliases TEXT
);

CREATE TABLE IF NOT EXISTS equipment (
    equipment_id TEXT PRIMARY KEY,
    equipment_class TEXT,
    criticality TEXT,
    zone_id TEXT,
    name TEXT,
    aliases TEXT
);
CREATE TABLE IF NOT EXISTS decision_traces (
    trace_id TEXT PRIMARY KEY,
    case_id TEXT REFERENCES cases(case_id),
    raw_reading TEXT,
    threshold_checks TEXT,
    rag_matches TEXT,
    learnings_snapshot TEXT,
    gemini_raw_response TEXT,
    latency_ms REAL,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS actions (
    action_id TEXT PRIMARY KEY,
    case_id TEXT REFERENCES cases(case_id),
    action_type TEXT,
    details TEXT,
    status TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS pending_actions (
    action_id TEXT PRIMARY KEY,
    case_id TEXT REFERENCES cases(case_id),
    action_type TEXT,
    details TEXT,
    status TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          DATETIME DEFAULT (datetime('now', 'utc')),
    zone_id     TEXT NOT NULL,
    sensor_type TEXT NOT NULL,
    value       REAL NOT NULL,
    unit        TEXT NOT NULL,
    is_anomaly  INTEGER DEFAULT 0,
    cycle_num   INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_readings_zone_ts
    ON sensor_readings(zone_id, ts DESC);

CREATE INDEX IF NOT EXISTS idx_readings_ts
    ON sensor_readings(ts DESC);

CREATE TABLE IF NOT EXISTS pending_permits (
    id              TEXT PRIMARY KEY,
    case_id         TEXT NOT NULL,
    zone_id         TEXT NOT NULL,
    action_type     TEXT NOT NULL,
    reason          TEXT NOT NULL,
    status          TEXT DEFAULT 'pending',
    created_at      DATETIME DEFAULT (datetime('now', 'utc')),
    resolved_at     DATETIME,
    resolved_by     TEXT,
    operator_command TEXT
);

CREATE TABLE IF NOT EXISTS plants (
    plant_id    TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    location    TEXT,
    metadata    TEXT
);

CREATE TABLE IF NOT EXISTS units (
    unit_id     TEXT PRIMARY KEY,
    plant_id    TEXT REFERENCES plants(plant_id),
    name        TEXT NOT NULL,
    unit_type   TEXT
);

CREATE TABLE IF NOT EXISTS assets (
    asset_id        TEXT PRIMARY KEY,
    unit_id         TEXT REFERENCES units(unit_id),
    name            TEXT NOT NULL,
    asset_class     TEXT,
    criticality     TEXT DEFAULT 'MEDIUM',
    operating_mode  TEXT DEFAULT 'NORMAL'
);

CREATE TABLE IF NOT EXISTS sensors (
    sensor_id       TEXT PRIMARY KEY,
    tag             TEXT,
    asset_id        TEXT REFERENCES assets(asset_id),
    equipment_id    TEXT,
    sensor_type     TEXT,
    unit            TEXT,
    alarm_high      REAL,
    alarm_low       REAL
);

CREATE TABLE IF NOT EXISTS telemetry_events (
    event_id    TEXT PRIMARY KEY,
    timestamp   TEXT NOT NULL,
    plant_id    TEXT,
    unit_id     TEXT,
    asset_id    TEXT,
    sensor_id   TEXT,
    parameter   TEXT,
    value       REAL NOT NULL,
    unit        TEXT,
    quality     TEXT DEFAULT 'GOOD',
    source      TEXT DEFAULT 'dcs',
    provenance  TEXT DEFAULT 'SYNTHETIC_NOVA_DATA'
);

CREATE INDEX IF NOT EXISTS idx_telem_asset_ts
    ON telemetry_events(asset_id, timestamp DESC);

CREATE TABLE IF NOT EXISTS alarms (
    alarm_id    TEXT PRIMARY KEY,
    asset_id    TEXT NOT NULL,
    severity    TEXT NOT NULL,
    parameter   TEXT,
    value       REAL,
    threshold   REAL,
    state       TEXT DEFAULT 'ACTIVE',
    timestamp   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS operational_episodes (
    episode_id              TEXT PRIMARY KEY,
    plant_id                TEXT,
    unit_id                 TEXT,
    asset_id                TEXT,
    operating_mode          TEXT,
    status                  TEXT,
    severity                TEXT,
    title                   TEXT,
    start_time              TEXT NOT NULL,
    end_time                TEXT,
    trigger_json            TEXT,
    telemetry_summary_json  TEXT,
    risk_score              REAL,
    outcome                 TEXT,
    provenance              TEXT
);

CREATE TABLE IF NOT EXISTS ml_assessments (
    assessment_id   TEXT PRIMARY KEY,
    episode_id      TEXT REFERENCES operational_episodes(episode_id),
    model_name      TEXT NOT NULL,
    model_version   TEXT NOT NULL,
    status          TEXT NOT NULL,
    prediction_json TEXT,
    score           REAL,
    confidence      REAL,
    evaluated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS risk_assessments (
    assessment_id   TEXT PRIMARY KEY,
    asset_id        TEXT NOT NULL,
    episode_id      TEXT REFERENCES operational_episodes(episode_id),
    timestamp       TEXT NOT NULL,
    risk_score      REAL NOT NULL,
    risk_tier       TEXT NOT NULL,
    factors_json    TEXT,
    policy_version  TEXT DEFAULT '1.0',
    advisory_only   INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS operator_feedback (
    feedback_id     TEXT PRIMARY KEY,
    episode_id      TEXT,
    case_id         TEXT,
    operator_id     TEXT,
    rating          INTEGER,
    comments        TEXT,
    action_taken    TEXT,
    timestamp       TEXT NOT NULL
);

-- Runtime workflow layer — references OperationalCase by case_id.
-- Does NOT store the full OperationalCase payload.
-- All audit entries are written to the shared audit_log table.
CREATE TABLE IF NOT EXISTS runtime_cases (
    case_id                 TEXT PRIMARY KEY,
    operational_case_ref    TEXT NOT NULL,
    equipment_id            TEXT NOT NULL,
    runtime_state           TEXT NOT NULL DEFAULT 'READY_FOR_REVIEW',
    priority                TEXT NOT NULL DEFAULT 'INFO',
    selected_action_id      TEXT,
    actor                   TEXT,
    resolution_summary      TEXT,
    created_at              TEXT NOT NULL,
    updated_at              TEXT NOT NULL,
    resolved_at             TEXT,
    closed_at               TEXT
);
"""


MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _is_memory_db(db_path: str | None) -> bool:
    """Return True if *db_path* refers to an in-memory SQLite database."""
    if not db_path:
        return False
    return db_path == ":memory:" or db_path.startswith("file::memory:")


def _default_db_path(db_path: str | None) -> str:
    """Resolve the DB path: explicit arg > SQLITE_DB_PATH env > settings > DEFAULT_DB_PATH.

    In-memory SQLite specifiers (``:memory:``, ``file::memory:...``) are returned
    verbatim and are never normalized as filesystem paths.
    """
    if db_path is not None and _is_memory_db(str(db_path)):
        return str(db_path)

    configured = os.environ.get("SQLITE_DB_PATH")
    if not configured:
        try:
            from backend.config import settings
            configured = settings.SQLITE_DB_PATH
        except Exception:
            configured = None

    p = str(db_path) if db_path is not None else (configured or str(DEFAULT_DB_PATH))
    if _is_memory_db(p):
        return p

    path_obj = Path(p)
    if path_obj.is_absolute():
        path_obj.parent.mkdir(parents=True, exist_ok=True)
        return str(path_obj)

    # If path already resolves cleanly relative to CWD (e.g. ./backend/vigil.db)
    cwd_target = (Path.cwd() / path_obj).resolve()
    if cwd_target.parent.exists():
        cwd_target.parent.mkdir(parents=True, exist_ok=True)
        return str(cwd_target)

    target = (DB_DIR / path_obj.name).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    return str(target)


def get_canonical_db_path(db_path: str | Path | None = None) -> str:
    """Public helper returning the canonical resolved SQLite DB path."""
    return _default_db_path(str(db_path) if db_path is not None else None)


_MIGRATIONS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    filename    TEXT PRIMARY KEY,
    applied_at  TEXT NOT NULL DEFAULT (datetime('now', 'utc'))
);
"""


def _list_migration_files() -> list[Path]:
    """Return sorted SQLite-compatible SQL migration files from ``backend/db/migrations``.

    PostgreSQL-specific migrations (such as ``002_pgvector_memory.sql``) are applied
    by ``backend/db/postgres_db.py`` and skipped for SQLite.
    """
    if not MIGRATIONS_DIR.exists():
        return []
    return sorted(
        p
        for p in MIGRATIONS_DIR.glob("*.sql")
        if p.is_file() and "pgvector" not in p.name.lower()
    )


async def run_migrations(db_path: str | None = None) -> list[str]:
    """Apply any unapplied SQL migrations idempotently and return applied filenames."""
    resolved_path = _default_db_path(db_path)
    applied_now: list[str] = []
    files = _list_migration_files()
    if not files:
        return applied_now

    async with aiosqlite.connect(resolved_path) as db:
        await db.executescript(_MIGRATIONS_TABLE_SQL)
        cursor = await db.execute("SELECT filename FROM schema_migrations")
        already_applied = {row[0] for row in await cursor.fetchall()}

        for sql_file in files:
            if sql_file.name in already_applied:
                continue
            sql_text = sql_file.read_text(encoding="utf-8")
            await db.executescript(sql_text)
            await db.execute(
                "INSERT INTO schema_migrations (filename) VALUES (?)",
                (sql_file.name,),
            )
            applied_now.append(sql_file.name)
        await db.commit()

    if applied_now:
        logger.info("NOVA: applied %d DB migration(s): %s", len(applied_now), ", ".join(applied_now))
    return applied_now


def get_connection(db_path: str | Path | None = None):
    """Open/create a *synchronous* SQLite connection and run schema init.

    Intended for sync contexts (e.g. pytest fixtures, one-off scripts). The
    async FastAPI app should use ``get_db``/``init_db`` below instead.

    Args:
        db_path: Path to the SQLite file, or ':memory:'. Defaults to
            SQLITE_DB_PATH env var / settings, then DEFAULT_DB_PATH.

    Returns:
        An open ``sqlite3.Connection`` with ``row_factory = sqlite3.Row``.
    """
    import sqlite3

    raw = str(db_path) if db_path is not None else None
    resolved_path = _default_db_path(raw)
    is_uri = resolved_path.startswith("file:")
    conn = sqlite3.connect(resolved_path, uri=is_uri)
    conn.row_factory = sqlite3.Row
    with conn:
        conn.executescript(SCHEMA_SQL)
        conn.executescript(_MIGRATIONS_TABLE_SQL)
    return conn


def get_db_engine_name() -> str:
    """Returns 'postgresql' if POSTGRES_URL/DATABASE_URL is set, else 'sqlite'."""
    try:
        from backend.db.postgres_db import get_postgres_url
        if get_postgres_url():
            return "postgresql"
    except Exception:
        pass
    return "sqlite"


async def init_db(db_path: str | None = None) -> None:
    """Execute the schema and migrations against *db_path* asynchronously.

    Also attempts PostgreSQL schema initialization if POSTGRES_URL is configured.
    Safe to call on every startup — every statement is idempotent.
    """
    # Attempt PostgreSQL schema init if configured
    try:
        from backend.db.postgres_db import get_postgres_url, init_postgres_db
        if get_postgres_url():
            pg_ok = await init_postgres_db()
            if pg_ok:
                logger.info("NOVA: PostgreSQL schema initialized successfully.")
    except Exception as pg_err:
        logger.warning("NOVA: PostgreSQL initialization failed (%s), running with SQLite.", pg_err)

    resolved_path = _default_db_path(db_path)
    async with aiosqlite.connect(resolved_path) as db:
        await db.executescript(SCHEMA_SQL)
        await db.executescript(_MIGRATIONS_TABLE_SQL)
        await db.commit()
    await run_migrations(resolved_path)
    logger.info("VIGIL: database schema initialised at %s", resolved_path)


async def seed_demo_cases(db_path: str | None = None) -> None:
    """Insert demo cases if not present, so the UI has active cases to show.

    Columns match the canonical `cases` schema exactly — see the note above
    SCHEMA_SQL before changing either.
    """
    resolved_path = _default_db_path(db_path)
    async with get_db(resolved_path) as db:
        now = "2026-08-09T06:00:00Z"

        await db.execute(
            """
            INSERT OR IGNORE INTO cases
                (case_id, zone_id, state, tier, compound_score, created_at, resolved_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("case-bay3", "Bay3", "INVESTIGATING", "high", 0.72, now, now),
        )

        await db.execute(
            """
            INSERT OR IGNORE INTO cases
                (case_id, zone_id, state, tier, compound_score, created_at, resolved_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("case-zone-b", "zone-b", "DETECTED", "medium", 0.45,
             "2026-08-09T06:30:00Z", "2026-08-09T06:30:00Z"),
        )

        # Seed initial permits for all bays
        initial_permits = [
            ("P-2291", "hot_work", "Bay3", "Officer-Singh", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
            ("PTW-0439", "electrical_isolation", "Bay1", "Ramesh Kumar", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
            ("PTW-0442", "line_break", "Bay2", "Suresh Patel", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
            ("PTW-0445", "instrumentation_maintenance", "Bay4", "Ankit Sharma", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
            ("PTW-0448", "offloading", "Bay5", "Vikram Singh", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
        ]
        for pid, ptype, zid, holder, status, wstart, wend in initial_permits:
            await db.execute(
                """
                INSERT OR IGNORE INTO permits
                    (permit_id, permit_type, zone_id, holder, status, window_start, window_end)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (pid, ptype, zid, holder, status, wstart, wend),
            )

        # Seed Reference Topology (plants, units, assets, sensors)
        from backend.config_reference_plant import REFERENCE_PLANT, REFERENCE_UNITS, REFERENCE_ASSETS
        await db.execute(
            """
            INSERT OR IGNORE INTO plants (plant_id, name, location, metadata)
            VALUES (?, ?, ?, '{}')
            """,
            (REFERENCE_PLANT.plant_id, REFERENCE_PLANT.name, REFERENCE_PLANT.location),
        )

        for u in REFERENCE_UNITS:
            await db.execute(
                """
                INSERT OR IGNORE INTO units (unit_id, plant_id, name, unit_type)
                VALUES (?, ?, ?, ?)
                """,
                (u.unit_id, u.plant_id, u.name, u.unit_type),
            )

        for a in REFERENCE_ASSETS:
            crit = a["criticality"].value if hasattr(a["criticality"], "value") else str(a["criticality"])
            await db.execute(
                """
                INSERT OR IGNORE INTO assets (asset_id, unit_id, name, asset_class, criticality, operating_mode)
                VALUES (?, ?, ?, ?, ?, 'NORMAL')
                """,
                (a["asset_id"], a.get("unit_id", "UNIT-CRACK-01"), a["name"], a["asset_class"], crit),
            )
            for tag in a.get("key_tags", []):
                stype = "temperature" if "TI" in tag else ("pressure" if "PI" in tag else ("flow" if "FI" in tag else ("level" if "LI" in tag else ("gas" if "GD" in tag or "FD" in tag else "vibration"))))
                unit_str = "°C" if "TI" in tag else ("bar" if "PI" in tag else ("kg/h" if "FI" in tag else ("%" if "LI" in tag else ("%LEL" if "GD" in tag else "mm/s"))))
                await db.execute(
                    """
                    INSERT OR IGNORE INTO sensors (sensor_id, tag, asset_id, equipment_id, sensor_type, unit, alarm_high, alarm_low)
                    VALUES (?, ?, ?, ?, ?, ?, 100.0, 0.0)
                    """,
                    (tag, tag, a["asset_id"], a["asset_id"], stype, unit_str),
                )

        # Also seed PostgreSQL if reachable
        try:
            from backend.db.postgres_db import get_postgres_url, seed_postgres_topology
            if get_postgres_url():
                await seed_postgres_topology()
        except Exception as pg_seed_err:
            logger.debug("NOVA: PostgreSQL topology seed notice: %s", pg_seed_err)

    logger.info("VIGIL: seeded demo cases, permits, and reference topology into %s", resolved_path)



@asynccontextmanager
async def get_db(db_path: str | None = None) -> AsyncGenerator[aiosqlite.Connection, None]:
    """Async context manager yielding an open aiosqlite connection.

    Commits on clean exit, rolls back on exception.

    Usage::

        async with get_db() as db:
            cursor = await db.execute("SELECT * FROM cases")
    """
    resolved_path = _default_db_path(db_path)
    async with aiosqlite.connect(resolved_path) as db:
        db.row_factory = aiosqlite.Row  # dict-like row access
        try:
            yield db
        except Exception:
            await db.rollback()
            raise
        else:
            await db.commit()