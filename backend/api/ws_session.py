"""
backend/api/ws_session.py — Thin WebSocket connection manager and session endpoint.

WS path: /ws/session/{session_id}

Responsibilities (transport only):
- Connection lifecycle management (multi-tab safe per session_id)
- Heartbeat keepalive with clean cancellation on disconnect
- Message JSON validation & logging
- Typed ``WsEnvelope`` serialization with ``schema_version`` and ``trace_id``
- EventBus -> WebSocket event forwarding

This module MUST NOT perform domain reasoning or direct database mutations.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.bus.contracts import CanonicalEventType, SCHEMA_VERSION, to_ws_envelope, utc_now_iso

if TYPE_CHECKING:
    from backend.bus.event_bus import EventBus

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websocket"])


class ConnectionManager:
    """Tracks WebSocket connections keyed by session_id (multi-tab safe)."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = {}

    async def connect(self, ws: WebSocket, session_id: str) -> None:
        await ws.accept()
        self._connections.setdefault(session_id, set()).add(ws)
        logger.info("WS connect: session=%s tabs=%d", session_id, len(self._connections[session_id]))

    def disconnect(self, ws: WebSocket, session_id: str) -> None:
        bucket = self._connections.get(session_id)
        if not bucket:
            return
        bucket.discard(ws)
        if not bucket:
            self._connections.pop(session_id, None)
        logger.info("WS disconnect: session=%s", session_id)

    async def broadcast(self, session_id: str, message: dict[str, Any]) -> None:
        """Push *message* to every tab connected under *session_id*."""
        dead: list[WebSocket] = []
        for ws in list(self._connections.get(session_id, set())):
            try:
                await ws.send_json(message)
            except Exception as exc:
                logger.debug("WS send failed on session=%s (%s); scheduling disconnect", session_id, type(exc).__name__)
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws, session_id)

    async def broadcast_all(self, message: dict[str, Any]) -> None:
        """Push *message* to every connected client across all sessions."""
        for session_id in list(self._connections.keys()):
            await self.broadcast(session_id, message)

    def get_stats(self) -> dict[str, int]:
        total_tabs = sum(len(s) for s in self._connections.values())
        return {
            "active_sessions": len(self._connections),
            "active_connections": total_tabs,
        }


manager = ConnectionManager()


async def _heartbeat(ws: WebSocket, session_id: str) -> None:
    """Send a heartbeat envelope every 3 seconds until cancelled."""
    while True:
        await asyncio.sleep(3)
        envelope = {
            "type": CanonicalEventType.CONNECTION_STATUS.value,
            "schema_version": SCHEMA_VERSION,
            "payload": {"status": "connected", "session_id": session_id},
            "ts": utc_now_iso(),
        }
        try:
            await ws.send_json(envelope)
        except Exception:
            break


@router.websocket("/ws/session/{session_id}")
async def ws_session_endpoint(ws: WebSocket, session_id: str) -> None:
    await manager.connect(ws, session_id)
    await ws.send_json({
        "type": CanonicalEventType.CONNECTION_STATUS.value,
        "schema_version": SCHEMA_VERSION,
        "payload": {"status": "connected", "session_id": session_id},
        "ts": utc_now_iso(),
    })
    heartbeat_task = asyncio.create_task(_heartbeat(ws, session_id), name=f"ws_hb_{session_id}")
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg: dict[str, Any] = json.loads(raw)
            except json.JSONDecodeError:
                logger.warning("WS session=%s: non-JSON message received, ignored", session_id)
                continue
            msg_type = msg.get("type", "<unknown>")
            if msg_type == "ping":
                await ws.send_json({
                    "type": "pong",
                    "schema_version": SCHEMA_VERSION,
                    "ts": utc_now_iso(),
                })
            else:
                logger.debug("WS session=%s recv: %s", session_id, msg_type)
    except WebSocketDisconnect:
        logger.info("WS session=%s: client disconnected", session_id)
    finally:
        heartbeat_task.cancel()
        await asyncio.gather(heartbeat_task, return_exceptions=True)
        manager.disconnect(ws, session_id)


async def start_ws_bridge(bus: "EventBus") -> None:
    """Subscribe to EventBus topics and forward typed WsEnvelopes to clients."""

    def _make_forwarder(ws_type: str):
        async def _forward(event: dict[str, Any]) -> None:
            envelope = to_ws_envelope(ws_type, event)
            await manager.broadcast_all(envelope)
        _forward.__name__ = f"ws_fwd_{ws_type.replace('.', '_')}"
        return _forward

    async def on_ui_directive(event: dict[str, Any]) -> None:
        directive_type = event.get("type") or CanonicalEventType.UI_ANNOUNCE.value
        envelope = to_ws_envelope(directive_type, event)
        # Preserve top-level payload shape expected by existing frontend handlers
        if "payload" in event and isinstance(event["payload"], dict):
            envelope["payload"] = event["payload"]
        await manager.broadcast_all(envelope)

    topic_map: list[tuple[str, str]] = [
        ("raw.telemetry", CanonicalEventType.RAW_TELEMETRY.value),
        ("risk.assessed", CanonicalEventType.RISK_UPDATED.value),
        ("case.state_changed", CanonicalEventType.CASE_STATE_CHANGED.value),
        ("tool.executed", CanonicalEventType.AUDIT_ENTRY.value),
        ("action.proposed", CanonicalEventType.ACTION_PROPOSED.value),
        ("action.resolved", CanonicalEventType.ACTION_RESOLVED.value),
        ("report.generated", CanonicalEventType.REPORT_GENERATED.value),
        ("telemetry.updated", CanonicalEventType.TELEMETRY_UPDATED.value),
        ("alarm.created", CanonicalEventType.ALARM_UPDATED.value),
        ("alarm.updated", CanonicalEventType.ALARM_UPDATED.value),
        ("episode.created", CanonicalEventType.EPISODE_UPDATED.value),
        ("episode.updated", CanonicalEventType.EPISODE_UPDATED.value),
        ("runtime.case.updated", CanonicalEventType.RUNTIME_CASE_UPDATED.value),
        ("plant_state.updated", CanonicalEventType.PLANT_STATE_UPDATED.value),
        ("simulator.incident_injected", CanonicalEventType.SIMULATOR_INCIDENT_INJECTED.value),
        ("simulator.reset", CanonicalEventType.SIMULATOR_RESET.value),
    ]

    for bus_topic, ws_type in topic_map:
        await bus.subscribe(bus_topic, _make_forwarder(ws_type))
    await bus.subscribe("ui.directive", on_ui_directive)

    logger.info("WS bridge: thin transport subscribed to %d EventBus topics", len(topic_map) + 1)
