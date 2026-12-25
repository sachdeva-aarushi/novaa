"""
backend/agents/industrial/orchestrator.py — Agent Orchestrator.

The Agent Orchestrator is the intelligence pipeline's final stage:
  1. Accepts an OperationalContextSnapshot
  2. Accepts an IndustrialRiskAssessment
  3. Dispatches to all four industrial agents
  4. Collects AgentAdvisory records
  5. Determines overall severity
  6. Assembles the final OrchestratedAdvisory for NOVA response generation

This is the entry point for the complete intelligence pipeline:
  ContextEngine → ContextRiskBridge → AgentOrchestrator → NOVA response

Zero-Actuation Rule:
  The orchestrator is purely advisory. It never issues commands.
  SafetyGuard enforces this at the API boundary.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from backend.agents.industrial.anomaly_agent import AnomalyIntelAgent
from backend.agents.industrial.base import AgentAdvisory, AgentSeverity, ModelStatus
from backend.agents.industrial.cot_agent import COTMonitorAgent
from backend.agents.industrial.fault_agent import FaultDiagnosisAgent
from backend.agents.industrial.tube_agent import TubeIntegrityAgent
from backend.services.context_engine import OperationalContextSnapshot

logger = logging.getLogger("nova.agents.orchestrator")

# Severity precedence (higher index = higher severity)
_SEVERITY_ORDER = [
    AgentSeverity.NORMAL,
    AgentSeverity.ADVISORY,
    AgentSeverity.WARNING,
    AgentSeverity.ALERT,
    AgentSeverity.CRITICAL,
]


class OrchestratedAdvisory(BaseModel):
    """
    The final assembled intelligence output from the Agent Orchestrator.

    Contains:
      - Overall severity (highest across all agents)
      - Individual agent advisories
      - Summary for NOVA response generation
      - Safety-critical flag (for escalation)
      - Risk score from the Risk Engine
    """
    orchestration_id: str = Field(default_factory=lambda: f"orch_{uuid.uuid4().hex[:12]}")
    asset_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    # Overall severity — highest across all agents
    overall_severity: AgentSeverity = AgentSeverity.NORMAL
    is_safety_critical: bool = False

    # Individual agent outputs
    advisories: List[AgentAdvisory] = Field(default_factory=list)

    # Summary fields for quick access
    headline: str = ""
    risk_score: Optional[float] = None
    risk_tier: Optional[str] = None

    # Context and pipeline metadata
    trace_id: Optional[str] = None
    context_id: Optional[str] = None
    agent_names: List[str] = Field(default_factory=list)
    model_statuses: Dict[str, str] = Field(default_factory=dict)
    orchestration_duration_ms: float = 0.0
    providers_used: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)

    def to_summary_text(self) -> str:
        """Render a concise summary for embedding in NOVA response."""
        lines = [
            f"NOVA Intelligence Advisory — Asset: {self.asset_id}",
            f"Overall Severity: {self.overall_severity.value}",
            f"Risk Score: {self.risk_score:.3f}" if self.risk_score is not None else "Risk Score: N/A",
            "",
        ]
        for adv in self.advisories:
            lines.append(f"[{adv.severity.value}] {adv.agent_name}: {adv.headline}")
        return "\n".join(lines)

    def to_full_text(self) -> str:
        """Render full advisory text for NOVA response generation."""
        lines = [self.to_summary_text(), ""]
        for adv in self.advisories:
            if adv.severity != AgentSeverity.NORMAL or self.overall_severity == AgentSeverity.NORMAL:
                lines.append("─" * 60)
                lines.append(adv.to_text())
                lines.append("")
        lines.append("─" * 60)
        lines.append(
            "IMPORTANT: All NOVA advisories are for qualified engineer review only. "
            "No process control actions have been initiated."
        )
        return "\n".join(lines)


class AgentOrchestrator:
    """
    NOVA Agent Orchestrator — dispatches context to all four agents
    and assembles the final OrchestratedAdvisory.

    Usage:
        orchestrator = AgentOrchestrator()
        result = orchestrator.run(context, risk_assessment)
        # result.to_full_text() → advisory text for NOVA response
    """

    def __init__(
        self,
        anomaly_agent: Optional[AnomalyIntelAgent] = None,
        fault_agent: Optional[FaultDiagnosisAgent] = None,
        cot_agent: Optional[COTMonitorAgent] = None,
        tube_agent: Optional[TubeIntegrityAgent] = None,
    ) -> None:
        self._agents = [
            anomaly_agent or AnomalyIntelAgent(),
            fault_agent or FaultDiagnosisAgent(),
            cot_agent or COTMonitorAgent(),
            tube_agent or TubeIntegrityAgent(),
        ]

    def _derive_model_status(
        self,
        context: OperationalContextSnapshot,
        advisory: AgentAdvisory,
    ) -> ModelStatus:
        """Determine honest model availability status without fabricating LOADED."""
        if advisory.model_status != ModelStatus.UNAVAILABLE:
            return advisory.model_status
        ml_summary = getattr(context, "ml_summary", None)
        if ml_summary is None:
            return ModelStatus.UNAVAILABLE
        prov = getattr(advisory, "provenance", {}) or {}
        if prov.get("is_mock") or prov.get("source") == "mock":
            return ModelStatus.MOCK
        raw_status = str(getattr(ml_summary, "status", "")).upper()
        if raw_status == "MOCK":
            return ModelStatus.MOCK
        if raw_status == "OK" and advisory.model_sources:
            return ModelStatus.LOADED
        return ModelStatus.UNAVAILABLE

    def run(
        self,
        context: OperationalContextSnapshot,
        risk_assessment: Optional[Any] = None,
        trace_id: Optional[str] = None,
    ) -> OrchestratedAdvisory:
        """
        Run all four agents synchronously against the operational context.
        """
        t0 = datetime.now(timezone.utc)
        resolved_trace_id = trace_id or getattr(context, "trace_id", None) or f"trc_{uuid.uuid4().hex[:12]}"
        advisories: List[AgentAdvisory] = []
        warnings: List[str] = []

        for agent in self._agents:
            try:
                advisory = agent.analyze(context, risk_assessment)
                if advisory.trace_id is None:
                    advisory.trace_id = resolved_trace_id
                advisory.model_status = self._derive_model_status(context, advisory)
                advisories.append(advisory)
            except Exception as exc:
                logger.error(
                    "AgentOrchestrator: agent %s failed for %s (trace_id=%s): %s",
                    agent.name, context.asset_id, resolved_trace_id, exc, exc_info=True,
                )
                warnings.append(f"Agent {agent.name} failed: {exc}")

        return self._assemble_result(t0, context, risk_assessment, advisories, warnings, resolved_trace_id)

    async def run_async(
        self,
        context: OperationalContextSnapshot,
        risk_assessment: Optional[Any] = None,
        trace_id: Optional[str] = None,
        per_agent_timeout_s: float = 5.0,
    ) -> OrchestratedAdvisory:
        """Run all four specialized agents concurrently with bounded per-agent timeouts."""
        t0 = datetime.now(timezone.utc)
        resolved_trace_id = trace_id or getattr(context, "trace_id", None) or f"trc_{uuid.uuid4().hex[:12]}"
        advisories: List[AgentAdvisory] = []
        warnings: List[str] = []

        async def _invoke(agent: Any) -> tuple[str, Optional[AgentAdvisory], Optional[str]]:
            try:
                adv = await asyncio.wait_for(
                    asyncio.to_thread(agent.analyze, context, risk_assessment),
                    timeout=per_agent_timeout_s,
                )
                if adv.trace_id is None:
                    adv.trace_id = resolved_trace_id
                adv.model_status = self._derive_model_status(context, adv)
                return agent.name, adv, None
            except asyncio.TimeoutError:
                msg = f"Agent {agent.name} timed out after {per_agent_timeout_s}s"
                logger.warning("AgentOrchestrator: %s (asset=%s trace_id=%s)", msg, context.asset_id, resolved_trace_id)
                return agent.name, None, msg
            except Exception as exc:
                msg = f"Agent {agent.name} failed: {exc}"
                logger.error("AgentOrchestrator: %s (asset=%s trace_id=%s)", msg, context.asset_id, resolved_trace_id, exc_info=True)
                return agent.name, None, msg

        outcomes = await asyncio.gather(*(_invoke(agent) for agent in self._agents))
        for _name, adv, err in outcomes:
            if adv is not None:
                advisories.append(adv)
            if err is not None:
                warnings.append(err)

        return self._assemble_result(t0, context, risk_assessment, advisories, warnings, resolved_trace_id)

    def _assemble_result(
        self,
        t0: datetime,
        context: OperationalContextSnapshot,
        risk_assessment: Optional[Any],
        advisories: List[AgentAdvisory],
        warnings: List[str],
        trace_id: str,
    ) -> OrchestratedAdvisory:
        overall_severity = self._compute_overall_severity(advisories)
        is_safety_critical = any(a.is_safety_critical for a in advisories)

        risk_score = None
        risk_tier = None
        if risk_assessment and hasattr(risk_assessment, "risk_score"):
            risk_score = risk_assessment.risk_score
            risk_tier = getattr(risk_assessment, "risk_tier", None)
            if risk_tier is not None:
                risk_tier = str(risk_tier.value if hasattr(risk_tier, "value") else risk_tier)

        headline = self._compute_headline(advisories, overall_severity, context.asset_id)
        duration_ms = (datetime.now(timezone.utc) - t0).total_seconds() * 1000.0

        result = OrchestratedAdvisory(
            asset_id=context.asset_id,
            timestamp=t0,
            overall_severity=overall_severity,
            is_safety_critical=is_safety_critical,
            advisories=advisories,
            headline=headline,
            risk_score=risk_score,
            risk_tier=risk_tier,
            trace_id=trace_id,
            context_id=context.context_id,
            agent_names=[a.agent_name for a in advisories],
            model_statuses={a.agent_name: a.model_status.value for a in advisories},
            orchestration_duration_ms=round(duration_ms, 2),
            providers_used=context.providers_used,
            warnings=warnings + context.warnings,
        )

        logger.info(
            "AgentOrchestrator: asset=%s trace_id=%s severity=%s safety_critical=%s duration=%.1fms",
            context.asset_id, trace_id, overall_severity.value, is_safety_critical, duration_ms,
        )
        return result

    def _compute_overall_severity(
        self,
        advisories: List[AgentAdvisory],
    ) -> AgentSeverity:
        """Return the highest severity across all advisories."""
        if not advisories:
            return AgentSeverity.NORMAL
        return max(
            (a.severity for a in advisories),
            key=lambda s: _SEVERITY_ORDER.index(s) if s in _SEVERITY_ORDER else 0,
        )

    def _compute_headline(
        self,
        advisories: List[AgentAdvisory],
        overall_severity: AgentSeverity,
        asset_id: str,
    ) -> str:
        """Extract headline from the most severe advisory."""
        if not advisories:
            return f"[{asset_id}] No advisory output"
        most_severe = max(
            advisories,
            key=lambda a: _SEVERITY_ORDER.index(a.severity) if a.severity in _SEVERITY_ORDER else 0,
        )
        return most_severe.headline


# Module-level singleton
agent_orchestrator = AgentOrchestrator()
