"""backend/voice/pipeline.py — Real-Time Voice Pipeline, Per-Session Barge-In & Latency Orchestrator.

Orchestrates the single canonical Gnani.ai voice loop:
  Audio (bytes | Path) -> Security Validation -> Gnani STT -> VoiceCopilot -> Gnani TTS Stream

Phase 7 guarantees:
  - Bounded session cache & latency cache with TTL eviction
  - Strict per-session barge-in cancellation (one session never interrupts another)
  - Audio format & size limits (never logs raw audio bytes)
  - Explicit failure isolation (provider errors degrade voice only)
  - Canonical asset reference resolution via normalize_asset_id()
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, Optional

from backend.config_reference_plant import normalize_asset_id
from backend.operational_context.models import OperationalCase
from backend.voice.asr_client import has_speech_energy
from backend.voice.copilot import VoiceCopilot
from backend.voice.gnani_client import GnaniSTTClient, synthesize_stream
from backend.voice.models import (
    TranscriptSegment,
    VoiceEventType,
    VoiceResponse,
    VoiceSessionContext,
    VoiceStreamEvent,
)
from backend.voice.protocols import (
    AudioInput,
    MAX_AUDIO_BYTES,
    VoiceValidationError,
    validate_audio_payload,
)

logger = logging.getLogger("nova.voice.pipeline")

DEFAULT_MAX_SESSIONS = 200
DEFAULT_SESSION_TTL_S = 1800.0  # 30 minutes


class VoicePipelineManager:
    """Orchestrates real-time audio streams with strict per-session isolation."""

    def __init__(
        self,
        stt_client: Optional[GnaniSTTClient] = None,
        copilot: Optional[VoiceCopilot] = None,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        session_ttl_seconds: float = DEFAULT_SESSION_TTL_S,
        tts_stream_fn: Optional[Any] = None,
    ) -> None:
        self.stt_client = stt_client or GnaniSTTClient()
        self.copilot = copilot or VoiceCopilot()
        self._tts_stream_fn = tts_stream_fn or synthesize_stream
        self.max_sessions = max_sessions
        self.session_ttl_seconds = session_ttl_seconds

        # Bounded LRU + TTL session store
        self.sessions: OrderedDict[str, VoiceSessionContext] = OrderedDict()
        self._session_last_access: Dict[str, float] = {}

        # Per-session cancellation primitives (never shared across sessions)
        self._active_tasks: Dict[str, asyncio.Task[Any]] = {}
        self._active_tts_cancellation_events: Dict[str, asyncio.Event] = {}

        # Bounded latency records: session_id -> {metric: value_s}
        self.latency_records: OrderedDict[str, Dict[str, float]] = OrderedDict()

    # -----------------------------------------------------------------------
    # Session Lifecycle (Bounded + TTL)
    # -----------------------------------------------------------------------

    def _evict_expired_and_overflow(self, now_mono: float) -> None:
        expired = [
            sid
            for sid, last_ts in self._session_last_access.items()
            if (now_mono - last_ts) > self.session_ttl_seconds
        ]
        for sid in expired:
            self._drop_session(sid)

        while len(self.sessions) > self.max_sessions:
            oldest_sid, _ = self.sessions.popitem(last=False)
            self._drop_session(oldest_sid)

    def _drop_session(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)
        self._session_last_access.pop(session_id, None)
        self.latency_records.pop(session_id, None)
        self._active_tts_cancellation_events.pop(session_id, None)
        task = self._active_tasks.pop(session_id, None)
        if task and not task.done():
            task.cancel()

    def get_or_create_session(
        self,
        session_id: Optional[str] = None,
        equipment_id: str = "F-201A",
    ) -> VoiceSessionContext:
        """Retrieve an active session or create a bounded canonical session."""
        now_mono = time.monotonic()
        self._evict_expired_and_overflow(now_mono)

        canonical_asset = normalize_asset_id(equipment_id)
        if session_id and session_id in self.sessions:
            self.sessions.move_to_end(session_id)
            self._session_last_access[session_id] = now_mono
            return self.sessions[session_id]

        new_session = VoiceSessionContext(equipment_id=canonical_asset)
        if session_id:
            new_session.session_id = session_id
        self.sessions[new_session.session_id] = new_session
        self._session_last_access[new_session.session_id] = now_mono
        self.latency_records[new_session.session_id] = {}
        self._evict_expired_and_overflow(now_mono)
        return new_session

    def get_pipeline_stats(self) -> Dict[str, Any]:
        return {
            "active_sessions": len(self.sessions),
            "max_sessions": self.max_sessions,
            "session_ttl_seconds": self.session_ttl_seconds,
            "active_tts_streams": len(self._active_tts_cancellation_events),
            "tracked_latency_sessions": len(self.latency_records),
        }

    # -----------------------------------------------------------------------
    # Latency Instrumentation
    # -----------------------------------------------------------------------

    def mark_latency(self, session_id: str, marker_name: str) -> None:
        if session_id not in self.latency_records:
            self.latency_records[session_id] = {}
        self.latency_records[session_id][marker_name] = time.perf_counter()
        self.latency_records.move_to_end(session_id)
        while len(self.latency_records) > self.max_sessions:
            self.latency_records.popitem(last=False)

    def get_latency_metric(
        self, session_id: str, start_marker: str, end_marker: str
    ) -> Optional[float]:
        records = self.latency_records.get(session_id, {})
        t0 = records.get(start_marker)
        t1 = records.get(end_marker)
        if t0 is not None and t1 is not None:
            return round((t1 - t0) * 1000, 2)
        return None

    # -----------------------------------------------------------------------
    # Per-Session Barge-In & Cancellation
    # -----------------------------------------------------------------------

    async def handle_barge_in(
        self,
        session_id: str,
        reason: str = "operator_speech_detected",
    ) -> VoiceStreamEvent:
        """Cancel ONLY the target session's active generation and TTS stream."""
        logger.info("Barge-in triggered for session=%s reason=%s", session_id, reason)
        session = self.get_or_create_session(session_id)
        session.is_speaking = False
        session.is_interrupted = True

        # Cancel ONLY this session's task and TTS event
        task = self._active_tasks.pop(session_id, None)
        if task and not task.done():
            task.cancel()

        cancel_ev = self._active_tts_cancellation_events.get(session_id)
        if cancel_ev is not None:
            cancel_ev.set()

        return VoiceStreamEvent(
            event_type=VoiceEventType.BARGE_IN,
            session_id=session_id,
            case_id=session.case_id,
            payload={
                "reason": reason,
                "interrupted_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    def detect_speech_interruption(
        self, audio_chunk: bytes, session_id: str, threshold: float = 500.0
    ) -> bool:
        session = self.get_or_create_session(session_id)
        if session.is_speaking and has_speech_energy(audio_chunk, threshold=threshold):
            task = asyncio.create_task(
                self.handle_barge_in(session_id, reason="vad_energy_detected"),
                name=f"barge_in_{session_id}",
            )
            self._active_tasks[session_id] = task
            return True
        return False

    # -----------------------------------------------------------------------
    # Core Streaming Pipeline
    # -----------------------------------------------------------------------

    async def process_text_query_stream(
        self,
        transcript: str,
        session_id: Optional[str] = None,
        operational_case: Optional[OperationalCase] = None,
    ) -> AsyncIterator[VoiceStreamEvent]:
        """Process a finalized text transcript into streaming events with failure isolation."""
        session = self.get_or_create_session(session_id)
        sess_id = session.session_id
        session.is_interrupted = False

        self.mark_latency(sess_id, "query_received")
        yield VoiceStreamEvent(
            event_type=VoiceEventType.TRANSCRIPT_FINAL,
            session_id=sess_id,
            case_id=session.case_id,
            payload={"text": transcript, "asset_id": session.equipment_id},
        )

        # 1. Grounded reasoning
        self.mark_latency(sess_id, "reasoning_started")
        yield VoiceStreamEvent(
            event_type=VoiceEventType.THINKING_STARTED,
            session_id=sess_id,
            case_id=session.case_id,
            payload={"query": transcript},
        )

        response: VoiceResponse = self.copilot.process_query(
            transcript=transcript,
            session_context=session,
            operational_case=operational_case,
        )
        self.mark_latency(sess_id, "reasoning_completed")

        yield VoiceStreamEvent(
            event_type=VoiceEventType.RESPONSE_STARTED,
            session_id=sess_id,
            case_id=response.case_id,
            payload={"response_id": response.response_id, "intent": response.intent},
        )

        # 2. Stream text deltas
        spoken_text = response.spoken_response
        words = spoken_text.split()
        for i in range(0, len(words), 3):
            delta = " ".join(words[i : i + 3]) + " "
            yield VoiceStreamEvent(
                event_type=VoiceEventType.RESPONSE_TEXT_DELTA,
                session_id=sess_id,
                case_id=response.case_id,
                payload={"delta": delta},
            )
            await asyncio.sleep(0)

        # 3. Per-session streaming TTS with failure isolation
        self.mark_latency(sess_id, "tts_started")
        first_audio = False
        cancel_event = asyncio.Event()
        self._active_tts_cancellation_events[sess_id] = cancel_event
        session.is_speaking = True

        try:
            yield VoiceStreamEvent(
                event_type=VoiceEventType.AUDIO_STARTED,
                session_id=sess_id,
                case_id=response.case_id,
                payload={"text": spoken_text},
            )

            async for audio_chunk in self._tts_stream_fn(spoken_text):
                if cancel_event.is_set() or session.is_interrupted:
                    logger.info("TTS stream cancelled for session=%s", sess_id)
                    yield VoiceStreamEvent(
                        event_type=VoiceEventType.RESPONSE_CANCELLED,
                        session_id=sess_id,
                        case_id=response.case_id,
                        payload={"reason": "barge_in"},
                    )
                    return

                if not first_audio:
                    self.mark_latency(sess_id, "first_audio_byte")
                    first_audio = True

                yield VoiceStreamEvent(
                    event_type=VoiceEventType.AUDIO_CHUNK,
                    session_id=sess_id,
                    case_id=response.case_id,
                    payload={"audio_bytes_length": len(audio_chunk), "audio_chunk": audio_chunk},
                )

            self.mark_latency(sess_id, "tts_completed")
            ttfa = self.get_latency_metric(sess_id, "query_received", "first_audio_byte") or 0.0
            reason_lat = self.get_latency_metric(sess_id, "reasoning_started", "reasoning_completed") or 0.0
            tts_lat = self.get_latency_metric(sess_id, "tts_started", "first_audio_byte") or 0.0

            yield VoiceStreamEvent(
                event_type=VoiceEventType.RESPONSE_COMPLETED,
                session_id=sess_id,
                case_id=response.case_id,
                payload={
                    "response": response.model_dump(mode="json"),
                    "latency": {
                        "time_to_first_audio_ms": ttfa,
                        "reasoning_ms": reason_lat,
                        "tts_first_byte_ms": tts_lat,
                    },
                },
            )
        except Exception as exc:
            logger.warning("TTS failure isolated to session=%s: %s", sess_id, type(exc).__name__)
            yield VoiceStreamEvent(
                event_type=VoiceEventType.ERROR,
                session_id=sess_id,
                case_id=response.case_id,
                payload={
                    "status": "degraded",
                    "error": f"Voice synthesis unavailable: {type(exc).__name__}",
                },
            )
        finally:
            session.is_speaking = False
            self._active_tts_cancellation_events.pop(sess_id, None)

    async def process_audio_utterance(
        self,
        audio_input: AudioInput,
        session_id: Optional[str] = None,
        operational_case: Optional[OperationalCase] = None,
        audio_format: str = "wav",
        max_bytes: int = MAX_AUDIO_BYTES,
    ) -> VoiceResponse:
        """Validate audio payload, transcribe via Gnani STT, and answer via VoiceCopilot."""
        raw_audio = validate_audio_payload(audio_input, audio_format=audio_format, max_bytes=max_bytes)

        session = self.get_or_create_session(session_id)
        sess_id = session.session_id

        self.mark_latency(sess_id, "audio_received")
        stt_result: TranscriptSegment = await self.stt_client.transcribe_audio_bytes(raw_audio)
        self.mark_latency(sess_id, "stt_completed")

        transcript = (stt_result.text or "").strip()
        if not transcript:
            raise VoiceValidationError("No speech detected in audio payload")

        return self.copilot.process_query(
            transcript=transcript,
            session_context=session,
            operational_case=operational_case,
        )
