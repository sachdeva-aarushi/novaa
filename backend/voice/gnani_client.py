"""
backend/voice/gnani_client.py — Official Gnani.ai Speech Platform Client (Hackathon Sponsor).

Provides:
- Gnani Timbre v2.5 low-latency Text-to-Speech (TTS) synthesis and chunked streaming
- Gnani Prisma v2.5 Speech-to-Text (STT) transcription with auto-WAV encapsulation
- Real-time client-side barge-in cancellation
- Seamless drop-in compatibility with the Voice Pipeline and HTTP audio endpoints
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import uuid
import wave
from typing import Any, AsyncIterator, Dict, Optional

import httpx

from backend.config import settings
from backend.voice.models import TranscriptSegment

logger = logging.getLogger("nova.voice.gnani")

AUDIO_FORMAT: str = "audio/wav"

# Global active response holder for client-side stream cancellation
_active_response: httpx.Response | None = None
_cancel_event: asyncio.Event = asyncio.Event()


class GnaniClientError(Exception):
    """Raised when Gnani TTS or STT API operations fail."""


def pcm_to_wav(pcm_bytes: bytes, sample_rate: int = 16000, channels: int = 1, sample_width: int = 2) -> bytes:
    """Ensure audio bytes have a valid RIFF WAV header for ffmpeg/Gnani ingestion."""
    if pcm_bytes.startswith(b"RIFF"):
        return pcm_bytes
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return out.getvalue()


class GnaniTTSClient:
    """
    Client for Gnani Timbre v2.5 Text-to-Speech API.
    Endpoint: https://api.vachana.ai/api/v1/tts/inference
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        voice: Optional[str] = None,
        model: Optional[str] = None,
        language: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else getattr(settings, "GNANI_API_KEY", "") or ""
        self.voice = voice or getattr(settings, "GNANI_TTS_VOICE", "Kaveri") or "Kaveri"
        self.model = model or getattr(settings, "GNANI_TTS_MODEL", "timbre-v2.5") or "timbre-v2.5"
        self.language = language or getattr(settings, "GNANI_LANGUAGE", "en-IN") or "en-IN"
        self.base_url = (base_url or getattr(settings, "GNANI_API_BASE_URL", "https://api.vachana.ai") or "https://api.vachana.ai").rstrip("/")

    @property
    def is_configured(self) -> bool:
        """True if a valid Gnani API key is present."""
        return bool(self.api_key and self.api_key.startswith("vach_") and len(self.api_key) > 20)

    async def synthesize_audio(self, text: str, voice: Optional[str] = None) -> bytes:
        """
        Synthesize full speech audio from text using Gnani Timbre v2.5.
        Returns raw RIFF WAV audio bytes.
        """
        if not text or not text.strip():
            return b""

        if not self.is_configured:
            logger.warning("Gnani API key not configured. Cannot synthesize TTS.")
            return b""

        url = f"{self.base_url}/api/v1/tts/inference"
        headers = {
            "X-API-Key-ID": self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NovaPetro/1.0",
        }
        payload = {
            "text": text.strip(),
            "voice": voice or self.voice,
            "model": self.model,
            "language": self.language,
            "speed": 1.0,
            "audio_config": {
                "sample_rate": 16000,
                "num_channels": 1,
                "sample_width": 2,
                "encoding": "linear_pcm",
                "container": "wav",
            },
        }

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code != 200:
                    err_msg = resp.text[:200]
                    logger.error("Gnani TTS inference failed (%d): %s", resp.status_code, err_msg)
                    raise GnaniClientError(f"Gnani TTS failed with status {resp.status_code}: {err_msg}")
                return resp.content
        except GnaniClientError:
            raise
        except Exception as exc:
            logger.error("Gnani TTS connection error: %s", exc)
            raise GnaniClientError(f"Gnani TTS request error: {exc}") from exc

    async def synthesize_stream(self, text: str, voice: Optional[str] = None) -> AsyncIterator[bytes]:
        """
        Stream synthesized audio chunks for low-latency playback.
        Chunks the synthesized WAV audio in 4KB fragments with barge-in cancellation support.
        """
        global _cancel_event
        _cancel_event.clear()

        audio_bytes = await self.synthesize_audio(text, voice=voice)
        if not audio_bytes:
            return

        chunk_size = 4096
        for i in range(0, len(audio_bytes), chunk_size):
            if _cancel_event.is_set():
                logger.info("Gnani TTS playback cancelled by operator barge-in.")
                break
            chunk = audio_bytes[i : i + chunk_size]
            yield chunk
            # Yield control to event loop so cancellation can be processed promptly
            await asyncio.sleep(0.005)

    async def health_check(self) -> Dict[str, Any]:
        """Perform a quick health check against Gnani TTS."""
        if not self.is_configured:
            return {"status": "unconfigured", "provider": "gnani", "model": self.model}
        try:
            data = await self.synthesize_audio("Check.")
            return {
                "status": "healthy" if data else "degraded",
                "provider": "gnani",
                "model": self.model,
                "voice": self.voice,
                "bytes_received": len(data),
            }
        except Exception as exc:
            return {"status": "unhealthy", "provider": "gnani", "error": str(exc)}


class GnaniSTTClient:
    """
    Client for Gnani Prisma v2.5 Speech-to-Text API.
    Endpoint: https://api.vachana.ai/stt/v3
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        language_code: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else getattr(settings, "GNANI_API_KEY", "") or ""
        self.language_code = language_code or getattr(settings, "GNANI_LANGUAGE", "en-IN") or "en-IN"
        self.base_url = (base_url or getattr(settings, "GNANI_API_BASE_URL", "https://api.vachana.ai") or "https://api.vachana.ai").rstrip("/")

    @property
    def is_configured(self) -> bool:
        """True if a valid Gnani API key is present."""
        return bool(self.api_key and self.api_key.startswith("vach_") and len(self.api_key) > 20)

    async def transcribe_audio_bytes(
        self,
        audio_bytes: bytes,
        content_type: str = "audio/wav",
        language_code: Optional[str] = None,
    ) -> TranscriptSegment:
        """
        Transcribe audio buffer via Gnani Prisma v2.5 REST API.
        Automatically wraps raw PCM in standard RIFF WAV header.
        """
        if not audio_bytes:
            return TranscriptSegment(text="", is_final=True, confidence=1.0)

        # 1. Fallback to local ASR if Gnani is not configured
        if not self.is_configured:
            from backend.voice.asr_client import transcribe_pcm_sync
            text = transcribe_pcm_sync(audio_bytes)
            return TranscriptSegment(text=text, is_final=True, confidence=0.85)

        # 2. Ensure audio is properly packaged as WAV
        wav_data = pcm_to_wav(audio_bytes)

        url = f"{self.base_url}/stt/v3"
        headers = {
            "X-API-Key-ID": self.api_key,
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NovaPetro/1.0",
        }
        lang = language_code or self.language_code

        files = {
            "audio_file": ("speech.wav", wav_data, "audio/wav"),
        }
        data = {
            "language_code": lang,
            "format": "transcribe",
        }

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, headers=headers, files=files, data=data)
                if resp.status_code == 200:
                    payload = resp.json()
                    transcript = payload.get("transcript", "").strip()
                    processing_time = payload.get("processing_time", 0.0)
                    logger.info(
                        "Gnani STT success: '%s' (time=%.3fs)", transcript, processing_time
                    )
                    return TranscriptSegment(
                        text=transcript,
                        is_final=True,
                        confidence=0.98 if transcript else 1.0,
                    )
                else:
                    logger.warning(
                        "Gnani STT returned code %d: %s", resp.status_code, resp.text[:200]
                    )
        except Exception as exc:
            logger.warning("Gnani STT request failed (%s), attempting local ASR fallback", exc)

        # Fallback to local faster-whisper if network error
        try:
            from backend.voice.asr_client import transcribe_pcm_sync
            text = transcribe_pcm_sync(audio_bytes)
            return TranscriptSegment(text=text, is_final=True, confidence=0.8)
        except Exception:
            return TranscriptSegment(text="", is_final=True, confidence=0.0)

    async def health_check(self) -> Dict[str, Any]:
        """Check Gnani STT readiness."""
        return {
            "status": "ready" if self.is_configured else "unconfigured",
            "provider": "gnani",
            "language": self.language_code,
        }


# ---------------------------------------------------------------------------
# Global Module-Level Functions (Drop-in compatibility with rime_client)
# ---------------------------------------------------------------------------

_default_tts_client: GnaniTTSClient | None = None
_default_stt_client: GnaniSTTClient | None = None


def get_gnani_tts() -> GnaniTTSClient:
    global _default_tts_client
    if _default_tts_client is None:
        _default_tts_client = GnaniTTSClient()
    return _default_tts_client


def get_gnani_stt() -> GnaniSTTClient:
    global _default_stt_client
    if _default_stt_client is None:
        _default_stt_client = GnaniSTTClient()
    return _default_stt_client


async def synthesize_stream(text: str, model: str | None = None) -> AsyncIterator[bytes]:
    """Module-level drop-in replacement for rime_client.synthesize_stream."""
    client = get_gnani_tts()
    async for chunk in client.synthesize_stream(text):
        yield chunk


async def cancel_synthesis() -> None:
    """Signal client-side cancellation for in-flight audio playback."""
    global _cancel_event
    _cancel_event.set()
    logger.info("Gnani TTS cancellation requested.")


async def health_check() -> Dict[str, Any]:
    """Health check for Gnani speech provider."""
    return await get_gnani_tts().health_check()
