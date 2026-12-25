"""DEPRECATED: Google Gemini has been disabled.

This compatibility shim delegates to ``backend.llm.client`` using ``groq`` (primary).
All callers should migrate directly to ``backend.llm.client.complete_json(provider='groq')``.
"""
from __future__ import annotations

import json
import logging
import warnings

from backend.llm.client import LLMClientError, complete

logger = logging.getLogger("nova.gemini")


async def classify(system_prompt: str, reading: dict) -> tuple[dict, str]:
    """DEPRECATED: Delegates to ``backend.llm.client.complete(provider='groq')``."""
    warnings.warn(
        "backend.services.gemini_client.classify is deprecated (Gemini removed); use backend.llm.client.complete_json(provider='groq').",
        DeprecationWarning,
        stacklevel=2,
    )
    try:
        raw = await complete(
            system_prompt=system_prompt,
            user_prompt=json.dumps(reading, indent=2),
            response_format="json",
            timeout_seconds=15.0,
            provider="groq",
        )
    except LLMClientError as exc:
        logger.warning("classify failed via unified gateway (groq): %s", exc)
        return {"flagged": False, "reason": str(exc), "confidence": 0.0}, ""

    try:
        return json.loads(raw), raw
    except json.JSONDecodeError:
        return {"flagged": False, "reason": "JSON decode error", "confidence": 0.0}, raw
