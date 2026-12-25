"""backend/memory/supabase_vector_store.py — Canonical Supabase PostgreSQL + pgvector Store.

Replaces Qdrant completely with PostgreSQL + pgvector (384-dim BAAI/bge-small-en-v1.5,
cosine distance). Performs ZERO network calls at import time.

When DATABASE_URL is not configured or unreachable, probes and operations return
explicit unavailable/degraded results without fabricating vectors or search hits.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from backend.config import settings

logger = logging.getLogger("nova.memory.pgvector")

VECTOR_DIMENSIONS = 384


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
            "dimensions": settings.VECTOR_DIMENSIONS,
            "embedding_model": settings.EMBEDDING_MODEL,
        }

    try:
        from backend.db.postgres_db import get_pg_pool

        pool = await get_pg_pool()
        if pool is None:
            return {
                "provider": "supabase_pgvector",
                "status": "unavailable",
                "dimensions": settings.VECTOR_DIMENSIONS,
                "embedding_model": settings.EMBEDDING_MODEL,
            }
        async with pool.acquire(timeout=timeout) as conn:
            has_vector = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector')"
            )
        return {
            "provider": "supabase_pgvector",
            "status": "available" if has_vector else "degraded",
            "pgvector_enabled": bool(has_vector),
            "dimensions": settings.VECTOR_DIMENSIONS,
            "embedding_model": settings.EMBEDDING_MODEL,
        }
    except Exception as exc:
        logger.warning("Supabase pgvector health probe failed: %s", type(exc).__name__)
        return {
            "provider": "supabase_pgvector",
            "status": "unavailable",
            "error": type(exc).__name__,
            "dimensions": settings.VECTOR_DIMENSIONS,
            "embedding_model": settings.EMBEDDING_MODEL,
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


async def search_similar(
    *,
    collection: str,
    query_embedding: list[float],
    limit: int = 10,
    asset_id: str | None = None,
    zone_id: str | None = None,
) -> list[dict[str, Any]]:
    """Run cosine-distance similarity search via pgvector ``<=>`` operator."""
    from backend.db.postgres_db import get_pg_pool

    pool = await get_pg_pool()
    if pool is None:
        logger.warning("pgvector search requested while Supabase pool is unavailable")
        return []

    vec_literal = _format_vector(query_embedding)
    clauses = ["collection = $1", "embedding IS NOT NULL"]
    params: list[Any] = [collection]

    if asset_id:
        params.append(asset_id)
        clauses.append(f"asset_id = ${len(params)}")
    if zone_id:
        params.append(zone_id)
        clauses.append(f"zone_id = ${len(params)}")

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
            "metadata": json.loads(r["metadata_json"]) if isinstance(r["metadata_json"], str) else dict(r["metadata_json"] or {}),
            "score": float(r["score"]) if r["score"] is not None else 0.0,
        }
        for r in rows
    ]
