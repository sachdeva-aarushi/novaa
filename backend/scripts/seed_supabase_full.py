"""
backend/scripts/seed_supabase_full.py — Reproducible, Idempotent Supabase Seeder.

Seeds into Supabase PostgreSQL + pgvector (384-dim BAAI/bge-small-en-v1.5):
  1. Reference plant topology (plants, units, assets, sensors, permits)
  2. Engineering & safety demo docs from data/knowledge/demo/*.md
  3. Migrated seed memory JSONL files from data/seed_memory/*.jsonl

Every document carries explicit provenance ('demo_knowledge_doc' / 'demo_seed_data'),
deterministic SHA-256 doc_id, source filename, and version='1.0' so re-running never
creates duplicates. Simulated/demo records are NEVER labelled as real plant history.

Usage:
    python backend/scripts/seed_supabase_full.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.config_reference_plant import normalize_asset_id
from backend.db.postgres_db import (
    close_postgres_pool,
    get_pg_pool,
    init_postgres_db,
    seed_postgres_topology,
)
from backend.memory.schema import MemoryCollection, MemoryDocument
from backend.memory.supabase_vector_store import ingest_document

SEED_MEMORY_DIR = REPO_ROOT / "data" / "seed_memory"
DEMO_KNOWLEDGE_DIR = REPO_ROOT / "data" / "knowledge" / "demo"

JSONL_TO_COLLECTION: Dict[str, Tuple[MemoryCollection, str, bool]] = {
    "safety_procedures.jsonl": (MemoryCollection.ENGINEERING_KNOWLEDGE, "sop", False),
    "equipment_context.jsonl": (MemoryCollection.ENGINEERING_KNOWLEDGE, "manual", False),
    "maintenance_history.jsonl": (MemoryCollection.INCIDENTS_HISTORICAL, "maintenance", False),
    "incidents_historical.jsonl": (MemoryCollection.INCIDENTS_HISTORICAL, "incident", False),
    "active_case_memory.jsonl": (MemoryCollection.INCIDENTS_HISTORICAL, "incident", False),
    "near_misses.jsonl": (MemoryCollection.NEAR_MISSES, "near_miss", False),
    "lessons_learned.jsonl": (MemoryCollection.LESSONS_LEARNED, "lesson", True),
    "risk_patterns.jsonl": (MemoryCollection.RISK_PATTERNS, "risk_pattern", True),
}


def _extract_doc_text(obj: Dict[str, Any]) -> str:
    for key in ("text_summary", "content", "summary", "text", "description"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return json.dumps(obj, sort_keys=True)


async def seed_demo_knowledge_markdown() -> int:
    if not DEMO_KNOWLEDGE_DIR.exists():
        return 0
    count = 0
    for md_file in sorted(DEMO_KNOWLEDGE_DIR.glob("*.md")):
        content = md_file.read_text(encoding="utf-8", errors="ignore").strip()
        if not content:
            continue
        stem = md_file.stem
        doc_type = "sop" if "_sop_" in stem else ("alarm_limit" if "_alm_" in stem else ("incident" if "_inc_" in stem else "manual"))
        asset_id = "F-201A" if "f201" in stem else ("K-201" if "c101" in stem else ("P-201A" if "p101" in stem else None))
        doc = MemoryDocument(
            collection=MemoryCollection.ENGINEERING_KNOWLEDGE,
            title=stem.replace("_", " "),
            content=content[:4000],
            doc_type=doc_type,
            asset_id=asset_id,
            source=f"data/knowledge/demo/{md_file.name}",
            doc_version="1.0",
            provenance="demo_knowledge_doc",
            metadata={"filename": md_file.name, "simulated_or_demo": True},
        )
        await ingest_document(doc, approved=False)
        count += 1
    return count


async def seed_memory_jsonl_files() -> Dict[str, int]:
    counts: Dict[str, int] = {}
    if not SEED_MEMORY_DIR.exists():
        return counts
    for filename, (collection, doc_type, needs_approval) in JSONL_TO_COLLECTION.items():
        fpath = SEED_MEMORY_DIR / filename
        if not fpath.exists():
            continue
        file_count = 0
        for line_no, raw in enumerate(fpath.read_text(encoding="utf-8").splitlines(), start=1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            text = _extract_doc_text(obj)
            raw_asset = obj.get("equipment_id") or obj.get("asset_id")
            asset_id = normalize_asset_id(raw_asset) if raw_asset else None
            zone_id = obj.get("zone_id")
            eq_class = obj.get("equipment_class")
            severity = obj.get("severity")
            title = obj.get("regulation_id") or obj.get("pattern_type") or obj.get("topic") or f"{filename}:{line_no}"
            doc = MemoryDocument(
                collection=collection,
                title=str(title),
                content=text,
                doc_type=doc_type,
                asset_id=asset_id,
                zone_id=str(zone_id) if zone_id else None,
                equipment_class=str(eq_class) if eq_class else None,
                severity=str(severity) if severity else None,
                source=f"data/seed_memory/{filename}#{line_no}",
                doc_version="1.0",
                provenance="demo_seed_data",
                approved_by="nova_seed_pipeline" if needs_approval else None,
                metadata={
                    "simulated_or_demo": True,
                    "original_file": filename,
                    "original_equipment_id": raw_asset,
                },
            )
            await ingest_document(doc, approved=needs_approval)
            file_count += 1
        counts[filename] = file_count
    return counts


async def print_db_counts() -> None:
    pool = await get_pg_pool()
    if pool is None:
        return
    async with pool.acquire() as conn:
        for tbl in ("plants", "units", "assets", "sensors", "permits", "nova_memory_documents"):
            cnt = await conn.fetchval(f"SELECT COUNT(*) FROM {tbl}")
            print(f"  table {tbl}: {cnt} rows")
        rows = await conn.fetch(
            "SELECT collection, COUNT(*) AS cnt FROM nova_memory_documents GROUP BY collection ORDER BY collection"
        )
        for r in rows:
            print(f"    collection {r['collection']}: {r['cnt']} docs")


async def main() -> int:
    print("=== NOVA Supabase Full Idempotent Seeder ===")
    ok_schema = await init_postgres_db()
    if not ok_schema:
        print("[ERROR] Failed to initialize Supabase PostgreSQL schema.")
        return 1

    ok_topo = await seed_postgres_topology()
    print(f"Topology seeded: {ok_topo}")

    md_count = await seed_demo_knowledge_markdown()
    print(f"Demo knowledge markdown docs upserted: {md_count}")

    jsonl_counts = await seed_memory_jsonl_files()
    print(f"Seed memory JSONL docs upserted: {sum(jsonl_counts.values())} {jsonl_counts}")

    print("\nVerified Supabase PostgreSQL row counts:")
    await print_db_counts()

    await close_postgres_pool()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
