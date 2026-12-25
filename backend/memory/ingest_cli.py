"""backend/memory/ingest_cli.py — Idempotent ingestion CLI for Supabase pgvector.

Usage:
    python -m backend.memory.ingest_cli \
        --collection nova_engineering_knowledge \
        --input data/knowledge/demo \
        --doc-type sop \
        --version 1.0 \
        --dry-run
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
from pathlib import Path
from typing import Iterable

from backend.memory.schema import MemoryCollection, MemoryDocument
from backend.memory.supabase_vector_store import ingest_document

logger = logging.getLogger("nova.memory.ingest_cli")


def load_documents_from_path(
    input_path: Path,
    collection: MemoryCollection,
    *,
    doc_type: str = "manual",
    doc_version: str = "1.0",
    asset_id: str | None = None,
    zone_id: str | None = None,
    approved_by: str | None = None,
) -> list[MemoryDocument]:
    """Load validated ``MemoryDocument`` objects from a JSONL file or directory of Markdown files."""
    if not input_path.exists():
        raise FileNotFoundError(f"Ingestion input not found: {input_path}")

    docs: list[MemoryDocument] = []
    files: Iterable[Path] = (
        sorted(p for p in input_path.rglob("*") if p.is_file())
        if input_path.is_dir()
        else [input_path]
    )

    for fp in files:
        suffix = fp.suffix.lower()
        if suffix == ".jsonl":
            for line_no, line in enumerate(fp.read_text(encoding="utf-8").splitlines(), start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                row = json.loads(stripped)
                content = str(row.get("content") or row.get("description") or row.get("text") or "").strip()
                if not content:
                    logger.debug("Skipping empty JSONL row %s:%d", fp.name, line_no)
                    continue
                docs.append(
                    MemoryDocument(
                        doc_id=row.get("doc_id") or row.get("id"),
                        collection=collection,
                        content=content,
                        title=row.get("title"),
                        doc_type=row.get("doc_type", doc_type),
                        asset_id=row.get("asset_id") or row.get("equipment_id") or asset_id,
                        zone_id=row.get("zone_id") or zone_id,
                        equipment_class=row.get("equipment_class"),
                        severity=row.get("severity"),
                        source=row.get("source") or f"{fp.name}:{line_no}",
                        doc_version=str(row.get("doc_version") or doc_version),
                        provenance=row.get("provenance", "ingested_jsonl"),
                        approved_by=row.get("approved_by") or approved_by,
                        metadata={
                            k: v
                            for k, v in row.items()
                            if k not in {"content", "description", "text", "doc_id", "id", "title"}
                        },
                    )
                )
        elif suffix in {".md", ".txt"}:
            text = fp.read_text(encoding="utf-8").strip()
            if not text:
                continue
            first_line = text.splitlines()[0].lstrip("#").strip()
            docs.append(
                MemoryDocument(
                    collection=collection,
                    content=text,
                    title=first_line[:120] or fp.stem,
                    doc_type=doc_type,
                    asset_id=asset_id,
                    zone_id=zone_id,
                    source=str(fp.as_posix()),
                    doc_version=doc_version,
                    provenance="ingested_document",
                    approved_by=approved_by,
                )
            )
    return docs


async def run_cli(args: argparse.Namespace) -> int:
    collection = MemoryCollection(args.collection)
    docs = load_documents_from_path(
        Path(args.input),
        collection,
        doc_type=args.doc_type,
        doc_version=args.version,
        asset_id=args.asset_id,
        zone_id=args.zone_id,
        approved_by=args.approved_by,
    )
    print(f"Loaded {len(docs)} document(s) for collection '{collection.value}'")

    if args.dry_run:
        for d in docs[:10]:
            print(f"  [dry-run] id={d.resolved_id()} source={d.source} title={d.title}")
        return 0

    ingested = 0
    for d in docs:
        await ingest_document(d, approved=bool(args.approved_by))
        ingested += 1
    print(f"Idempotently upserted {ingested} document(s) into '{collection.value}'")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="NOVA Idempotent pgvector Ingestion CLI")
    parser.add_argument("--collection", required=True, choices=[c.value for c in MemoryCollection])
    parser.add_argument("--input", required=True, help="JSONL file or directory of Markdown/text docs")
    parser.add_argument("--doc-type", default="manual")
    parser.add_argument("--version", default="1.0")
    parser.add_argument("--asset-id", default=None)
    parser.add_argument("--zone-id", default=None)
    parser.add_argument("--approved-by", default=None, help="Required for supervisory collections")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    return asyncio.run(run_cli(args))


if __name__ == "__main__":
    raise SystemExit(main())
