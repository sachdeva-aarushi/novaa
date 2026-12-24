"""backend/api/routes_readings.py — Endpoints for sensor readings and pending permits."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from backend.db.db import get_db

router = APIRouter(prefix="/api", tags=["readings"])


@router.get("/readings/latest")
async def get_latest_readings() -> dict[str, dict[str, Any]]:
    """Return the most recent reading per zone per sensor type from SQLite."""
    async with get_db() as db:
        cur = await db.execute("""
            SELECT zone_id, sensor_type, value, unit, ts
            FROM sensor_readings sr1
            WHERE ts = (
                SELECT MAX(ts) FROM sensor_readings sr2
                WHERE sr2.zone_id = sr1.zone_id
                  AND sr2.sensor_type = sr1.sensor_type
            )
            ORDER BY zone_id, sensor_type
        """)
        rows = await cur.fetchall()

    readings: dict[str, dict[str, Any]] = {}
    for row in rows:
        zone, sensor, value, unit, ts = row["zone_id"], row["sensor_type"], row["value"], row["unit"], row["ts"]
        if zone not in readings:
            readings[zone] = {}
        readings[zone][sensor] = {"value": value, "unit": unit, "ts": ts}
    return readings


@router.get("/readings/history")
async def get_readings_history(
    zone_id: str = Query("Z-03"),
    sensor_type: str = Query("gas_lel"),
    limit: int = Query(20, ge=1, le=100),
) -> list[dict[str, Any]]:
    """Return the last N real readings for a zone and sensor type."""
    async with get_db() as db:
        cur = await db.execute(
            """
            SELECT id, ts, zone_id, sensor_type, value, unit, is_anomaly, cycle_num
            FROM sensor_readings
            WHERE zone_id = ? AND sensor_type = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (zone_id, sensor_type, limit),
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


@router.get("/permits/pending")
async def get_pending_permits(case_id: str | None = Query(None)) -> list[dict[str, Any]]:
    """Return all pending permit proposals."""
    async with get_db() as db:
        if case_id:
            cur = await db.execute(
                "SELECT * FROM pending_permits WHERE status = 'pending' AND case_id = ? ORDER BY created_at DESC",
                (case_id,),
            )
        else:
            cur = await db.execute(
                "SELECT * FROM pending_permits WHERE status = 'pending' ORDER BY created_at DESC",
            )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


@router.get("/permits/{permit_id}")
async def get_permit_by_id(permit_id: str) -> dict[str, Any]:
    """Return a single permit row by ID."""
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM pending_permits WHERE id = ?", (permit_id,))
        row = await cur.fetchone()
        if not row:
            cur = await db.execute("SELECT * FROM permits WHERE permit_id = ?", (permit_id,))
            row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Permit not found")
        return dict(row)
