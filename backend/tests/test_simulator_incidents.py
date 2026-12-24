import pytest
import asyncio
from backend.bus.event_bus import EventBus
from backend.simulator.service import BackgroundSimulatorService, AVAILABLE_INCIDENTS
from backend.services.plant_state_service import plant_state_service
from backend.services.industrial_risk_service import industrial_risk_engine

@pytest.mark.asyncio
async def test_simulator_nominal_and_incident_lifecycle():
    bus = EventBus()
    sim = BackgroundSimulatorService(bus)
    
    # Verify initial nominal state
    assert sim.get_status()["mode"] == "NOMINAL"
    assert sim.active_incident is None
    
    # Step simulation once in nominal mode
    await sim.step_physics_once()
    
    # Risk in nominal mode should be low/normal (well below 40%)
    state = plant_state_service.get_current_state()
    risk = industrial_risk_engine.evaluate_plant_state(state)
    assert risk.risk_score < 0.35, f"Expected low nominal risk, got {risk.risk_score}"
    
    # Inject Furnace Thermal Excursion in Bay 2
    furnace_inc = await sim.inject_incident("furnace_thermal_excursion")
    assert sim.get_status()["mode"] == "INCIDENT"
    assert sim.active_incident["id"] == "furnace_thermal_excursion"
    assert furnace_inc["incident"]["asset_id"] == "F-201A"
    
    # Step simulation with active incident
    await sim.step_physics_once()
    
    # Verify alarm was triggered on F-201A
    active_alarms = plant_state_service.get_current_state().active_alarms
    f201_alarms = [a for a in active_alarms if a.asset_id == "F-201A"]
    assert len(f201_alarms) > 0, "Expected active alarm on F-201A after incident injection"
    
    # Verify risk elevated
    new_state = plant_state_service.get_current_state()
    new_risk = industrial_risk_engine.evaluate_plant_state(new_state)
    assert new_risk.risk_score > 0.45, f"Expected elevated risk > 0.45, got {new_risk.risk_score}"
    
    # Reset back to nominal
    await sim.reset_to_nominal()
    assert sim.get_status()["mode"] == "NOMINAL"
    assert sim.active_incident is None
    
    # Step once after reset
    await sim.step_physics_once()
    
    # Verify alarms cleared and risk reduced
    cleared_alarms = plant_state_service.get_current_state().active_alarms
    assert len(cleared_alarms) == 0, f"Expected zero alarms after reset, found {len(cleared_alarms)}"
    
    reset_state = plant_state_service.get_current_state()
    reset_risk = industrial_risk_engine.evaluate_plant_state(reset_state)
    assert reset_risk.risk_score < 0.35, f"Expected restored nominal risk, got {reset_risk.risk_score}"
