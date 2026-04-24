"""Contacts API: history + export."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from backend.core.paths import CONTACTED_PATH

from ..services.scheduler_service import _load_contacted

router = APIRouter()


@router.get("")
def list_contacts() -> dict[str, list[dict]]:
    return _load_contacted()


@router.get("/flat")
def list_contacts_flat() -> list[dict]:
    contacted = _load_contacted()
    flat: list[dict] = []
    for company, rows in contacted.items():
        for row in rows:
            flat.append({**row, "company": company})
    flat.sort(key=lambda r: (r.get("date") or ""), reverse=True)
    return flat


@router.get("/export")
def export_contacts():
    if not CONTACTED_PATH.exists():
        CONTACTED_PATH.write_text("{}")
    return FileResponse(
        path=str(CONTACTED_PATH),
        media_type="application/json",
        filename="contacted.json",
    )
