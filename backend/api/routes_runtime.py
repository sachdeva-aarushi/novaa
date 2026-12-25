"""
backend/api/routes_runtime.py — REST API for the Runtime Operator Workflow.

Exposes endpoints for the human-in-the-loop operator workflow:
- GET  /api/runtime/cases                   → List runtime cases
- GET  /api/runtime/cases/{case_id}         → Present case (RuntimeResult)
- POST /api/runtime/cases/{case_id}/transition     → State machine transition
- POST /api/runtime/cases/{case_id}/select-action → Select an advisory action
- POST /api/runtime/cases/{case_id}/decision      → Submit typed decision (APPROVE/REJECT)
- POST /api/runtime/cases/{case_id}/resolve       → Resolve case with notes
- POST /api/runtime/cases/{case_id}/close         → Close case (terminal)
- GET  /api/runtime/cases/{case_id}/timeline      → Case timeline events
- GET  /api/runtime/cases/{case_id}/audit         → Audit trail
- POST /api/runtime/cases/register                → Ingest OperationalCase
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.operational_context.models import OperationalCase
from backend.runtime.models import (
    DecisionOutcome,
    InvalidDecisionError,
    RuntimeCase,
    RuntimeCaseState,
    RuntimeDecision,
    RuntimeResult,
    TimelineEvent,
)
from backend.runtime.service import runtime_service
from backend.runtime.state_machine import InvalidRuntimeTransitionError
from backend.services.audit_service import get_case_audit_trail

logger = logging.getLogger("nova.api.runtime")

router = APIRouter(prefix="/runtime", tags=["runtime"])


# ---------------------------------------------------------------------------
# Request Bodies
# ---------------------------------------------------------------------------

class TransitionRequest(BaseModel):
    to_state: str = Field(..., description="Target RuntimeCaseState string")
    actor: str = Field(default="operator", description="Operator identity")


class SelectActionRequest(BaseModel):
    action_id: str = Field(..., description="action_id of the OperatorAction to select")
    actor: str = Field(default="operator", description="Operator identity")


class DecisionRequest(BaseModel):
    decision: DecisionOutcome = Field(..., description="APPROVE or REJECT")
    action_id: str = Field(..., description="action_id being decided upon")
    actor: str = Field(..., description="Operator identity (cannot be empty)")
    reason: str = Field(default="", description="Mandatory non-empty reason for REJECT")


class ResolveRequest(BaseModel):
    resolution_summary: str = Field(..., description="Mandatory resolution notes")
    actor: str = Field(default="operator", description="Operator identity")


class CloseRequest(BaseModel):
    actor: str = Field(default="operator", description="Operator identity")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/cases", response_model=List[RuntimeCase])
async def list_cases(
    state: Optional[str] = Query(default=None, description="Filter by RuntimeCaseState"),
) -> List[RuntimeCase]:
    """List all runtime cases, optionally filtered by state."""
    try:
        cases = runtime_service.list_runtime_cases(state=state)
        if not cases and state is None:
            from backend.operational_context.models import (
                CasePriority as OpCasePriority,
                OperationalCase,
                RiskIndicator,
            )
            from backend.services.plant_state_service import plant_state_service

            plant_state = plant_state_service.get_current_state()
            live_indicators: List[RiskIndicator] = []
            primary_asset = "F-201A"

            for alarm in plant_state.active_alarms[:5]:
                primary_asset = alarm.asset_id or primary_asset
                sev_raw = (
                    alarm.severity.value
                    if hasattr(alarm.severity, "value")
                    else str(alarm.severity)
                ).upper()
                try:
                    sev_enum = OpCasePriority(sev_raw)
                except ValueError:
                    sev_enum = OpCasePriority.MEDIUM
                live_indicators.append(
                    RiskIndicator(
                        name=f"alarm_{alarm.parameter or alarm.alarm_id}",
                        value=alarm.value if alarm.value is not None else True,
                        source=f"Alarm {alarm.alarm_id}",
                        severity=sev_enum,
                        description=alarm.message or f"Active alarm on {alarm.asset_id}",
                    )
                )

            priority = (
                OpCasePriority.CRITICAL
                if any(i.severity == OpCasePriority.CRITICAL for i in live_indicators)
                else (OpCasePriority.HIGH if live_indicators else OpCasePriority.INFO)
            )
            summary = (
                f"{len(plant_state.active_alarms)} active alarm(s) derived from live simulated plant telemetry."
                if plant_state.active_alarms
                else "Baseline operational monitoring case derived from live simulated plant state."
            )

            default_case = OperationalCase(
                case_id=f"CASE-LIVE-{primary_asset}",
                equipment_id=primary_asset,
                equipment_type="furnace" if "F-" in primary_asset else "process_equipment",
                unit_area=plant_state.unit_id or "UNIT-CRACK-01",
                title=f"Live Operational Supervision — {primary_asset}",
                summary=summary,
                priority=priority,
                overall_state=plant_state.operating_mode.value,
                risk_indicators=live_indicators,
                safety_context=[],
            )
            runtime_service.register_case(default_case)
            cases = runtime_service.list_runtime_cases()
        return cases
    except Exception as exc:
        logger.error("Failed to list runtime cases: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/cases/register", response_model=RuntimeCase)
async def register_case(case: OperationalCase) -> RuntimeCase:
    """Register an upstream OperationalCase into the runtime layer."""
    try:
        return runtime_service.register_case(case)
    except Exception as exc:
        logger.error("Failed to register case '%s': %s", case.case_id, exc)
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/cases/{case_id}", response_model=RuntimeResult)
async def get_case(case_id: str) -> RuntimeResult:
    """Retrieve the full frontend presentation for a runtime case."""
    try:
        return runtime_service.present_case(case_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        logger.error("Failed to present case '%s': %s", case_id, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/cases/{case_id}/transition", response_model=RuntimeCase)
async def transition_case(case_id: str, req: TransitionRequest) -> RuntimeCase:
    """Execute an explicit state transition on a case."""
    try:
        return runtime_service.transition(case_id, req.to_state, actor=req.actor)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except InvalidRuntimeTransitionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Failed to transition case '%s': %s", case_id, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/cases/{case_id}/select-action", response_model=RuntimeCase)
async def select_action(case_id: str, req: SelectActionRequest) -> RuntimeCase:
    """Select an advisory action for a case under review."""
    try:
        return runtime_service.select_action(case_id, req.action_id, actor=req.actor)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (InvalidDecisionError, InvalidRuntimeTransitionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Failed to select action on case '%s': %s", case_id, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/cases/{case_id}/decision", response_model=RuntimeCase)
async def record_decision(case_id: str, req: DecisionRequest) -> RuntimeCase:
    """Record a human operator decision (APPROVE / REJECT)."""
    try:
        decision = RuntimeDecision(
            decision=req.decision,
            action_id=req.action_id,
            actor=req.actor,
            reason=req.reason,
        )
        return runtime_service.record_decision(case_id, decision)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (InvalidDecisionError, InvalidRuntimeTransitionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Failed to record decision on case '%s': %s", case_id, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/cases/{case_id}/resolve", response_model=RuntimeCase)
async def resolve_case(case_id: str, req: ResolveRequest) -> RuntimeCase:
    """Record resolution notes and transition case to RESOLVED."""
    try:
        return runtime_service.resolve_case(case_id, req.resolution_summary, actor=req.actor)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (InvalidRuntimeTransitionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Failed to resolve case '%s': %s", case_id, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/cases/{case_id}/close", response_model=RuntimeCase)
async def close_case(case_id: str, req: CloseRequest) -> RuntimeCase:
    """Close a resolved case. CLOSED is terminal and immutable."""
    try:
        return runtime_service.close_case(case_id, actor=req.actor)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except InvalidRuntimeTransitionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Failed to close case '%s': %s", case_id, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/cases/{case_id}/timeline", response_model=List[TimelineEvent])
async def get_timeline(case_id: str) -> List[TimelineEvent]:
    """Retrieve the chronological timeline of events for a case."""
    try:
        return runtime_service.get_timeline(case_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        logger.error("Failed to get timeline for case '%s': %s", case_id, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/cases/{case_id}/audit", response_model=List[Dict[str, Any]])
async def get_audit(case_id: str) -> List[Dict[str, Any]]:
    """Retrieve raw audit trail entries for a case from existing audit infrastructure."""
    entries = get_case_audit_trail(case_id)
    return [e.model_dump() if hasattr(e, "model_dump") else dict(e) for e in entries]


# ---------------------------------------------------------------------------
# Phase 8: Post-Incident Debrief & Verified Lesson Write-Back Endpoints
# ---------------------------------------------------------------------------

class CreateDebriefRequest(BaseModel):
    operator_findings: str = Field(..., min_length=1)
    proposed_lessons: List[str] = Field(default_factory=list)
    proposed_risk_patterns: List[str] = Field(default_factory=list)
    advisories_summary: List[str] = Field(default_factory=list)
    trace_id: Optional[str] = None
    actor: str = Field(default="operator")


class VerifyDebriefRequest(BaseModel):
    verified_by: str = Field(..., min_length=1)
    approve: bool = Field(default=True)
    approved_lessons: Optional[List[str]] = None
    approved_risk_patterns: Optional[List[str]] = None
    verification_notes: str = Field(default="")


@router.post("/cases/{case_id}/debrief")
async def create_case_debrief(case_id: str, req: CreateDebriefRequest) -> Dict[str, Any]:
    """Create an unverified post-incident debrief draft from a runtime case."""
    from backend.services.debrief_service import debrief_service

    case = runtime_service.get_runtime_case(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"Runtime case '{case_id}' not found.")
    try:
        draft = debrief_service.create_draft(
            case_id=case_id,
            equipment_id=case.equipment_id,
            operator_findings=req.operator_findings,
            resolution_summary=case.resolution_summary or "",
            proposed_lessons=req.proposed_lessons,
            proposed_risk_patterns=req.proposed_risk_patterns,
            advisories_summary=req.advisories_summary,
            trace_id=req.trace_id,
            actor=req.actor,
        )
        return draft.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/debriefs/{debrief_id}/verify")
async def verify_case_debrief(debrief_id: str, req: VerifyDebriefRequest) -> Dict[str, Any]:
    """Explicitly verify (or reject) a debrief and persist approved lessons to RAG memory."""
    from backend.services.debrief_service import debrief_service

    try:
        result = await debrief_service.verify_and_store(
            debrief_id,
            verified_by=req.verified_by,
            approve=req.approve,
            approved_lessons=req.approved_lessons,
            approved_risk_patterns=req.approved_risk_patterns,
            verification_notes=req.verification_notes,
        )
        return result.model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/debriefs")
async def list_case_debriefs(case_id: Optional[str] = Query(default=None)) -> List[Dict[str, Any]]:
    """List post-incident debrief drafts and verified records."""
    from backend.services.debrief_service import debrief_service

    return [d.model_dump(mode="json") for d in debrief_service.list_debriefs(case_id=case_id)]
