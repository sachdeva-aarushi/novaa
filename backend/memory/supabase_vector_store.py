"""backend/memory/supabase_vector_store.py — Canonical Supabase PostgreSQL + pgvector Store.

Implements the single authoritative Phase 6 retrieval & persistent memory layer:
  - Embedding model: BAAI/bge-small-en-v1.5 (384 dimensions, cosine distance)
  - 5 canonical collections in ``nova_memory_documents``
  - Metadata filtering: asset_id, zone_id, equipment_class, severity, doc_type, date range
  - Controlled write-back requiring explicit human approval for supervisory lessons
  - Honest degraded/unavailable responses (never fabricated hits or random vectors)
  - Zero network calls at module import time
"""
from __future__ import annotations

import json
import logging
from typing import Any

from backend.config import settings
from backend.memory.embeddings import (
    CANONICAL_EMBEDDING_MODEL,
    CANONICAL_VECTOR_DIMENSIONS,
    EmbeddingUnavailableError,
    embed_text,
)
from backend.memory.schema import (
    ALL_CANONICAL_COLLECTIONS,
    AttributedEvidence,
    MemoryCollection,
    MemoryDocument,
    RetrievalFilter,
    RetrievalResult,
    SUPERVISORY_COLLECTIONS,
    category_for_collection,
)

logger = logging.getLogger("nova.memory.pgvector")

VECTOR_DIMENSIONS = CANONICAL_VECTOR_DIMENSIONS


def _format_vector(vec: list[float]) -> str:
    if len(vec) != VECTOR_DIMENSIONS:
        raise ValueError(
            f"Expected {VECTOR_DIMENSIONS}-dim embedding vector, got {len(vec)}"
        )
    return "[" + ",".join(f"{float(x):.8f}" for x in vec) + "]"


async def probe_vector_store_health(timeout: float = 3.0) -> dict[str, Any]:
    """Check Supabase PostgreSQL + pgvector availability without exposing secrets."""
    db_url = settings.get_postgres_url()
    if not db_url:
        return {
            "provider": "supabase_pgvector",
            "status": "unconfigured",
            "dimensions": VECTOR_DIMENSIONS,
            "embedding_model": CANONICAL_EMBEDDING_MODEL,
            "collections": list(ALL_CANONICAL_COLLECTIONS),
        }

    try:
        from backend.db.postgres_db import get_pg_pool

        pool = await get_pg_pool()
        if pool is None:
            return {
                "provider": "supabase_pgvector",
                "status": "unavailable",
                "dimensions": VECTOR_DIMENSIONS,
                "embedding_model": CANONICAL_EMBEDDING_MODEL,
                "collections": list(ALL_CANONICAL_COLLECTIONS),
            }
        async with pool.acquire(timeout=timeout) as conn:
            has_vector = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector')"
            )
        return {
            "provider": "supabase_pgvector",
            "status": "available" if has_vector else "degraded",
            "pgvector_enabled": bool(has_vector),
            "dimensions": VECTOR_DIMENSIONS,
            "embedding_model": CANONICAL_EMBEDDING_MODEL,
            "collections": list(ALL_CANONICAL_COLLECTIONS),
        }
    except Exception as exc:
        logger.warning("Supabase pgvector health probe failed: %s", type(exc).__name__)
        return {
            "provider": "supabase_pgvector",
            "status": "unavailable",
            "error": type(exc).__name__,
            "dimensions": VECTOR_DIMENSIONS,
            "embedding_model": CANONICAL_EMBEDDING_MODEL,
        }


async def upsert_document(
    *,
    doc_id: str,
    collection: str,
    content: str,
    embedding: list[float],
    title: str | None = None,
    asset_id: str | None = None,
    zone_id: str | None = None,
    equipment_class: str | None = None,
    severity: str | None = None,
    source: str | None = None,
    doc_version: str = "1.0",
    metadata: dict[str, Any] | None = None,
) -> bool:
    """Idempotently upsert a 384-dim embedded document into ``nova_memory_documents``."""
    from backend.db.postgres_db import get_pg_pool

    pool = await get_pg_pool()
    if pool is None:
        raise RuntimeError("Supabase PostgreSQL pool is unavailable")

    vec_literal = _format_vector(embedding)
    meta_json = json.dumps(metadata or {})

    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO nova_memory_documents (
                doc_id, collection, title, content, asset_id, zone_id,
                equipment_class, severity, source, doc_version,
                metadata_json, embedding, updated_at
            )
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb,$12::vector,CURRENT_TIMESTAMP)
            ON CONFLICT (doc_id) DO UPDATE SET
                collection = EXCLUDED.collection,
                title = EXCLUDED.title,
                content = EXCLUDED.content,
                asset_id = EXCLUDED.asset_id,
                zone_id = EXCLUDED.zone_id,
                equipment_class = EXCLUDED.equipment_class,
                severity = EXCLUDED.severity,
                source = EXCLUDED.source,
                doc_version = EXCLUDED.doc_version,
                metadata_json = EXCLUDED.metadata_json,
                embedding = EXCLUDED.embedding,
                updated_at = CURRENT_TIMESTAMP
            """,
            doc_id,
            collection,
            title,
            content,
            asset_id,
            zone_id,
            equipment_class,
            severity,
            source,
            doc_version,
            meta_json,
            vec_literal,
        )
    return True


async def ingest_document(doc: MemoryDocument, *, approved: bool = False) -> str:
    """Validate, enforce approval gate for supervisory memory, embed, and upsert."""
    if doc.collection.value in SUPERVISORY_COLLECTIONS:
        if not approved or not (doc.approved_by and doc.approved_by.strip()):
            raise PermissionError(
                f"Writing to supervisory collection '{doc.collection.value}' requires "
                "explicit human approval (approved=True and non-empty approved_by)."
            )

    resolved_id = doc.resolved_id()
    embedding = embed_text(doc.content)
    meta = dict(doc.metadata)
    meta["doc_type"] = doc.doc_type
    meta["provenance"] = doc.provenance
    if doc.occurred_at is not None:
        meta["occurred_at"] = doc.occurred_at.isoformat()
    if doc.approved_by:
        meta["approved_by"] = doc.approved_by

    await upsert_document(
        doc_id=resolved_id,
        collection=doc.collection.value,
        content=doc.content,
        embedding=embedding,
        title=doc.title,
        asset_id=doc.asset_id,
        zone_id=doc.zone_id,
        equipment_class=doc.equipment_class,
        severity=doc.severity,
        source=doc.source,
        doc_version=doc.doc_version,
        metadata=meta,
    )
    return resolved_id


async def search_similar(
    *,
    collection: str,
    query_embedding: list[float],
    limit: int = 10,
    asset_id: str | None = None,
    zone_id: str | None = None,
    equipment_class: str | None = None,
    severity: str | None = None,
    doc_type: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> list[dict[str, Any]]:
    """Run metadata-filtered cosine similarity search via pgvector ``<=>`` operator."""
    from backend.db.postgres_db import get_pg_pool

    pool = await get_pg_pool()
    if pool is None:
        logger.warning("pgvector search requested while Supabase pool is unavailable")
        return []

    vec_literal = _format_vector(query_embedding)
    clauses = ["collection = $1", "embedding IS NOT NULL"]
    params: list[Any] = [collection]

    for col_name, val in (
        ("asset_id", asset_id),
        ("zone_id", zone_id),
        ("equipment_class", equipment_class),
        ("severity", severity),
    ):
        if val:
            params.append(val)
            clauses.append(f"{col_name} = ${len(params)}")

    if doc_type:
        params.append(doc_type)
        clauses.append(f"metadata_json->>'doc_type' = ${len(params)}")
    if date_from:
        params.append(date_from)
        clauses.append(f"created_at >= ${len(params)}::timestamptz")
    if date_to:
        params.append(date_to)
        clauses.append(f"created_at <= ${len(params)}::timestamptz")

    params.append(vec_literal)
    vec_idx = len(params)
    params.append(max(1, min(limit, 100)))
    limit_idx = len(params)

    sql = f"""
        SELECT doc_id, collection, title, content, asset_id, zone_id,
               equipment_class, severity, source, doc_version, metadata_json,
               1 - (embedding <=> ${vec_idx}::vector) AS score
        FROM nova_memory_documents
        WHERE {' AND '.join(clauses)}
        ORDER BY embedding <=> ${vec_idx}::vector ASC
        LIMIT ${limit_idx}
    """

    async with pool.acquire() as conn:
        rows = await conn.fetch(sql, *params)

    return [
        {
            "id": r["doc_id"],
            "collection": r["collection"],
            "title": r["title"],
            "content": r["content"],
            "asset_id": r["asset_id"],
            "zone_id": r["zone_id"],
            "equipment_class": r["equipment_class"],
            "severity": r["severity"],
            "source": r["source"],
            "doc_version": r["doc_version"],
            "metadata": json.loads(r["metadata_json"])
            if isinstance(r["metadata_json"], str)
            else dict(r["metadata_json"] or {}),
            "score": float(r["score"]) if r["score"] is not None else 0.0,
        }
        for r in rows
    ]


async def retrieve_evidence(
    query: str,
    filters: RetrievalFilter,
) -> RetrievalResult:
    """Grounded retrieval returning typed, attributed evidence or explicit degraded state."""
    if not query or not query.strip():
        return RetrievalResult(
            status="empty",
            collection=filters.collection.value,
            query=query,
            reason="Empty query string",
        )

    try:
        query_vec = embed_text(query)
    except EmbeddingUnavailableError as exc:
        logger.warning("Retrieval degraded: %s", exc)
        return RetrievalResult(
            status="unavailable",
            collection=filters.collection.value,
            query=query,
            reason=f"Embedding model unavailable: {exc}",
        )

    from backend.db.postgres_db import get_pg_pool

    pool = await get_pg_pool()
    if pool is None:
        return RetrievalResult(
            status="unavailable",
            collection=filters.collection.value,
            query=query,
            reason="Supabase PostgreSQL vector store is unavailable",
        )

    try:
        hits = await search_similar(
            collection=filters.collection.value,
            query_embedding=query_vec,
            limit=filters.limit,
            asset_id=filters.asset_id,
            zone_id=filters.zone_id,
            equipment_class=filters.equipment_class,
            severity=filters.severity,
            doc_type=filters.doc_type,
            date_from=filters.date_from,
            date_to=filters.date_to,
        )
    except Exception as exc:
        logger.error("pgvector search failed on %s: %s", filters.collection.value, exc)
        return RetrievalResult(
            status="unavailable",
            collection=filters.collection.value,
            query=query,
            reason=f"Vector query failed: {type(exc).__name__}",
        )

    if not hits:
        return RetrievalResult(
            status="empty",
            collection=filters.collection.value,
            query=query,
            reason="No matching attributed records found",
        )

    cat = category_for_collection(filters.collection.value)
    attributed = [
        AttributedEvidence(
            doc_id=h["id"],
            collection=h["collection"],
            category=cat,
            title=h.get("title"),
            content=h["content"],
            score=h["score"],
            source=h.get("source"),
            doc_version=h.get("doc_version", "1.0"),
            asset_id=h.get("asset_id"),
            zone_id=h.get("zone_id"),
            severity=h.get("severity"),
            metadata=h.get("metadata", {}),
        )
        for h in hits
    ]
    return RetrievalResult(
        status="ok",
        collection=filters.collection.value,
        query=query,
        results=attributed,
    )
