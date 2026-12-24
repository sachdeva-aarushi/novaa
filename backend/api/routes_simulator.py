"""
backend/api/routes_simulator.py — Dynamic Simulator Control & Incident Injection Endpoints.

Provides operator controls for:
- Querying simulator engine mode (NOMINAL vs INCIDENT)
- Listing available industrial incident presets
- Injecting targeted anomalous incidents to showcase NOVA's multi-signal diagnosis,
  predictive risk reasoning, and autonomous voice advisories
- Restoring plant telemetry to calibrated nominal steady state
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.simulator.service import get_simulator_service, AVAILABLE_INCIDENTS

logger = logging.getLogger("nova.api.simulator")

router = APIRouter(tags=["simulator"])


class InjectIncidentRequest(BaseModel):
    incident_id: str = Field(..., description="Unique incident identifier to inject")


class IncidentResponse(BaseModel):
    status: str
    incident: Optional[Dict[str, Any]] = None
    mode: str


@router.get("/simulator/status")
@router.get("/api/simulator/status")
async def get_simulator_status() -> Dict[str, Any]:
    """Inspect current physics simulation engine state and active disturbances."""
    svc = get_simulator_service()
    return svc.get_status()


@router.get("/simulator/incidents")
@router.get("/api/simulator/incidents")
async def list_simulator_incidents() -> List[Dict[str, Any]]:
    """List available pre-configured industrial incident presets."""
    return AVAILABLE_INCIDENTS


@router.post("/simulator/inject")
@router.post("/api/simulator/inject")
async def inject_simulator_incident(req: InjectIncidentRequest) -> Dict[str, Any]:
    """Inject a targeted process disturbance to demonstrate Nova detection & response."""
    svc = get_simulator_service()
    try:
        result = await svc.inject_incident(req.incident_id)
        return result
    except ValueError as val_err:
        raise HTTPException(status_code=404, detail=str(val_err))
    except Exception as exc:
        logger.error("Failed to inject incident '%s': %s", req.incident_id, exc)
        raise HTTPException(status_code=500, detail=f"Incident injection failed: {exc}")


@router.post("/simulator/reset")
@router.post("/api/simulator/reset")
async def reset_simulator() -> Dict[str, Any]:
    """Reset the simulator back to nominal non-anomalous steady state."""
    svc = get_simulator_service()
    try:
        result = await svc.reset_to_nominal()
        return result
    except Exception as exc:
        logger.error("Failed to reset simulator: %s", exc)
        raise HTTPException(status_code=500, detail=f"Simulator reset failed: {exc}")
