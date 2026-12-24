"""backend/services/groq_client.py — High-Performance Groq LLM Client with Multi-Model Fallback."""
from __future__ import annotations

import logging
import os
import json
import httpx
from typing import Any, Dict, List, Optional

from backend.config import get_settings

logger = logging.getLogger("nova.groq")

# Verified active Groq candidate models
DEFAULT_CANDIDATE_MODELS = [
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-120b",
    "groq/compound",
    "openai/gpt-oss-20b",
]

def _get_candidate_models() -> List[str]:
    try:
        s = get_settings()
        configured = getattr(s, "GROQ_MODEL", None) or getattr(s, "LLM_MODEL", None)
    except Exception:
        configured = None
    if not configured:
        configured = os.getenv("GROQ_MODEL") or os.getenv("LLM_MODEL") or "openai/gpt-oss-120b"
    models = [configured] + DEFAULT_CANDIDATE_MODELS
    # Deduplicate preserving order
    return list(dict.fromkeys(models))


def _get_api_key() -> str:
    key = ""
    try:
        s = get_settings()
        key = getattr(s, "GROQ_API_KEY", "") or getattr(s, "LLM_API_KEY", "")
    except Exception:
        pass
    if not key:
        key = os.getenv("GROQ_API_KEY") or os.getenv("LLM_API_KEY") or ""
    key = str(key).strip()
    if not key:
        raise RuntimeError("GROQ_API_KEY not configured in environment or settings.")
    return key


def _get_base_url() -> str:
    try:
        s = get_settings()
        url = getattr(s, "GROQ_API_BASE_URL", "")
        if url:
            return url.rstrip("/")
    except Exception:
        pass
    return (os.getenv("GROQ_API_BASE_URL") or "https://api.groq.com/openai/v1").rstrip("/")


async def chat(system_prompt: str, user_prompt: str, timeout: float = 12.0) -> str:
    """
    Calls Groq API with system and user prompt with automatic multi-model failover.
    Returns plain text or raises error if all candidates fail.
    """
    api_key = _get_api_key()
    url = f"{_get_base_url()}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NOVA-Industrial/1.0",
    }
    
    candidate_models = _get_candidate_models()
    last_err: Optional[Exception] = None

    async with httpx.AsyncClient(timeout=timeout) as client:
        for model in candidate_models:
            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.2,
                "max_tokens": 1000,
            }
            try:
                resp = await client.post(url, json=payload, headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    content = data.get("choices", [])[0].get("message", {}).get("content", "").strip()
                    if content:
                        logger.info(f"Groq chat completion success using model: {model}")
                        return content
                elif resp.status_code == 429:
                    logger.warning(f"Groq model {model} rate limited (429), trying next candidate...")
                    continue
                else:
                    logger.warning(f"Groq model {model} returned {resp.status_code}: {resp.text[:120]}")
                    continue
            except Exception as exc:
                logger.warning(f"Groq model {model} request failed: {exc}")
                last_err = exc
                continue

    # Fallback to NVIDIA if available in environment
    nvidia_key = os.getenv("NVIDIA_API_KEY")
    if nvidia_key:
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    "https://integrate.api.nvidia.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {nvidia_key}", "Content-Type": "application/json"},
                    json={
                        "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        "max_tokens": 1000,
                        "temperature": 0.2,
                    },
                )
                if resp.status_code == 200:
                    content = resp.json().get("choices", [])[0].get("message", {}).get("content", "").strip()
                    if content:
                        logger.info("NVIDIA fallback chat completion success")
                        return content
        except Exception as n_err:
            logger.warning("NVIDIA fallback failed: %s", n_err)

    raise RuntimeError(f"All LLM providers failed. Last error: {last_err}")


def _extract_json_dict(text: str) -> Optional[Dict[str, Any]]:
    """Extract JSON object from text response cleanly."""
    import re
    text = text.strip()
    # If wrapped in markdown ```json ... ```
    if "```" in text:
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except Exception:
                pass
    # Try finding outermost braces
    match = re.search(r"(\{.*\})", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except Exception:
            pass
    try:
        return json.loads(text)
    except Exception:
        return None


async def chat_json(system_prompt: str, user_prompt: str, timeout: float = 14.0) -> Dict[str, Any]:
    """
    Calls Groq API requesting JSON format with automatic multi-model failover.
    Gracefully handles JSON mode 400 fallbacks and extracts clean JSON.
    """
    api_key = _get_api_key()
    url = f"{_get_base_url()}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NOVA-Industrial/1.0",
    }
    
    candidate_models = _get_candidate_models()
    last_err: Optional[Exception] = None

    async with httpx.AsyncClient(timeout=timeout) as client:
        for model in candidate_models:
            # 1. Try with response_format json_object
            for use_json_mode in (True, False):
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt + "\nCRITICAL: Respond ONLY with a valid JSON object matching the requested schema. Do NOT include any markdown code blocks or text outside the JSON."},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.2,
                    "max_tokens": 1200,
                }
                if use_json_mode:
                    payload["response_format"] = {"type": "json_object"}
                
                try:
                    resp = await client.post(url, json=payload, headers=headers)
                    if resp.status_code == 200:
                        data = resp.json()
                        text_response = data.get("choices", [])[0].get("message", {}).get("content", "{}").strip()
                        parsed = _extract_json_dict(text_response)
                        if parsed and isinstance(parsed, dict):
                            logger.info(f"Groq chat_json success using model: {model} (json_mode={use_json_mode})")
                            return parsed
                    elif resp.status_code == 429:
                        logger.warning(f"Groq model {model} rate limited (429), trying next candidate...")
                        break  # Break out to next model
                    elif resp.status_code == 400 and use_json_mode:
                        # Retry this model without response_format
                        logger.debug(f"Groq model {model} 400 on json_mode, retrying without format flag...")
                        continue
                    else:
                        logger.warning(f"Groq model {model} returned {resp.status_code}: {resp.text[:120]}")
                        break
                except Exception as exc:
                    logger.warning(f"Groq model {model} request failed: {exc}")
                    last_err = exc
                    break

    # Fallback to NVIDIA if available
    nvidia_key = os.getenv("NVIDIA_API_KEY")
    if nvidia_key:
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    "https://integrate.api.nvidia.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {nvidia_key}", "Content-Type": "application/json"},
                    json={
                        "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
                        "messages": [
                            {"role": "system", "content": system_prompt + "\nCRITICAL: Return ONLY a valid JSON object matching the schema."},
                            {"role": "user", "content": user_prompt},
                        ],
                        "max_tokens": 1200,
                        "temperature": 0.2,
                    },
                )
                if resp.status_code == 200:
                    text_response = resp.json().get("choices", [])[0].get("message", {}).get("content", "{}").strip()
                    parsed = _extract_json_dict(text_response)
                    if parsed and isinstance(parsed, dict):
                        logger.info("NVIDIA fallback chat_json success")
                        return parsed
        except Exception as n_err:
            logger.warning("NVIDIA fallback chat_json failed: %s", n_err)

    raise RuntimeError(f"All LLM providers failed for chat_json. Last error: {last_err}")

