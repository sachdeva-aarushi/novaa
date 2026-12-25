"""backend/voice/protocols.py — Standardized STT/TTS Provider Protocols & Security Guards.

Single source of truth for:
  - STTProvider protocol (accepts ``bytes | Path``)
  - TTSProvider protocol (streaming + per-session cancellation)
  - Audio payload size & format validation
  - Canonical voice WebSocket message types
"""
from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import AsyncIterator, Protocol, Union, runtime_checkable

from backend.voice.models import TranscriptSegment

AudioInput = Union[bytes, Path]

# Security limits (never log raw audio bytes)
MAX_AUDIO_BYTES: int = 10 * 1024 * 1024  # 10 MB hard cap per utterance
ALLOWED_AUDIO_FORMATS: frozenset[str] = frozenset({
    "wav",
    "pcm",
    "mp3",
    "webm",
    "ogg",
    "flac",
    "m4a",
})


class VoiceValidationError(ValueError):
    """Raised when an audio payload fails size or format validation."""


class VoiceMessageType(str, Enum):
    """Canonical WebSocket message vocabulary shared by backend and frontend."""

    AUDIO_INPUT = "audio_input"
    TRANSCRIPTION = "transcription"
    CAPTION = "caption"
    AUDIO_START = "audio_start"
    AUDIO_END = "audio_end"
    CANCEL = "cancel"
    LATENCY = "latency"
    ERROR = "error"
    PING = "ping"
    PONG = "pong"


def validate_audio_payload(
    audio: AudioInput,
    audio_format: str = "wav",
    max_bytes: int = MAX_AUDIO_BYTES,
) -> bytes:
    """Validate audio format and size limit and return raw bytes.

    Accepts either raw ``bytes`` or a filesystem ``Path``.
    """
    fmt = audio_format.strip().lower().lstrip(".")
    if fmt not in ALLOWED_AUDIO_FORMATS:
        raise VoiceValidationError(
            f"Unsupported audio format '{audio_format}'. Allowed: {sorted(ALLOWED_AUDIO_FORMATS)}"
        )

    if isinstance(audio, Path):
        if not audio.exists() or not audio.is_file():
            raise VoiceValidationError(f"Audio file not found: {audio.name}")
        size = audio.stat().st_size
        if size == 0:
            raise VoiceValidationError("Audio payload is empty")
        if size > max_bytes:
            raise VoiceValidationError(
                f"Audio payload size {size} bytes exceeds limit of {max_bytes} bytes"
            )
        return audio.read_bytes()

    if not isinstance(audio, (bytes, bytearray)):
        raise VoiceValidationError(f"Unsupported audio input type: {type(audio).__name__}")
    raw = bytes(audio)
    if len(raw) == 0:
        raise VoiceValidationError("Audio payload is empty")
    if len(raw) > max_bytes:
        raise VoiceValidationError(
            f"Audio payload size {len(raw)} bytes exceeds limit of {max_bytes} bytes"
        )
    return raw


@runtime_checkable
class STTProvider(Protocol):
    """Standardized Speech-to-Text provider protocol."""

    async def transcribe(
        self,
        audio: AudioInput,
        *,
        audio_format: str = "wav",
        timeout_seconds: float = 15.0,
    ) -> TranscriptSegment:
        ...


@runtime_checkable
class TTSProvider(Protocol):
    """Standardized Text-to-Speech provider protocol with per-session cancellation."""

    async def synthesize(self, text: str) -> bytes:
        ...

    def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        ...

    async def cancel(self, session_id: str) -> None:
        ...
