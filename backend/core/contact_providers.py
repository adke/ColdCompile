import logging
import os
import re

import requests as http_requests
from tavily import TavilyClient
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from pydantic import BaseModel, Field

from .cache import read_cache, write_cache, run_stats
from .domain_utils import normalize_email_domain
from .email_verifier import verify_email
from .serper_client import serper_search

logger = logging.getLogger(__name__)

# Match nodes.LOCAL_OLLAMA_MODEL — small local model from `ollama list`.
LOCAL_OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "gemma3:latest")

HUNTER_TTL = 168  # 7 days
TAVILY_TTL = 168  # 7 days

# Hunter API department values (from docs)
# executive, it, finance, management, sales, legal, support, hr,
# marketing, communication, education, design, health, operations

ROLE_TO_DEPARTMENT: dict[str, str] = {
    "recruiter": "hr",
    "talent": "hr",
    "campus": "hr",
    "university": "hr",
    "manager": "management",
    "engineering": "management",
    "director": "management",
}

RECRUITER_KEYWORDS = {
    "recruiter", "recruiting", "talent", "campus", "university",
    "people", "early career", "human resources", "hr ", "staffing",
}
MANAGER_KEYWORDS = {
    "manager", "director", "head of", "vp", "vice president",
    "lead", "principal", "engineering manager", "staff",
}


def _department_for_role(target_role: str) -> str | None:
    """Map a target_role string to a Hunter API department value."""
    target_lower = target_role.lower()
    for keyword, department in ROLE_TO_DEPARTMENT.items():
        if keyword in target_lower:
            return department
    return None


def _hunter_cache_key(company: str, department: str | None = None) -> str:
    key = company.strip().lower()
    if department:
        key += f"|dept:{department}"
    return key


def _hunter_domain_search_params(
    domain: str, offset: int, department: str | None = None
) -> dict:
    params: dict = {
        "domain": domain,
        "api_key": os.environ["HUNTER_API_KEY"],
        "limit": 10,
        "offset": offset,
        "type": "personal",
        "required_field": "full_name",
    }
    if department:
        params["department"] = department
    return params


def _get_llm():
    return ChatOpenAI(
        model=LOCAL_OLLAMA_MODEL,
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        temperature=0.0,
    )


def _role_score(entry: dict, target_role: str) -> int:
    """Score how well a Hunter email entry matches the target role."""
    position = (entry.get("position") or "").lower()
    department = (entry.get("department") or "").lower()
    target_lower = target_role.lower()

    is_recruiter_target = any(
        kw in target_lower
        for kw in ("recruiter", "talent", "campus", "university", "hr")
    )
    is_manager_target = any(
        kw in target_lower
        for kw in ("manager", "engineering", "management", "director")
    )

    score = 0
    if is_recruiter_target:
        if department == "hr":
            score += 10
        if any(kw in position for kw in RECRUITER_KEYWORDS):
            score += 20
    elif is_manager_target:
        if department in ("management", "executive"):
            score += 10
        if any(kw in position for kw in MANAGER_KEYWORDS):
            score += 20
    return score


# ---------------------------------------------------------------------------
# Provider 1: Hunter  (filtered first, unfiltered fallback)
# ---------------------------------------------------------------------------
class HunterProvider:
    @staticmethod
    def find_contact(
        company: str,
        exclude: set[str],
        *,
        domain: str,
        target_role: str = "",
        department: str | None = None,
    ) -> dict | None:
        """Query Hunter by domain. Uses department filter when provided.

        Returns a single Contact dict or None.
        """
        domain = normalize_email_domain(domain)
        if not domain:
            return None

        cache_key = _hunter_cache_key(company, department)
        cached = read_cache("hunter", cache_key, ttl_hours=HUNTER_TTL)
        if cached:
            contact = _pick_best_contact(cached, exclude, target_role)
            if contact:
                logger.info("[hunter] Using cached contact for %s -> %s", company, contact["email"])
                return contact
            if cached.get("exhausted"):
                logger.debug("[hunter] Cache exhausted for %s (dept=%s), no new contacts",
                             company, department or "all")
                return None

        offset = len(cached.get("emails", [])) if cached else 0

        try:
            logger.info(
                "[hunter] API call -> domain-search for '%s' (domain=%s, dept=%s, offset=%d)",
                company, domain, department or "all", offset,
            )
            run_stats["hunter_api_calls"] += 1
            resp = http_requests.get(
                "https://api.hunter.io/v2/domain-search",
                params=_hunter_domain_search_params(domain, offset, department),
                timeout=15,
            )

            if resp.status_code == 429 or (
                resp.status_code == 401
                and "usage" in resp.text.lower()
            ):
                logger.warning(
                    "[hunter] Quota exceeded (%s)", resp.status_code
                )
                return None

            resp.raise_for_status()

            body = resp.json()
            errors = body.get("errors") or []
            if errors:
                logger.error("[hunter] API errors for %s: %s", company, errors)
                return None

            data = body.get("data", {})
            new_emails = data.get("emails", [])
            logger.info(
                "[hunter] Got %d emails for %s (domain: %s, pattern: %s)",
                len(new_emails), company,
                data.get("domain", "?"), data.get("pattern", "?"),
            )

            if not new_emails:
                logger.info("[hunter] No emails found for %s (dept=%s), skipping cache",
                            company, department or "all")
                return None

            existing_emails = cached.get("emails", []) if cached else []
            merged_emails = existing_emails + new_emails

            cache_entry = {
                "domain": data.get("domain", "") or (cached or {}).get("domain", ""),
                "pattern": data.get("pattern", "") or (cached or {}).get("pattern", ""),
                "emails": merged_emails,
                "exhausted": len(new_emails) < 10,
            }
            write_cache("hunter", cache_key, cache_entry)

            return _pick_best_contact(cache_entry, exclude, target_role)

        except Exception as e:
            logger.error("[hunter] API error for %s: %s", company, e)
            return None

def _pick_best_contact(
    cached: dict, exclude: set[str], target_role: str
) -> dict | None:
    """Pick the best role-matched contact from cached Hunter results."""
    candidates = []
    for entry in cached.get("emails", []):
        email = entry.get("value", "")
        if email and email not in exclude:
            candidates.append(entry)

    if not candidates:
        return None

    candidates.sort(key=lambda e: _role_score(e, target_role), reverse=True)

    best = candidates[0]
    first = best.get("first_name", "")
    last = best.get("last_name", "")
    position = best.get("position", "") or best.get("department", "")
    return {
        "name": f"{first} {last}".strip(),
        "email": best["value"],
        "position": position,
        "source": "hunter",
    }


# ---------------------------------------------------------------------------
# Provider 2: Serper-based public email extraction (+ Tavily fallback)
# ---------------------------------------------------------------------------
def _serper_query_templates(company: str, domain: str, target_role: str) -> list[str]:
    """Fixed list of queries tried in order (no prioritization across them)."""
    role = (target_role or "").strip() or "recruiter"
    email_domain = f"@{domain}"
    return [
        f'{email_domain} "{company}" recruiter',
        f'{email_domain} "{company}" "talent acquisition"',
        f'{email_domain} "{company}" "engineering manager"',
        f'{email_domain} "{company}" "hiring manager"',
        f'site:linkedin.com/in "{company}" "{role}"',
        f'"{company}" team about contact {email_domain}',
    ]


def _tavily_snippets(query: str) -> list[dict]:
    """Fallback to Tavily when Serper returns nothing. Cached via namespace 'tavily'."""
    cache_key = f"tavily-fallback::{query}"
    cached = read_cache("tavily", cache_key, ttl_hours=TAVILY_TTL)
    if cached is not None:
        return cached.get("results", [])
    try:
        logger.info("[tavily-fallback] API call -> '%s'", query)
        run_stats["tavily_api_calls"] += 1
        client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
        response = client.search(query=query, search_depth="basic", max_results=5)
        results = [
            {
                "title": r.get("title", ""),
                "snippet": r.get("content", ""),
                "link": r.get("url", ""),
            }
            for r in response.get("results", [])
        ]
        write_cache("tavily", cache_key, {"results": results})
        return results
    except Exception as e:
        logger.error("[tavily-fallback] Error for '%s': %s", query, e)
        return []


def _snippet_text(result: dict) -> str:
    parts = [
        result.get("title") or "",
        result.get("snippet") or result.get("content") or "",
    ]
    return " ".join(p for p in parts if p)


def _extract_domain_emails(text: str, domain: str) -> list[str]:
    """Return `@domain` addresses in appearance order, deduped."""
    pattern = re.compile(
        rf"[a-zA-Z0-9._+\-]+@{re.escape(domain)}", re.IGNORECASE
    )
    seen: set[str] = set()
    ordered: list[str] = []
    for match in pattern.finditer(text):
        email = match.group(0).lower()
        if email in seen:
            continue
        seen.add(email)
        ordered.append(email)
    return ordered


class EmailPersonPairing(BaseModel):
    """Structured pairing of an email address with a person's name and title."""

    is_role_inbox: bool = Field(
        description=(
            "True if the email is a shared/role inbox such as info@, support@, "
            "careers@, hr@, hello@, contact@, admin@, team@, noreply@, etc. "
            "When true, set name and title to empty strings."
        )
    )
    name: str = Field(
        description=(
            "The person's full name. Prefer a name found near the email in the "
            "snippets. If none is found, infer from the email's local-part "
            "(e.g., john.doe@x.com -> 'John Doe'). Empty string if is_role_inbox "
            "is true."
        )
    )
    title: str = Field(
        description=(
            "The person's job title if found in the snippets. Empty string if not "
            "found — do NOT invent one. Empty string if is_role_inbox is true."
        )
    )


def _pair_email_with_person(
    email: str, snippets: list[dict], company: str
) -> tuple[str, str]:
    """Ask the local LLM to pair an email with a name (and optional title).

    Returns (name, title). Title may be empty when not identifiable.
    Skip (returns empty name) for shared/role inboxes like info@, careers@.
    """
    joined = "\n---\n".join(
        f"{_snippet_text(r)}"
        for r in snippets
        if email in (_snippet_text(r) or "").lower()
    ) or "\n---\n".join(_snippet_text(r) for r in snippets[:5])

    try:
        llm = _get_llm()
        structured_llm = llm.with_structured_output(EmailPersonPairing)
        messages = [
            SystemMessage(
                content=(
                    "Given an email address and web search snippets, determine the "
                    "person's full name and job title. Prefer evidence found near "
                    "the email in the snippets; otherwise infer the name from the "
                    "email's local-part. Never invent a title. If the email is a "
                    "shared/role inbox, mark is_role_inbox=true and leave name "
                    "and title empty."
                )
            ),
            HumanMessage(
                content=(
                    f"Company: {company}\n"
                    f"Email: {email}\n\n"
                    f"Snippets:\n{joined[:3000]}"
                )
            ),
        ]
        result = structured_llm.invoke(messages)
        if not isinstance(result, EmailPersonPairing):
            logger.debug("[serper-pair] Unexpected LLM result type for %s: %r",
                         email, type(result))
            return "", ""
        if result.is_role_inbox:
            return "", ""
        return result.name.strip(), result.title.strip()
    except Exception as e:
        logger.debug("[serper-pair] LLM pairing failed for %s: %s", email, e)
        return "", ""


class SerperEmailProvider:
    @staticmethod
    def find_contact(
        company: str, target_role: str, domain: str, exclude: set[str]
    ) -> dict | None:
        """Find a real, published email at `domain` via Serper (Tavily fallback).

        Walks a fixed query list; for each query, scans organic snippets for
        `@domain` addresses in appearance order; returns the first one that is
        not in `exclude` and verifies as valid/catch_all via MyEmailVerifier.
        """
        domain = normalize_email_domain(domain)
        if not domain:
            return None

        queries = _serper_query_templates(company, domain, target_role)
        tried: set[str] = set()

        for query in queries:
            organic = serper_search(query, num=10)
            if not organic:
                organic = _tavily_snippets(query)
            if not organic:
                continue

            # Regex-scan snippets in API return order, left-to-right
            combined_text = "\n".join(_snippet_text(r) for r in organic)
            candidates = _extract_domain_emails(combined_text, domain)
            if not candidates:
                continue

            for email in candidates:
                if email in tried or email in exclude:
                    continue
                tried.add(email)

                result = verify_email(email)
                logger.info(
                    "[serper] Verifying %s (query='%s') -> %s", email, query, result
                )
                if result not in ("valid", "catch_all"):
                    continue

                name, title = _pair_email_with_person(email, organic, company)
                if not name:
                    # Skip addresses we can't attribute to a person (role
                    # accounts like info@, careers@ would leave name blank).
                    logger.debug("[serper] No name paired for %s; skipping", email)
                    continue

                logger.info("[serper] Found contact: %s <%s>", name, email)
                return {
                    "name": name,
                    "email": email,
                    "position": title,
                    "source": "serper",
                }

        return None


# ---------------------------------------------------------------------------
# Fallback chain — main entry point
# ---------------------------------------------------------------------------
def discover_contact(
    company: str,
    target_role: str,
    contacted_emails: list[str],
    *,
    company_domain: str,
) -> tuple[dict | None, str]:
    """Run the provider fallback chain.

    Strategy:
      1. Hunter filtered by department (hr or management based on target_role)
      2. Hunter unfiltered (broad fallback)
      3. Serper-based public email extraction (Tavily as within-provider fallback)

    Returns (contact_dict, status) where status is 'pending' or 'no_lead_found'.
    """
    company_domain = normalize_email_domain(company_domain)
    if not company_domain:
        logger.info("[discover] No usable email domain for %s", company)
        return None, "no_lead_found"

    exclude = set(contacted_emails)
    department = _department_for_role(target_role)
    logger.info(
        "[discover] Starting contact discovery for %s (dept=%s, excluding %d emails)",
        company, department or "?", len(exclude),
    )

    # 1. Hunter filtered query (when we have a department hint)
    if department:
        contact = HunterProvider.find_contact(
            company, exclude,
            domain=company_domain, target_role=target_role, department=department,
        )
        if contact:
            logger.info("[discover] Found via Hunter (dept=%s): %s <%s>",
                        department, contact["name"], contact["email"])
            return contact, "pending"

    # 2. Hunter broad fallback
    contact = HunterProvider.find_contact(
        company, exclude,
        domain=company_domain, target_role=target_role,
    )
    if contact:
        logger.info("[discover] Found via Hunter (broad): %s <%s>",
                    contact["name"], contact["email"])
        return contact, "pending"

    # 3. Serper-based public email extraction (+ Tavily fallback)
    contact = SerperEmailProvider.find_contact(
        company, target_role, company_domain, exclude
    )
    if contact:
        logger.info("[discover] Found via Serper extraction: %s <%s>",
                    contact["name"], contact["email"])
        return contact, "pending"

    logger.info("[discover] No contact found for %s", company)
    return None, "no_lead_found"
