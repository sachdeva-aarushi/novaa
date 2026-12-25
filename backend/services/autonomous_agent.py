"""
backend/services/autonomous_agent.py — Autonomous Industrial Plant Supervisor for NOVA.

Operates continuously in the background:
1. Inspects authoritative plant state, active alarms, permits, and telemetry every 3 seconds.
2. Identifies compound hazards, rapid thermal/pressure excursions, and SIMOPS conflicts.
3. Formulates concise, natural spoken alerts and periodic situational awareness updates.
4. Broadcasts spoken alerts across the ambient voice channel and WebSocket bridge.
5. Employs intelligent throttling and deduplication so operators are not fatigued.
6. Fires UI directives: camera.zoom_to_bay and permit.review for the frontend to react.

Nova Brain Tool Functions (callable by the AI agent or autonomously triggered):
  - zoom_to_bay(bay_id, asset_id)        → Camera zoom + highlight
  - zoom_to_equipment(asset_id)          → Zoom to specific equipment
  - speak_alert(text, severity)          → Voice alert via TTS
  - open_equipment_drawer(asset_id)      → Open equipment info card drawer
  - trigger_permit_review(permit)        → Open floating permit modal with countdown
  - acknowledge_alarm(alarm_id)          → Auto-acknowledge alarm
  - run_risk_assessment(asset_id)        → Trigger risk assessment pipeline
  - fetch_sensor_snapshot(asset_id)      → Return current telemetry snapshot
  - compare_telemetry(asset_ids)         → Compare telemetry across assets
  - set_plant_watch(asset_id, param)     → Set a watch/threshold override on asset
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from backend.bus.event_bus import bus
from backend.config_reference_plant import normalize_asset_id
from backend.models.industrial_domain import RiskTier
from backend.policy_engine.safety_guard import DirectControlAttemptError, safety_guard
from backend.services.alert_manager import AlertManager, alert_manager as default_alert_manager
from backend.services.plant_state_service import plant_state_service

logger = logging.getLogger("nova.autonomous_agent")


# ─────────────────────────────────────────────────────────────────────────────
# Nova Brain Tool Registry — all callable functions exposed to the AI agent
# ─────────────────────────────────────────────────────────────────────────────

NOVA_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "zoom_to_bay",
        "description": "Pan and zoom the 3D plant camera to a specific bay and highlight the target asset.",
        "parameters": {
            "bay_id": "string — e.g. 'bay-2'",
            "asset_id": "string — canonical asset tag e.g. 'F-201A'",
        },
    },
    {
        "name": "zoom_to_equipment",
        "description": "Zoom the 3D plant camera directly to a specific piece of equipment and open its detail card.",
        "parameters": {
            "asset_id": "string — canonical asset tag e.g. 'C-101'",
        },
    },
    {
        "name": "speak_alert",
        "description": "Have Nova speak an alert aloud via the TTS pipeline. Use for critical safety notices.",
        "parameters": {
            "text": "string — the message to speak",
            "severity": "string — 'critical' | 'high' | 'normal'",
        },
    },
    {
        "name": "open_equipment_drawer",
        "description": "Open the equipment details side drawer for a specific asset, showing telemetry, alarms, and risk score.",
        "parameters": {
            "asset_id": "string — canonical asset tag",
        },
    },
    {
        "name": "trigger_permit_review",
        "description": "Open the floating Permit Review window with auto-authorization countdown for operator approval.",
        "parameters": {
            "permit_id": "string — permit identifier e.g. 'P-2291'",
            "permit_type": "string — e.g. 'Hot Work', 'Cold Work', 'Scaffolding'",
            "area": "string — affected area e.g. 'Bay 3'",
            "issued_by": "string — authority name",
            "expires_at": "string — ISO8601 expiry timestamp",
            "auto_authorize_in_sec": "number — countdown before auto-authorization (default 5)",
        },
    },
    {
        "name": "acknowledge_alarm",
        "description": "Automatically acknowledge an active alarm in the backend alarm registry.",
        "parameters": {
            "alarm_id": "string — alarm identifier",
        },
    },
    {
        "name": "run_risk_assessment",
        "description": "Trigger a fresh risk assessment pipeline run for a specific asset and broadcast the result.",
        "parameters": {
            "asset_id": "string — canonical asset tag",
        },
    },
    {
        "name": "fetch_sensor_snapshot",
        "description": "Return the current live telemetry snapshot for a specific asset.",
        "parameters": {
            "asset_id": "string — canonical asset tag",
        },
    },
    {
        "name": "compare_telemetry",
        "description": "Compare live telemetry across multiple assets and identify the highest-risk deviation.",
        "parameters": {
            "asset_ids": "list[string] — list of canonical asset tags to compare",
        },
    },
    {
        "name": "set_plant_watch",
        "description": "Set a heightened monitoring watch on a specific asset parameter with a custom threshold.",
        "parameters": {
            "asset_id": "string — canonical asset tag",
            "parameter": "string — parameter name e.g. 'temperature'",
            "threshold": "number — alert threshold override",
        },
    },
]


# ─────────────────────────────────────────────────────────────────────────────
# Autonomous Plant Supervisor
# ─────────────────────────────────────────────────────────────────────────────

class AutonomousPlantSupervisor:
    """
    Autonomous intelligence supervisor that continuously evaluates plant safety,
    detects anomalies, and speaks alerts and updates proactively.

    Also exposes Nova Brain Tool execution methods that can be triggered both
    autonomously and by the AI copilot agent via function-call patterns.
    """

    def __init__(
        self,
        check_interval_sec: float = 3.0,
        alert_mgr: Optional[AlertManager] = None,
    ) -> None:
        self.check_interval_sec = check_interval_sec
        self.alert_manager: AlertManager = alert_mgr or default_alert_manager
        self._running = False
        self._task: Optional[asyncio.Task[None]] = None
        self._last_alert_time: Dict[str, float] = {}
        self._alert_cooldown_sec = 90.0  # Avoid repeating identical alarm within 90 seconds
        self._min_broadcast_interval_sec = 24.0  # Max 2-3 alerts per minute globally
        self._last_global_broadcast_time = 0.0
        self._last_was_critical = False
        self._announcements_log: List[Dict[str, Any]] = []
        self._max_log_entries = 50
        self._last_periodic_update_time = time.time()
        self._periodic_update_interval_sec = 45.0
        self.enabled = True
        # Active watches set via set_plant_watch tool
        self._plant_watches: Dict[str, Dict[str, Any]] = {}

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop(), name="autonomous_plant_supervisor")
        logger.info("Autonomous Plant Supervisor started (interval=%.1fs, max 2-3 alerts/min)", self.check_interval_sec)

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Autonomous Plant Supervisor stopped")

    async def _run_loop(self) -> None:
        # Give system 4 seconds to establish initial simulator state
        await asyncio.sleep(4.0)

        while self._running:
            try:
                if self.enabled:
                    await self._evaluate_and_broadcast()
                await asyncio.sleep(self.check_interval_sec)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Error in autonomous supervisor loop: %s", exc)
                await asyncio.sleep(self.check_interval_sec)

    def correlate_compound_hazards(
        self,
        state: Optional[Any] = None,
        trace_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Correlate moderate signals across telemetry, alarms, permits, and maintenance.

        Returns structured compound hazard records where 2+ independent signals combine
        into an elevated (HIGH/CRITICAL) operational risk. Never fabricates telemetry.
        """
        current = state if state is not None else plant_state_service.get_current_state()
        trc = trace_id or f"trc_{uuid.uuid4().hex[:12]}"

        # Group signals by canonical asset_id
        asset_signals: Dict[str, List[Dict[str, Any]]] = {}

        def _add(asset_raw: str, signal_type: str, summary: str, weight: float, detail: Dict[str, Any]) -> None:
            canon = normalize_asset_id(asset_raw) or (asset_raw or "PLANT")
            asset_signals.setdefault(canon, []).append({
                "signal_type": signal_type,
                "summary": summary,
                "weight": weight,
                "detail": detail,
            })

        # 1. Telemetry drift / elevated readings (individually moderate or high)
        for _tag, pt in getattr(current, "telemetry", {}).items():
            param_upper = (pt.parameter or pt.tag or "").upper()
            val = float(pt.value)
            if ("TI-201" in param_upper or "COT" in param_upper) and val >= 845.0:
                weight = 2.0 if val >= 854.0 else 1.2
                _add(pt.asset_id, "telemetry_cot", f"COT elevated at {val:.1f} {pt.unit or 'C'}", weight, {"tag": pt.tag, "value": val, "unit": pt.unit})
            elif ("GAS" in param_upper or "LEL" in param_upper or pt.unit == "ppm") and (
                val >= 120.0 or (pt.unit == "%LEL" and val >= 10.0)
            ):
                weight = 2.5 if (val >= 215.0 or (pt.unit == "%LEL" and val >= 15.0)) else 1.3
                _add(pt.asset_id, "telemetry_gas", f"Gas/LEL reading elevated at {val:.1f} {pt.unit}", weight, {"tag": pt.tag, "value": val, "unit": pt.unit})
            elif ("VIB" in param_upper or "PRESS" in param_upper) and val >= 4.0 and "VIB" in param_upper:
                _add(pt.asset_id, "telemetry_vibration", f"Vibration elevated at {val:.1f} {pt.unit}", 1.2, {"tag": pt.tag, "value": val, "unit": pt.unit})

        # 2. Active alarms
        for alarm in getattr(current, "active_alarms", []):
            sev = alarm.severity.value if hasattr(alarm.severity, "value") else str(alarm.severity)
            weight = 2.0 if sev.upper() == "CRITICAL" else 1.2
            _add(
                alarm.asset_id,
                "active_alarm",
                f"{sev} alarm on {alarm.parameter or alarm.tag} ({alarm.value})",
                weight,
                {"alarm_id": alarm.alarm_id, "severity": sev, "value": alarm.value},
            )

        # 3. Active permits (SIMOPS exposure)
        active_permits = getattr(current, "active_permits", []) or []
        for permit in active_permits:
            p_asset = getattr(permit, "asset_id", None) or (permit.get("asset_id") if isinstance(permit, dict) else None)
            p_id = getattr(permit, "permit_id", None) or (permit.get("permit_id") if isinstance(permit, dict) else "PERMIT")
            p_type = getattr(permit, "permit_type", None) or (permit.get("permit_type") if isinstance(permit, dict) else "Work Permit")
            if p_asset:
                _add(p_asset, "active_permit", f"Active permit {p_id} ({p_type})", 1.2, {"permit_id": p_id, "permit_type": p_type})

        # 4. Active maintenance records
        active_maint = getattr(current, "active_maintenance", []) or []
        for rec in active_maint:
            m_asset = getattr(rec, "asset_id", None) or (rec.get("asset_id") if isinstance(rec, dict) else None)
            m_id = getattr(rec, "work_order_id", None) or getattr(rec, "id", None) or (rec.get("work_order_id") if isinstance(rec, dict) else "WO")
            if m_asset:
                _add(m_asset, "maintenance", f"Open maintenance {m_id}", 1.0, {"work_order_id": m_id})

        # 5. Cross-asset coupling: if plant-wide permits exist and an asset has >=1 process signal
        hazards: List[Dict[str, Any]] = []
        for asset_id, sigs in asset_signals.items():
            # Require at least 2 distinct signal types for compound hazard correlation
            sig_types = {s["signal_type"] for s in sigs}
            effective_sigs = list(sigs)
            if active_permits and "active_permit" not in sig_types and any(
                t in sig_types for t in ("telemetry_cot", "telemetry_gas", "active_alarm")
            ):
                p0 = active_permits[0]
                p_id = getattr(p0, "permit_id", None) or (p0.get("permit_id") if isinstance(p0, dict) else "PERMIT")
                effective_sigs.append({
                    "signal_type": "simops_permit",
                    "summary": f"SIMOPS exposure with active permit {p_id}",
                    "weight": 1.2,
                    "detail": {"permit_id": p_id},
                })
                sig_types.add("simops_permit")

            if len(sig_types) < 2:
                continue

            score = round(sum(s["weight"] for s in effective_sigs), 2)
            severity = "CRITICAL" if score >= 3.5 else "HIGH"
            hazards.append({
                "hazard_id": f"haz_{asset_id.lower()}_{uuid.uuid4().hex[:6]}",
                "asset_id": asset_id,
                "case_id": f"CASE-AUTO-{asset_id}",
                "trace_id": trc,
                "severity": severity,
                "compound_score": score,
                "signal_types": sorted(sig_types),
                "evidence": effective_sigs,
                "summary": (
                    f"Compound hazard on {asset_id} ({severity}, score={score}): "
                    + "; ".join(s["summary"] for s in effective_sigs[:4])
                ),
            })

        hazards.sort(key=lambda h: h["compound_score"], reverse=True)
        return hazards

    def validate_proposed_action(self, action_name: str, parameters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Validate any supervisor-proposed action against deterministic PolicyEngine/SafetyGuard."""
        try:
            safety_guard.validate_action(action_name, parameters or {})
            return {"allowed": True, "requires_human_approval": True, "reason": None}
        except DirectControlAttemptError as exc:
            logger.warning("AutonomousPlantSupervisor blocked prohibited action '%s': %s", action_name, exc)
            return {"allowed": False, "requires_human_approval": True, "reason": str(exc)}

    async def _emit_managed_alert(
        self,
        *,
        asset_id: str,
        category: str,
        signal_key: str,
        severity: str,
        text: str,
        case_id: str,
        trace_id: str,
        evidence: Optional[List[Dict[str, Any]]] = None,
    ) -> bool:
        """Route a candidate alert through AlertManager (dedup + escalation visibility)."""
        canon_asset = normalize_asset_id(asset_id) or asset_id
        decision = self.alert_manager.submit(
            asset_id=canon_asset,
            category=category,
            signal_key=signal_key,
            severity=severity,
            message=text,
            case_id=case_id,
            trace_id=trace_id,
            evidence=evidence or [],
        )
        if not decision.emit or decision.alert is None:
            return False

        await self._dispatch_voice_alert(
            text=text,
            category=category,
            severity=decision.alert.severity.value,
            asset_id=canon_asset,
            case_id=decision.alert.case_id,
            trace_id=decision.alert.trace_id,
            alert_id=decision.alert.alert_id,
            escalated=decision.escalated,
        )
        return True

    async def _evaluate_and_broadcast(self) -> None:
        now = time.time()
        trace_id = f"trc_{uuid.uuid4().hex[:12]}"
        state = plant_state_service.get_current_state()

        # 0. Compound Hazard Correlation (multiple moderate signals -> elevated risk)
        compound_hazards = self.correlate_compound_hazards(state=state, trace_id=trace_id)
        if compound_hazards:
            top = compound_hazards[0]
            emitted = await self._emit_managed_alert(
                asset_id=top["asset_id"],
                category="COMPOUND_HAZARD",
                signal_key="compound:" + "+".join(top["signal_types"]),
                severity=top["severity"],
                text=top["summary"],
                case_id=top["case_id"],
                trace_id=trace_id,
                evidence=top["evidence"],
            )
            if emitted:
                await self.zoom_to_bay(_asset_to_bay(top["asset_id"]), top["asset_id"])
                self._last_global_broadcast_time = now
                self._last_was_critical = (top["severity"] == "CRITICAL")
                return

        # 1. Critical and High Severity Alarms (AlertManager preserves escalations even inside cooldown)
        for alarm in state.active_alarms:
            canon_asset = normalize_asset_id(alarm.asset_id) or alarm.asset_id
            signal_key = f"alarm:{alarm.parameter or alarm.tag}"
            alert_text = self._build_alarm_speech(alarm)
            emitted = await self._emit_managed_alert(
                asset_id=canon_asset,
                category="ALARM",
                signal_key=signal_key,
                severity=alarm.severity.value,
                text=alert_text,
                case_id=f"CASE-AUTO-{canon_asset}",
                trace_id=trace_id,
                evidence=[{"alarm_id": alarm.alarm_id, "parameter": alarm.parameter or alarm.tag, "value": alarm.value}],
            )
            if emitted:
                bay_id = _asset_to_bay(canon_asset)
                await self.zoom_to_bay(bay_id, canon_asset)
                await self.open_equipment_drawer(canon_asset)
                self._last_alert_time[f"alarm:{alarm.asset_id}:{alarm.parameter or alarm.tag}"] = now
                self._last_global_broadcast_time = now
                self._last_was_critical = (alarm.severity == RiskTier.CRITICAL)
                return  # Emit one high-priority alert per cycle

        # 2. SIMOPS Conflict Detection — triggers permit review (explicit human approval)
        has_permits = len(state.active_permits) > 0
        has_alarms = len(state.active_alarms) > 0
        if has_permits and has_alarms:
            p = state.active_permits[0]
            p_id = getattr(p, "permit_id", None) or (p.get("permit_id") if isinstance(p, dict) else "P-2291")
            p_type = getattr(p, "permit_type", None) or (p.get("permit_type") if isinstance(p, dict) else "Hot Work")
            p_area = getattr(p, "area", None) or (p.get("area") if isinstance(p, dict) else "Bay 3")
            p_issued = getattr(p, "issued_by", None) or (p.get("issued_by") if isinstance(p, dict) else "Safety Authority")
            speech = f"Attention: Simultaneous operations hazard active. Permit {p_id} {p_type} ongoing during elevated process alarm."
            emitted = await self._emit_managed_alert(
                asset_id="Bay3",
                category="SIMOPS",
                signal_key=f"simops:{p_id}",
                severity="CRITICAL",
                text=speech,
                case_id=f"CASE-SIMOPS-{p_id}",
                trace_id=trace_id,
                evidence=[{"permit_id": p_id, "permit_type": p_type, "area": p_area, "active_alarms": len(state.active_alarms)}],
            )
            if emitted:
                await self.zoom_to_bay("bay-3", "Bay3")
                await self.trigger_permit_review(
                    permit_id=p_id,
                    permit_type=p_type,
                    area=p_area,
                    issued_by=p_issued,
                    expires_at=datetime.now(timezone.utc).isoformat(),
                    auto_authorize_in_sec=0,  # Explicit human approval required
                )
                self._last_alert_time["simops:active_conflict"] = now
                self._last_global_broadcast_time = now
                self._last_was_critical = True
                return

        # 3. Process Drift Inspection (Furnace COT, Gas elevation)
        for _tag, pt in state.telemetry.items():
            param_upper = (pt.parameter or pt.tag or "").upper()
            val = float(pt.value)
            canon_asset = normalize_asset_id(pt.asset_id) or pt.asset_id

            if ("TI-201" in param_upper or "COT" in param_upper) and val >= 854.0:
                speech = f"Notice: Furnace F-201A coil outlet temperature elevated to {val:.1f} degrees Celsius."
                emitted = await self._emit_managed_alert(
                    asset_id="F-201A",
                    category="PROCESS_DRIFT",
                    signal_key="cot:elevation",
                    severity="CRITICAL" if val >= 870.0 else "HIGH",
                    text=speech,
                    case_id="CASE-AUTO-F-201A",
                    trace_id=trace_id,
                    evidence=[{"tag": pt.tag, "value": val, "unit": pt.unit}],
                )
                if emitted:
                    await self.zoom_to_bay("bay-2", "F-201A")
                    await self.open_equipment_drawer("F-201A")
                    self._last_alert_time["cot:elevation"] = now
                    self._last_global_broadcast_time = now
                    self._last_was_critical = val >= 870.0
                    return

            if ("GAS" in param_upper or "LEL" in param_upper or pt.unit == "ppm") and (val >= 215.0 or (pt.unit == "%LEL" and val >= 15.0)):
                speech = f"Warning: Combustible gas elevation on {canon_asset} at {val:.1f} {pt.unit}."
                emitted = await self._emit_managed_alert(
                    asset_id=canon_asset,
                    category="GAS_LEAK",
                    signal_key=f"gas:{canon_asset}",
                    severity="CRITICAL",
                    text=speech,
                    case_id=f"CASE-AUTO-{canon_asset}",
                    trace_id=trace_id,
                    evidence=[{"tag": pt.tag, "value": val, "unit": pt.unit}],
                )
                if emitted:
                    bay = _asset_to_bay(canon_asset)
                    await self.zoom_to_bay(bay, canon_asset)
                    await self.open_equipment_drawer(canon_asset)
                    self._last_alert_time[f"gas:{pt.asset_id}"] = now
                    self._last_global_broadcast_time = now
                    self._last_was_critical = True
                    return

        # 4. Check active plant watches (set by operator or AI via set_plant_watch)
        for watch_key, watch in self._plant_watches.items():
            asset_id = watch.get("asset_id", "")
            param = watch.get("parameter", "")
            threshold = watch.get("threshold", 0.0)
            for _tag, pt in state.telemetry.items():
                if pt.asset_id == asset_id and param.lower() in (pt.parameter or "").lower():
                    val = float(pt.value)
                    if val >= threshold:
                        speech = f"Plant watch alert: {asset_id} {param} has reached {val:.1f}, exceeding your set threshold of {threshold:.1f}."
                        emitted = await self._emit_managed_alert(
                            asset_id=asset_id,
                            category="PLANT_WATCH",
                            signal_key=f"watch:{watch_key}",
                            severity="HIGH",
                            text=speech,
                            case_id=f"CASE-WATCH-{asset_id}",
                            trace_id=trace_id,
                            evidence=[{"parameter": param, "value": val, "threshold": threshold}],
                        )
                        if emitted:
                            bay = _asset_to_bay(asset_id)
                            await self.zoom_to_bay(bay, asset_id)
                            await self.open_equipment_drawer(asset_id)
                            self._last_alert_time[f"watch:{watch_key}"] = now
                            self._last_global_broadcast_time = now
                            return

    # ─────────────────────────────────────────────────────────────────────
    # Nova Brain Tool Implementations
    # ─────────────────────────────────────────────────────────────────────

    async def zoom_to_bay(self, bay_id: str, asset_id: str = "") -> None:
        """Tool: Pan and zoom the 3D plant camera to a specific bay."""
        now_iso = datetime.now(timezone.utc).isoformat()
        logger.info("🎥 [NOVA TOOL] zoom_to_bay: bay=%s asset=%s", bay_id, asset_id)
        try:
            from backend.api.ws_session import manager
            await manager.broadcast_all({
                "type": "ui.directive",
                "payload": {
                    "directive": "camera.zoom_to_bay",
                    "bay_id": bay_id,
                    "asset_id": asset_id,
                    "ts": now_iso,
                },
                "ts": now_iso,
            })
        except Exception as e:
            logger.warning("zoom_to_bay broadcast failed: %s", e)

    async def zoom_to_equipment(self, asset_id: str) -> None:
        """Tool: Zoom the 3D camera directly to a specific piece of equipment."""
        bay_id = _asset_to_bay(asset_id)
        now_iso = datetime.now(timezone.utc).isoformat()
        logger.info("🎥 [NOVA TOOL] zoom_to_equipment: asset=%s", asset_id)
        try:
            from backend.api.ws_session import manager
            await manager.broadcast_all({
                "type": "ui.directive",
                "payload": {
                    "directive": "camera.zoom_to_equipment",
                    "asset_id": asset_id,
                    "bay_id": bay_id,
                    "ts": now_iso,
                },
                "ts": now_iso,
            })
        except Exception as e:
            logger.warning("zoom_to_equipment broadcast failed: %s", e)

    async def speak_alert(self, text: str, severity: str = "normal") -> None:
        """Tool: Have Nova speak an alert aloud via the TTS pipeline."""
        await self._dispatch_voice_alert(
            text=text,
            category="TOOL_SPEAK",
            severity=severity.upper(),
            asset_id="global",
        )

    async def open_equipment_drawer(self, asset_id: str) -> None:
        """Tool: Open the equipment details side drawer for a specific asset."""
        now_iso = datetime.now(timezone.utc).isoformat()
        logger.info("📋 [NOVA TOOL] open_equipment_drawer: asset=%s", asset_id)
        try:
            from backend.api.ws_session import manager
            await manager.broadcast_all({
                "type": "ui.directive",
                "payload": {
                    "directive": "equipment.open_drawer",
                    "asset_id": asset_id,
                    "ts": now_iso,
                },
                "ts": now_iso,
            })
        except Exception as e:
            logger.warning("open_equipment_drawer broadcast failed: %s", e)

    async def trigger_permit_review(
        self,
        permit_id: str,
        permit_type: str,
        area: str,
        issued_by: str = "Safety Authority",
        expires_at: str = "",
        auto_authorize_in_sec: int = 5,
    ) -> None:
        """Tool: Open the floating Permit Review window with auto-authorization countdown."""
        now_iso = datetime.now(timezone.utc).isoformat()
        logger.info("📋 [NOVA TOOL] trigger_permit_review: permit=%s type=%s area=%s", permit_id, permit_type, area)
        try:
            from backend.api.ws_session import manager
            await manager.broadcast_all({
                "type": "ui.directive",
                "payload": {
                    "directive": "permit.review",
                    "permit": {
                        "permit_id": permit_id,
                        "permit_type": permit_type,
                        "area": area,
                        "issued_by": issued_by,
                        "expires_at": expires_at or now_iso,
                    },
                    "auto_authorize_in_sec": auto_authorize_in_sec,
                    "ts": now_iso,
                },
                "ts": now_iso,
            })
        except Exception as e:
            logger.warning("trigger_permit_review broadcast failed: %s", e)

    async def acknowledge_alarm(self, alarm_id: str) -> Dict[str, Any]:
        """Tool: Acknowledge an alarm in the backend registry."""
        logger.info("✅ [NOVA TOOL] acknowledge_alarm: alarm_id=%s", alarm_id)
        try:
            from backend.services.plant_state_service import plant_state_service as pss
            alarm = pss._active_alarms.get(alarm_id)
            if alarm:
                alarm.acknowledged = True
                now_iso = datetime.now(timezone.utc).isoformat()
                from backend.api.ws_session import manager
                await manager.broadcast_all({
                    "type": "alarm.updated",
                    "payload": {"alarm_id": alarm_id, "acknowledged": True},
                    "ts": now_iso,
                })
                return {"success": True, "alarm_id": alarm_id}
            return {"success": False, "reason": "Alarm not found"}
        except Exception as e:
            logger.warning("acknowledge_alarm failed: %s", e)
            return {"success": False, "reason": str(e)}

    async def run_risk_assessment(self, asset_id: str) -> Dict[str, Any]:
        """Tool: Trigger a fresh risk assessment pipeline run for a specific asset."""
        logger.info("🧠 [NOVA TOOL] run_risk_assessment: asset=%s", asset_id)
        try:
            from backend.models.case import OperationalContext, ShiftState
            from backend.models.event import NormalizedEvent
            from backend.agents.risk_reasoner.agent import RiskReasonerAgent
            import uuid

            event_data = {
                "event_id": str(uuid.uuid4()),
                "zone_id": asset_id,
                "asset_id": asset_id,
                "severity_hint": "elevated",
                "parameter": "telemetry_check",
                "value": 0.0,
                "metadata": {},
            }
            ctx = OperationalContext(
                zone_id=asset_id,
                ts=datetime.now(timezone.utc),
                active_permits=[],
                recent_maintenance=[],
                shift_state=ShiftState(current_shift="Day", changeover_at=None),
                equipment=[],
                recent_events=[NormalizedEvent(**event_data)],
            )
            reasoner = RiskReasonerAgent()
            assessment = await reasoner.assess(ctx, f"case-{asset_id.lower()}")
            result = assessment.model_dump(mode="json")
            await bus.publish("risk.assessed", result)
            return result
        except Exception as e:
            logger.warning("run_risk_assessment failed: %s", e)
            return {"success": False, "reason": str(e)}

    def fetch_sensor_snapshot(self, asset_id: str) -> Dict[str, Any]:
        """Tool: Return the current live telemetry snapshot for a specific asset (sync)."""
        logger.info("📊 [NOVA TOOL] fetch_sensor_snapshot: asset=%s", asset_id)
        state = plant_state_service.get_current_state()
        readings: List[Dict[str, Any]] = []
        for _tag, pt in state.telemetry.items():
            if pt.asset_id == asset_id:
                readings.append({
                    "parameter": pt.parameter or pt.tag,
                    "value": pt.value,
                    "unit": pt.unit,
                    "timestamp": pt.timestamp.isoformat() if pt.timestamp else None,
                })
        alarms = [
            {
                "alarm_id": a.alarm_id,
                "parameter": a.parameter,
                "severity": a.severity.value,
                "value": a.value,
            }
            for a in state.active_alarms
            if a.asset_id == asset_id
        ]
        return {
            "asset_id": asset_id,
            "readings": readings,
            "active_alarms": alarms,
            "equipment_status": state.equipment_status.get(asset_id, "UNKNOWN"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def compare_telemetry(self, asset_ids: List[str]) -> Dict[str, Any]:
        """Tool: Compare live telemetry across multiple assets."""
        logger.info("📊 [NOVA TOOL] compare_telemetry: assets=%s", asset_ids)
        results: Dict[str, Any] = {}
        highest_risk = {"asset_id": None, "risk_score": 0.0}
        state = plant_state_service.get_current_state()

        for asset_id in asset_ids:
            readings: List[Dict[str, Any]] = []
            alarm_count = 0
            for _tag, pt in state.telemetry.items():
                if pt.asset_id == asset_id:
                    readings.append({
                        "parameter": pt.parameter or pt.tag,
                        "value": pt.value,
                        "unit": pt.unit,
                    })
            for a in state.active_alarms:
                if a.asset_id == asset_id:
                    alarm_count += 1
            risk_score = alarm_count * 25.0  # Simple heuristic
            results[asset_id] = {
                "readings": readings,
                "alarm_count": alarm_count,
                "risk_score": risk_score,
                "equipment_status": state.equipment_status.get(asset_id, "UNKNOWN"),
            }
            if risk_score > highest_risk["risk_score"]:
                highest_risk = {"asset_id": asset_id, "risk_score": risk_score}

        return {
            "comparison": results,
            "highest_risk_asset": highest_risk,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    async def set_plant_watch(self, asset_id: str, parameter: str, threshold: float) -> Dict[str, Any]:
        """Tool: Set a heightened monitoring watch on a specific asset parameter."""
        watch_key = f"{asset_id}:{parameter}"
        self._plant_watches[watch_key] = {
            "asset_id": asset_id,
            "parameter": parameter,
            "threshold": threshold,
            "set_at": datetime.now(timezone.utc).isoformat(),
        }
        logger.info("👁️ [NOVA TOOL] set_plant_watch: %s | param=%s threshold=%.2f", asset_id, parameter, threshold)
        speech = f"Watch set on {asset_id}. I will alert you when {parameter} exceeds {threshold:.1f}."
        await self.speak_alert(speech, severity="normal")
        return {"success": True, "watch_key": watch_key, "asset_id": asset_id, "parameter": parameter, "threshold": threshold}

    # ─────────────────────────────────────────────────────────────────────
    # Internal helpers
    # ─────────────────────────────────────────────────────────────────────

    def _build_alarm_speech(self, alarm: Any) -> str:
        """Create a clear, crisp spoken sentence for an alarm."""
        sev_label = "Critical Alarm" if alarm.severity == RiskTier.CRITICAL else "Warning"
        asset = alarm.asset_id
        param = alarm.parameter or alarm.tag or "process parameter"
        val = f"{alarm.value:.1f}" if isinstance(alarm.value, (int, float)) else str(alarm.value)
        return f"{sev_label} on asset {asset}. {param} reading is {val}."

    async def _dispatch_voice_alert(
        self,
        text: str,
        category: str,
        severity: str,
        asset_id: str,
        case_id: str = "global",
        trace_id: Optional[str] = None,
        alert_id: Optional[str] = None,
        escalated: bool = False,
    ) -> None:
        """Send spoken alert across EventBus, WebSockets, and log history with trace_id."""
        now_iso = datetime.now(timezone.utc).isoformat()
        resolved_trace = trace_id or f"trc_{uuid.uuid4().hex[:12]}"
        entry = {
            "id": alert_id or f"ann_{int(time.time()*1000)}",
            "alert_id": alert_id,
            "case_id": case_id,
            "trace_id": resolved_trace,
            "escalated": escalated,
            "timestamp": now_iso,
            "text": text,
            "category": category,
            "severity": severity,
            "asset_id": asset_id,
        }
        self._announcements_log.insert(0, entry)
        if len(self._announcements_log) > self._max_log_entries:
            self._announcements_log.pop()

        logger.info(
            "🔊 [AUTONOMOUS NOVA ALERT] %s (case=%s trace=%s escalated=%s): %s",
            severity,
            case_id,
            resolved_trace,
            escalated,
            text,
        )

        # 1. Publish to EventBus for unified voice gateway, dashboard, and copilot subscribers
        try:
            await bus.publish("voice.speak", {
                "text": text,
                "case_id": case_id,
                "trace_id": resolved_trace,
                "alert_id": alert_id,
                "priority": severity.lower(),
                "category": category,
                "escalated": escalated,
            })
        except Exception as e:
            logger.warning("Failed to publish voice.speak on EventBus: %s", e)

        # 2. Push to WebSocket clients
        try:
            from backend.api.ws_session import manager
            await manager.broadcast_all({
                "type": "voice.alert",
                "trace_id": resolved_trace,
                "case_id": case_id,
                "payload": entry,
                "ts": now_iso,
            })
        except Exception as e:
            logger.debug("Failed to broadcast voice.alert: %s", e)

    def get_status(self) -> Dict[str, Any]:
        """Return status, alert metrics, and recent voice announcements."""
        return {
            "status": "ONLINE" if self._running else "OFFLINE",
            "enabled": self.enabled,
            "check_interval_sec": self.check_interval_sec,
            "total_announcements": len(self._announcements_log),
            "recent_announcements": list(self._announcements_log[:10]),
            "active_watches": list(self._plant_watches.values()),
            "available_tools": [t["name"] for t in NOVA_TOOLS],
            "alert_metrics": self.alert_manager.get_stats(),
        }

    def get_tools(self) -> List[Dict[str, Any]]:
        """Return the full Nova Brain Tool registry."""
        return NOVA_TOOLS


# ─────────────────────────────────────────────────────────────────────────────
# Helper — derive bay_id from asset_id
# ─────────────────────────────────────────────────────────────────────────────

def _asset_to_bay(asset_id: str) -> str:
    """Map a canonical asset_id to its plant bay."""
    tag = (asset_id or "").upper()
    if any(x in tag for x in ["F-201", "F-301", "B-10", "B-20", "HE-201", "PRV-201"]):
        return "bay-2"
    if any(x in tag for x in ["TLE", "T-101", "P-301", "V-301", "C-14", "K-302", "HT-301"]):
        return "bay-3"
    if any(x in tag for x in ["C-101", "C-102", "K-201", "E-401", "C-401", "C-402", "TK-401", "TK-402"]):
        return "bay-4"
    if any(x in tag for x in ["CW", "GD-", "SYS-", "FLARE", "T-201", "LA-501", "VC-504"]):
        return "bay-5"
    return "bay-1"


# Global singleton supervisor
autonomous_supervisor = AutonomousPlantSupervisor()
