"""backend/memory/embeddings.py — Canonical embedding wrapper for BAAI/bge-small-en-v1.5.

Canonical specification:
  - Model:      BAAI/bge-small-en-v1.5
  - Dimensions: 384
  - Distance:   Cosine (vectors normalized to unit length)

No random or hash-based fallback embeddings are permitted. If the embedding
model cannot be loaded, an explicit ``EmbeddingUnavailableError`` is raised so
callers degrade honestly instead of polluting vector storage or search results.
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

CANONICAL_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
CANONICAL_VECTOR_DIMENSIONS = 384

_model = None


class EmbeddingUnavailableError(RuntimeError):
    """Raised when the canonical BAAI/bge-small-en-v1.5 model cannot be loaded."""


def _get_model():
    """Lazily load BAAI/bge-small-en-v1.5 on first use."""
    global _model
    if _model is None:
        try:
            # Avoid broken NumPy-1.x TensorFlow imports in transformers on NumPy 2.x
            os.environ.setdefault("USE_TF", "0")
            os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
            from sentence_transformers import SentenceTransformer

            logger.info("Loading embedding model %s …", CANONICAL_EMBEDDING_MODEL)
            loaded = SentenceTransformer(CANONICAL_EMBEDDING_MODEL)
            dim = int(loaded.get_sentence_embedding_dimension())
            if dim != CANONICAL_VECTOR_DIMENSIONS:
                raise EmbeddingUnavailableError(
                    f"Loaded embedding dimension {dim} != expected {CANONICAL_VECTOR_DIMENSIONS}"
                )
            _model = loaded
            logger.info("Embedding model loaded (dim=%d).", dim)
        except EmbeddingUnavailableError:
            raise
        except Exception as exc:
            raise EmbeddingUnavailableError(
                f"Canonical embedding model '{CANONICAL_EMBEDDING_MODEL}' unavailable: {type(exc).__name__}: {exc}"
            ) from exc
    return _model


def embed_text(text: str) -> list[float]:
    """Embed a single string into a normalized 384-dim vector."""
    if not text or not text.strip():
        raise ValueError("Cannot embed empty text")
    model = _get_model()
    vec = model.encode(text, normalize_embeddings=True)
    result = vec.tolist()
    if len(result) != CANONICAL_VECTOR_DIMENSIONS:
        raise EmbeddingUnavailableError(
            f"Unexpected vector dimension {len(result)} (expected {CANONICAL_VECTOR_DIMENSIONS})"
        )
    return result


def embed_batch(texts: list[str]) -> list[list[float]]:
    """Embed a batch of strings into normalized 384-dim vectors."""
    if not texts:
        return []
    model = _get_model()
    vecs = model.encode(texts, normalize_embeddings=True)
    return [v.tolist() for v in vecs]
