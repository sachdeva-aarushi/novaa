"""Phase 3 Reliable Event Processing & Real-Time Streaming Tests."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from backend.api import ws_audio, ws_session
from backend.bus.contracts import (
    CanonicalEventType,
    EventEnvelope,
    SCHEMA_VERSION,
    WsEnvelope,
    to_ws_envelope,
)
from backend.bus.event_bus import EventBus
from backend.services.risk_telemetry_subscriber import (
    _is_duplicate_event,
    _last_risk_assessment,
    _record_assessment_time,
    _seen_event_ids,
    reset_caches,
)


def test_event_and_ws_envelope_contracts() -> None:
    env = EventEnvelope(
        event_type=CanonicalEventType.TELEMETRY_UPDATED.value,
        source="simulator",
        asset_id="F-201A",
        payload={"value": 840.2},
    )
    assert env.schema_version == SCHEMA_VERSION
    assert env.event_id.startswith("evt_")
    assert env.trace_id.startswith("trc_")
    assert env.timestamp.tzinfo is not None

    ws_dict = to_ws_envelope(
        CanonicalEventType.TELEMETRY_UPDATED.value,
        env.model_dump(mode="json"),
    )
    parsed = WsEnvelope(**ws_dict)
    assert parsed.trace_id == env.trace_id
    assert parsed.asset_id == "F-201A"
    assert parsed.schema_version == SCHEMA_VERSION


@pytest.mark.asyncio
async def test_event_bus_bounded_overflow_drop_oldest() -> None:
    bus = EventBus(maxsize=3, overflow_policy="drop_oldest")
    # Do not start dispatch loop so queue fills deterministically
    for i in range(5):
        enqueued = await bus.publish("raw.telemetry", {"seq": i})
        assert enqueued is True

    metrics = bus.get_metrics()
    assert metrics["queue_depth"] == 3
    assert metrics["max_queue_size"] == 3
    assert metrics["dropped_events"] == 2
    assert metrics["events_published"] == 5


@pytest.mark.asyncio
async def test_event_bus_bounded_overflow_drop_newest() -> None:
    bus = EventBus(maxsize=2, overflow_policy="drop_newest")
    assert await bus.publish("raw.telemetry", {"seq": 1}) is True
    assert await bus.publish("raw.telemetry", {"seq": 2}) is True
    assert await bus.publish("raw.telemetry", {"seq": 3}) is False

    metrics = bus.get_metrics()
    assert metrics["queue_depth"] == 2
    assert metrics["dropped_events"] == 1


@pytest.mark.asyncio
async def test_event_bus_subscriber_exception_visibility() -> None:
    bus = EventBus(maxsize=10)
    ok_received: list[dict] = []

    async def failing_handler(event: dict) -> None:
        raise RuntimeError("boom")

    async def healthy_handler(event: dict) -> None:
        ok_received.append(event)

    await bus.subscribe("risk.assessed", failing_handler)
    await bus.subscribe("risk.assessed", healthy_handler)
    await bus.start()

    await bus.publish("risk.assessed", {"trace_id": "trc_err_01", "tier": "high"})
    await asyncio.sleep(0.1)
    await bus.shutdown()

    metrics = bus.get_metrics()
    assert metrics["subscriber_failures"] == 1
    assert "failing_handler@risk.assessed" in (metrics["last_error"] or "")
    assert metrics["active_tasks"] == 0
    assert len(ok_received) == 1
    assert ok_received[0]["trace_id"] == "trc_err_01"


@pytest.mark.asyncio
async def test_event_bus_trace_id_propagation_to_ws_bridge() -> None:
    bus = EventBus(maxsize=50)
    fake_ws = AsyncMock()
    await ws_session.manager.connect(fake_ws, "sess_trace")
    try:
        await ws_session.start_ws_bridge(bus)
        await bus.start()
        await bus.publish(
            "telemetry.updated",
            {"asset_id": "F-201A", "trace_id": "trc_e2e_123", "value": 855.0},
        )
        await asyncio.sleep(0.1)
        await bus.shutdown()

        sent_messages = [call.args[0] for call in fake_ws.send_json.call_args_list]
        assert any(
            m.get("type") == "telemetry.updated" and m.get("trace_id") == "trc_e2e_123"
            for m in sent_messages
        )
    finally:
        ws_session.manager.disconnect(fake_ws, "sess_trace")


@pytest.mark.asyncio
async def test_event_bus_burst_soak_remains_bounded() -> None:
    bus = EventBus(maxsize=100, overflow_policy="drop_oldest")
    count = 0

    async def fast_consumer(event: dict) -> None:
        nonlocal count
        count += 1

    await bus.subscribe("telemetry.updated", fast_consumer)
    await bus.start()
    for i in range(2000):
        await bus.publish("telemetry.updated", {"seq": i, "asset_id": "F-201A"})
    await bus.shutdown(timeout=5.0)

    metrics = bus.get_metrics()
    assert metrics["queue_depth"] == 0
    assert metrics["active_tasks"] == 0
    assert metrics["subscriber_failures"] == 0
    assert count + metrics["dropped_events"] == 2000


def test_ws_audio_multi_tab_isolation_and_latency_cleanup() -> None:
    tab1 = object()
    tab2 = object()
    cid = "case-multitab-test"

    ws_audio._register_socket(cid, tab1)  # type: ignore[arg-type]
    ws_audio._register_socket(cid, tab2)  # type: ignore[arg-type]
    ws_audio.mark_latency(cid, "speak_triggered")

    assert len(ws_audio._audio_connections[cid]) == 2
    assert cid in ws_audio._latency_marks

    # Closing tab1 must NOT remove tab2 or latency marks
    ws_audio._unregister_socket(cid, tab1)  # type: ignore[arg-type]
    assert cid in ws_audio._audio_connections
    assert len(ws_audio._audio_connections[cid]) == 1
    assert cid in ws_audio._latency_marks

    # Closing tab2 cleans up both connection bucket and latency marks
    ws_audio._unregister_socket(cid, tab2)  # type: ignore[arg-type]
    assert cid not in ws_audio._audio_connections
    assert cid not in ws_audio._latency_marks


def test_risk_subscriber_caches_are_bounded_and_deduplicate() -> None:
    reset_caches()
    assert _is_duplicate_event("evt-1") is False
    assert _is_duplicate_event("evt-1") is True

    for i in range(2500):
        _is_duplicate_event(f"evt-{i}")
    assert len(_seen_event_ids) <= 2000

    for i in range(700):
        _record_assessment_time(f"case-{i}", float(i))
    assert len(_last_risk_assessment) <= 500
    reset_caches()


def test_ws_session_module_contains_no_db_or_risk_reasoning() -> None:
    from pathlib import Path

    src = Path(ws_session.__file__).read_text(encoding="utf-8")
    assert "get_db(" not in src
    assert "RiskReasonerAgent" not in src
    assert "INSERT INTO cases" not in src
