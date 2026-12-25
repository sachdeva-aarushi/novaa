"""
backend/services/alert_manager.py — Authoritative Alert Lifecycle & Escalation Manager.

Provides bounded, observable, traceable alert management for NOVA's autonomous
supervisory workflows:
  - Deduplication by (asset_id, category, signal_key)
  - Severity-escalation bypass: escalating severity is NEVER suppressed by cooldown
  - Cooldown and fatigue throttling (with CRITICAL escalation priority)
  - Acknowledgement, escalation level tracking, and resolution lifecycle
  - Unified trace_id and case_id propagation across alerts and notifications
"""
from __future__ import annotations

import logging
import time
import uuid
from collections import OrderedDict, deque
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Deque, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

logger = logging.getLogger("nova.alert_manager")


class AlertSeverity(str, Enum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


SEVERITY_RANK: Dict[str, int] = {
    "INFO": 0,
    "LOW": 1,
    "NORMAL": 1,
    "MEDIUM": 2,
    "ELEVATED": 2,
    "HIGH": 3,
    "CRITICAL": 4,
}


def normalize_severity(raw: str | AlertSeverity | None) -> AlertSeverity:
    if isinstance(raw, AlertSeverity):
        return raw
    val = str(raw or "INFO").upper()
    if val in AlertSeverity.__members__:
        return AlertSeverity[val]
    if val == "ELEVATED":
        return AlertSeverity.MEDIUM
    if val == "NORMAL":
        return AlertSeverity.LOW
    return AlertSeverity.INFO


class AlertStatus(str, Enum):
    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    ESCALATED = "ESCALATED"
    RESOLVED = "RESOLVED"


class ManagedAlert(BaseModel):
    """Evidence-backed, traceable operational alert."""

    alert_id: str = Field(default_factory=lambda: f"alt_{uuid.uuid4().hex[:10]}")
    dedup_key: str
    asset_id: str
    category: str
    signal_key: str
    severity: AlertSeverity
    previous_severity: Optional[AlertSeverity] = None
    message: str
    evidence: List[Dict[str, Any]] = Field(default_factory=list)
    case_id: str
    trace_id: str
    status: AlertStatus = AlertStatus.ACTIVE
    escalation_level: int = 0
    escalation_target: str = "officer"
    occurrence_count: int = 1
    acknowledged_by: Optional[str] = None
    acknowledged_at: Optional[datetime] = None
    resolved_by: Optional[str] = None
    resolved_at: Optional[datetime] = None
    resolution_note: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AlertDecision(BaseModel):
    """Outcome of submitting a candidate alert to AlertManager."""

    emit: bool
    reason: str
    escalated: bool = False
    suppressed: bool = False
    alert: Optional[ManagedAlert] = None


class AlertManager:
    """Bounded alert manager with deduplication, escalation bypass, and fatigue control."""

    def __init__(
        self,
        cooldown_sec: float = 90.0,
        min_global_interval_sec: float = 10.0,
        max_alerts_per_minute: int = 6,
        max_stored_alerts: int = 500,
    ) -> None:
        self.cooldown_sec = cooldown_sec
        self.min_global_interval_sec = min_global_interval_sec
        self.max_alerts_per_minute = max_alerts_per_minute
        self.max_stored_alerts = max_stored_alerts

        self._alerts: OrderedDict[str, ManagedAlert] = OrderedDict()
        self._by_dedup_key: Dict[str, str] = {}
        self._last_emitted_monotonic: Dict[str, float] = {}
        self._global_emit_times: Deque[float] = deque(maxlen=max(20, max_alerts_per_minute * 4))

        self.emitted_count = 0
        self.suppressed_count = 0
        self.escalation_count = 0

    def _evict_if_needed(self) -> None:
        while len(self._alerts) > self.max_stored_alerts:
            old_id, old_alert = self._alerts.popitem(last=False)
            if self._by_dedup_key.get(old_alert.dedup_key) == old_id:
                self._by_dedup_key.pop(old_alert.dedup_key, None)
            self._last_emitted_monotonic.pop(old_alert.dedup_key, None)

    def _prune_window(self, now_mono: float) -> None:
        cutoff = now_mono - 60.0
        while self._global_emit_times and self._global_emit_times[0] < cutoff:
            self._global_emit_times.popleft()

    def submit(
        self,
        *,
        asset_id: str,
        category: str,
        signal_key: str,
        severity: str | AlertSeverity,
        message: str,
        case_id: str,
        trace_id: str,
        evidence: Optional[List[Dict[str, Any]]] = None,
        now_monotonic: Optional[float] = None,
    ) -> AlertDecision:
        """Evaluate a candidate alert for emission, deduplication, or escalation."""
        now_mono = time.monotonic() if now_monotonic is None else now_monotonic
        now_utc = datetime.now(timezone.utc)
        norm_sev = normalize_severity(severity)
        dedup_key = f"{asset_id}:{category}:{signal_key}"

        existing_id = self._by_dedup_key.get(dedup_key)
        existing = self._alerts.get(existing_id) if existing_id else None
        is_active = existing is not None and existing.status != AlertStatus.RESOLVED

        # Check meaningful severity escalation — NEVER suppress escalations
        if is_active and existing is not None:
            old_rank = SEVERITY_RANK.get(existing.severity.value, 0)
            new_rank = SEVERITY_RANK.get(norm_sev.value, 0)
            if new_rank > old_rank:
                existing.previous_severity = existing.severity
                existing.severity = norm_sev
                existing.message = message
                existing.evidence = list(evidence or existing.evidence)
                existing.trace_id = trace_id
                existing.case_id = case_id or existing.case_id
                existing.status = AlertStatus.ESCALATED
                existing.escalation_level += 1
                existing.escalation_target = (
                    "fallback" if existing.escalation_level >= 2 else "shift_manager"
                )
                existing.occurrence_count += 1
                existing.updated_at = now_utc
                self._alerts.move_to_end(existing.alert_id)
                self._last_emitted_monotonic[dedup_key] = now_mono
                self._global_emit_times.append(now_mono)
                self.emitted_count += 1
                self.escalation_count += 1
                logger.warning(
                    "Alert ESCALATED id=%s key=%s %s -> %s trace_id=%s",
                    existing.alert_id,
                    dedup_key,
                    existing.previous_severity.value,
                    norm_sev.value,
                    trace_id,
                )
                return AlertDecision(
                    emit=True,
                    reason="severity_escalation",
                    escalated=True,
                    alert=existing,
                )

            # Same or lower severity within cooldown -> deduplicate & suppress
            last_emit = self._last_emitted_monotonic.get(dedup_key, float("-inf"))
            if (now_mono - last_emit) < self.cooldown_sec:
                existing.occurrence_count += 1
                existing.updated_at = now_utc
                self.suppressed_count += 1
                return AlertDecision(
                    emit=False,
                    reason="deduplicated_cooldown",
                    suppressed=True,
                    alert=existing,
                )

        # Global fatigue throttling (bypassed only for CRITICAL alerts)
        self._prune_window(now_mono)
        if norm_sev != AlertSeverity.CRITICAL:
            if len(self._global_emit_times) >= self.max_alerts_per_minute:
                self.suppressed_count += 1
                return AlertDecision(
                    emit=False,
                    reason="fatigue_rate_limit",
                    suppressed=True,
                    alert=existing if is_active else None,
                )
            if (
                self._global_emit_times
                and (now_mono - self._global_emit_times[-1]) < self.min_global_interval_sec
            ):
                self.suppressed_count += 1
                return AlertDecision(
                    emit=False,
                    reason="fatigue_min_interval",
                    suppressed=True,
                    alert=existing if is_active else None,
                )

        # Create new alert (or reopen after RESOLVED)
        alert = ManagedAlert(
            dedup_key=dedup_key,
            asset_id=asset_id,
            category=category,
            signal_key=signal_key,
            severity=norm_sev,
            message=message,
            evidence=list(evidence or []),
            case_id=case_id,
            trace_id=trace_id,
            created_at=now_utc,
            updated_at=now_utc,
        )
        self._alerts[alert.alert_id] = alert
        self._by_dedup_key[dedup_key] = alert.alert_id
        self._last_emitted_monotonic[dedup_key] = now_mono
        self._global_emit_times.append(now_mono)
        self._evict_if_needed()
        self.emitted_count += 1
        return AlertDecision(emit=True, reason="new_alert", alert=alert)

    def acknowledge(self, alert_id: str, actor: str = "operator") -> ManagedAlert:
        alert = self._alerts.get(alert_id)
        if alert is None:
            raise KeyError(f"Alert '{alert_id}' not found.")
        if alert.status == AlertStatus.RESOLVED:
            return alert
        alert.status = AlertStatus.ACKNOWLEDGED
        alert.acknowledged_by = actor
        alert.acknowledged_at = datetime.now(timezone.utc)
        alert.updated_at = alert.acknowledged_at
        return alert

    def resolve(
        self,
        alert_id: str,
        actor: str = "operator",
        resolution_note: str = "",
    ) -> ManagedAlert:
        alert = self._alerts.get(alert_id)
        if alert is None:
            raise KeyError(f"Alert '{alert_id}' not found.")
        alert.status = AlertStatus.RESOLVED
        alert.resolved_by = actor
        alert.resolved_at = datetime.now(timezone.utc)
        alert.resolution_note = resolution_note.strip() or None
        alert.updated_at = alert.resolved_at
        return alert

    def escalate(self, alert_id: str, target: Optional[str] = None) -> ManagedAlert:
        alert = self._alerts.get(alert_id)
        if alert is None:
            raise KeyError(f"Alert '{alert_id}' not found.")
        alert.status = AlertStatus.ESCALATED
        alert.escalation_level += 1
        if target:
            alert.escalation_target = target
        else:
            alert.escalation_target = (
                "fallback" if alert.escalation_level >= 2 else "shift_manager"
            )
        alert.updated_at = datetime.now(timezone.utc)
        self.escalation_count += 1
        return alert

    def list_alerts(
        self,
        *,
        status: Optional[str] = None,
        asset_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[ManagedAlert]:
        items = list(reversed(self._alerts.values()))
        if status:
            target = status.upper()
            items = [a for a in items if a.status.value == target]
        if asset_id:
            items = [a for a in items if a.asset_id == asset_id]
        return items[: max(1, min(limit, 200))]

    def get_alert(self, alert_id: str) -> Optional[ManagedAlert]:
        return self._alerts.get(alert_id)

    def get_stats(self) -> Dict[str, Any]:
        active = sum(1 for a in self._alerts.values() if a.status != AlertStatus.RESOLVED)
        escalated = sum(1 for a in self._alerts.values() if a.status == AlertStatus.ESCALATED)
        return {
            "stored_alerts": len(self._alerts),
            "active_alerts": active,
            "escalated_alerts": escalated,
            "emitted_count": self.emitted_count,
            "suppressed_count": self.suppressed_count,
            "escalation_count": self.escalation_count,
            "cooldown_sec": self.cooldown_sec,
            "max_alerts_per_minute": self.max_alerts_per_minute,
        }

    def clear(self) -> None:
        self._alerts.clear()
        self._by_dedup_key.clear()
        self._last_emitted_monotonic.clear()
        self._global_emit_times.clear()
        self.emitted_count = 0
        self.suppressed_count = 0
        self.escalation_count = 0


# Module-level singleton
alert_manager = AlertManager()
