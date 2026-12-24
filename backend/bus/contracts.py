"""backend/bus/contracts.py — Canonical versioned event and UI directive contracts.

Defines typed Pydantic envelopes used across:
- EventBus ingestion & dispatch
- PlantStateService / EpisodeEngine / RuntimeOrchestrator trace propagation
- Thin WebSocket transport forwarding to the React frontend
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1.0"


def utc_now_iso() -> str:
    """Return timezone-aware UTC ISO-8601 timestamp string."""
    return datetime.now(timezone.utc).isoformat()


class CanonicalEventType(str, Enum):
    """Single canonical vocabulary for backend events and frontend directives."""

    # Connection / system
    CONNECTION_STATUS = "connection.status"
    HEARTBEAT = "connection.heartbeat"

    # Telemetry & plant state
    RAW_TELEMETRY = "raw.telemetry"
    TELEMETRY_UPDATED = "telemetry.updated"
    PLANT_STATE_UPDATED = "plant_state.updated"

    # Alarms & episodes
    ALARM_CREATED = "alarm.created"
    ALARM_UPDATED = "alarm.updated"
    EPISODE_CREATED = "episode.created"
    EPISODE_UPDATED = "episode.updated"

    # Risk & cases
    RISK_ASSESSED = "risk.assessed"
    RISK_UPDATED = "risk.updated"
    CASE_STATE_CHANGED = "case.state_changed"
    RUNTIME_CASE_UPDATED = "runtime.case.updated"

    # Actions, permits & audit
    ACTION_PROPOSED = "action.proposed"
    ACTION_RESOLVED = "action.resolved"
    PERMIT_UPDATED = "permit.updated"
    TOOL_EXECUTED = "tool.executed"
    AUDIT_ENTRY = "audit.entry"
    REPORT_GENERATED = "report.generated"

    # Simulator control
    SIMULATOR_INCIDENT_INJECTED = "simulator.incident_injected"
    SIMULATOR_RESET = "simulator.reset"

    # UI directives & copilot notifications
    UI_FOCUS_ZONE = "ui.focus_zone"
    UI_RESET_VIEW = "ui.reset_view"
    UI_FOCUS_PERMIT = "ui.focus_permit"
    UI_OPEN_PANEL = "ui.open_panel"
    UI_ANNOUNCE = "ui.announce"
    UI_PROPOSE_EDIT = "ui.propose_edit"
    VOICE_SPEAK = "voice.speak"


class EventEnvelope(BaseModel):
    """Versioned internal event envelope propagated across the EventBus."""

    event_id: str = Field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:12]}")
    event_type: str
    schema_version: str = SCHEMA_VERSION
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source: str = "system"
    asset_id: str | None = None
    trace_id: str = Field(default_factory=lambda: f"trc_{uuid.uuid4().hex[:12]}")
    payload: dict[str, Any] = Field(default_factory=dict)


class WsEnvelope(BaseModel):
    """Versioned WebSocket envelope forwarded from backend transport to frontend."""

    type: str
    schema_version: str = SCHEMA_VERSION
    event_id: str = Field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:12]}")
    trace_id: str | None = None
    asset_id: str | None = None
    case_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    ts: str = Field(default_factory=utc_now_iso)


def ensure_event_metadata(topic: str, event: dict[str, Any]) -> dict[str, Any]:
    """Attach missing event_id, trace_id, schema_version, and UTC timestamp to an event dict.

    Preserves existing keys so legacy dict-based subscribers remain compatible.
    """
    enriched = dict(event)
    enriched.setdefault("event_id", f"evt_{uuid.uuid4().hex[:12]}")
    enriched.setdefault("event_type", topic)
    enriched.setdefault("schema_version", SCHEMA_VERSION)
    enriched.setdefault("timestamp", utc_now_iso())
    enriched.setdefault("trace_id", f"trc_{uuid.uuid4().hex[:12]}")
    return enriched


def to_ws_envelope(
    msg_type: str,
    event: dict[str, Any],
    *,
    asset_id: str | None = None,
    case_id: str | None = None,
) -> dict[str, Any]:
    """Build a validated WsEnvelope dict ready for ``ws.send_json``."""
    env = WsEnvelope(
        type=msg_type,
        event_id=str(event.get("event_id") or f"evt_{uuid.uuid4().hex[:12]}"),
        trace_id=event.get("trace_id"),
        asset_id=asset_id or event.get("asset_id") or event.get("equipment_id"),
        case_id=case_id or event.get("case_id"),
        payload=event,
        ts=str(event.get("timestamp") or utc_now_iso()),
    )
    return env.model_dump(mode="json")
