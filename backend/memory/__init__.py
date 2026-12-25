"""backend.memory package exports — canonical Supabase PostgreSQL + pgvector store."""

from backend.memory.schema import (
    ALL_CANONICAL_COLLECTIONS,
    AttributedEvidence,
    EvidenceCategory,
    MemoryCollection,
    MemoryDocument,
    RetrievalFilter,
    RetrievalResult,
)
from backend.memory.supabase_vector_store import (
    ingest_document,
    probe_vector_store_health,
    retrieve_evidence,
    search_similar,
    upsert_document,
)

__all__ = [
    "ALL_CANONICAL_COLLECTIONS",
    "AttributedEvidence",
    "EvidenceCategory",
    "MemoryCollection",
    "MemoryDocument",
    "RetrievalFilter",
    "RetrievalResult",
    "ingest_document",
    "probe_vector_store_health",
    "retrieve_evidence",
    "search_similar",
    "upsert_document",
]
