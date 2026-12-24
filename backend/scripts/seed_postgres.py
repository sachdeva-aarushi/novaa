"""
backend/scripts/seed_postgres.py — Standalone CLI utility to migrate & seed PostgreSQL.

Usage:
    python backend/scripts/seed_postgres.py [POSTGRES_URL]
Example:
    python backend/scripts/seed_postgres.py "postgresql://postgres:password@localhost:5432/nova"
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# Ensure repo root is on sys.path
_repo_root = str(Path(__file__).resolve().parent.parent.parent)
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from backend.db.postgres_db import (
    init_postgres_db,
    seed_postgres_topology,
    close_postgres_pool,
    get_pg_pool,
)


async def main() -> None:
    if len(sys.argv) > 1:
        os.environ["POSTGRES_URL"] = sys.argv[1]

    url = os.environ.get("POSTGRES_URL") or os.environ.get("DATABASE_URL")
    if not url:
        print("Error: No POSTGRES_URL or DATABASE_URL provided.")
        print("Usage: python backend/scripts/seed_postgres.py <connection_url>")
        sys.exit(1)

    print(f"Connecting to PostgreSQL at: {url}...")
    pool = await get_pg_pool()
    if not pool:
        print("Failed to connect to PostgreSQL. Please verify credentials and host.")
        sys.exit(1)

    print("Creating PostgreSQL tables...")
    schema_ok = await init_postgres_db()
    if not schema_ok:
        print("Error initializing schema.")
        await close_postgres_pool()
        sys.exit(1)

    print("Seeding reference plant topology, assets, sensors, and permits...")
    seed_ok = await seed_postgres_topology()
    if seed_ok:
        print("✅ PostgreSQL database successfully migrated and seeded!")
    else:
        print("❌ Failed to seed PostgreSQL database.")

    await close_postgres_pool()


if __name__ == "__main__":
    asyncio.run(main())
