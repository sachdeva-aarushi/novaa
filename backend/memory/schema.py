"""backend/memory/schema.py — Canonical Phase 6 RAG & Persistent Memory Schema.

Defines the 5 approved collections, embedding contract, metadata filters,
attributed retrieval contracts, and deterministic document ID hashing for
idempotent ingestion into Supabase PostgreSQL + pgvector.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.memory.embeddings import (
    CANONICAL_EMBEDDING_MODEL,
    CANONICAL_VECTOR_DIMENSIONS,
)

CANONICAL_DISTANCE_METRIC = "cosine"


class MemoryCollection(str, Enum):
    """The 5 canonical NOVA persistent memory collections."""

    ENGINEERING_KNOWLEDGE = "nova_engineering_knowledge"
    INCIDENTS_HISTORICAL = "nova_incidents_historical"
    NEAR_MISSES = "nova_near_misses"
    LESSONS_LEARNED = "nova_lessons_learned"
    RISK_PATTERNS = "nova_risk_patterns"


ALL_CANONICAL_COLLECTIONS: tuple[str, ...] = tuple(c.value for c in MemoryCollection)

SUPERVISORY_COLLECTIONS: frozenset[str] = frozenset({
    MemoryCollection.LESSONS_LEARNED.value,
    MemoryCollection.RISK_PATTERNS.value,
})


class EvidenceCategory(str, Enum):
    """Explicit separation between live state, history, engineering docs, and inference."""

    LIVE_OPERATIONAL_FACT = "live_operational_fact"
    ENGINEERING_KNOWLEDGE = "engineering_knowledge"
    HISTORICAL_EVIDENCE = "historical_evidence"
    SUPERVISORY_LESSON = "supervisory_lesson"
    MODEL_INFERENCE = "model_inference"
    UNKNOWN = "unknown"


def compute_doc_id(
    collection: str,
    source: str,
    content: str,
    asset_id: str | None = None,
    doc_version: str = "1.0",
) -> str:
    """Deterministic SHA-256 document ID ensuring repeated ingestion is idempotent."""
    raw = f"{collection}|{source}|{doc_version}|{asset_id or ''}|{content.strip()}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"{collection[:10]}_{digest}"


class MemoryDocument(BaseModel):
    """Validated document contract prior to embedding and pgvector upsert."""

    doc_id: str | None = None
    collection: MemoryCollection
    content: str = Field(..., min_length=1)
    title: str | None = None
    doc_type: str = Field(default="manual", description="manual | sop | spec | alarm_limit | incident | near_miss | lesson | risk_pattern")
    asset_id: str | None = None
    zone_id: str | None = None
    equipment_class: str | None = None
    severity: str | None = None
    source: str = Field(..., min_length=1)
    doc_version: str = "1.0"
    provenance: str = "verified_source"
    occurred_at: datetime | None = None
    approved_by: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def resolved_id(self) -> str:
        return self.doc_id or compute_doc_id(
            collection=self.collection.value,
            source=self.source,
            content=self.content,
            asset_id=self.asset_id,
            doc_version=self.doc_version,
        )


class RetrievalFilter(BaseModel):
    """Structured metadata filters applied during pgvector similarity search."""

    collection: MemoryCollection
    asset_id: str | None = None
    zone_id: str | None = None
    equipment_class: str | None = None
    severity: str | None = None
    doc_type: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    limit: int = Field(default=5, ge=1, le=50)


class AttributedEvidence(BaseModel):
    """Source-attributed retrieval hit with explicit evidence category."""

    doc_id: str
    collection: str
    category: EvidenceCategory
    title: str | None = None
    content: str
    score: float
    source: str | None = None
    doc_version: str = "1.0"
    asset_id: str | None = None
    zone_id: str | None = None
    severity: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetrievalResult(BaseModel):
    """Explicit retrieval outcome distinguishing OK, EMPTY, and UNAVAILABLE/DEGRADED."""

    status: Literal["ok", "empty", "unavailable", "degraded"]
    collection: str
    query: str
    embedding_model: str = CANONICAL_EMBEDDING_MODEL
    vector_dimensions: int = CANONICAL_VECTOR_DIMENSIONS
    distance_metric: str = CANONICAL_DISTANCE_METRIC
    results: list[AttributedEvidence] = Field(default_factory=list)
    reason: str | None = None
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def category_for_collection(collection: str) -> EvidenceCategory:
    if collection == MemoryCollection.ENGINEERING_KNOWLEDGE.value:
        return EvidenceCategory.ENGINEERING_KNOWLEDGE
    if collection in (
        MemoryCollection.INCIDENTS_HISTORICAL.value,
        MemoryCollection.NEAR_MISSES.value,
    ):
        return EvidenceCategory.HISTORICAL_EVIDENCE
    if collection in SUPERVISORY_COLLECTIONS:
        return EvidenceCategory.SUPERVISORY_LESSON
    return EvidenceCategory.UNKNOWN
