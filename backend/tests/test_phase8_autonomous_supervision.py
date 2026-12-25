"""
backend/tests/test_phase8_autonomous_supervision.py — Phase 8 Integration Tests.

Covers:
  1. Compound hazard correlation from multiple moderate operational signals.
  2. Evidence-backed, traceable alerts carrying case_id and trace_id.
  3. Alert deduplication suppresses identical repeats inside cooldown.
  4. Meaningful severity escalation bypasses cooldown and remains visible.
  5. Autonomous monitoring cannot bypass PolicyEngine / SafetyGuard.
  6. Consequential actions require authorized human approval via RuntimeService.
  7. Alert acknowledge & resolve lifecycle and REST API endpoints.
  8. Post-incident debrief requires operator verification before RAG write-back.
  9. Verified lessons are stored via canonical ingest_document(approved=True) and
     gracefully report 'unavailable' when vector store is offline.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, List

import pytest
from httpx import ASGITransport, AsyncClient

from backend.main import app
from backend.memory.schema import MemoryCollection, MemoryDocument
from backend.models.industrial_domain import (
    Alarm,
    ProcessTelemetry,
    RiskTier,
    SensorQuality,
)
from backend.services.alert_manager import AlertManager, AlertSeverity, AlertStatus
from backend.services.autonomous_agent import AutonomousPlantSupervisor, autonomous_supervisor
from backend.services.debrief_service import DebriefService
from backend.services.plant_state_service import plant_state_service


def test_alert_deduplication_and_severity_escalation_bypass():
    mgr = AlertManager(cooldown_sec=90.0, min_global_interval_sec=10.0, max_alerts_per_minute=5)

    d1 = mgr.submit(
        asset_id="F-201A",
        category="PROCESS_DRIFT",
        signal_key="cot:elevation",
        severity=AlertSeverity.MEDIUM,
        message="COT drifting upward",
        case_id="CASE-F201A-1",
        trace_id="trc_1",
        evidence=[{"tag": "TI-201", "value": 847.0}],
        now_monotonic=100.0,
    )
    assert d1.emit is True
    assert d1.escalated is False
    assert d1.alert is not None
    assert d1.alert.trace_id == "trc_1"
    assert d1.alert.case_id == "CASE-F201A-1"

    # Duplicate same severity inside cooldown -> suppressed
    d2 = mgr.submit(
        asset_id="F-201A",
        category="PROCESS_DRIFT",
        signal_key="cot:elevation",
        severity=AlertSeverity.MEDIUM,
        message="COT still drifting",
        case_id="CASE-F201A-1",
        trace_id="trc_2",
        now_monotonic=110.0,
    )
    assert d2.emit is False
    assert d2.suppressed is True
    assert d2.reason == "deduplicated_cooldown"
    assert mgr.suppressed_count == 1

    # Meaningful severity escalation (MEDIUM -> HIGH) inside cooldown -> MUST emit!
    d3 = mgr.submit(
        asset_id="F-201A",
        category="PROCESS_DRIFT",
        signal_key="cot:elevation",
        severity=AlertSeverity.HIGH,
        message="COT escalated to 860 C",
        case_id="CASE-F201A-1",
        trace_id="trc_3",
        evidence=[{"tag": "TI-201", "value": 860.0}],
        now_monotonic=115.0,
    )
    assert d3.emit is True
    assert d3.escalated is True
    assert d3.reason == "severity_escalation"
    assert d3.alert is not None
    assert d3.alert.status == AlertStatus.ESCALATED
    assert d3.alert.previous_severity == AlertSeverity.MEDIUM
    assert d3.alert.severity == AlertSeverity.HIGH
    assert d3.alert.trace_id == "trc_3"

    # Acknowledge & resolve lifecycle
    acked = mgr.acknowledge(d3.alert.alert_id, actor="lead_operator")
    assert acked.status == AlertStatus.ACKNOWLEDGED
    assert acked.acknowledged_by == "lead_operator"

    resolved = mgr.resolve(d3.alert.alert_id, actor="lead_operator", resolution_note="Burner trimmed")
    assert resolved.status == AlertStatus.RESOLVED
    assert resolved.resolution_note == "Burner trimmed"


def test_compound_hazard_correlates_multiple_moderate_signals():
    now_dt = datetime.now(timezone.utc)
    plant_state_service.reset_state()

    # Moderate COT elevation (not critical alone)
    plant_state_service.update_telemetry(
        ProcessTelemetry(
            event_id="p8_cot_mod",
            timestamp=now_dt,
            plant_id="PLANT-ETH-01",
            unit_id="UNIT-CRACK-01",
            asset_id="F-201A",
            sensor_id="TI-201",
            tag="TI-201",
            parameter="COT",
            value=848.0,
            unit="C",
            quality=SensorQuality.GOOD,
            source="test_p8",
        )
    )
    # Moderate gas elevation (not critical alone)
    plant_state_service.update_telemetry(
        ProcessTelemetry(
            event_id="p8_gas_mod",
            timestamp=now_dt,
            plant_id="PLANT-ETH-01",
            unit_id="UNIT-CRACK-01",
            asset_id="F-201A",
            sensor_id="GD-201",
            tag="GD-201",
            parameter="combustible_gas",
            value=140.0,
            unit="ppm",
            quality=SensorQuality.GOOD,
            source="test_p8",
        )
    )

    sup = AutonomousPlantSupervisor(alert_mgr=AlertManager(min_global_interval_sec=0.0))
    hazards = sup.correlate_compound_hazards(trace_id="trc_compound_01")
    assert len(hazards) >= 1
    top = hazards[0]
    assert top["asset_id"] == "F-201A"
    assert top["trace_id"] == "trc_compound_01"
    assert top["severity"] in ("HIGH", "CRITICAL")
    assert "telemetry_cot" in top["signal_types"]
    assert "telemetry_gas" in top["signal_types"]
    assert len(top["evidence"]) >= 2


def test_autonomous_supervisor_cannot_bypass_safety_guard():
    sup = AutonomousPlantSupervisor()
    for prohibited in ("plc_write", "dcs_write", "setpoint_change", "override_interlock"):
        blocked = sup.validate_proposed_action(prohibited, {"asset_id": "F-201A"})
        assert blocked["allowed"] is False
        assert blocked["requires_human_approval"] is True
        assert blocked["reason"]

    allowed = sup.validate_proposed_action("advisory_inspect_firing_balance", {"asset_id": "F-201A"})
    assert allowed["allowed"] is True
    assert allowed["requires_human_approval"] is True


@pytest.mark.asyncio
async def test_debrief_requires_verification_and_stores_approved_lessons():
    service = DebriefService()
    draft = service.create_draft(
        case_id="CASE-P8-001",
        equipment_id="F-201A",
        operator_findings="Tube skin drift coincided with fouled burner tips.",
        resolution_summary="Cleaned burner tips during planned dip.",
        proposed_lessons=["Inspect burner tips when COT rises > 8C above baseline."],
        proposed_risk_patterns=["COT drift + moderate gas ppm indicates potential leak/fouling."],
        trace_id="trc_deb_01",
        actor="op_alice",
    )
    assert draft.verified is False
    assert draft.status == "draft"
    assert draft.storage_status == "pending"

    # Empty verifier rejected
    with pytest.raises(PermissionError):
        await service.verify_and_store(draft.debrief_id, verified_by="   ", approve=True)

    # Verified + approved stores via ingest_fn with approved=True
    ingested: List[tuple[MemoryDocument, bool]] = []

    async def fake_ingest(doc: MemoryDocument, *, approved: bool = False) -> str:
        ingested.append((doc, approved))
        return f"doc_{len(ingested)}"

    stored = await service.verify_and_store(
        draft.debrief_id,
        verified_by="shift_lead_bob",
        approve=True,
        verification_notes="Confirmed against field log.",
        ingest_fn=fake_ingest,
    )
    assert stored.verified is True
    assert stored.status == "stored"
    assert stored.storage_status == "stored"
    assert len(stored.stored_doc_ids) == 2
    assert all(approved is True for _, approved in ingested)
    assert ingested[0][0].collection == MemoryCollection.LESSONS_LEARNED
    assert ingested[1][0].collection == MemoryCollection.RISK_PATTERNS
    assert ingested[0][0].approved_by == "shift_lead_bob"

    # Offline vector store reports unavailable honestly (never fabricates storage)
    draft2 = service.create_draft(
        case_id="CASE-P8-002",
        equipment_id="K-201",
        operator_findings="Suction filter clogged.",
        proposed_lessons=["Monitor dP across suction filter every shift."],
        actor="op_alice",
    )

    async def failing_ingest(doc: MemoryDocument, *, approved: bool = False) -> str:
        raise RuntimeError("pgvector offline")

    degraded = await service.verify_and_store(
        draft2.debrief_id,
        verified_by="shift_lead_bob",
        approve=True,
        ingest_fn=failing_ingest,
    )
    assert degraded.verified is True
    assert degraded.storage_status == "unavailable"
    assert "RuntimeError" in (degraded.storage_reason or "")


@pytest.mark.asyncio
async def test_phase8_alerts_and_hazards_api_endpoints():
    autonomous_supervisor.alert_manager.clear()
    decision = autonomous_supervisor.alert_manager.submit(
        asset_id="K-201",
        category="ALARM",
        signal_key="vib:high",
        severity="HIGH",
        message="Vibration high on K-201",
        case_id="CASE-AUTO-K-201",
        trace_id="trc_api_01",
        now_monotonic=10.0,
    )
    assert decision.alert is not None
    alert_id = decision.alert.alert_id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        res_list = await client.get("/api/autonomous/alerts")
        assert res_list.status_code == 200
        body = res_list.json()
        assert any(a["alert_id"] == alert_id for a in body["alerts"])

        res_ack = await client.post(
            f"/api/autonomous/alerts/{alert_id}/acknowledge",
            json={"actor": "op_test"},
        )
        assert res_ack.status_code == 200
        assert res_ack.json()["alert"]["status"] == "ACKNOWLEDGED"

        res_res = await client.post(
            f"/api/autonomous/alerts/{alert_id}/resolve",
            json={"actor": "op_test", "resolution_note": "Verified stable"},
        )
        assert res_res.status_code == 200
        assert res_res.json()["alert"]["status"] == "RESOLVED"

        res_haz = await client.get("/api/autonomous/hazards")
        assert res_haz.status_code == 200
        assert "hazards" in res_haz.json()
