"""
backend/services/debrief_service.py — Post-Incident Learning & Debrief Workflow.

Enforces the Phase 8 human-verification gate:
  1. Collect case history, audit trail, telemetry snapshot, and operator findings.
  2. Build a DebriefDraft marked verified=False.
  3. NEVER automatically convert an unverified explanation/LLM output into a
     trusted industrial lesson.
  4. Require explicit operator verification (verified_by + approve=True) before
     writing approved lessons/risk patterns to the canonical RAG memory store
     (Supabase PostgreSQL + pgvector, BAAI/bge-small-en-v1.5, 384-dim cosine).
  5. Report storage_status='unavailable' honestly if the vector store is offline.
"""
from __future__ import annotations

import logging
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from backend.memory.schema import MemoryCollection, MemoryDocument
from backend.services.audit_service import get_case_audit_trail
from backend.services.plant_state_service import plant_state_service

logger = logging.getLogger("nova.debrief_service")


class DebriefDraft(BaseModel):
    """Post-incident debrief record requiring explicit operator verification."""

    debrief_id: str = Field(default_factory=lambda: f"deb_{uuid.uuid4().hex[:10]}")
    case_id: str
    equipment_id: str
    trace_id: Optional[str] = None
    resolution_summary: str = ""
    operator_findings: str
    proposed_lessons: List[str] = Field(default_factory=list)
    proposed_risk_patterns: List[str] = Field(default_factory=list)
    telemetry_snapshot: List[Dict[str, Any]] = Field(default_factory=list)
    audit_events_count: int = 0
    advisories_summary: List[str] = Field(default_factory=list)
    status: Literal["draft", "verified", "stored", "rejected"] = "draft"
    verified: bool = False
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None
    verification_notes: Optional[str] = None
    stored_doc_ids: List[str] = Field(default_factory=list)
    storage_status: Literal["pending", "stored", "unavailable", "rejected"] = "pending"
    storage_reason: Optional[str] = None
    created_by: str = "operator"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DebriefService:
    """Bounded in-memory debrief coordinator backed by canonical RAG write-back."""

    def __init__(self, max_debriefs: int = 200) -> None:
        self._max_debriefs = max_debriefs
        self._debriefs: OrderedDict[str, DebriefDraft] = OrderedDict()

    def create_draft(
        self,
        *,
        case_id: str,
        equipment_id: str,
        operator_findings: str,
        resolution_summary: str = "",
        proposed_lessons: Optional[List[str]] = None,
        proposed_risk_patterns: Optional[List[str]] = None,
        advisories_summary: Optional[List[str]] = None,
        trace_id: Optional[str] = None,
        actor: str = "operator",
    ) -> DebriefDraft:
        """Assemble case evidence into an unverified debrief draft."""
        if not operator_findings or not operator_findings.strip():
            raise ValueError("operator_findings must not be empty.")

        audit_trail = get_case_audit_trail(case_id)
        state = plant_state_service.get_current_state()
        snapshot: List[Dict[str, Any]] = [
            {
                "tag": pt.tag,
                "parameter": pt.parameter or pt.tag,
                "value": pt.value,
                "unit": pt.unit,
                "timestamp": pt.timestamp.isoformat() if pt.timestamp else None,
            }
            for pt in state.telemetry.values()
            if pt.asset_id == equipment_id
        ]

        draft = DebriefDraft(
            case_id=case_id,
            equipment_id=equipment_id,
            trace_id=trace_id,
            resolution_summary=resolution_summary.strip(),
            operator_findings=operator_findings.strip(),
            proposed_lessons=[l.strip() for l in (proposed_lessons or []) if l.strip()],
            proposed_risk_patterns=[p.strip() for p in (proposed_risk_patterns or []) if p.strip()],
            telemetry_snapshot=snapshot,
            audit_events_count=len(audit_trail),
            advisories_summary=[a.strip() for a in (advisories_summary or []) if a.strip()],
            status="draft",
            verified=False,
            storage_status="pending",
            created_by=actor,
        )
        self._debriefs[draft.debrief_id] = draft
        while len(self._debriefs) > self._max_debriefs:
            self._debriefs.popitem(last=False)
        logger.info("Created debrief draft id=%s case=%s asset=%s", draft.debrief_id, case_id, equipment_id)
        return draft

    async def verify_and_store(
        self,
        debrief_id: str,
        *,
        verified_by: str,
        approve: bool = True,
        approved_lessons: Optional[List[str]] = None,
        approved_risk_patterns: Optional[List[str]] = None,
        verification_notes: str = "",
        ingest_fn: Optional[Any] = None,
    ) -> DebriefDraft:
        """Verify a debrief draft and, if approved, persist lessons to RAG memory."""
        draft = self._debriefs.get(debrief_id)
        if draft is None:
            raise KeyError(f"Debrief '{debrief_id}' not found.")

        verifier = (verified_by or "").strip()
        if not verifier:
            raise PermissionError("Explicit verified_by identity is required to verify a debrief.")

        now = datetime.now(timezone.utc)
        draft.verified_by = verifier
        draft.verified_at = now
        draft.verification_notes = verification_notes.strip() or None

        if not approve:
            draft.verified = False
            draft.status = "rejected"
            draft.storage_status = "rejected"
            draft.storage_reason = "Operator rejected debrief; nothing written to supervisory memory."
            return draft

        lessons = (
            [l.strip() for l in approved_lessons if l.strip()]
            if approved_lessons is not None
            else list(draft.proposed_lessons)
        )
        patterns = (
            [p.strip() for p in approved_risk_patterns if p.strip()]
            if approved_risk_patterns is not None
            else list(draft.proposed_risk_patterns)
        )

        draft.verified = True
        draft.status = "verified"

        if not lessons and not patterns:
            draft.storage_status = "pending"
            draft.storage_reason = "Verified with no lessons or risk patterns to store."
            return draft

        if ingest_fn is None:
            from backend.memory.supabase_vector_store import ingest_document

            ingest_fn = ingest_document

        doc_ids: List[str] = []
        try:
            for lesson in lessons:
                doc = MemoryDocument(
                    collection=MemoryCollection.LESSONS_LEARNED,
                    title=f"Lesson from {draft.case_id} ({draft.equipment_id})",
                    content=lesson,
                    doc_type="lesson",
                    asset_id=draft.equipment_id,
                    source=f"debrief:{draft.debrief_id}",
                    provenance="operator_verified_debrief",
                    approved_by=verifier,
                    metadata={
                        "case_id": draft.case_id,
                        "debrief_id": draft.debrief_id,
                        "trace_id": draft.trace_id,
                    },
                )
                doc_id = await ingest_fn(doc, approved=True)
                doc_ids.append(doc_id)

            for pattern in patterns:
                doc = MemoryDocument(
                    collection=MemoryCollection.RISK_PATTERNS,
                    title=f"Risk pattern from {draft.case_id} ({draft.equipment_id})",
                    content=pattern,
                    doc_type="risk_pattern",
                    asset_id=draft.equipment_id,
                    source=f"debrief:{draft.debrief_id}",
                    provenance="operator_verified_debrief",
                    approved_by=verifier,
                    metadata={
                        "case_id": draft.case_id,
                        "debrief_id": draft.debrief_id,
                        "trace_id": draft.trace_id,
                    },
                )
                doc_id = await ingest_fn(doc, approved=True)
                doc_ids.append(doc_id)

            draft.stored_doc_ids = doc_ids
            draft.status = "stored"
            draft.storage_status = "stored"
            draft.storage_reason = None
        except Exception as exc:
            logger.warning("Debrief %s verified but vector store unavailable: %s", debrief_id, exc)
            draft.storage_status = "unavailable"
            draft.storage_reason = f"Vector store unavailable: {type(exc).__name__}"

        return draft

    def get_debrief(self, debrief_id: str) -> Optional[DebriefDraft]:
        return self._debriefs.get(debrief_id)

    def list_debriefs(self, case_id: Optional[str] = None) -> List[DebriefDraft]:
        items = list(reversed(self._debriefs.values()))
        if case_id:
            items = [d for d in items if d.case_id == case_id]
        return items


# Module-level singleton
debrief_service = DebriefService()
