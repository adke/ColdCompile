"""Per-cycle metrics persisted to cycles.json for the dashboard timeline chart."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from backend.core.paths import CYCLES_PATH

logger = logging.getLogger(__name__)

MAX_RETAINED = 200


def _load() -> list[dict]:
    if not CYCLES_PATH.exists():
        return []
    try:
        data = json.loads(CYCLES_PATH.read_text())
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            cycles = data.get("cycles")
            if isinstance(cycles, list):
                return cycles
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("[cycles_store] Failed to read %s: %s", CYCLES_PATH, e)
    return []


def _save(cycles: list[dict]) -> None:
    CYCLES_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CYCLES_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cycles, indent=2))
    tmp.replace(CYCLES_PATH)


def record(stats: dict) -> dict:
    """Append a cycle entry and return the stored row."""
    cycles = _load()
    next_index = (cycles[-1]["cycle"] + 1) if cycles else 1
    row = {
        "cycle": stats.get("cycle", next_index),
        "scraped": int(stats.get("scraped", 0)),
        "new": int(stats.get("new", 0)),
        "drafted": int(stats.get("drafted", 0)),
        "no_lead": int(stats.get("no_lead", 0)),
        "bounced": int(stats.get("bounced", 0)),
        "failed": int(stats.get("failed", 0)),
        "timestamp": stats.get("timestamp") or datetime.now(timezone.utc).isoformat(),
    }
    cycles.append(row)
    if len(cycles) > MAX_RETAINED:
        cycles = cycles[-MAX_RETAINED:]
    _save(cycles)
    return row


def recent(limit: int = 10) -> list[dict]:
    cycles = _load()
    return cycles[-limit:]


def last() -> dict | None:
    cycles = _load()
    return cycles[-1] if cycles else None
