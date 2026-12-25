"""backend/services/risk_telemetry_subscriber.py — Domain risk evaluation subscriber.

Extracted from ``backend/api/ws_session.py`` so WebSocket transport handlers remain
thin and perform zero domain reasoning or direct database mutations.
"""
from __future__ import annotations

import logging
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any

from backend.config_reference_plant import normalize_asset_id
from backend.db.db import get_db

logger = logging.getLogger(__name__)

# Bounded cooldown cache keyed by case_id (prevents unbounded memory growth)
_MAX_COOLDOWN_ENTRIES = 500
_COOLDOWN_SECONDS = 45.0
_last_risk_assessment: OrderedDict[str, float] = OrderedDict()

# Bounded deduplication cache keyed by event_id
_MAX_SEEN_EVENTS = 2000
_seen_event_ids: OrderedDict[str, None] = OrderedDict()


def _is_duplicate_event(event_id: str | None) -> bool:
    if not event_id:
        return False
    if event_id in _seen_event_ids:
        return True
    _seen_event_ids[event_id] = None
    while len(_seen_event_ids) > _MAX_SEEN_EVENTS:
        _seen_event_ids.popitem(last=False)
    return False


def _record_assessment_time(case_id: str, now_ts: float) -> None:
    _last_risk_assessment[case_id] = now_ts
    _last_risk_assessment.move_to_end(case_id)
    while len(_last_risk_assessment) > _MAX_COOLDOWN_ENTRIES:
        _last_risk_assessment.popitem(last=False)


def reset_caches() -> None:
    """Clear bounded caches (intended for tests)."""
    _last_risk_assessment.clear()
    _seen_event_ids.clear()


async def handle_telemetry_risk_evaluation(event: dict[str, Any], bus: Any) -> None:
    """Evaluate telemetry events for risk transitions outside the WebSocket layer.

    Preserves ``trace_id`` from ingestion through risk assessment and EventBus publication.
    """
    event_id = event.get("event_id")
    if _is_duplicate_event(event_id):
        return

    hint = event.get("severity_hint", "normal")
    val = event.get("value")
    zone_id = event.get("zone_id", "unknown_zone")
    asset_id = normalize_asset_id(event.get("asset_id") or event.get("equipment_id"), zone_id)
    trace_id = event.get("trace_id") or f"trc_{uuid.uuid4().hex[:12]}"

    is_high_signal = (hint in ("elevated", "critical")) or (isinstance(val, (int, float)) and val >= 210)
    case_id = f"case-{zone_id.lower()}"

    need_assessment = is_high_signal
    if not is_high_signal and zone_id:
        try:
            async with get_db() as db:
                cur = await db.execute("SELECT tier FROM cases WHERE case_id=?", (case_id,))
                row = await cur.fetchone()
                if row and row["tier"] != "low":
                    need_assessment = True
        except Exception as exc:
            logger.warning("Risk subscriber DB tier check failed for %s: %s", case_id, exc)

    if not need_assessment or not zone_id:
        return

    now_ts = time.time()
    last_t = _last_risk_assessment.get(case_id, 0.0)
    if now_ts - last_t < _COOLDOWN_SECONDS:
        return
    _record_assessment_time(case_id, now_ts)

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()

    from backend.models.case import OperationalContext, ShiftState
    from backend.models.event import NormalizedEvent
    from backend.agents.risk_reasoner.agent import RiskReasonerAgent

    event_copy = dict(event)
    event_copy.setdefault("event_id", str(uuid.uuid4()))
    event_copy.setdefault("severity_hint", hint)
    event_copy.setdefault("metadata", {})

    ctx = OperationalContext(
        zone_id=zone_id,
        ts=now_dt,
        active_permits=[],
        recent_maintenance=[],
        shift_state=ShiftState(current_shift="Day", changeover_at=None),
        equipment=[],
        recent_events=[NormalizedEvent(**event_copy)],
    )

    reasoner = RiskReasonerAgent()
    assessment = await reasoner.assess(ctx, case_id)

    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO cases (case_id, zone_id, state, tier, compound_score, created_at, resolved_at)
            VALUES (?, ?, 'DETECTED', ?, ?, ?, NULL)
            ON CONFLICT(case_id) DO UPDATE SET
                tier = excluded.tier,
                compound_score = excluded.compound_score,
                state = CASE WHEN cases.state = 'RESOLVED' THEN 'DETECTED' ELSE cases.state END
            """,
            (case_id, zone_id, assessment.tier, assessment.compound_score, now_iso),
        )

    risk_payload = assessment.model_dump(mode="json")
    risk_payload["case_id"] = case_id
    risk_payload["asset_id"] = asset_id
    risk_payload["trace_id"] = trace_id
    await bus.publish("risk.assessed", risk_payload)
