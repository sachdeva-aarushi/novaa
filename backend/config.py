"""backend/config.py — Typed settings loader for VIGIL.

Uses pydantic-settings to load and validate every environment variable from
the ``.env`` file at repo root.  A single ``settings`` instance is exported
at module level and loaded once at import time.

Variable names and defaults mirror ``.env.example``.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_INLINE_COMMENT_RE = re.compile(r"\s+#.*$")


class Settings(BaseSettings):
    """All VIGIL/NOVA configuration, loaded from environment / ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── App ────────────────────────────────────────────────────────────────
    APP_ENV: str = "development"
    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    FRONTEND_ORIGIN: str = "http://localhost:5173"
    VITE_ORIGIN: str = ""
    ALLOWED_ORIGINS: str = ""
    SESSION_SECRET: str = ""
    ENABLE_DEBUG_TRANSPORT: bool = False
    ENABLE_PREWARM_EMBEDDINGS: bool = False

    # ── LLM ────────────────────────────────────────────────────────────────
    LLM_PROVIDER: Literal["ollama", "openai", "anthropic", "google", "groq", "nvidia"] = "ollama"
    LLM_MODEL: str = "llama3.1:8b"
    LLM_API_KEY: str = ""
    LLM_API_BASE_URL: str = ""
    OLLAMA_HOST: str = "http://localhost:11434"

    # ── AI Brain (Groq, NVIDIA, Gemini) ────────────────────────────────────
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_API_BASE_URL: str = "https://api.groq.com/openai/v1"
    NVIDIA_API_KEY: str = ""
    NVIDIA_MODEL: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    NVIDIA_API_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-1.5-flash"

    # ── Embeddings & Reranking ─────────────────────────────────────────────
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    RERANKER_MODEL: str = "BAAI/bge-reranker-base"

    # ── ASR & STT ───────────────────────────────────────────────────────────
    ASR_MODEL: str = "small.en"
    STT_PROVIDER: str = "gnani"
    GNANI_API_KEY: str = ""
    GNANI_TTS_VOICE: str = "Kaveri"
    GNANI_TTS_MODEL: str = "timbre-v2.5"
    GNANI_STT_MODEL: str = "gnani-prisma-v2.5"
    GNANI_LANGUAGE: str = "en-IN"
    GNANI_API_BASE_URL: str = "https://api.vachana.ai"

    DEEPGRAM_API_KEY: str = ""
    DEEPGRAM_MODEL: str = "nova-2"
    DEEPGRAM_LANGUAGE: str = "en"
    DEEPGRAM_API_BASE_URL: str = "https://api.deepgram.com"

    # ── TTS (voice synthesis) ──────────────────────────────────────────────
    TTS_PROVIDER: str = "gnani"
    RIME_API_KEY: str = ""
    RIME_MODEL_LIVE: str = "mist-v3"
    RIME_MODEL_DEBRIEF: str = "coda"
    RIME_SPEAKER: str = "astra"
    RIME_API_BASE_URL: str = "https://users.rime.ai"

    # ── Qdrant ─────────────────────────────────────────────────────────────
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str = ""
    QDRANT_COLLECTION_PREFIX: str = "vigil_"

    # ── Databases ──────────────────────────────────────────────────────────
    SQLITE_DB_PATH: str = "./backend/vigil.db"
    POSTGRES_URL: str = ""
    DATABASE_URL: str = ""

    # ── Data simulator ─────────────────────────────────────────────────────
    SIMULATOR_ENABLED: bool = True
    SIMULATOR_MODE: str = "scripted"
    SIMULATOR_DEFAULT_SCENARIO: str = "hero_scenario"

    # ── Logging ────────────────────────────────────────────────────────────
    LOG_LEVEL: str = "info"

    # ── Validators ─────────────────────────────────────────────────────────

    @field_validator("*", mode="before")
    @classmethod
    def _strip_inline_comments(cls, v: Any) -> Any:
        if isinstance(v, str):
            stripped = v.strip()
            if stripped.startswith("#"):
                return ""
            return _INLINE_COMMENT_RE.sub("", stripped).strip()
        return v

    @field_validator("LLM_MODEL", mode="before")
    @classmethod
    def _default_llm_model_if_empty(cls, v: Any) -> Any:
        if isinstance(v, str):
            cleaned = _INLINE_COMMENT_RE.sub("", v.strip()).strip()
            if not cleaned or cleaned.startswith("#"):
                return "llama3.1:8b"
            return cleaned
        return v

    @model_validator(mode="after")
    def _require_api_key_for_hosted_providers(self) -> "Settings":
        """Validate provider-specific credentials for hosted LLM providers.

        Ollama runs locally and requires no hosted API key.
        """
        provider = self.LLM_PROVIDER
        if provider == "ollama":
            return self
        if provider == "groq":
            if not (self.GROQ_API_KEY or self.LLM_API_KEY):
                raise ValueError(
                    "GROQ_API_KEY (or LLM_API_KEY) is required when LLM_PROVIDER == 'groq'"
                )
            return self
        if provider == "google":
            if not (self.GEMINI_API_KEY or self.LLM_API_KEY):
                raise ValueError(
                    "GEMINI_API_KEY (or LLM_API_KEY) is required when LLM_PROVIDER == 'google'"
                )
            return self
        if provider == "nvidia":
            if not (self.NVIDIA_API_KEY or self.LLM_API_KEY):
                raise ValueError(
                    "NVIDIA_API_KEY (or LLM_API_KEY) is required when LLM_PROVIDER == 'nvidia'"
                )
            return self
        if not self.LLM_API_KEY:
            raise ValueError(
                f"LLM_API_KEY is required when LLM_PROVIDER == '{provider}'"
            )
        return self

    # ── Helpers ────────────────────────────────────────────────────────────

    def get_postgres_url(self) -> str | None:
        """Return configured PostgreSQL URL if set."""
        url = (self.POSTGRES_URL or self.DATABASE_URL).strip()
        return url or None

    def get_allowed_origins(self) -> list[str]:
        """Return explicit trusted CORS origins (never wildcard ``*``)."""
        origins: list[str] = []

        def _add(origin: str) -> None:
            cleaned = origin.strip().rstrip("/")
            if cleaned and cleaned != "*" and cleaned not in origins:
                origins.append(cleaned)

        is_prod = self.APP_ENV.lower() in ("production", "prod")
        if not is_prod:
            for dev_origin in (
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                "http://localhost:5174",
                "http://127.0.0.1:5174",
                "http://localhost:5175",
                "http://127.0.0.1:5175",
            ):
                _add(dev_origin)

        if self.FRONTEND_ORIGIN:
            _add(self.FRONTEND_ORIGIN)
        if self.VITE_ORIGIN:
            _add(self.VITE_ORIGIN)
        if self.ALLOWED_ORIGINS:
            for item in self.ALLOWED_ORIGINS.split(","):
                _add(item)

        return origins

    def provider_key_status(self) -> dict[str, bool]:
        """Return boolean presence of provider credentials (never values)."""
        return {
            "ollama": True,
            "groq": bool(self.GROQ_API_KEY or self.LLM_API_KEY),
            "google": bool(self.GEMINI_API_KEY or self.LLM_API_KEY),
            "nvidia": bool(self.NVIDIA_API_KEY or self.LLM_API_KEY),
            "openai": bool(self.LLM_API_KEY),
            "anthropic": bool(self.LLM_API_KEY),
            "qdrant_api_key": bool(self.QDRANT_API_KEY),
            "deepgram": bool(self.DEEPGRAM_API_KEY),
            "gnani": bool(self.GNANI_API_KEY),
            "rime": bool(self.RIME_API_KEY),
        }


# Module-level singleton — loaded once at import time.
settings = Settings()


def get_settings() -> Settings:
    """Return the global Settings instance."""
    return settings

