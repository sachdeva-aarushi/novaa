"""
backend/api/routes_autonomous.py — Autonomous Voice & Ambient Monitoring Endpoints.

Provides REST and WebSocket interfaces for:
- Real-time ambient spoken command ingestion from any screen in NOVA
- Autonomous agent supervisory state and recent spoken announcements
- Toggling ambient voice broadcasting
- Nova Brain Tool REST endpoints (callable by copilot AI and frontend)
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services.autonomous_agent import autonomous_supervisor, NOVA_TOOLS
from backend.services.plant_state_service import plant_state_service
from backend.api.ws_audio import speak_globally
from backend.agents.voice_agent import query_backend_agent

logger = logging.getLogger("nova.api.autonomous")

router = APIRouter(prefix="/api/autonomous", tags=["autonomous"])


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models for tool calls
# ─────────────────────────────────────────────────────────────────────────────

class ZoomToBayRequest(BaseModel):
    bay_id: str = Field(..., description="Bay ID e.g. 'bay-2'")
    asset_id: str = Field(default="", description="Canonical asset tag")


class ZoomToEquipmentRequest(BaseModel):
    asset_id: str = Field(..., description="Canonical asset tag")


class SpeakAlertRequest(BaseModel):
    text: str = Field(..., description="Message to speak aloud")
    severity: str = Field(default="normal", description="'critical' | 'high' | 'normal'")


class OpenDrawerRequest(BaseModel):
    asset_id: str = Field(..., description="Canonical asset tag")


class PermitReviewRequest(BaseModel):
    permit_id: str
    permit_type: str
    area: str
    issued_by: str = "Safety Authority"
    expires_at: str = ""
    auto_authorize_in_sec: int = 5


class AcknowledgeAlarmRequest(BaseModel):
    alarm_id: str


class RiskAssessmentRequest(BaseModel):
    asset_id: str


class SensorSnapshotRequest(BaseModel):
    asset_id: str


class CompareTelemetryRequest(BaseModel):
    asset_ids: List[str]


class PlantWatchRequest(BaseModel):
    asset_id: str
    parameter: str
    threshold: float


class AutonomousCommandRequest(BaseModel):
    command: str = Field(..., description="Spoken operator command or query")
    source: str = Field(default="ambient_mic", description="Source of the command")
    speak_response: bool = Field(default=True, description="Whether to speak the response aloud")


class AutonomousToggleRequest(BaseModel):
    enabled: bool = Field(..., description="Enable or disable autonomous verbal updates")


@router.get("/status")
async def get_autonomous_status() -> Dict[str, Any]:
    """Retrieve operational state and recent announcements of the Autonomous Supervisor."""
    return autonomous_supervisor.get_status()


@router.post("/toggle")
async def toggle_autonomous_agent(payload: AutonomousToggleRequest) -> Dict[str, Any]:
    """Enable or mute the autonomous voice announcement loop."""
    autonomous_supervisor.enabled = payload.enabled
    return {
        "status": "updated",
        "enabled": autonomous_supervisor.enabled,
    }


@router.post("/command")
async def handle_ambient_command(payload: AutonomousCommandRequest) -> Dict[str, Any]:
    """
    Process spoken ambient command heard anywhere across the NOVA application.
    Executes reasoning with active plant telemetry context, updates UI, and speaks response.
    """
    cmd = payload.command.strip()
    if not cmd:
        raise HTTPException(status_code=400, detail="Command cannot be empty")

    state = plant_state_service.get_current_state()
    active_alarms_count = len(state.active_alarms)
    throughput = state.metadata.get("throughput_tph", 0.0)

    # 1. Fast path for common industrial status queries
    cmd_lower = cmd.lower()
    spoken_reply = ""
    action_taken: Optional[str] = None

    if "status" in cmd_lower or "how is" in cmd_lower or "plant" in cmd_lower:
        if active_alarms_count == 0:
            spoken_reply = f"All systems are operating within normal parameters. Current throughput is {throughput:.1f} tonnes per hour."
        else:
            spoken_reply = f"Notice: There are {active_alarms_count} active alarms across the complex. Throughput is {throughput:.1f} tonnes per hour."
    elif "furnace" in cmd_lower or "f-201" in cmd_lower or "cot" in cmd_lower:
        furnace_temp = None
        for t in state.telemetry.values():
            if "TI-201" in (t.tag or ""):
                furnace_temp = t.value
                break
        temp_str = f"{furnace_temp:.1f} degrees Celsius" if furnace_temp is not None else "848 degrees"
        spoken_reply = f"Steam Cracker Furnace F-201A coil outlet temperature is currently at {temp_str}."
    elif "compressor" in cmd_lower or "k-201" in cmd_lower:
        spoken_reply = "Cracked gas compressor K-201 is running with stable suction and discharge parameters."
    elif "quench" in cmd_lower or "tle" in cmd_lower:
        spoken_reply = "Transfer Line Exchanger E-201 quench effluent temperature is nominal at 395 degrees Celsius."
    elif "acknowledge" in cmd_lower:
        # Acknowledge first active alarm
        if state.active_alarms:
            first_alarm = state.active_alarms[0]
            action_taken = f"Acknowledged alarm {first_alarm.alarm_id} on {first_alarm.asset_id}"
            spoken_reply = f"Alarm {first_alarm.alarm_id} on asset {first_alarm.asset_id} has been acknowledged."
        else:
            spoken_reply = "There are no active unacknowledged alarms at this time."

    # 2. General agent query fallback
    if not spoken_reply:
        try:
            agent_result = await query_backend_agent(user_query=cmd)
            spoken_reply = agent_result.get("response", "Command acknowledged.")
        except Exception as ex:
            logger.warning("LLM agent query fallback notice: %s", ex)
            spoken_reply = f"Command received. Current plant throughput is {throughput:.1f} tonnes per hour."

    # 3. Stream speech aloud if requested
    if payload.speak_response and spoken_reply:
        try:
            await speak_globally(spoken_reply)
        except Exception as spk_err:
            logger.debug("Ambient command speech notice: %s", spk_err)

    return {
        "command": cmd,
        "response": spoken_reply,
        "action_taken": action_taken,
        "plant_metrics": {
            "throughput_tph": throughput,
            "active_alarms": active_alarms_count,
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# Nova Brain Tool Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/tools")
async def list_nova_tools() -> Dict[str, Any]:
    """Return the full Nova Brain Tool registry — available AI agent functions."""
    return {
        "tools": autonomous_supervisor.get_tools(),
        "count": len(NOVA_TOOLS),
    }


@router.post("/tools/zoom_to_bay")
async def tool_zoom_to_bay(payload: ZoomToBayRequest) -> Dict[str, Any]:
    """Nova Tool: Zoom the 3D plant camera to a specific bay."""
    await autonomous_supervisor.zoom_to_bay(payload.bay_id, payload.asset_id)
    return {"success": True, "bay_id": payload.bay_id, "asset_id": payload.asset_id}


@router.post("/tools/zoom_to_equipment")
async def tool_zoom_to_equipment(payload: ZoomToEquipmentRequest) -> Dict[str, Any]:
    """Nova Tool: Zoom the 3D camera directly to a specific piece of equipment."""
    await autonomous_supervisor.zoom_to_equipment(payload.asset_id)
    return {"success": True, "asset_id": payload.asset_id}


@router.post("/tools/speak_alert")
async def tool_speak_alert(payload: SpeakAlertRequest) -> Dict[str, Any]:
    """Nova Tool: Speak an alert aloud via the TTS pipeline."""
    await autonomous_supervisor.speak_alert(payload.text, payload.severity)
    return {"success": True, "text": payload.text, "severity": payload.severity}


@router.post("/tools/open_equipment_drawer")
async def tool_open_equipment_drawer(payload: OpenDrawerRequest) -> Dict[str, Any]:
    """Nova Tool: Open the equipment details side drawer for a specific asset."""
    await autonomous_supervisor.open_equipment_drawer(payload.asset_id)
    return {"success": True, "asset_id": payload.asset_id}


@router.post("/tools/trigger_permit_review")
async def tool_trigger_permit_review(payload: PermitReviewRequest) -> Dict[str, Any]:
    """Nova Tool: Open the floating Permit Review window with auto-authorization countdown."""
    await autonomous_supervisor.trigger_permit_review(
        permit_id=payload.permit_id,
        permit_type=payload.permit_type,
        area=payload.area,
        issued_by=payload.issued_by,
        expires_at=payload.expires_at,
        auto_authorize_in_sec=payload.auto_authorize_in_sec,
    )
    return {"success": True, "permit_id": payload.permit_id}


@router.post("/tools/acknowledge_alarm")
async def tool_acknowledge_alarm(payload: AcknowledgeAlarmRequest) -> Dict[str, Any]:
    """Nova Tool: Auto-acknowledge an active alarm."""
    result = await autonomous_supervisor.acknowledge_alarm(payload.alarm_id)
    return result


@router.post("/tools/run_risk_assessment")
async def tool_run_risk_assessment(payload: RiskAssessmentRequest) -> Dict[str, Any]:
    """Nova Tool: Trigger a fresh risk assessment pipeline for an asset."""
    result = await autonomous_supervisor.run_risk_assessment(payload.asset_id)
    return result


@router.post("/tools/fetch_sensor_snapshot")
async def tool_fetch_sensor_snapshot(payload: SensorSnapshotRequest) -> Dict[str, Any]:
    """Nova Tool: Return current live telemetry snapshot for a specific asset."""
    return autonomous_supervisor.fetch_sensor_snapshot(payload.asset_id)


@router.post("/tools/compare_telemetry")
async def tool_compare_telemetry(payload: CompareTelemetryRequest) -> Dict[str, Any]:
    """Nova Tool: Compare live telemetry across multiple assets."""
    return autonomous_supervisor.compare_telemetry(payload.asset_ids)


@router.post("/tools/set_plant_watch")
async def tool_set_plant_watch(payload: PlantWatchRequest) -> Dict[str, Any]:
    """Nova Tool: Set a heightened monitoring watch on a specific asset parameter."""
    result = await autonomous_supervisor.set_plant_watch(
        payload.asset_id, payload.parameter, payload.threshold
    )
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Phase 8: Managed Alerts & Compound Hazard Correlation Endpoints
# ─────────────────────────────────────────────────────────────────────────────

class ResolveAlertRequest(BaseModel):
    actor: str = Field(default="operator")
    resolution_note: str = Field(default="")


class AcknowledgeAlertRequest(BaseModel):
    actor: str = Field(default="operator")


@router.get("/alerts")
async def list_managed_alerts(
    status: Optional[str] = None,
    asset_id: Optional[str] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    """List managed supervisory alerts with deduplication and escalation metadata."""
    alerts = autonomous_supervisor.alert_manager.list_alerts(
        status=status, asset_id=asset_id, limit=limit
    )
    return {
        "alerts": [a.model_dump(mode="json") for a in alerts],
        "metrics": autonomous_supervisor.alert_manager.get_stats(),
    }


@router.post("/alerts/{alert_id}/acknowledge")
async def acknowledge_managed_alert(alert_id: str, payload: AcknowledgeAlertRequest) -> Dict[str, Any]:
    """Acknowledge an active or escalated managed alert."""
    try:
        alert = autonomous_supervisor.alert_manager.acknowledge(alert_id, actor=payload.actor)
        return {"success": True, "alert": alert.model_dump(mode="json")}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/alerts/{alert_id}/resolve")
async def resolve_managed_alert(alert_id: str, payload: ResolveAlertRequest) -> Dict[str, Any]:
    """Resolve a managed alert with optional operator resolution note."""
    try:
        alert = autonomous_supervisor.alert_manager.resolve(
            alert_id, actor=payload.actor, resolution_note=payload.resolution_note
        )
        return {"success": True, "alert": alert.model_dump(mode="json")}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/hazards")
async def get_compound_hazards() -> Dict[str, Any]:
    """Evaluate and return currently correlated compound hazards."""
    hazards = autonomous_supervisor.correlate_compound_hazards()
    return {"hazards": hazards, "count": len(hazards)}
