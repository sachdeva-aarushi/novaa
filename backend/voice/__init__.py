"""backend.voice package — NOVA Unified Voice Layer (Gnani.ai Only).

Exports:
- GnaniSTTClient / GnaniTTSClient (canonical speech provider)
- Local ASR energy check helper
- VoiceCopilot intelligence engine
- VoicePipelineManager streaming orchestrator
- Voice data contracts (models, events, sessions)
"""

from backend.voice.asr_client import (
    get_model,
    has_speech_energy,
    transcribe_stream,
    transcribe_utterance,
)
from backend.voice.copilot import VoiceCopilot
from backend.voice.gnani_client import (
    GnaniClientError,
    GnaniSTTClient,
    GnaniTTSClient,
    cancel_synthesis,
    get_gnani_stt,
    get_gnani_tts,
    synthesize_stream,
)
from backend.voice.models import (
    TranscriptSegment,
    VoiceEventType,
    VoiceResponse,
    VoiceSessionContext,
    VoiceStreamEvent,
)
from backend.voice.pipeline import VoicePipelineManager

__all__ = [
    # Gnani (Single Speech Provider) STT & TTS
    "GnaniClientError",
    "GnaniTTSClient",
    "GnaniSTTClient",
    "get_gnani_tts",
    "get_gnani_stt",
    "cancel_synthesis",
    "synthesize_stream",
    # Local VAD / ASR helper
    "get_model",
    "has_speech_energy",
    "transcribe_stream",
    "transcribe_utterance",
    # Data Contracts
    "TranscriptSegment",
    "VoiceEventType",
    "VoiceResponse",
    "VoiceSessionContext",
    "VoiceStreamEvent",
    # Intelligence & Pipeline
    "VoiceCopilot",
    "VoicePipelineManager",
]
