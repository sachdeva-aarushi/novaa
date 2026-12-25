"""Phase 1 Foundation Verification Tests.

Covers:
- Configuration validation (provider-specific keys, ollama without key, inline comments, CORS)
- Type hint evaluation for Settings and VoicePipelineManager
- HTTPException import in routes_voice_command
- In-memory SQLite (:memory:) on Windows and Linux
- Repeatable database initialization and migrations
- Zero network calls on module import (backend.memory.client)
- Missing Qdrant degraded behaviour
- FastAPI lifespan startup/shutdown, /health, and /health/ready without secret leaks
"""

from __future__ import annotations

import typing
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.config import Settings
from backend.db.db import get_canonical_db_path, get_connection, init_db, run_migrations


# ── Configuration Validation ──────────────────────────────────────────────────


def test_settings_type_hints_evaluate() -> None:
    hints_strip = typing.get_type_hints(Settings._strip_inline_comments)
    hints_model = typing.get_type_hints(Settings._default_llm_model_if_empty)
    assert hints_strip["v"] is typing.Any
    assert hints_strip["return"] is typing.Any
    assert hints_model["v"] is typing.Any


def test_ollama_requires_no_api_key() -> None:
    s = Settings(
        _env_file=None,
        LLM_PROVIDER="ollama",
        LLM_API_KEY="",
        GROQ_API_KEY="",
        GEMINI_API_KEY="",
        NVIDIA_API_KEY="",
    )
    assert s.LLM_PROVIDER == "ollama"
    assert s.provider_key_status()["ollama"] is True


@pytest.mark.parametrize(
    "provider,key_field,missing_msg",
    [
        ("groq", "GROQ_API_KEY", "GROQ_API_KEY"),
        ("google", "GEMINI_API_KEY", "GEMINI_API_KEY"),
        ("nvidia", "NVIDIA_API_KEY", "NVIDIA_API_KEY"),
        ("openai", "LLM_API_KEY", "LLM_API_KEY"),
        ("anthropic", "LLM_API_KEY", "LLM_API_KEY"),
    ],
)
def test_hosted_provider_requires_specific_key(
    provider: str, key_field: str, missing_msg: str
) -> None:
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            LLM_PROVIDER=provider,
            LLM_API_KEY="",
            GROQ_API_KEY="",
            GEMINI_API_KEY="",
            NVIDIA_API_KEY="",
        )
    assert missing_msg in str(exc_info.value)

    valid = Settings(_env_file=None, LLM_PROVIDER=provider, **{key_field: "test-placeholder-key"})
    assert valid.LLM_PROVIDER == provider
    assert valid.provider_key_status()[provider] is True


def test_inline_comment_stripping_preserves_hash_inside_values() -> None:
    s = Settings(
        _env_file=None,
        LLM_PROVIDER="ollama",
        OLLAMA_HOST="http://localhost:11434 # local ollama",
        GNANI_API_BASE_URL="https://api.vachana.ai#frag",
        LLM_MODEL="  # comment only",
    )
    assert s.OLLAMA_HOST == "http://localhost:11434"
    assert s.GNANI_API_BASE_URL == "https://api.vachana.ai#frag"
    assert s.LLM_MODEL == "llama3.1:8b"


def test_cors_origins_restricted_in_production() -> None:
    prod = Settings(
        _env_file=None,
        APP_ENV="production",
        FRONTEND_ORIGIN="https://nova.example.com",
        ALLOWED_ORIGINS="https://ops.example.com, *",
        LLM_PROVIDER="ollama",
    )
    origins = prod.get_allowed_origins()
    assert "*" not in origins
    assert "http://localhost:5173" not in origins
    assert origins == ["https://nova.example.com", "https://ops.example.com"]


def test_provider_key_status_never_exposes_secret_values() -> None:
    secret = "super-secret-value-12345"
    s = Settings(_env_file=None, LLM_PROVIDER="groq", GROQ_API_KEY=secret)
    status = s.provider_key_status()
    assert all(isinstance(v, bool) for v in status.values())
    assert secret not in str(status)


# ── Database & Migrations ─────────────────────────────────────────────────────


def test_get_connection_in_memory_sqlite() -> None:
    conn = get_connection(":memory:")
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "cases" in tables
        assert "audit_log" in tables
        assert "permits" in tables
        assert "sensor_readings" in tables
        assert "runtime_cases" in tables
        assert "schema_migrations" in tables
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_init_db_and_migrations_are_repeatable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = str(tmp_path / "phase1_test.db")
    monkeypatch.setenv("SQLITE_DB_PATH", db_file)

    assert get_canonical_db_path() == str(Path(db_file).resolve())

    await init_db(db_file)
    # Second call to init_db and run_migrations must be idempotent
    await init_db(db_file)
    applied_again = await run_migrations(db_file)
    assert applied_again == []


# ── Voice Pipeline & Routes ───────────────────────────────────────────────────


def test_voice_pipeline_type_hints_evaluate() -> None:
    from backend.voice.pipeline import VoicePipelineManager

    init_hints = typing.get_type_hints(VoicePipelineManager.__init__)
    stream_hints = typing.get_type_hints(VoicePipelineManager.process_text_query_stream)
    assert "stt_client" in init_hints
    assert "copilot" in init_hints
    assert "return" in stream_hints


def test_routes_voice_command_imports_http_exception() -> None:
    from fastapi import HTTPException
    from backend.api import routes_voice_command

    assert getattr(routes_voice_command, "HTTPException", None) is HTTPException


# ── Qdrant Import Isolation & Degraded Behaviour ──────────────────────────────


def test_qdrant_probe_handles_missing_qdrant_gracefully() -> None:
    from backend.memory.client import QdrantMemoryClient, probe_qdrant_health

    with patch.object(QdrantMemoryClient, "health_check", return_value=False):
        result = probe_qdrant_health(timeout=0.5)
    assert result["status"] == "unavailable"
    assert isinstance(result["api_key_configured"], bool)


def test_qdrant_client_module_has_no_import_time_probe() -> None:
    import backend.memory.client as mem_client

    assert not hasattr(mem_client, "_startup_health_check")


# ── App Lifespan & Health Endpoints ───────────────────────────────────────────


def test_app_lifespan_and_health_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = str(tmp_path / "lifespan_test.db")
    monkeypatch.setenv("SQLITE_DB_PATH", db_file)
    monkeypatch.setenv("SIMULATOR_ENABLED", "false")

    import backend.main as main_mod
    from backend.memory.client import QdrantMemoryClient

    fake_secret = "never-leak-this-key-xyz"
    monkeypatch.setattr(main_mod.settings, "GROQ_API_KEY", fake_secret)

    with patch(
        "backend.memory.supabase_vector_store.probe_vector_store_health",
        return_value={"provider": "supabase_pgvector", "status": "unavailable"},
    ):
        with TestClient(main_mod.app) as client:
            live = client.get("/health")
            assert live.status_code == 200
            live_data = live.json()
            assert live_data["status"] == "ok"
            assert fake_secret not in live.text

            ready = client.get("/health/ready")
            assert ready.status_code == 200
            ready_data = ready.json()
            assert ready_data["status"] in ("ready", "degraded")
            assert ready_data["dependencies"]["database"]["status"] == "available"
            assert ready_data["dependencies"]["vector_store"]["status"] == "unavailable"
            assert ready_data["dependencies"]["voice"]["tts_provider"] == "gnani"
            assert ready_data["dependencies"]["llm"]["providers_configured"]["groq"] is True
            assert fake_secret not in ready.text
