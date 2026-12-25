"""backend/api/ws_audio.py — Multi-tab WebSocket endpoint for streaming TTS audio chunks.

Usage:
    Client connects to WS /ws/audio/{case_id}
    Backend streams raw MP3 bytes (audio/mpeg) when a voice synthesis is triggered.
    Client sends JSON messages: {"type": "cancel"} to barge-in.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import OrderedDict
from typing import Dict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.config import settings
from backend.voice.rime_client import (
    cancel_synthesis as rime_cancel_synthesis,
    synthesize_stream as rime_synthesize_stream,
)

logger = logging.getLogger(__name__)
router = APIRouter()

# Multi-tab safe: case_id -> set of active WebSockets
_audio_connections: Dict[str, set[WebSocket]] = {}

# Bounded latency tracking per case: key -> timestamp
_MAX_LATENCY_CASES = 500
_latency_marks: OrderedDict[str, Dict[str, float]] = OrderedDict()


def mark_latency(case_id: str, key: str) -> None:
    if case_id not in _latency_marks:
        _latency_marks[case_id] = {}
    _latency_marks[case_id][key] = time.time()
    _latency_marks.move_to_end(case_id)
    while len(_latency_marks) > _MAX_LATENCY_CASES:
        _latency_marks.popitem(last=False)


def get_latency_ms(case_id: str, from_key: str, to_key: str) -> float | None:
    marks = _latency_marks.get(case_id, {})
    t1 = marks.get(from_key)
    t2 = marks.get(to_key)
    if t1 is not None and t2 is not None:
        return round((t2 - t1) * 1000, 1)
    return None


def _register_socket(case_id: str, ws: WebSocket) -> None:
    _audio_connections.setdefault(case_id, set()).add(ws)


def _unregister_socket(case_id: str, ws: WebSocket) -> None:
    bucket = _audio_connections.get(case_id)
    if not bucket:
        return
    bucket.discard(ws)
    if not bucket:
        _audio_connections.pop(case_id, None)
        _latency_marks.pop(case_id, None)


def get_audio_connection_stats() -> dict[str, int]:
    return {
        "active_cases": len(_audio_connections),
        "active_connections": sum(len(s) for s in _audio_connections.values()),
        "tracked_latency_cases": len(_latency_marks),
    }


def _get_synthesize_stream():
    if settings.TTS_PROVIDER == "gnani" or bool(settings.GNANI_API_KEY):
        from backend.voice.gnani_client import synthesize_stream as gnani_synth
        return gnani_synth
    return rime_synthesize_stream


async def _cancel_all_synthesis() -> None:
    try:
        from backend.voice.gnani_client import cancel_synthesis as gnani_cancel
        await gnani_cancel()
    except Exception as exc:
        logger.debug("Gnani cancel notice: %s", exc)
    try:
        await rime_cancel_synthesis()
    except Exception as exc:
        logger.debug("Rime cancel notice: %s", exc)


async def speak_globally(text: str, model: str | None = None) -> None:
    """Stream synthesized audio to all connected audio WebSocket tabs."""
    targets: list[tuple[str, WebSocket]] = [
        (cid, ws) for cid, bucket in list(_audio_connections.items()) for ws in list(bucket)
    ]
    if not targets:
        logger.debug("speak_globally: no audio clients currently connected")
        return

    dead: list[tuple[str, WebSocket]] = []
    for cid, ws in targets:
        try:
            await ws.send_text(json.dumps({"type": "caption", "text": text, "case_id": "global"}))
        except Exception:
            dead.append((cid, ws))

    live = [(cid, ws) for cid, ws in targets if (cid, ws) not in dead]
    try:
        synth_func = _get_synthesize_stream()
        async for chunk in synth_func(text, model=model):
            for cid, ws in live:
                try:
                    await ws.send_bytes(chunk)
                except Exception:
                    dead.append((cid, ws))
        for cid, ws in live:
            try:
                await ws.send_text(json.dumps({"type": "audio_end", "case_id": "global"}))
            except Exception:
                dead.append((cid, ws))
    except Exception as exc:
        logger.warning("speak_globally audio streaming failed: %s", exc)
    finally:
        for cid, ws in dead:
            _unregister_socket(cid, ws)


async def speak_to_case(case_id: str, text: str, model: str | None = None) -> None:
    """Stream synthesized audio to all tabs connected to *case_id*, or globally if absent."""
    bucket = list(_audio_connections.get(case_id, set()))
    if case_id == "global" or not bucket:
        await speak_globally(text, model=model)
        return

    mark_latency(case_id, "speak_triggered")
    first_byte_sent = False
    dead: list[WebSocket] = []

    try:
        for ws in bucket:
            try:
                await ws.send_text(json.dumps({"type": "caption", "text": text, "case_id": case_id}))
            except Exception:
                dead.append(ws)

        live = [ws for ws in bucket if ws not in dead]
        chunk_count = 0
        synth_func = _get_synthesize_stream()
        async for chunk in synth_func(text, model=model):
            if not first_byte_sent:
                mark_latency(case_id, "first_audio_byte")
                first_byte_sent = True
                ttfb = get_latency_ms(case_id, "speak_triggered", "first_audio_byte")
                payload = json.dumps({"type": "latency", "key": "speech_ttfb_ms", "value": ttfb})
                for ws in live:
                    try:
                        await ws.send_text(payload)
                    except Exception:
                        dead.append(ws)

            for ws in live:
                if ws in dead:
                    continue
                try:
                    await ws.send_bytes(chunk)
                except Exception:
                    dead.append(ws)
            chunk_count += 1

        mark_latency(case_id, "stream_complete")
        logger.info(
            "speak_to_case(%s): streamed %d chunks to %d tab(s), TTFB=%.0fms",
            case_id,
            chunk_count,
            len(live) - len(dead),
            get_latency_ms(case_id, "speak_triggered", "first_audio_byte") or 0,
        )

        end_msg = json.dumps({"type": "audio_end", "case_id": case_id})
        for ws in live:
            if ws not in dead:
                try:
                    await ws.send_text(end_msg)
                except Exception:
                    dead.append(ws)
    except Exception as exc:
        logger.warning("speak_to_case(%s): TTS streaming failed: %s", case_id, exc)
        err_msg = json.dumps({"type": "error", "message": "TTS synthesis unavailable"})
        for ws in bucket:
            if ws not in dead:
                try:
                    await ws.send_text(err_msg)
                except Exception:
                    dead.append(ws)
    finally:
        for ws in dead:
            _unregister_socket(case_id, ws)


@router.websocket("/ws/audio/{case_id}")
async def audio_websocket(websocket: WebSocket, case_id: str) -> None:
    """WebSocket endpoint for streaming audio to one or more browser tabs per case."""
    await websocket.accept()
    _register_socket(case_id, websocket)
    logger.info("Audio WS connected: case_id=%s tabs=%d", case_id, len(_audio_connections.get(case_id, set())))

    try:
        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                msg = json.loads(data)
                if msg.get("type") == "cancel":
                    logger.info("Barge-in cancel received for case %s", case_id)
                    mark_latency(case_id, "barge_in")
                    await _cancel_all_synthesis()
                    await websocket.send_text(json.dumps({
                        "type": "cancelled",
                        "latency_ms": get_latency_ms(case_id, "speak_triggered", "barge_in"),
                    }))
                elif msg.get("type") == "ping":
                    await websocket.send_text(json.dumps({"type": "pong"}))
            except asyncio.TimeoutError:
                await websocket.send_text(json.dumps({"type": "ping"}))
            except Exception as exc:
                logger.debug("Audio WS receive error on case_id=%s: %s", case_id, exc)
                break
    except WebSocketDisconnect:
        logger.info("Audio WS disconnected: case_id=%s", case_id)
    finally:
        _unregister_socket(case_id, websocket)
