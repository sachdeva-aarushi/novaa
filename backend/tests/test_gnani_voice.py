"""
backend/tests/test_gnani_voice.py — Unit tests for Gnani.ai STT & TTS clients.
"""

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from backend.voice.gnani_client import (
    GnaniClientError,
    GnaniSTTClient,
    GnaniTTSClient,
    cancel_synthesis,
    get_gnani_stt,
    get_gnani_tts,
    pcm_to_wav,
    synthesize_stream,
)


def test_pcm_to_wav_header_generation():
    """Verify raw PCM bytes are properly encapsulated with standard RIFF WAV header."""
    raw_pcm = b"\x00\x01\x00\x02" * 100
    wav_bytes = pcm_to_wav(raw_pcm, sample_rate=16000, channels=1, sample_width=2)
    assert wav_bytes.startswith(b"RIFF")
    assert b"WAVE" in wav_bytes[:16]
    # Existing WAV should not be double-wrapped
    assert pcm_to_wav(wav_bytes) == wav_bytes


def test_gnani_clients_configuration():
    """Verify is_configured detects valid vach_ keys."""
    tts_unconfigured = GnaniTTSClient(api_key="")
    assert not tts_unconfigured.is_configured

    tts_configured = GnaniTTSClient(api_key="vach_1ytE2CY5X2EsMQAAWNmI2DlwQP9OOE6zGjTEokoqPLZpHFlqHkDbvMjAfqabQhV4xkapZqjWG84VOT4uzOIswF32ybi93zvy_4fe576efb4b280211e6ba67a8335cedf")
    assert tts_configured.is_configured
    assert tts_configured.voice == "Kaveri"
    assert tts_configured.model == "timbre-v2.5"

    stt_configured = GnaniSTTClient(api_key="vach_1ytE2CY5X2EsMQAAWNmI2DlwQP9OOE6zGjTEokoqPLZpHFlqHkDbvMjAfqabQhV4xkapZqjWG84VOT4uzOIswF32ybi93zvy_4fe576efb4b280211e6ba67a8335cedf")
    assert stt_configured.is_configured
    assert stt_configured.language_code == "en-IN"


@pytest.mark.asyncio
async def test_gnani_tts_synthesize_stream_mock():
    """Test synthesize_stream yields chunks and handles cancellation."""
    tts = GnaniTTSClient(api_key="vach_test_key_with_sufficient_length_for_validation")
    fake_wav = b"RIFF" + b"\x00" * 10000

    with patch.object(tts, "synthesize_audio", AsyncMock(return_value=fake_wav)):
        chunks = []
        async for chunk in tts.synthesize_stream("Test speech"):
            chunks.append(chunk)

        assert len(chunks) >= 2
        assert b"".join(chunks) == fake_wav


@pytest.mark.asyncio
async def test_gnani_tts_cancellation():
    """Test cancel_synthesis halts stream generation."""
    tts = GnaniTTSClient(api_key="vach_test_key_with_sufficient_length_for_validation")
    fake_wav = b"RIFF" + b"\x00" * 40000

    with patch.object(tts, "synthesize_audio", AsyncMock(return_value=fake_wav)):
        chunks = []
        async for chunk in tts.synthesize_stream("Long test speech"):
            chunks.append(chunk)
            await cancel_synthesis()

        # Should have stopped after first or second chunk due to cancellation
        assert len(chunks) < (len(fake_wav) // 4096)


@pytest.mark.asyncio
async def test_gnani_live_roundtrip():
    """Live roundtrip verification against Gnani.ai sponsor API."""
    tts = get_gnani_tts()
    stt = get_gnani_stt()

    if not tts.is_configured or not stt.is_configured:
        pytest.skip("Gnani API key not configured")

    # 1. Synthesize audio
    audio_wav = await tts.synthesize_audio("Safety valve 101 operational.")
    assert len(audio_wav) > 1000
    assert audio_wav.startswith(b"RIFF")

    # 2. Transcribe synthesized audio
    seg = await stt.transcribe_audio_bytes(audio_wav)
    assert seg.text
    assert seg.confidence > 0.0
