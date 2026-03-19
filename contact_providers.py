import logging
import os
import re

import requests as http_requests
from tavily import TavilyClient
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

from cache import read_cache, write_cache, run_stats
from rate_limiter import RateLimiter
from email_verifier import verify_email_smtp

logger = logging.getLogger(__name__)

HUNTER_TTL = 168  # 7 days
TAVILY_TTL = 168  # 7 days

hunter_limiter = RateLimiter("hunter_domain_search", 25)
tavily_limiter = RateLimiter("tavily_search", 1000)


def _hunter_cache_key(
    company: str, department: str | None, job_titles: str | None
) -> str:
    """Distinct cache entries per Domain Search filter set."""
    c = company.strip().lower()
    parts = [c]
    if department and department.strip():
        parts.append(f"dept:{department.strip().lower()}")
    if job_titles and job_titles.strip():
        parts.append(f"titles:{job_titles.strip().lower()}")
    return "|".join(parts)


def _hunter_domain_search_params(
    company: str, offset: int, department: str | None, job_titles: str | None
) -> dict:
    params: dict = {
        "company": company,
        "api_key": os.environ["HUNTER_API_KEY"],
        "limit": 10,
        "offset": offset,
    }
    if department and department.strip():
        params["department"] = department.strip()
    if job_titles and job_titles.strip():
        params["job_titles"] = job_titles.strip()
    return params


def _get_llm():
    return ChatOpenAI(
        model="mistral:latest",
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        temperature=0.0,
    )


# ---------------------------------------------------------------------------
# Provider 1: Hunter (cache-first, 25 API calls/month)
# ---------------------------------------------------------------------------
class HunterProvider:
    @staticmethod
    def find_contact(
        company: str,
        exclude: set[str],
        *,
        department: str | None = None,
        job_titles: str | None = None,
    ) -> dict | None:
        """Return a single Contact dict or None."""
        cache_key = _hunter_cache_key(company, department, job_titles)
        cached = read_cache("hunter", cache_key, ttl_hours=HUNTER_TTL)
        if cached:
            contact = _pick_from_hunter_cache(cached, exclude)
            if contact:
                logger.info("[hunter] Using cached contact for %s -> %s", company, contact["email"])
                return contact
            if cached.get("exhausted"):
                logger.debug("[hunter] Cache exhausted for %s, no new contacts", company)
                return None

        if not hunter_limiter.can_call():
            logger.warning("[hunter] Rate limit reached (%d/%d used), skipping API call for %s",
                           hunter_limiter.limit - hunter_limiter.remaining(), hunter_limiter.limit, company)
            return None

        offset = len(cached.get("emails", [])) if cached else 0

        try:
            logger.info(
                "[hunter] API call -> domain-search for '%s' (offset=%d, dept=%s, job_titles=%s)",
                company,
                offset,
                department or "-",
                (job_titles[:80] + "…") if job_titles and len(job_titles) > 80 else (job_titles or "-"),
            )
            run_stats["hunter_api_calls"] += 1
            resp = http_requests.get(
                "https://api.hunter.io/v2/domain-search",
                params=_hunter_domain_search_params(company, offset, department, job_titles),
                timeout=15,
            )
            resp.raise_for_status()
            hunter_limiter.record_call()

            data = resp.json().get("data", {})
            new_emails = data.get("emails", [])
            logger.info("[hunter] Got %d emails for %s (domain: %s)",
                        len(new_emails), company, data.get("domain", "?"))

            existing_emails = cached.get("emails", []) if cached else []
            merged_emails = existing_emails + new_emails

            cache_entry = {
                "domain": data.get("domain", "") or (cached or {}).get("domain", ""),
                "pattern": data.get("pattern", "") or (cached or {}).get("pattern", ""),
                "emails": merged_emails,
                "exhausted": len(new_emails) < 10,
            }
            write_cache("hunter", cache_key, cache_entry)

            return _pick_from_hunter_cache(cache_entry, exclude)

        except Exception as e:
            logger.error("[hunter] API error for %s: %s", company, e)
            return None

    @staticmethod
    def get_cached_pattern(
        company: str,
        *,
        department: str | None = None,
        job_titles: str | None = None,
    ) -> tuple[str, str] | None:
        """Return (domain, pattern) from cache if available."""
        cache_key = _hunter_cache_key(company, department, job_titles)
        cached = read_cache("hunter", cache_key, ttl_hours=HUNTER_TTL)
        if cached and cached.get("domain") and cached.get("pattern"):
            return cached["domain"], cached["pattern"]
        return None


def _pick_from_hunter_cache(cached: dict, exclude: set[str]) -> dict | None:
    for entry in cached.get("emails", []):
        email = entry.get("value", "")
        if email and email not in exclude:
            first = entry.get("first_name", "")
            last = entry.get("last_name", "")
            position = entry.get("position", "") or entry.get("department", "")
            return {
                "name": f"{first} {last}".strip(),
                "email": email,
                "position": position,
                "source": "hunter",
            }
    return None


# ---------------------------------------------------------------------------
# Provider 2: Tavily people search + Hunter-confirmed pattern
# ---------------------------------------------------------------------------
class TavilyPeopleProvider:
    @staticmethod
    def find_contact(
        company: str, target_role: str, domain: str, pattern: str, exclude: set[str]
    ) -> dict | None:
        """Search for people via Tavily, generate email using confirmed pattern."""
        names = _tavily_find_people(company, target_role)
        if not names:
            logger.debug("[tavily-people] No names found for %s", company)
            return None

        for name, title in names:
            email = _apply_pattern(name, domain, pattern)
            if not email or email in exclude:
                continue
            logger.debug("[tavily-people] Verifying generated email: %s", email)
            result = verify_email_smtp(email)
            if result in ("valid", "catch_all"):
                logger.info("[tavily-people] Found contact: %s <%s>", name, email)
                return {
                    "name": name,
                    "email": email,
                    "position": title,
                    "source": "tavily",
                }
        return None


def _tavily_find_people(company: str, target_role: str) -> list[tuple[str, str]]:
    """Return list of (name, title) from Tavily search. Cached."""
    cache_key = f"{company} {target_role} people"
    cached = read_cache("tavily", cache_key, ttl_hours=TAVILY_TTL)
    if cached:
        people = [tuple(p) for p in cached.get("people", [])]
        logger.info("[tavily] Using cached people search for %s (%d people)", company, len(people))
        return people

    if not tavily_limiter.can_call():
        logger.warning("[tavily] Rate limit reached, skipping people search for %s", company)
        return []

    try:
        logger.info("[tavily] API call -> people search for '%s %s'", company, target_role)
        run_stats["tavily_api_calls"] += 1
        client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
        response = client.search(
            query=f'"{company}" {target_role} site:linkedin.com',
            search_depth="basic",
            max_results=5,
        )
        tavily_limiter.record_call()

        snippets = "\n".join(
            r.get("content", "") for r in response.get("results", [])
        )

        if not snippets.strip():
            logger.info("[tavily] No results for people search: %s", company)
            write_cache("tavily", cache_key, {"people": []})
            return []

        llm = _get_llm()
        messages = [
            SystemMessage(
                content=(
                    "Extract people's names and job titles from these LinkedIn search "
                    "snippets. Only include people who work at the specified company.\n"
                    "Output one person per line in this exact format: Name | Title\n"
                    "If no relevant people are found, output NONE.\n"
                    "Output ONLY the lines, nothing else."
                )
            ),
            HumanMessage(content=f"Company: {company}\n\nSnippets:\n{snippets[:3000]}"),
        ]
        resp = llm.invoke(messages)
        people = _parse_people(resp.content)
        logger.info("[tavily] Found %d people for %s", len(people), company)
        write_cache("tavily", cache_key, {"people": people})
        return people

    except Exception as e:
        logger.error("[tavily-people] Error for %s: %s", company, e)
        return []


def _parse_people(text: str) -> list[tuple[str, str]]:
    if "NONE" in text.upper():
        return []
    people = []
    for line in text.strip().split("\n"):
        line = line.strip()
        if "|" in line:
            parts = line.split("|", 1)
            name = parts[0].strip()
            title = parts[1].strip()
            if name and len(name.split()) >= 2:
                people.append((name, title))
    return people


# ---------------------------------------------------------------------------
# Pattern application
# ---------------------------------------------------------------------------
def _apply_pattern(full_name: str, domain: str, pattern: str) -> str | None:
    """Generate email from name + domain + Hunter pattern string."""
    parts = full_name.strip().split()
    if len(parts) < 2:
        return None

    first = parts[0].lower()
    last = parts[-1].lower()
    fi = first[0]  # first initial
    li = last[0]   # last initial

    # Hunter patterns: {first}, {last}, {f}, {l}, {first}{last}, {f}{last}, etc.
    local = pattern
    local = local.replace("{first}", first)
    local = local.replace("{last}", last)
    local = local.replace("{f}", fi)
    local = local.replace("{l}", li)

    # Clean up any remaining braces (unknown pattern tokens)
    if "{" in local or "}" in local:
        return None

    email = f"{local}@{domain}"
    # Basic sanity check
    if not re.match(r"^[a-z0-9._+-]+@[a-z0-9.-]+\.[a-z]{2,}$", email):
        return None
    return email


# ---------------------------------------------------------------------------
# Fallback chain — main entry point
# ---------------------------------------------------------------------------
def discover_contact(
    company: str,
    target_role: str,
    contacted_emails: list[str],
    *,
    hunter_department: str | None = None,
    hunter_job_titles: str | None = None,
) -> tuple[dict | None, str]:
    """Run the provider fallback chain.

    Returns (contact_dict, status) where status is 'pending' or 'no_lead_found'.
    """
    exclude = set(contacted_emails)
    logger.info("[discover] Starting contact discovery for %s (excluding %d emails)", company, len(exclude))

    # 1. Hunter (cache-first)
    contact = HunterProvider.find_contact(
        company,
        exclude,
        department=hunter_department,
        job_titles=hunter_job_titles,
    )
    if contact:
        logger.info("[discover] Found via Hunter: %s <%s>", contact["name"], contact["email"])
        return contact, "pending"

    # 2. Check for Hunter-confirmed pattern (needed for providers 2 & 3)
    pattern_info = HunterProvider.get_cached_pattern(
        company,
        department=hunter_department,
        job_titles=hunter_job_titles,
    )
    if not pattern_info:
        logger.info("[discover] No Hunter pattern for %s, cannot generate emails", company)
        return None, "no_lead_found"

    domain, pattern = pattern_info
    logger.debug("[discover] Using Hunter pattern: %s@%s", pattern, domain)

    # 3. Tavily people search + confirmed pattern
    contact = TavilyPeopleProvider.find_contact(
        company, target_role, domain, pattern, exclude
    )
    if contact:
        logger.info("[discover] Found via Tavily+pattern: %s <%s>", contact["name"], contact["email"])
        return contact, "pending"

    logger.info("[discover] No contact found for %s", company)
    return None, "no_lead_found"
