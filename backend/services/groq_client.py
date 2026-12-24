"""DEPRECATED (Phase 2): Compatibility shim delegating to ``backend.llm.client``.

All new and existing callers should import ``complete`` / ``complete_json``
from ``backend.llm.client`` directly.
"""
from __future__ import annotations

import logging
import warnings
from typing import Any

from backend.llm.client import complete, complete_json

logger = logging.getLogger("nova.groq")


async def chat(system_prompt: str, user_prompt: str, timeout: float = 12.0) -> str:
    """DEPRECATED: Delegates to ``backend.llm.client.complete(provider='groq')``."""
    warnings.warn(
        "backend.services.groq_client.chat is deprecated; use backend.llm.client.complete().",
        DeprecationWarning,
        stacklevel=2,
    )
    return await complete(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_format="text",
        timeout_seconds=timeout,
        provider="groq",
    )


async def chat_json(system_prompt: str, user_prompt: str, timeout: float = 15.0) -> dict[str, Any]:
    """DEPRECATED: Delegates to ``backend.llm.client.complete_json(provider='groq')``."""
    warnings.warn(
        "backend.services.groq_client.chat_json is deprecated; use backend.llm.client.complete_json().",
        DeprecationWarning,
        stacklevel=2,
    )
    return await complete_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        timeout_seconds=timeout,
        provider="groq",
    )
