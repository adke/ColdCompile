"""Outreach API: per-contact touch timeline, LLM compose, and Gmail drafts.

The compose flow is intentionally lighter than the full LangGraph pipeline: it
only needs company research (cache-first, Tavily fallback), the resume, the
contact's prior touches, and an optional free-text prompt. It never scrapes,
verifies, or discovers contacts.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.core.nodes import (
    classify_node,
    compose_email,
    create_gmail_draft,
    research_company,
    resume_node,
)

from ..services import outreach_store, settings_store

logger = logging.getLogger(__name__)

router = APIRouter()


def _load_resume_text() -> str:
    from pypdf import PdfReader

    path = settings_store.resume_path()
    if not path.exists():
        raise HTTPException(
            status_code=400,
            detail=f"Resume PDF not found at {path}. Upload one via Settings.",
        )
    reader = PdfReader(str(path))
    return "\n".join(page.extract_text() or "" for page in reader.pages)[:8000]


class AddContactBody(BaseModel):
    company: str
    name: str = ""
    email: str
    position: str = ""
    domain: str = ""


class ComposeBody(BaseModel):
    company: str
    name: str = ""
    email: str = ""
    position: str = ""
    domain: str = ""
    mode: Literal["initial", "follow_up"] = "initial"
    prompt: str = ""


class DraftBody(BaseModel):
    company: str
    name: str = ""
    email: str
    position: str = ""
    domain: str = ""
    subject: str
    body: str
    mode: Literal["initial", "follow_up"] = "initial"
    prompt: Optional[str] = None


@router.get("/contacts")
def list_outreach_contacts() -> list[dict]:
    return outreach_store.list_contacts()


@router.post("/contacts", status_code=201)
def add_outreach_contact(body: AddContactBody) -> dict:
    if not body.company.strip() or not body.email.strip():
        raise HTTPException(status_code=400, detail="company and email are required")
    return outreach_store.add_contact(
        company=body.company.strip(),
        name=body.name.strip(),
        email=body.email.strip(),
        position=body.position.strip(),
        domain=body.domain.strip(),
    )


def _compose_blocking(body: ComposeBody, resume_text: str) -> dict:
    research = research_company(body.company, body.domain)
    context = research.get("company_context", "")
    domain = research.get("company_domain", "") or body.domain

    industry = ""
    if context:
        try:
            industry = classify_node(
                {"company_name": body.company, "company_context": context}
            ).get("company_industry", "")
        except Exception as e:  # pragma: no cover - local LLM may be offline
            logger.warning("[outreach] classify failed for %s: %s", body.company, e)

    resume_evidence = ""
    try:
        resume_evidence = resume_node({
            "company_name": body.company,
            "company_industry": industry,
            "company_context": context,
            "resume_text": resume_text,
        }).get("selected_internship", "")
    except Exception as e:  # pragma: no cover - local LLM may be offline
        logger.warning("[outreach] resume selection failed for %s: %s", body.company, e)
    if not resume_evidence:
        resume_evidence = resume_text[:2000]

    prior_touches: list[dict] = []
    if body.email:
        existing = outreach_store.find_contact(body.company, body.email)
        if existing:
            prior_touches = existing.get("touches", [])

    lead = {"name": body.name, "email": body.email, "position": body.position}
    result = compose_email(
        mode=body.mode,
        company=body.company,
        lead=lead,
        company_context=context,
        company_industry=industry,
        resume_evidence=resume_evidence,
        prior_touches=prior_touches,
        user_prompt=body.prompt,
    )
    return {"subject": result["subject"], "body": result["body"], "domain": domain}


@router.post("/compose")
async def compose(body: ComposeBody) -> dict:
    if not body.company.strip():
        raise HTTPException(status_code=400, detail="company is required")
    resume_text = _load_resume_text()
    try:
        return await asyncio.to_thread(_compose_blocking, body, resume_text)
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("[outreach] compose failed for %s: %s", body.company, e)
        raise HTTPException(status_code=502, detail=f"Failed to compose email: {e}")


@router.post("/draft", status_code=201)
async def create_draft(body: DraftBody) -> dict:
    if not body.email.strip():
        raise HTTPException(status_code=400, detail="email is required")
    if not body.subject.strip() or not body.body.strip():
        raise HTTPException(status_code=400, detail="subject and body are required")
    try:
        draft_id = await asyncio.to_thread(
            create_gmail_draft, body.email.strip(), body.subject, body.body
        )
    except Exception as e:
        logger.exception("[outreach] gmail draft failed for %s: %s", body.email, e)
        raise HTTPException(status_code=502, detail=f"Failed to create Gmail draft: {e}")

    contact = outreach_store.append_touch(
        company=body.company.strip(),
        email=body.email.strip(),
        name=body.name.strip(),
        position=body.position.strip(),
        domain=body.domain.strip(),
        kind=body.mode,
        subject=body.subject,
        body=body.body,
        gmail_draft_id=draft_id,
        prompt=body.prompt,
    )
    return {"contact": contact, "gmail_draft_id": draft_id}
