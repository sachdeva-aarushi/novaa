"""
backend/tests/test_autonomous_supervisor.py — Verification of Autonomous Plant Supervisor & Ambient Voice API.
"""
import pytest
from httpx import AsyncClient, ASGITransport
from backend.main import app
from backend.services.autonomous_agent import autonomous_supervisor
from backend.services.plant_state_service import plant_state_service
from backend.models.industrial_domain import Alarm, RiskTier, ProcessTelemetry, SensorQuality
from backend.db.db import get_db_engine_name
from datetime import datetime, timezone
import time


@pytest.mark.asyncio
async def test_db_engine_name():
    """Verify that get_db_engine_name returns postgresql or sqlite gracefully."""
    engine_name = get_db_engine_name()
    assert engine_name in ["postgresql", "sqlite"]


@pytest.mark.asyncio
async def test_autonomous_status_and_toggle_endpoints():
    """Verify GET /api/autonomous/status and POST /api/autonomous/toggle endpoints."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Check initial status
        res = await client.get("/api/autonomous/status")
        assert res.status_code == 200
        data = res.json()
        assert "status" in data
        assert "enabled" in data
        assert "recent_announcements" in data

        # Toggle disable
        res_toggle = await client.post("/api/autonomous/toggle", json={"enabled": False})
        assert res_toggle.status_code == 200
        assert res_toggle.json()["enabled"] is False

        # Toggle enable back
        res_toggle2 = await client.post("/api/autonomous/toggle", json={"enabled": True})
        assert res_toggle2.status_code == 200
        assert res_toggle2.json()["enabled"] is True


@pytest.mark.asyncio
async def test_autonomous_command_endpoint():
    """Verify spoken operator command routing via POST /api/autonomous/command."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Fast-path plant query
        res = await client.post(
            "/api/autonomous/command",
            json={"command": "How is the overall plant operating?", "source": "ambient_mic", "speak_response": False}
        )
        assert res.status_code == 200
        payload = res.json()
        assert "response" in payload
        assert len(payload["response"]) > 0

        # Fast-path furnace inquiry
        res_furnace = await client.post(
            "/api/autonomous/command",
            json={"command": "Check furnace F-201A temperature", "source": "ambient_mic", "speak_response": False}
        )
        assert res_furnace.status_code == 200
        f_payload = res_furnace.json()
        assert "F-201A" in f_payload["response"] or "degrees" in f_payload["response"].lower()


@pytest.mark.asyncio
async def test_autonomous_supervisor_evaluation_alert():
    """Verify that AutonomousPlantSupervisor identifies critical gas excursions and triggers alert."""
    now_dt = datetime.now(timezone.utc)
    plant_state_service.reset_state()
    # Inject a critical gas excursion telemetry
    gas_telem = ProcessTelemetry(
        event_id="test_gas_spike_01",
        timestamp=now_dt,
        plant_id="PLANT-ETH-01",
        unit_id="UNIT-CRACK-01",
        asset_id="F-201A",
        sensor_id="GD-201",
        tag="GD-201",
        parameter="combustible_gas",
        value=245.0,
        unit="ppm",
        quality=SensorQuality.GOOD,
        source="gas_sensor",
    )
    plant_state_service.update_telemetry(gas_telem)

    # Force cooldown expiration
    autonomous_supervisor._last_alert_time.clear()

    # Run one evaluation pass
    await autonomous_supervisor._evaluate_and_broadcast()

    # Verify announcement was generated
    status = autonomous_supervisor.get_status()
    assert status["total_announcements"] > 0
    recent = status["recent_announcements"]
    assert any("gas" in a["text"].lower() or a["category"] == "GAS_LEAK" for a in recent)
