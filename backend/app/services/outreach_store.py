"""Read/modify/write helpers for the contact + touches store (contacted.json).

Builds on the per-company `contacted.json` layout (see `_append_contacted` in
`pipeline.py`) and exposes a contact-centric view where each person owns a list
of `touches` (initial email + follow-ups). Legacy flat entries are upgraded
on read via `_ensure_touches`, so older data keeps rendering.
"""

from __future__ import annotations

import secrets
from datetime import date
from typing import Optional

from .cycle_service import _load_contacted, _save_contacted


def _now_date() -> str:
    return str(date.today())


def _make_touch_id() -> str:
    return f"t_{secrets.token_hex(4)}"


def _same_email(a: str, b: str) -> bool:
    return bool(a) and bool(b) and a.strip().lower() == b.strip().lower()


def _ensure_touches(entry: dict) -> dict:
    """Backward-compat: synthesize a `touches` list for legacy flat entries.

    Legacy entries (pre-touches) stored only metadata, so the synthesized
    initial touch has an empty subject/body. Bounced contacts get no touch.
    """
    if isinstance(entry.get("touches"), list):
        return entry
    touches: list[dict] = []
    if entry.get("status") != "bounced":
        touches.append({
            "id": _make_touch_id(),
            "kind": "initial",
            "subject": entry.get("email_subject", "") or "",
            "body": "",
            "status": "draft",
            "gmail_draft_id": entry.get("gmail_draft_id"),
            "prompt": None,
            "date": entry.get("date", ""),
            "trigger": entry.get("trigger", "scraper"),
        })
    entry["touches"] = touches
    return entry


def _summarize(company: str, entry: dict) -> dict:
    """Flatten a stored entry into the shape the Outreach page consumes."""
    entry = _ensure_touches(entry)
    touches = entry.get("touches", [])
    last = touches[-1] if touches else None
    return {
        "company": company,
        "name": entry.get("name", ""),
        "email": entry.get("email", ""),
        "position": entry.get("position", ""),
        "source": entry.get("source", "unknown"),
        "domain": entry.get("company_domain", ""),
        "touches": touches,
        "touch_count": len(touches),
        "last_contacted": (last.get("date") if last else entry.get("date", "")) or "",
        "last_status": (last.get("status") if last else entry.get("status")) or "draft",
    }


def list_contacts() -> list[dict]:
    """Flat list of every contacted person across companies, newest first."""
    contacted = _load_contacted()
    out: list[dict] = []
    for company, rows in contacted.items():
        for row in rows:
            out.append(_summarize(company, dict(row)))
    out.sort(key=lambda c: (c.get("last_contacted") or ""), reverse=True)
    return out


def find_contact(company: str, email: str) -> Optional[dict]:
    """Return the summarized contact for (company, email), or None."""
    contacted = _load_contacted()
    for row in contacted.get(company, []):
        if _same_email(row.get("email", ""), email):
            return _summarize(company, dict(row))
    return None


def add_contact(
    *,
    company: str,
    name: str,
    email: str,
    position: str = "",
    domain: str = "",
) -> dict:
    """Add a manual contact. If the email already exists, return it unchanged."""
    contacted = _load_contacted()
    rows = contacted.setdefault(company, [])
    for row in rows:
        if _same_email(row.get("email", ""), email):
            return _summarize(company, dict(row))

    entry = {
        "name": name,
        "email": email,
        "position": position,
        "source": "manual",
        "company_domain": domain,
        "date": _now_date(),
        "trigger": "manual",
        "touches": [],
    }
    rows.append(entry)
    _save_contacted(contacted)
    return _summarize(company, dict(entry))


def append_touch(
    *,
    company: str,
    email: str,
    name: str = "",
    position: str = "",
    domain: str = "",
    kind: str,
    subject: str,
    body: str,
    gmail_draft_id: Optional[str] = None,
    prompt: Optional[str] = None,
) -> dict:
    """Append a touch to a contact, creating the contact if it does not exist."""
    contacted = _load_contacted()
    rows = contacted.setdefault(company, [])

    target: Optional[dict] = None
    for row in rows:
        if _same_email(row.get("email", ""), email):
            target = row
            break

    if target is None:
        target = {
            "name": name,
            "email": email,
            "position": position,
            "source": "manual",
            "company_domain": domain,
            "date": _now_date(),
            "trigger": "outreach",
            "touches": [],
        }
        rows.append(target)
    else:
        _ensure_touches(target)
        if domain and not target.get("company_domain"):
            target["company_domain"] = domain

    target.setdefault("touches", []).append({
        "id": _make_touch_id(),
        "kind": kind,
        "subject": subject,
        "body": body,
        "status": "draft",
        "gmail_draft_id": gmail_draft_id,
        "prompt": prompt,
        "date": _now_date(),
        "trigger": "outreach",
    })
    _save_contacted(contacted)
    return _summarize(company, dict(target))
