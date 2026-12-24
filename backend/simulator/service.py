"""
backend/simulator/service.py — Internal background data simulator service.

Runs inside FastAPI's lifespan when SIMULATOR_ENABLED is active (default: true).
Continuous Five-Bay Physics Simulation Loop (ProcessSimulationEngine):
- Advances a causal, thermodynamics-informed physical process model across all 5 bays every 2 seconds.
- In nominal state: generates realistic, non-anomalous process telemetry (~12-18% baseline risk, 0 active alarms).
- On-demand Incident Injection: dynamically injects targeted equipment disturbances to demo Nova's diagnostic,
  risk assessment, root cause correlation, and voice advisory capabilities.
- Persists telemetry and deterministic risk snapshots into SQLite for real historical trend analytics.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional

if TYPE_CHECKING:
    from backend.bus.event_bus import EventBus

logger = logging.getLogger("vigil.simulator")

_SCENARIOS_DIR = Path(__file__).parent.parent.parent / "data_simulator" / "scenarios"

AVAILABLE_INCIDENTS: List[Dict[str, Any]] = [
    {
        "id": "furnace_thermal_excursion",
        "title": "Cracking Furnace F-201A Thermal Excursion",
        "bay_id": "bay-2",
        "bay_name": "Bay 2 (Cracking Furnaces)",
        "asset_id": "F-201A",
        "severity": "CRITICAL",
        "primary_parameter": "TI-201 (Coil Outlet Temp)",
        "description": "Fuel gas control valve FV-201 drifts open to 88.5% with header pressure surging to 0.41 MPa. Radiant Coil Outlet Temperature (COT) rapidly escalates past 889°C, triggering ALM-TI-201-AH and critical radiant coil coking risk.",
        "spoken_alert": "Urgent alert: Cracking Furnace F-201A coil outlet temperature is escalating rapidly at 889 degrees Celsius following a fuel valve deviation. Immediate firing reduction advised.",
        "expected_risk": 88,
    },
    {
        "id": "compressor_vibration_instability",
        "title": "Cracked Gas Compressor C-101 / K-201 Vibration Surge",
        "bay_id": "bay-4",
        "bay_name": "Bay 4 (Compression & Separation)",
        "asset_id": "K-201",
        "severity": "HIGH",
        "primary_parameter": "VI-401 (Radial Vibration)",
        "description": "Stage 1 radial vibration surges past 5.8 mm/s with bearing temperature spiking to 92°C and power consumption jumping to 17.5 MW. High risk of impeller dynamic unbalance and mechanical seal damage.",
        "spoken_alert": "Warning: Cracked Gas Compressor K-201 radial vibration has exceeded high threshold at 5.8 millimeters per second. Inspect surge control and bearing temperatures.",
        "expected_risk": 78,
    },
    {
        "id": "cooling_water_failure",
        "title": "Bay 5 Cooling Water Supply Interruption",
        "bay_id": "bay-5",
        "bay_name": "Bay 5 (Utilities & Safety)",
        "asset_id": "SYS-CW",
        "severity": "HIGH",
        "primary_parameter": "FI-501 (Cooling Water Flow)",
        "description": "Cooling water circulation drops to 1100 m³/h. Secondary heat transfer collapses, triggering compressor discharge cooler outlet temperature surge to 54°C and quench tower overhead temperature escalation.",
        "spoken_alert": "Advisory: Plant cooling water circulation has dropped to 1100 cubic meters per hour. Monitor downstream compressor cooler temperatures.",
        "expected_risk": 74,
    },
    {
        "id": "bay3_compound_simops",
        "title": "Bay 3 SIMOPS Conflict & Combustible Gas Hazard",
        "bay_id": "bay-3",
        "bay_name": "Bay 3 (Transfer & Quench)",
        "asset_id": "E-201",
        "severity": "CRITICAL",
        "primary_parameter": "GD-501 (Combustible Gas % LEL)",
        "description": "Combustible hydrocarbon gas accumulation detected at 24% LEL while Hot-Work Maintenance Permit P-2291 is active in Bay 3, creating an immediate SIMOPS explosion hazard.",
        "spoken_alert": "Critical Safety Alert: Combustible gas detected at 24 percent LEL in Bay 3 while hot work permit P-2291 is active. Suspend all hot work immediately.",
        "expected_risk": 92,
    },
]


class BackgroundSimulatorService:
    """
    Internal background data simulator service.
    Drives continuous, multi-modal live plant data into PlantStateService and EventBus.
    """

    def __init__(self, bus: EventBus) -> None:
        from backend.simulator.engine import ProcessSimulationEngine

        self.bus = bus
        self.engine = ProcessSimulationEngine(seed=42, sampling_interval_sec=2.0)
        self._physics_task: asyncio.Task[None] | None = None
        self._published_alarms: Dict[str, float] = {}
        self._running = False

        # Incident state
        self.active_incident_id: Optional[str] = None
        self.active_incident: Optional[Dict[str, Any]] = None
        self.incident_start_time: Optional[float] = None
        self._incident_alert_spoken = False

    async def start(self) -> None:
        from backend.config import settings
        enabled = os.environ.get("SIMULATOR_ENABLED")
        if enabled is not None:
            is_enabled = enabled.lower() in ("true", "1")
        else:
            is_enabled = settings.SIMULATOR_ENABLED
        if not is_enabled:
            logger.info("Internal Simulator Service is disabled (SIMULATOR_ENABLED=false)")
            return

        if self._running:
            logger.warning("Internal Simulator Service already running")
            return

        self._running = True
        self.engine.reset()

        self._physics_task = asyncio.create_task(
            self._run_physics_loop(),
            name="simulator_physics_engine",
        )
        logger.info("Internal Simulator Service started (5-Bay Physics Loop active, interval=2.0s)")

    def get_status(self) -> Dict[str, Any]:
        """Return live simulation status and available incidents."""
        return {
            "is_running": self._running,
            "mode": "INCIDENT" if self.active_incident_id else "NOMINAL",
            "active_incident": self.active_incident,
            "active_incident_id": self.active_incident_id,
            "incident_start_time": self.incident_start_time,
            "tick_count": self.engine.tick_count,
            "sampling_interval_sec": self.engine.sampling_interval_sec,
            "available_incidents": AVAILABLE_INCIDENTS,
        }

    async def inject_incident(self, incident_id: str) -> Dict[str, Any]:
        """Inject an intentional anomaly scenario into the physics simulation engine."""
        found = next((inc for inc in AVAILABLE_INCIDENTS if inc["id"] == incident_id), None)
        if not found:
            raise ValueError(f"Unknown incident '{incident_id}'. Available: {[i['id'] for i in AVAILABLE_INCIDENTS]}")

        self.active_incident_id = incident_id
        self.active_incident = found
        self.incident_start_time = time.time()
        self._incident_alert_spoken = False

        if incident_id == "furnace_thermal_excursion":
            self.engine.fuel_valve = 88.5
            self.engine.fuel_pressure = 0.41
            self.engine.furnace_cot = 889.2
            self.engine.furnace_tmt_surrogate = 1045.0
            self.engine.inject_disturbance(
                scenario_id=incident_id,
                fuel_valve=88.5,
                fuel_pressure=0.41,
            )
        elif incident_id == "compressor_vibration_instability":
            self.engine.comp_vibration = 5.8
            self.engine.inject_disturbance(
                scenario_id=incident_id,
                comp_vibration=5.8,
            )
        elif incident_id == "cooling_water_failure":
            self.engine.cw_supply_flow = 1100.0
            self.engine.inject_disturbance(
                scenario_id=incident_id,
                cw_flow=1100.0,
            )
        elif incident_id == "bay3_compound_simops":
            self.engine.gas_detector_bay2 = 24.0
            self.engine.inject_disturbance(
                scenario_id=incident_id,
                gas_leak=24.0,
            )
            # Register active hot-work permit in plant_state_service
            from backend.models.industrial_domain import Permit
            from backend.services.plant_state_service import plant_state_service
            p = Permit(
                permit_id="P-2291",
                permit_type="HOT_WORK",
                zone_id="Bay3",
                holder="Officer-Singh",
                status="ACTIVE",
                window_start=datetime.now(timezone.utc),
                window_end=datetime.now(timezone.utc),
                asset_id="E-201",
            )
            plant_state_service.update_permit(p)

        logger.info("Simulator: Injected incident '%s' (%s)", incident_id, found["title"])

        # Broadcast incident injection event on EventBus
        await self.bus.publish("simulator.incident_injected", {
            "incident_id": incident_id,
            "details": found,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        # Emit voice alert once for this critical incident
        spoken = found.get("spoken_alert")
        if spoken:
            await self.bus.publish("voice.alert", {
                "text": spoken,
                "severity": found.get("severity", "HIGH"),
                "incident_id": incident_id,
            })
            self._incident_alert_spoken = True

        return {
            "status": "injected",
            "incident": found,
            "mode": "INCIDENT",
        }

    async def reset_to_nominal(self) -> Dict[str, Any]:
        """Restore simulator to nominal steady-state operation."""
        from backend.services.plant_state_service import plant_state_service
        from backend.services.episode_engine import episode_engine

        self.active_incident_id = None
        self.active_incident = None
        self.incident_start_time = None
        self._incident_alert_spoken = False
        self._published_alarms.clear()

        # Reset physics engine
        self.engine.reset()

        # Clear active alarms and permits in PlantStateService
        plant_state_service.clear_alarms()
        plant_state_service.clear_permits()
        episode_engine.clear_episodes()

        logger.info("Simulator: Reset plant to nominal steady state.")

        # Broadcast reset event on EventBus
        now_iso = datetime.now(timezone.utc).isoformat()
        await self.bus.publish("simulator.reset", {
            "status": "nominal",
            "timestamp": now_iso,
        })
        await self.bus.publish("plant_state.updated", {
            "timestamp": now_iso,
            "tick": self.engine.tick_count,
            "total_points": len(self.engine._assemble_telemetry_points()),
            "active_alarms": 0,
        })

        return {
            "status": "nominal_restored",
            "mode": "NOMINAL",
        }

    async def step_physics_once(self) -> None:
        """Perform a single step of the physics simulation and downstream pipelines."""
        from backend.services.plant_state_service import plant_state_service
        from backend.services.episode_engine import episode_engine
        from backend.services.industrial_risk_service import industrial_risk_engine
        from backend.ml.inference.pipeline import ml_pipeline
        from backend.models.industrial_domain import (
            ProcessTelemetry,
            Alarm,
            RiskTier,
            SensorQuality,
        )
        from backend.db.db import get_db, _default_db_path

        db_path = _default_db_path(None)

        asset_map = {
            "P-101A": "P-201A",
            "P-101B": "P-201B",
            "V-101": "V-201",
            "V-201A": "V-201",
            "F-201A": "F-201A",
            "TLE-201": "E-201",
            "T-101": "T-201",
            "V-301": "V-201",
            "C-101": "K-201",
            "E-401": "E-201",
            "C-401": "V-201",
            "C-402": "V-201",
            "SYS-CW": "SYS-CW",
            "SYS-FLARE": "SYS-FLARE",
            "SYS-FNG": "SYS-FNG",
        }

        plant_state = self.engine.step()
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        tick = plant_state.metadata.get("tick_count", 0)

        db_readings = []
        for pt in plant_state.telemetry.values():
            p_asset = asset_map.get(pt.equipment_id, pt.equipment_id or "F-201A")
            event_id = f"sim_{pt.tag}_{tick}"
            telem = ProcessTelemetry(
                event_id=event_id,
                timestamp=now_dt,
                plant_id="PLANT-ETH-01",
                unit_id="UNIT-CRACK-01",
                asset_id=p_asset,
                sensor_id=pt.tag,
                tag=pt.tag,
                parameter=pt.tag,
                value=pt.value,
                unit=pt.unit,
                quality=SensorQuality.GOOD,
                source="synthetic_stream",
            )
            plant_state_service.update_telemetry(telem)
            db_readings.append((
                event_id,
                now_iso,
                "PLANT-ETH-01",
                "UNIT-CRACK-01",
                p_asset,
                pt.tag,
                pt.tag,
                pt.value,
                pt.unit,
                "GOOD",
                "synthetic_stream",
                "NOVA_5BAY_SIMULATOR",
            ))

        # Batch persist telemetry points to SQLite
        if db_readings:
            try:
                async with get_db(db_path) as db:
                    await db.executemany(
                        """
                        INSERT INTO telemetry_events
                            (event_id, timestamp, plant_id, unit_id, asset_id, sensor_id, parameter, value, unit, quality, source, provenance)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(event_id) DO NOTHING
                        """,
                        db_readings,
                    )
            except Exception as db_err:
                logger.debug("Telemetry batch persistence notice: %s", db_err)

        # Process active alarms from physics engine
        for alm in plant_state.alarms:
            a_asset = alm.equipment_id or asset_map.get(alm.tag.split("-")[0], "F-201A")
            sev_val = RiskTier.CRITICAL if alm.severity.value.upper() == "CRITICAL" else RiskTier.HIGH
            alarm_obj = Alarm(
                alarm_id=alm.alarm_id,
                asset_id=a_asset,
                severity=sev_val,
                parameter=alm.parameter_name,
                value=alm.actual_value,
                threshold=alm.threshold,
                state="ACTIVE",
                timestamp=now_dt,
                acknowledged=False,
                message=alm.message,
            )
            plant_state_service.update_alarm(alarm_obj)
            episode_engine.correlate_observation(asset_id=a_asset, alarms=[alarm_obj])
            now_ts = time.time()
            last_pub = self._published_alarms.get(alm.alarm_id, 0.0)
            if (now_ts - last_pub) >= 45.0:
                self._published_alarms[alm.alarm_id] = now_ts
                await self.bus.publish("alarm.created", {
                    "alarm_id": alm.alarm_id,
                    "asset_id": a_asset,
                    "severity": sev_val.value,
                    "parameter": alm.parameter_name,
                    "value": alm.actual_value,
                    "threshold": alm.threshold,
                    "message": alm.message,
                })

        # Deterministically evaluate risk snapshot and persist to SQLite risk_assessments
        try:
            curr_state = plant_state_service.get_current_state()
            target_asset = "F-201A"
            if self.active_incident and self.active_incident.get("asset_id"):
                target_asset = self.active_incident["asset_id"]

            ml_results = ml_pipeline.run_pipeline(input_data=curr_state, asset_id=target_asset)
            assessment = industrial_risk_engine.evaluate_plant_state(
                plant_state=curr_state,
                ml_assessments=ml_results,
                target_asset_id=target_asset,
            )
            episode = episode_engine.correlate_observation(asset_id=target_asset, risk=assessment)

            async with get_db(db_path) as db:
                await db.execute(
                    """
                    INSERT OR REPLACE INTO risk_assessments (
                        assessment_id, asset_id, episode_id, timestamp, risk_score, risk_tier, factors_json, policy_version, advisory_only
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        assessment.assessment_id,
                        assessment.asset_id,
                        episode.episode_id if episode else None,
                        assessment.timestamp.isoformat(),
                        assessment.risk_score,
                        assessment.risk_tier.value,
                        json.dumps(assessment.factors),
                        assessment.policy_version,
                        1 if assessment.advisory_only else 0,
                    ),
                )

            # Publish risk.updated on bus
            await self.bus.publish("risk.updated", {
                "assessment": assessment.model_dump(mode="json"),
                "timestamp": now_iso,
            })

        except Exception as risk_err:
            logger.debug("Risk snapshot evaluation notice: %s", risk_err)

        # Publish plant state pulse on bus for connected listeners
        await self.bus.publish("plant_state.updated", {
            "timestamp": now_iso,
            "tick": tick,
            "total_points": len(plant_state.telemetry),
            "active_alarms": len(plant_state.alarms),
            "mode": "INCIDENT" if self.active_incident_id else "NOMINAL",
        })

    async def _run_physics_loop(self) -> None:
        """
        Steps the 5-bay physical process simulator every 2 seconds, populating
        live telemetry across Bay 1 to Bay 5 into PlantStateService and SQLite.
        """
        while self._running:
            try:
                await asyncio.sleep(2.0)
                if not self._running:
                    break
                await self.step_physics_once()
            except asyncio.CancelledError:
                logger.info("Simulator physics task cancelled")
                break
            except Exception as exc:
                logger.error("Simulator physics engine loop error: %s", exc)
                await asyncio.sleep(5.0)

    async def stop(self) -> None:
        self._running = False
        if self._physics_task:
            self._physics_task.cancel()
            try:
                await self._physics_task
            except asyncio.CancelledError:
                pass
        self._physics_task = None
        logger.info("Internal Simulator Service stopped cleanly")


# Global module singleton instance
simulator_service: Optional[BackgroundSimulatorService] = None


def get_simulator_service(bus: Optional[EventBus] = None) -> BackgroundSimulatorService:
    global simulator_service
    if simulator_service is None:
        if bus is None:
            from backend.bus.event_bus import bus as global_bus
            bus = global_bus
        simulator_service = BackgroundSimulatorService(bus)
    return simulator_service
