"""Phase 6 — Unified RAG & Persistent Memory Evaluation Tests (Supabase pgvector).

Covers:
- Canonical 384-dim BAAI/bge-small-en-v1.5 embedding contract (zero random fallback)
- Exact 5 canonical collections and evidence category separation
- Deterministic SHA-256 IDs for idempotent ingestion
- Controlled supervisory write-back (requires explicit operator approval)
- Metadata filtering (asset_id, zone_id, severity, doc_type, date range)
- Source attribution, empty results, and graceful outage degradation
- Idempotent CLI loader for JSONL and Markdown inputs
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from backend.memory import embeddings
from backend.memory.ingest_cli import load_documents_from_path
from backend.memory.schema import (
    ALL_CANONICAL_COLLECTIONS,
    CANONICAL_DISTANCE_METRIC,
    EvidenceCategory,
    MemoryCollection,
    MemoryDocument,
    RetrievalFilter,
    category_for_collection,
    compute_doc_id,
)
from backend.memory.supabase_vector_store import (
    ingest_document,
    retrieve_evidence,
    search_similar,
)


def test_canonical_embedding_and_collections() -> None:
    assert embeddings.CANONICAL_EMBEDDING_MODEL == "BAAI/bge-small-en-v1.5"
    assert embeddings.CANONICAL_VECTOR_DIMENSIONS == 384
    assert CANONICAL_DISTANCE_METRIC == "cosine"
    assert set(ALL_CANONICAL_COLLECTIONS) == {
        "nova_engineering_knowledge",
        "nova_incidents_historical",
        "nova_near_misses",
        "nova_lessons_learned",
        "nova_risk_patterns",
    }


def test_evidence_categories_distinguish_engineering_history_and_lessons() -> None:
    assert category_for_collection("nova_engineering_knowledge") == EvidenceCategory.ENGINEERING_KNOWLEDGE
    assert category_for_collection("nova_incidents_historical") == EvidenceCategory.HISTORICAL_EVIDENCE
    assert category_for_collection("nova_near_misses") == EvidenceCategory.HISTORICAL_EVIDENCE
    assert category_for_collection("nova_lessons_learned") == EvidenceCategory.SUPERVISORY_LESSON
    assert category_for_collection("nova_risk_patterns") == EvidenceCategory.SUPERVISORY_LESSON
    assert category_for_collection("unknown_collection") == EvidenceCategory.UNKNOWN


def test_no_random_embedding_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embeddings, "_model", None)
    with patch("builtins.__import__", side_effect=ImportError("sentence_transformers missing")):
        with pytest.raises(embeddings.EmbeddingUnavailableError):
            embeddings.embed_text("high COT alarm on F-201A")


def test_deterministic_doc_id_prevents_duplicates() -> None:
    id1 = compute_doc_id("nova_engineering_knowledge", "sop/cot.md", "Keep COT below 885 C.", "F-201A", "1.0")
    id2 = compute_doc_id("nova_engineering_knowledge", "sop/cot.md", "Keep COT below 885 C.", "F-201A", "1.0")
    id3 = compute_doc_id("nova_engineering_knowledge", "sop/cot.md", "Keep COT below 885 C.", "F-201A", "2.0")
    assert id1 == id2
    assert id1 != id3


@pytest.mark.asyncio
async def test_supervisory_write_back_requires_operator_approval() -> None:
    doc = MemoryDocument(
        collection=MemoryCollection.LESSONS_LEARNED,
        content="Verify redundant thermocouple before cutting fuel gas.",
        source="debrief/case-101",
        asset_id="F-201A",
    )
    with pytest.raises(PermissionError):
        await ingest_document(doc, approved=False)

    doc_approved = doc.model_copy(update={"approved_by": "ShiftSupervisor_A"})
    with (
        patch("backend.memory.supabase_vector_store.embed_text", return_value=[0.01] * 384),
        patch("backend.memory.supabase_vector_store.upsert_document", new_callable=AsyncMock, return_value=True) as mock_upsert,
    ):
        doc_id = await ingest_document(doc_approved, approved=True)
    assert doc_id == doc_approved.resolved_id()
    mock_upsert.assert_awaited_once()


@pytest.mark.asyncio
async def test_retrieve_evidence_degrades_gracefully_on_outage() -> None:
    flt = RetrievalFilter(collection=MemoryCollection.ENGINEERING_KNOWLEDGE, asset_id="F-201A")

    # 1. Embedding model unavailable -> explicit unavailable, zero fake hits
    with patch(
        "backend.memory.supabase_vector_store.embed_text",
        side_effect=embeddings.EmbeddingUnavailableError("model missing"),
    ):
        res = await retrieve_evidence("high COT SOP", flt)
    assert res.status == "unavailable"
    assert res.results == []

    # 2. Vector DB unreachable -> explicit unavailable, zero fake hits
    with (
        patch("backend.memory.supabase_vector_store.embed_text", return_value=[0.0] * 384),
        patch("backend.db.postgres_db.get_pg_pool", new_callable=AsyncMock, return_value=None),
    ):
        res2 = await retrieve_evidence("high COT SOP", flt)
    assert res2.status == "unavailable"
    assert res2.results == []


@pytest.mark.asyncio
async def test_retrieve_evidence_attribution_and_empty_results() -> None:
    flt = RetrievalFilter(
        collection=MemoryCollection.INCIDENTS_HISTORICAL,
        asset_id="K-201",
        severity="high",
    )
    fake_hit = {
        "id": "inc_abc",
        "collection": "nova_incidents_historical",
        "title": "Compressor surge event",
        "content": "Surge detected on K-201 suction header.",
        "asset_id": "K-201",
        "zone_id": "bay-4",
        "severity": "high",
        "source": "incident_reports/k201_2025.md",
        "doc_version": "1.0",
        "metadata": {"doc_type": "incident"},
        "score": 0.91,
    }
    fake_pool = object()

    with (
        patch("backend.memory.supabase_vector_store.embed_text", return_value=[0.01] * 384),
        patch("backend.db.postgres_db.get_pg_pool", new_callable=AsyncMock, return_value=fake_pool),
        patch("backend.memory.supabase_vector_store.search_similar", new_callable=AsyncMock, return_value=[fake_hit]),
    ):
        res = await retrieve_evidence("K-201 surge", flt)
    assert res.status == "ok"
    assert len(res.results) == 1
    ev = res.results[0]
    assert ev.category == EvidenceCategory.HISTORICAL_EVIDENCE
    assert ev.source == "incident_reports/k201_2025.md"
    assert ev.asset_id == "K-201"
    assert ev.score == pytest.approx(0.91)

    # Incorrect asset query -> explicit empty result
    with (
        patch("backend.memory.supabase_vector_store.embed_text", return_value=[0.01] * 384),
        patch("backend.db.postgres_db.get_pg_pool", new_callable=AsyncMock, return_value=fake_pool),
        patch("backend.memory.supabase_vector_store.search_similar", new_callable=AsyncMock, return_value=[]),
    ):
        empty_res = await retrieve_evidence("nonexistent asset", RetrievalFilter(collection=MemoryCollection.INCIDENTS_HISTORICAL, asset_id="Z-999"))
    assert empty_res.status == "empty"
    assert empty_res.results == []


def test_ingest_cli_loads_jsonl_and_markdown(tmp_path: Path) -> None:
    jsonl_file = tmp_path / "incidents.jsonl"
    jsonl_file.write_text(
        json.dumps({"title": "COT excursion", "content": "COT hit 892 C on F-201A", "asset_id": "F-201A", "severity": "high"}) + "\n",
        encoding="utf-8",
    )
    docs = load_documents_from_path(jsonl_file, MemoryCollection.INCIDENTS_HISTORICAL, doc_type="incident")
    assert len(docs) == 1
    assert docs[0].asset_id == "F-201A"
    assert docs[0].severity == "high"

    md_dir = tmp_path / "sops"
    md_dir.mkdir()
    (md_dir / "sop_f201a.md").write_text("# High COT SOP\nVerify redundant thermocouples first.\n", encoding="utf-8")
    md_docs = load_documents_from_path(md_dir, MemoryCollection.ENGINEERING_KNOWLEDGE, doc_type="sop", asset_id="F-201A")
    assert len(md_docs) == 1
    assert md_docs[0].title == "High COT SOP"
    assert md_docs[0].doc_type == "sop"


@pytest.mark.asyncio
async def test_search_similar_builds_all_metadata_filters() -> None:
    captured: dict = {}

    class _FakeConn:
        async def fetch(self, sql, *params):
            captured["sql"] = sql
            captured["params"] = params
            return []

    class _AcquireCtx:
        async def __aenter__(self):
            return _FakeConn()

        async def __aexit__(self, *args):
            return None

    class _FakePool:
        def acquire(self):
            return _AcquireCtx()

    with patch("backend.db.postgres_db.get_pg_pool", new_callable=AsyncMock, return_value=_FakePool()):
        await search_similar(
            collection="nova_engineering_knowledge",
            query_embedding=[0.0] * 384,
            limit=5,
            asset_id="F-201A",
            zone_id="bay-3",
            equipment_class="furnace",
            severity="high",
            doc_type="sop",
            date_from="2026-01-01T00:00:00Z",
            date_to="2026-12-31T23:59:59Z",
        )

    sql = captured["sql"]
    assert "asset_id =" in sql
    assert "zone_id =" in sql
    assert "equipment_class =" in sql
    assert "severity =" in sql
    assert "metadata_json->>'doc_type' =" in sql
    assert "created_at >=" in sql
    assert "created_at <=" in sql
