-- NOVA Migration 002 — Supabase PostgreSQL + pgvector Memory Schema
-- Embedding model: BAAI/bge-small-en-v1.5 (384 dimensions, cosine distance)
-- Safe to run repeatedly (idempotent).

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS nova_memory_documents (
    doc_id          VARCHAR(128) PRIMARY KEY,
    collection      VARCHAR(64) NOT NULL,
    title           TEXT,
    content         TEXT NOT NULL,
    asset_id        VARCHAR(64),
    zone_id         VARCHAR(64),
    equipment_class VARCHAR(64),
    severity        VARCHAR(32),
    source          VARCHAR(128),
    doc_version     VARCHAR(32) DEFAULT '1.0',
    metadata_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding       vector(384),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_nova_memory_collection
    ON nova_memory_documents (collection);

CREATE INDEX IF NOT EXISTS idx_nova_memory_asset_id
    ON nova_memory_documents (asset_id);

CREATE INDEX IF NOT EXISTS idx_nova_memory_zone_id
    ON nova_memory_documents (zone_id);

-- HNSW cosine similarity index for 384-dim pgvector search
CREATE INDEX IF NOT EXISTS idx_nova_memory_embedding_hnsw
    ON nova_memory_documents
    USING hnsw (embedding vector_cosine_ops);
