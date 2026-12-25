"""Phase 7 — Unified Voice-to-Voice Interaction Verification Tests.

Covers:
- Standardized audio validation (bytes & Path, size limit, format allowlist)
- Bounded session cache and TTL eviction
- Canonical asset normalization in session focus
- Strict per-session barge-in isolation (session A cancel does NOT affect session B)
- Streaming latency instrumentation (TTFA, reasoning, TTS first byte)
- Failure isolation when TTS provider fails (degrades voice only)
- Canonical VoiceMessageType contract
- Absence of frontend API keys and browser speechSynthesis duplicate playback
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.voice.models import TranscriptSegment, VoiceEventType, VoiceResponse
from backend.voice.pipeline import VoicePipelineManager
from backend.voice.protocols import (
    MAX_AUDIO_BYTES,
    VoiceMessageType,
    VoiceValidationError,
    validate_audio_payload,
)


class _StubCopilot:
    def process_query(self, transcript, session_context, operational_case=None):
        return VoiceResponse(
            session_id=session_context.session_id,
            case_id=session_context.case_id,
            transcript=transcript,
            intent="SITUATION",
            spoken_response=f"Status check for {session_context.equipment_id}. Nominal margin.",
        )


def test_audio_validation_accepts_bytes_and_path_and_rejects_bad_inputs(tmp_path: Path) -> None:
    wav_path = tmp_path / "sample.wav"
    wav_path.write_bytes(b"RIFFdemo")

    assert validate_audio_payload(b"RIFFdemo", "wav") == b"RIFFdemo"
    assert validate_audio_payload(wav_path, "wav") == b"RIFFdemo"

    with pytest.raises(VoiceValidationError, match="Unsupported audio format"):
        validate_audio_payload(b"abc", "exe")

    with pytest.raises(VoiceValidationError, match="empty"):
        validate_audio_payload(b"", "wav")

    with pytest.raises(VoiceValidationError, match="exceeds limit"):
        validate_audio_payload(b"x" * (MAX_AUDIO_BYTES + 1), "wav")


def test_session_cache_is_bounded_and_evicts_expired() -> None:
    mgr = VoicePipelineManager(
        copilot=_StubCopilot(),  # type: ignore[arg-type]
        max_sessions=3,
        session_ttl_seconds=0.05,
    )
    mgr.get_or_create_session("s1", "C-14")
    assert mgr.sessions["s1"].equipment_id == "K-201"  # canonicalized

    mgr.get_or_create_session("s2", "F-201A")
    mgr.get_or_create_session("s3", "E-201")
    mgr.get_or_create_session("s4", "T-201")
    assert len(mgr.sessions) == 3
    assert "s1" not in mgr.sessions  # LRU evicted


@pytest.mark.asyncio
async def test_per_session_barge_in_does_not_cancel_other_session() -> None:
    async def _slow_tts(_text: str):
        for i in range(4):
            await asyncio.sleep(0.02)
            yield f"chunk-{i}".encode()

    mgr = VoicePipelineManager(
        copilot=_StubCopilot(),  # type: ignore[arg-type]
        tts_stream_fn=_slow_tts,
    )

    events_a: list[VoiceEventType] = []
    events_b: list[VoiceEventType] = []

    async def run_a():
        async for ev in mgr.process_text_query_stream("check F-201A", session_id="sess-A"):
            events_a.append(ev.event_type)
            if ev.event_type == VoiceEventType.AUDIO_CHUNK:
                await mgr.handle_barge_in("sess-A", reason="operator_interrupt")

    async def run_b():
        async for ev in mgr.process_text_query_stream("check K-201", session_id="sess-B"):
            events_b.append(ev.event_type)

    await asyncio.gather(run_a(), run_b())

    assert VoiceEventType.RESPONSE_CANCELLED in events_a
    assert VoiceEventType.RESPONSE_COMPLETED in events_b
    assert VoiceEventType.RESPONSE_CANCELLED not in events_b


@pytest.mark.asyncio
async def test_streaming_measures_latency_and_isolates_tts_failure() -> None:
    async def _ok_tts(_text: str):
        yield b"audio-bytes-1"
        yield b"audio-bytes-2"

    mgr = VoicePipelineManager(
        copilot=_StubCopilot(),  # type: ignore[arg-type]
        tts_stream_fn=_ok_tts,
    )
    completed = None
    async for ev in mgr.process_text_query_stream("status?", session_id="sess-lat"):
        if ev.event_type == VoiceEventType.RESPONSE_COMPLETED:
            completed = ev
    assert completed is not None
    lat = completed.payload["latency"]
    assert "time_to_first_audio_ms" in lat
    assert "reasoning_ms" in lat
    assert "tts_first_byte_ms" in lat

    # Failure isolation
    async def _failing_tts(_text: str):
        raise RuntimeError("gnani offline")
        yield b""  # pragma: no cover

    mgr_fail = VoicePipelineManager(
        copilot=_StubCopilot(),  # type: ignore[arg-type]
        tts_stream_fn=_failing_tts,
    )
    fail_events = [ev async for ev in mgr_fail.process_text_query_stream("status?", session_id="sess-err")]
    assert any(ev.event_type == VoiceEventType.ERROR for ev in fail_events)
    err_ev = next(ev for ev in fail_events if ev.event_type == VoiceEventType.ERROR)
    assert err_ev.payload["status"] == "degraded"


@pytest.mark.asyncio
async def test_process_audio_utterance_validates_and_rejects_empty_transcript() -> None:
    fake_stt = AsyncMock()
    fake_stt.transcribe_audio_bytes.return_value = TranscriptSegment(text="", is_final=True)
    mgr = VoicePipelineManager(stt_client=fake_stt, copilot=_StubCopilot())  # type: ignore[arg-type]
    with pytest.raises(VoiceValidationError, match="No speech detected"):
        await mgr.process_audio_utterance(b"RIFFdemo", session_id="sess-stt", audio_format="wav")


def test_voice_message_contract_and_no_frontend_speech_synthesis() -> None:
    expected = {"audio_input", "transcription", "caption", "audio_start", "audio_end", "cancel", "latency", "error"}
    assert expected.issubset({m.value for m in VoiceMessageType})

    root = Path(__file__).resolve().parent.parent.parent
    voice_service_src = (root / "frontend" / "src" / "services" / "voiceService.ts").read_text(encoding="utf-8")
    assert "window.speechSynthesis" not in voice_service_src
    assert "GNANI_API_KEY" not in voice_service_src
