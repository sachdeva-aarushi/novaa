"""
backend/db/postgres_db.py — PostgreSQL Connection Pool, Schema Initialization & Seeding.

Supports local or remote PostgreSQL instances via asyncpg with:
- Automatic connection pooling
- Full DDL schema creation matching NOVA's 24 industrial tables
- Automatic seeding of reference plant topology, units, assets, sensors, and initial baseline data
- Clean fallback hooks when PostgreSQL is unavailable
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger("nova.db.postgres")

try:
    import asyncpg
    ASYNCPG_AVAILABLE = True
except ImportError:
    ASYNCPG_AVAILABLE = False
    logger.warning("asyncpg is not installed. Run: pip install asyncpg")

POSTGRES_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS plants (
    plant_id    VARCHAR(64) PRIMARY KEY,
    name        VARCHAR(255) NOT NULL,
    location    VARCHAR(255),
    metadata    TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS units (
    unit_id     VARCHAR(64) PRIMARY KEY,
    plant_id    VARCHAR(64) REFERENCES plants(plant_id) ON DELETE CASCADE,
    name        VARCHAR(255) NOT NULL,
    unit_type   VARCHAR(128)
);

CREATE TABLE IF NOT EXISTS assets (
    asset_id        VARCHAR(64) PRIMARY KEY,
    unit_id         VARCHAR(64) REFERENCES units(unit_id) ON DELETE CASCADE,
    name            VARCHAR(255) NOT NULL,
    asset_class     VARCHAR(128),
    criticality     VARCHAR(64) DEFAULT 'MEDIUM',
    operating_mode  VARCHAR(64) DEFAULT 'NORMAL'
);

CREATE TABLE IF NOT EXISTS sensors (
    sensor_id       VARCHAR(64) PRIMARY KEY,
    tag             VARCHAR(64),
    asset_id        VARCHAR(64) REFERENCES assets(asset_id) ON DELETE CASCADE,
    equipment_id    VARCHAR(64),
    sensor_type     VARCHAR(64),
    unit            VARCHAR(32),
    alarm_high      DOUBLE PRECISION,
    alarm_low       DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS telemetry_events (
    event_id    VARCHAR(128) PRIMARY KEY,
    timestamp   VARCHAR(64) NOT NULL,
    plant_id    VARCHAR(64),
    unit_id     VARCHAR(64),
    asset_id    VARCHAR(64),
    sensor_id   VARCHAR(64),
    parameter   VARCHAR(128),
    value       DOUBLE PRECISION NOT NULL,
    unit        VARCHAR(32),
    quality     VARCHAR(32) DEFAULT 'GOOD',
    source      VARCHAR(64) DEFAULT 'dcs',
    provenance  VARCHAR(128) DEFAULT 'SYNTHETIC_NOVA_DATA'
);

CREATE INDEX IF NOT EXISTS idx_pg_telem_asset_ts ON telemetry_events(asset_id, timestamp DESC);

CREATE TABLE IF NOT EXISTS alarms (
    alarm_id    VARCHAR(128) PRIMARY KEY,
    asset_id    VARCHAR(64) NOT NULL,
    severity    VARCHAR(32) NOT NULL,
    parameter   VARCHAR(128),
    value       DOUBLE PRECISION,
    threshold   DOUBLE PRECISION,
    state       VARCHAR(32) DEFAULT 'ACTIVE',
    timestamp   VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS permits (
    permit_id    VARCHAR(64) PRIMARY KEY,
    permit_type  VARCHAR(64),
    zone_id      VARCHAR(64),
    holder       VARCHAR(128),
    status       VARCHAR(32),
    window_start VARCHAR(64),
    window_end   VARCHAR(64)
);

CREATE TABLE IF NOT EXISTS maintenance_records (
    record_id    VARCHAR(64) PRIMARY KEY,
    equipment_id VARCHAR(64),
    fault_code   VARCHAR(64),
    logged_at    VARCHAR(64),
    summary      TEXT
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    id          SERIAL PRIMARY KEY,
    ts          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    zone_id     VARCHAR(64) NOT NULL,
    sensor_type VARCHAR(64) NOT NULL,
    value       DOUBLE PRECISION NOT NULL,
    unit        VARCHAR(32) NOT NULL,
    is_anomaly  INTEGER DEFAULT 0,
    cycle_num   INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pg_readings_zone_ts ON sensor_readings(zone_id, ts DESC);

CREATE TABLE IF NOT EXISTS cases (
    case_id        VARCHAR(64) PRIMARY KEY,
    zone_id        VARCHAR(64) NOT NULL,
    state          VARCHAR(64) NOT NULL,
    tier           VARCHAR(32),
    compound_score DOUBLE PRECISION,
    created_at     VARCHAR(64),
    resolved_at    VARCHAR(64)
);

CREATE TABLE IF NOT EXISTS runtime_cases (
    case_id                 VARCHAR(64) PRIMARY KEY,
    operational_case_ref    VARCHAR(128) NOT NULL,
    equipment_id            VARCHAR(64) NOT NULL,
    runtime_state           VARCHAR(64) NOT NULL DEFAULT 'READY_FOR_REVIEW',
    priority                VARCHAR(32) NOT NULL DEFAULT 'INFO',
    selected_action_id      VARCHAR(64),
    actor                   VARCHAR(128),
    resolution_summary      TEXT,
    created_at              VARCHAR(64) NOT NULL,
    updated_at              VARCHAR(64) NOT NULL,
    resolved_at             VARCHAR(64),
    closed_at               VARCHAR(64)
);

CREATE TABLE IF NOT EXISTS operational_episodes (
    episode_id              VARCHAR(128) PRIMARY KEY,
    plant_id                VARCHAR(64),
    unit_id                 VARCHAR(64),
    asset_id                VARCHAR(64),
    operating_mode          VARCHAR(64),
    status                  VARCHAR(32),
    severity                VARCHAR(32),
    title                   VARCHAR(255),
    start_time              VARCHAR(64) NOT NULL,
    end_time                VARCHAR(64),
    trigger_json            TEXT,
    telemetry_summary_json  TEXT,
    risk_score              DOUBLE PRECISION,
    outcome                 TEXT,
    provenance              VARCHAR(128)
);

CREATE TABLE IF NOT EXISTS risk_assessments (
    assessment_id   VARCHAR(128) PRIMARY KEY,
    asset_id        VARCHAR(64) NOT NULL,
    episode_id      VARCHAR(128),
    timestamp       VARCHAR(64) NOT NULL,
    risk_score      DOUBLE PRECISION NOT NULL,
    risk_tier       VARCHAR(32) NOT NULL,
    factors_json    TEXT,
    policy_version  VARCHAR(32) DEFAULT '1.0',
    advisory_only   INTEGER DEFAULT 1
);
"""

_pool: Optional[asyncpg.Pool] = None


def get_postgres_url() -> Optional[str]:
    """Retrieve the PostgreSQL connection string from settings/environment if set."""
    env_url = os.environ.get("POSTGRES_URL") or os.environ.get("DATABASE_URL")
    if env_url:
        return env_url
    try:
        from backend.config import settings
        return settings.get_postgres_url()
    except Exception:
        return None


async def get_pg_pool() -> Optional[asyncpg.Pool]:
    """Get or initialize the asyncpg connection pool."""
    global _pool
    if not ASYNCPG_AVAILABLE:
        return None
    url = get_postgres_url()
    if not url:
        return None

    if _pool is None:
        try:
            _pool = await asyncpg.create_pool(url, min_size=1, max_size=10, timeout=10.0)
            logger.info("PostgreSQL connection pool established.")
        except Exception as exc:
            logger.warning("Could not connect to PostgreSQL: %s. Falling back to SQLite.", exc)
            return None
    return _pool


async def init_postgres_db() -> bool:
    """Initialize schema in PostgreSQL if connection is available."""
    pool = await get_pg_pool()
    if not pool:
        return False

    try:
        async with pool.acquire() as conn:
            await conn.execute(POSTGRES_SCHEMA_SQL)
            # Apply pgvector memory schema migration if present
            from pathlib import Path

            mig_path = Path(__file__).parent / "migrations" / "002_pgvector_memory.sql"
            if mig_path.exists():
                try:
                    await conn.execute(mig_path.read_text(encoding="utf-8"))
                    logger.info("Supabase pgvector memory schema initialized.")
                except Exception as vec_exc:
                    logger.warning(
                        "pgvector extension/schema unavailable (%s); vector memory degraded.",
                        vec_exc,
                    )
        logger.info("PostgreSQL schema successfully initialized.")
        return True
    except Exception as exc:
        logger.error("Failed to initialize PostgreSQL schema: %s", exc)
        return False


async def seed_postgres_topology() -> bool:
    """Seed reference plant, units, assets, sensors, and initial permits into PostgreSQL."""
    pool = await get_pg_pool()
    if not pool:
        return False

    from backend.config_reference_plant import REFERENCE_PLANT, REFERENCE_UNITS, REFERENCE_ASSETS

    try:
        async with pool.acquire() as conn:
            # Seed plant
            await conn.execute(
                """
                INSERT INTO plants (plant_id, name, location, metadata)
                VALUES ($1, $2, $3, '{}')
                ON CONFLICT (plant_id) DO NOTHING
                """,
                REFERENCE_PLANT.plant_id, REFERENCE_PLANT.name, REFERENCE_PLANT.location
            )

            # Seed units
            for u in REFERENCE_UNITS:
                await conn.execute(
                    """
                    INSERT INTO units (unit_id, plant_id, name, unit_type)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (unit_id) DO NOTHING
                    """,
                    u.unit_id, u.plant_id, u.name, u.unit_type
                )

            # Seed assets and sensors
            for a in REFERENCE_ASSETS:
                crit = a["criticality"].value if hasattr(a["criticality"], "value") else str(a["criticality"])
                await conn.execute(
                    """
                    INSERT INTO assets (asset_id, unit_id, name, asset_class, criticality, operating_mode)
                    VALUES ($1, $2, $3, $4, $5, 'NORMAL')
                    ON CONFLICT (asset_id) DO NOTHING
                    """,
                    a["asset_id"], a.get("unit_id", "UNIT-CRACK-01"), a["name"], a["asset_class"], crit
                )
                for tag in a.get("key_tags", []):
                    stype = "temperature" if "TI" in tag else ("pressure" if "PI" in tag else ("flow" if "FI" in tag else ("level" if "LI" in tag else ("gas" if "GD" in tag or "FD" in tag else "vibration"))))
                    unit_str = "°C" if "TI" in tag else ("bar" if "PI" in tag else ("kg/h" if "FI" in tag else ("%" if "LI" in tag else ("%LEL" if "GD" in tag else "mm/s"))))
                    await conn.execute(
                        """
                        INSERT INTO sensors (sensor_id, tag, asset_id, equipment_id, sensor_type, unit, alarm_high, alarm_low)
                        VALUES ($1, $2, $3, $4, $5, $6, 100.0, 0.0)
                        ON CONFLICT (sensor_id) DO NOTHING
                        """,
                        tag, tag, a["asset_id"], a["asset_id"], stype, unit_str
                    )

            # Seed initial permits
            initial_permits = [
                ("P-2291", "hot_work", "Bay3", "Officer-Singh", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
                ("PTW-0439", "electrical_isolation", "Bay1", "Ramesh Kumar", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
                ("PTW-0442", "line_break", "Bay2", "Suresh Patel", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
                ("PTW-0445", "instrumentation_maintenance", "Bay4", "Ankit Sharma", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
                ("PTW-0448", "offloading", "Bay5", "Vikram Singh", "active", "2026-08-01T00:00:00Z", "2030-01-01T00:00:00Z"),
            ]
            for pid, ptype, zid, holder, status, wstart, wend in initial_permits:
                await conn.execute(
                    """
                    INSERT INTO permits (permit_id, permit_type, zone_id, holder, status, window_start, window_end)
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    ON CONFLICT (permit_id) DO NOTHING
                    """,
                    pid, ptype, zid, holder, status, wstart, wend
                )

        logger.info("PostgreSQL successfully seeded with reference plant topology and permits.")
        return True
    except Exception as exc:
        logger.error("Failed to seed PostgreSQL topology: %s", exc)
        return False


async def close_postgres_pool() -> None:
    """Close the global asyncpg connection pool gracefully."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
        logger.info("PostgreSQL connection pool closed.")
