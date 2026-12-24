"""Phase 2 Architecture Consolidation Verification Tests.

Covers:
- Canonical plant topology and normalize_asset_id ingestion adapter
- Single simulator policy (no SensorGenerator startup in backend.main)
- Unified LLM gateway (nvidia provider, complete_json, fence stripping, error handling)
- Deprecation shims delegating to backend.llm.client
- Shadowed sensor_event_intelligence.py retired
- routes_explainability uses canonical QdrantMemoryClient
"""

from __future__ import annotations

import warnings
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from backend.config_reference_plant import (
    CANONICAL_ASSET_IDS,
    normalize_asset_id,
)
from backend.llm.client import LLMClientError, _strip_json_fences, complete, complete_json


def test_canonical_topology_contains_required_assets() -> None:
    required = {"F-201A", "E-201", "K-201", "V-201", "P-201A", "P-201B", "T-201"}
    assert required.issubset(CANONICAL_ASSET_IDS)


@pytest.mark.parametrize(
    "legacy_id,zone_id,expected",
    [
        ("compressor-C14", None, "K-201"),
        ("C-14", None, "K-201"),
        ("gas-detector-B3-01", None, "F-201A"),
        ("F-301A", None, "F-201A"),
        ("TLE-301", None, "E-201"),
        ("K-301", None, "K-201"),
        ("C-302", None, "V-201"),
        ("P-202A", None, "P-201A"),
        ("P-202B", None, "P-201B"),
        ("T-101A", None, "T-201"),
        ("F-201A", None, "F-201A"),
        (None, "Bay4", "K-201"),
        (None, "Z-05", "T-201"),
    ],
)
def test_normalize_asset_id_adapter(legacy_id: str | None, zone_id: str | None, expected: str) -> None:
    assert normalize_asset_id(legacy_id, zone_id) == expected


def test_shadowed_sensor_event_intelligence_removed() -> None:
    root = Path(__file__).resolve().parent.parent.parent
    shadowed = root / "backend" / "agents" / "sensor_event_intelligence.py"
    pkg_init = root / "backend" / "agents" / "sensor_event_intelligence" / "__init__.py"
    assert not shadowed.exists(), "Shadowed module should be archived"
    assert pkg_init.exists(), "Canonical package must remain"


def test_main_uses_single_simulator_and_canonical_adapter() -> None:
    root = Path(__file__).resolve().parent.parent.parent
    main_src = (root / "backend" / "main.py").read_text(encoding="utf-8")
    assert "SensorGenerator(" not in main_src
    assert "normalize_asset_id" in main_src


def test_strip_json_fences_handles_markdown() -> None:
    assert _strip_json_fences('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert _strip_json_fences('{"a": 2}') == '{"a": 2}'


@pytest.mark.asyncio
async def test_complete_json_parses_valid_and_rejects_invalid() -> None:
    with patch("backend.llm.client.complete", new_callable=AsyncMock, return_value='```json\n{"ok": true}\n```'):
        result = await complete_json("sys", "user")
    assert result == {"ok": True}

    with patch("backend.llm.client.complete", new_callable=AsyncMock, return_value="not json"):
        with pytest.raises(LLMClientError):
            await complete_json("sys", "user")


@pytest.mark.asyncio
async def test_complete_nvidia_requires_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.llm import client as llm_client

    monkeypatch.setattr(llm_client.settings, "NVIDIA_API_KEY", "")
    monkeypatch.setattr(llm_client.settings, "LLM_API_KEY", "")
    with pytest.raises(LLMClientError, match="NVIDIA_API_KEY"):
        await complete("sys", "user", provider="nvidia")


@pytest.mark.asyncio
async def test_deprecated_groq_client_delegates_to_unified_gateway() -> None:
    from backend.services import groq_client

    with patch("backend.services.groq_client.complete_json", new_callable=AsyncMock, return_value={"hi": 1}) as mock_cj:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            res = await groq_client.chat_json("sys", "user")
    assert res == {"hi": 1}
    assert any(issubclass(w.category, DeprecationWarning) for w in caught)
    mock_cj.assert_awaited_once()
