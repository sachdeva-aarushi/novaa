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
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from backend.bus.event_bus import bus
from backend.services.plant_state_service import plant_state_service
from backend.models.industrial_domain import RiskTier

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

    def __init__(self, check_interval_sec: float = 3.0) -> None:
        self.check_interval_sec = check_interval_sec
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

    async def _evaluate_and_broadcast(self) -> None:
        now = time.time()
        # Enforce strict global rate limit: at most 2 to 3 alerts per minute
        if (now - self._last_global_broadcast_time) < self._min_broadcast_interval_sec:
            return

        state = plant_state_service.get_current_state()

        # 1. Critical and High Severity Alarms
        for alarm in state.active_alarms:
            alarm_key = f"alarm:{alarm.asset_id}:{alarm.parameter or alarm.tag}"
            last_spoken = self._last_alert_time.get(alarm_key, 0.0)

            if (now - last_spoken) >= self._alert_cooldown_sec:
                alert_text = self._build_alarm_speech(alarm)
                bay_id = _asset_to_bay(alarm.asset_id)

                # Speak the alert
                await self._dispatch_voice_alert(
                    text=alert_text,
                    category="ALARM",
                    severity=alarm.severity.value,
                    asset_id=alarm.asset_id,
                )
                # Auto-zoom camera to affected bay
                await self.zoom_to_bay(bay_id, alarm.asset_id)
                # Open equipment drawer so card shows bay/equipment state
                await self.open_equipment_drawer(alarm.asset_id)

                self._last_alert_time[alarm_key] = now
                self._last_global_broadcast_time = now
                self._last_was_critical = (alarm.severity == RiskTier.CRITICAL)
                return  # Speak one high-priority alert per cycle

        # 2. SIMOPS Conflict Detection — triggers permit review
        has_permits = len(state.active_permits) > 0
        has_alarms = len(state.active_alarms) > 0
        if has_permits and has_alarms:
            simops_key = "simops:active_conflict"
            if (now - self._last_alert_time.get(simops_key, 0.0)) >= self._alert_cooldown_sec:
                p = state.active_permits[0]
                p_id = getattr(p, "permit_id", None) or (p.get("permit_id") if isinstance(p, dict) else "P-2291")
                p_type = getattr(p, "permit_type", None) or (p.get("permit_type") if isinstance(p, dict) else "Hot Work")
                p_area = getattr(p, "area", None) or (p.get("area") if isinstance(p, dict) else "Bay 3")
                p_issued = getattr(p, "issued_by", None) or (p.get("issued_by") if isinstance(p, dict) else "Safety Authority")

                speech = f"Attention: Simultaneous operations hazard active. Permit {p_id} {p_type} ongoing during elevated process alarm."
                await self._dispatch_voice_alert(
                    text=speech,
                    category="SIMOPS",
                    severity="CRITICAL",
                    asset_id="Bay3",
                )
                # Zoom to SIMOPS area
                await self.zoom_to_bay("bay-3", "Bay3")
                # Trigger permit review floating window
                await self.trigger_permit_review(
                    permit_id=p_id,
                    permit_type=p_type,
                    area=p_area,
                    issued_by=p_issued,
                    expires_at=datetime.now(timezone.utc).isoformat(),
                    auto_authorize_in_sec=5,
                )

                self._last_alert_time[simops_key] = now
                self._last_global_broadcast_time = now
                self._last_was_critical = True
                return

        # 3. Process Drift Inspection (Furnace COT, Gas elevation, Compressor pressure)
        for tag, pt in state.telemetry.items():
            param_upper = (pt.parameter or pt.tag or "").upper()
            val = float(pt.value)

            # Furnace F-201A COT elevation
            if ("TI-201" in param_upper or "COT" in param_upper) and val >= 854.0:
                cot_key = "cot:elevation"
                if (now - self._last_alert_time.get(cot_key, 0.0)) >= self._alert_cooldown_sec:
                    speech = f"Notice: Furnace F-201A coil outlet temperature elevated to {val:.1f} degrees Celsius."
                    await self._dispatch_voice_alert(
                        text=speech,
                        category="PROCESS_DRIFT",
                        severity="HIGH",
                        asset_id="F-201A",
                    )
                    await self.zoom_to_bay("bay-2", "F-201A")
                    await self.open_equipment_drawer("F-201A")
                    self._last_alert_time[cot_key] = now
                    self._last_global_broadcast_time = now
                    self._last_was_critical = False
                    return

            # Toxic/Flammable Gas Spike
            if ("GAS" in param_upper or "LEL" in param_upper or pt.unit == "ppm") and (val >= 215.0 or (pt.unit == "%LEL" and val >= 15.0)):
                gas_key = f"gas:{pt.asset_id}"
                if (now - self._last_alert_time.get(gas_key, 0.0)) >= self._alert_cooldown_sec:
                    speech = f"Warning: Combustible gas elevation on {pt.asset_id} at {val:.1f} {pt.unit}."
                    await self._dispatch_voice_alert(
                        text=speech,
                        category="GAS_LEAK",
                        severity="CRITICAL",
                        asset_id=pt.asset_id,
                    )
                    bay = _asset_to_bay(pt.asset_id)
                    await self.zoom_to_bay(bay, pt.asset_id)
                    await self.open_equipment_drawer(pt.asset_id)
                    self._last_alert_time[gas_key] = now
                    self._last_global_broadcast_time = now
                    self._last_was_critical = True
                    return

        # 4. Check active plant watches (set by operator or AI via set_plant_watch)
        for watch_key, watch in self._plant_watches.items():
            asset_id = watch.get("asset_id", "")
            param = watch.get("parameter", "")
            threshold = watch.get("threshold", 0.0)
            # Find matching telemetry
            for _tag, pt in state.telemetry.items():
                if pt.asset_id == asset_id and param.lower() in (pt.parameter or "").lower():
                    val = float(pt.value)
                    if val >= threshold:
                        watch_alert_key = f"watch:{watch_key}"
                        if (now - self._last_alert_time.get(watch_alert_key, 0.0)) >= self._alert_cooldown_sec:
                            speech = f"Plant watch alert: {asset_id} {param} has reached {val:.1f}, exceeding your set threshold of {threshold:.1f}."
                            await self._dispatch_voice_alert(
                                text=speech,
                                category="PLANT_WATCH",
                                severity="HIGH",
                                asset_id=asset_id,
                            )
                            bay = _asset_to_bay(asset_id)
                            await self.zoom_to_bay(bay, asset_id)
                            await self.open_equipment_drawer(asset_id)
                            self._last_alert_time[watch_alert_key] = now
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
    ) -> None:
        """Send spoken alert across EventBus, WebSockets, and log history."""
        now_iso = datetime.now(timezone.utc).isoformat()
        entry = {
            "id": f"ann_{int(time.time()*1000)}",
            "timestamp": now_iso,
            "text": text,
            "category": category,
            "severity": severity,
            "asset_id": asset_id,
        }
        self._announcements_log.insert(0, entry)
        if len(self._announcements_log) > self._max_log_entries:
            self._announcements_log.pop()

        logger.info("🔊 [AUTONOMOUS NOVA SPOKEN ALERT] %s: %s", severity, text)

        # 1. Publish to EventBus for audio synthesis
        try:
            await bus.publish("voice.speak", {
                "text": text,
                "case_id": "global",
                "priority": severity.lower(),
                "category": category,
            })
        except Exception as e:
            logger.warning("Failed to publish voice.speak on EventBus: %s", e)

        # 2. Push to WebSocket clients
        try:
            from backend.api.ws_session import manager
            await manager.broadcast_all({
                "type": "voice.alert",
                "payload": entry,
                "ts": now_iso,
            })
        except Exception as e:
            logger.debug("Failed to broadcast voice.alert: %s", e)

    def get_status(self) -> Dict[str, Any]:
        """Return status and recent voice announcements."""
        return {
            "status": "ONLINE" if self._running else "OFFLINE",
            "enabled": self.enabled,
            "check_interval_sec": self.check_interval_sec,
            "total_announcements": len(self._announcements_log),
            "recent_announcements": list(self._announcements_log[:10]),
            "active_watches": list(self._plant_watches.values()),
            "available_tools": [t["name"] for t in NOVA_TOOLS],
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
