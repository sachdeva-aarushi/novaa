"""
DEPRECATED (Phase 2): Superseded by ``backend/db/db.py`` (``get_db()``) and
``backend/api/routes_readings.py``.

backend/agents/sensor_watcher.py — SensorWatcher agent for 10-second polling loop.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import warnings
from typing import Any

from backend.db.db import get_canonical_db_path

logger = logging.getLogger(__name__)


class SensorWatcher:
    """DEPRECATED: Polls sensor_readings table on a 10-second loop."""

    def __init__(self, db_path: str | None = None) -> None:
        warnings.warn(
            "SensorWatcher is deprecated; use backend.db.db.get_db() instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        self.db_path = get_canonical_db_path(db_path)

    async def get_latest_readings(self) -> dict[str, dict[str, Any]]:
        """Pull the most recent reading per zone per sensor type from SQLite."""
        def _sync_query() -> dict[str, dict[str, Any]]:
            conn = sqlite3.connect(self.db_path)
            try:
                rows = conn.execute("""
                    SELECT zone_id, sensor_type, value, unit, ts
                    FROM sensor_readings sr1
                    WHERE ts = (
                        SELECT MAX(ts) FROM sensor_readings sr2
                        WHERE sr2.zone_id = sr1.zone_id
                          AND sr2.sensor_type = sr1.sensor_type
                    )
                    ORDER BY zone_id, sensor_type
                """).fetchall()

                readings: dict[str, dict[str, Any]] = {}
                for row in rows:
                    zone, sensor, value, unit, ts = row
                    if zone not in readings:
                        readings[zone] = {}
                    readings[zone][sensor] = {"value": value, "unit": unit, "ts": ts}

                return readings
            finally:
                conn.close()

        return await asyncio.to_thread(_sync_query)
