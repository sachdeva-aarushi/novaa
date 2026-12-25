"""Phase 4 — Industrial Intelligence & Supervisory Workflow (MDV) Verification Tests.

Covers:
- All 7 repeatable scenarios:
  1. Equipment anomaly
  2. Furnace operational risk (High COT)
  3. Compressor fault
  4. Tube integrity concern
  5. Compound hazard involving multiple signals
  6. Missing model availability (honest UNAVAILABLE status)
  7. Incomplete operational context
- AgentOrchestrator bounded async execution & agent failure isolation
- trace_id propagation across IntelligenceService -> OrchestratedAdvisory -> AgentAdvisory
- EventBusNotifier single notification path + deduplication (DummyNotifier removed)
- Full MDV loop: OperationalCase -> RuntimeService -> PolicyEngine/SafetyGuard -> HITL approval/rejection -> audit persistence
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.agents.industrial.base import AgentAdvisory, AgentSeverity, ModelStatus
from backend.agents.industrial.orchestrator import AgentOrchestrator
from backend.bus.event_bus import EventBus
from backend.operational_context.builder import build_operational_case
from backend.operational_context.models import CasePriority, Observation
from backend.operational_context.scenarios import (
    create_high_cot_scenario,
)
from backend.runtime.models import RuntimeCaseState
from backend.runtime.service import RuntimeService
from backend.services.context_engine import (
    ContextField,
    DataProvenance,
    OperationalContextSnapshot,
)
from backend.services.notification_service import EventBusNotifier


def _make_snapshot(
    asset_id: str = "F-201A",
    telemetry: dict | None = None,
    alarms: list | None = None,
    ml_summary=None,
) -> OperationalContextSnapshot:
    return OperationalContextSnapshot(
        asset_id=asset_id,
        telemetry={
            k: ContextField(value=v, provenance=DataProvenance.OBSERVED, source="simulator")
            for k, v in (telemetry or {}).items()
        },
        active_alarms=alarms or [],
        ml_summary=ml_summary,
    )


def test_dummy_notifier_removed_from_main() -> None:
    root = Path(__file__).resolve().parent.parent.parent
    main_src = (root / "backend" / "main.py").read_text(encoding="utf-8")
    assert "DummyNotifier" not in main_src
    assert "EventBusNotifier" in main_src


@pytest.mark.asyncio
async def test_event_bus_notifier_deduplicates_alerts() -> None:
    bus = EventBus(maxsize=20)
    notifier = EventBusNotifier(bus, cooldown_seconds=30.0, max_entries=100)
    received: list[dict] = []

    async def collector(event: dict) -> None:
        received.append(event)

    await bus.subscribe("ui.directive", collector)
    await bus.start()

    notifier.notify("officer", "High COT on F-201A", "case-f201a")
    notifier.notify("officer", "High COT on F-201A", "case-f201a")  # duplicate
    await asyncio.sleep(0.1)
    await bus.shutdown()

    assert notifier.sent_count == 1
    assert notifier.suppressed_count == 1
    assert len(received) == 1
    assert received[0]["type"] == "ui.announce"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario_name,asset_id,telemetry",
    [
        ("equipment_anomaly", "P-201A", {"VI-20182": 8.4, "FI-20180": 120.0}),
        ("furnace_cot_risk", "F-201A", {"TI-20101": 892.0, "PI-20110": 1.3}),
        ("compressor_fault", "K-201", {"VI-20150": 9.8, "TI-20155": 115.0}),
        ("tube_integrity", "F-201A", {"TI-20101": 885.0, "TMT": 1035.0}),
        ("compound_hazard", "F-201A", {"TI-20101": 896.0, "TMT": 1042.0, "GD-20050": 24.0}),
        ("missing_models", "E-201", {"TI-20120": 420.0}),
        ("incomplete_context", "T-201", {}),
    ],
)
async def test_agent_orchestrator_all_scenarios_and_trace_id(
    scenario_name: str,
    asset_id: str,
    telemetry: dict,
) -> None:
    ctx = _make_snapshot(asset_id=asset_id, telemetry=telemetry, ml_summary=None)
    orchestrator = AgentOrchestrator()
    trace_id = f"trc_{scenario_name}"

    result = await orchestrator.run_async(ctx, risk_assessment=None, trace_id=trace_id, per_agent_timeout_s=5.0)

    assert result.trace_id == trace_id
    assert result.asset_id == asset_id
    assert len(result.advisories) == 4
    # With no ML artifacts present, every agent must report UNAVAILABLE honestly
    for adv in result.advisories:
        assert adv.trace_id == trace_id
        assert adv.model_status == ModelStatus.UNAVAILABLE


@pytest.mark.asyncio
async def test_agent_orchestrator_isolates_timeout_and_failure() -> None:
    class SlowAgent:
        name = "SlowAgent"

        def analyze(self, context, risk_assessment=None) -> AgentAdvisory:
            time.sleep(0.5)
            return AgentAdvisory(
                agent_name=self.name,
                asset_id=context.asset_id,
                headline="Too slow",
                analysis="Should time out",
            )

    class FailingAgent:
        name = "FailingAgent"

        def analyze(self, context, risk_assessment=None) -> AgentAdvisory:
            raise RuntimeError("synthetic agent error")

    orchestrator = AgentOrchestrator(
        anomaly_agent=SlowAgent(),  # type: ignore[arg-type]
        fault_agent=FailingAgent(),  # type: ignore[arg-type]
    )
    ctx = _make_snapshot(asset_id="F-201A", telemetry={"TI-20101": 890.0})
    result = await orchestrator.run_async(ctx, trace_id="trc_fault_iso", per_agent_timeout_s=0.1)

    assert result.trace_id == "trc_fault_iso"
    assert len(result.advisories) == 2  # COT and Tube still succeeded
    assert any("timed out" in w for w in result.warnings)
    assert any("synthetic agent error" in w for w in result.warnings)


def test_mdv_operational_case_to_runtime_hitl_and_audit(tmp_path: Path) -> None:
    db_file = str(tmp_path / "mdv_test.db")
    runtime = RuntimeService(db_path=db_file)

    # 1. Build real scenario OperationalCase (Furnace High COT) with offline stub KB
    from types import SimpleNamespace
    from backend.knowledge.models import RetrievalStatus

    class _EmptyKB:
        def retrieve(self, **kwargs):
            return SimpleNamespace(status=RetrievalStatus.OK, results=[])

        def get_equipment_metadata(self, equipment_id: str):
            return None

    scenario = create_high_cot_scenario()
    op_case = build_operational_case(
        telemetry=scenario.observations,
        equipment_id=scenario.equipment_id,
        equipment_type=scenario.equipment_type,
        unit_area=scenario.unit_area,
        alarms=scenario.alarms,
        scenario_context=scenario.scenario_context,
        kb=_EmptyKB(),
    )
    assert op_case.equipment_id == "F-201A"
    assert op_case.priority in (CasePriority.MEDIUM, CasePriority.HIGH, CasePriority.CRITICAL)

    # 2. Register in RuntimeService -> RuntimeCase READY_FOR_REVIEW
    rc = runtime.register_case(op_case, actor="phase4_test")
    assert rc.runtime_state == RuntimeCaseState.READY_FOR_REVIEW

    # 3. Presentation lists advisory actions; select and reject with explicit reason
    pres = runtime.present_case(rc.case_id)
    assert pres is not None
    assert len(pres.operator_actions) > 0
    action_id = pres.operator_actions[0].action_id

    rc_rev = runtime.start_review(rc.case_id, actor="operator_a")
    assert rc_rev.runtime_state == RuntimeCaseState.UNDER_REVIEW

    rc_sel = runtime.select_action(rc.case_id, action_id, actor="operator_a")
    assert rc_sel.runtime_state == RuntimeCaseState.ACTION_SELECTED

    from backend.runtime.models import DecisionOutcome, RuntimeDecision

    rc_rej = runtime.record_decision(
        rc.case_id,
        RuntimeDecision(
            action_id=action_id,
            decision=DecisionOutcome.REJECT,
            actor="operator_a",
            reason="Holding setpoint pending field thermocouple verification.",
        ),
    )
    assert rc_rej.runtime_state == RuntimeCaseState.REJECTED

    # 4. Audit trail persisted
    timeline = runtime.get_timeline(rc.case_id)
    assert len(timeline) >= 3
