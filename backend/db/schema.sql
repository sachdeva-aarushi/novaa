-- VIGIL/NOVA Canonical SQLite Schema Reference
-- NOTE: The runtime authoritative schema is SCHEMA_SQL in backend/db/db.py,
-- reconciled with versioned migrations in backend/db/migrations/.
-- Keep this file in sync whenever SCHEMA_SQL changes.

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

CREATE TABLE IF NOT EXISTS schema_migrations (
    filename    TEXT PRIMARY KEY,
    applied_at  TEXT NOT NULL DEFAULT (datetime('now', 'utc'))
);
