import os
import re

import requests as http_requests
from tavily import TavilyClient
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

from cache import read_cache, write_cache
from rate_limiter import RateLimiter
from email_verifier import verify_email_smtp

HUNTER_TTL = 168  # 7 days
TAVILY_TTL = 168  # 7 days

hunter_limiter = RateLimiter("hunter_domain_search", 25)
tavily_limiter = RateLimiter("tavily_search", 1000)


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
    def find_contact(company: str, exclude: set[str]) -> dict | None:
        """Return a single Contact dict or None."""
        cached = read_cache("hunter", company, ttl_hours=HUNTER_TTL)
        if cached:
            contact = _pick_from_hunter_cache(cached, exclude)
            if contact:
                return contact
            if cached.get("exhausted"):
                return None

        if not hunter_limiter.can_call():
            return None

        offset = len(cached.get("emails", [])) if cached else 0

        try:
            resp = http_requests.get(
                "https://api.hunter.io/v2/domain-search",
                params={
                    "company": company,
                    "api_key": os.environ["HUNTER_API_KEY"],
                    "limit": 10,
                    "offset": offset,
                },
                timeout=15,
            )
            resp.raise_for_status()
            hunter_limiter.record_call()

            data = resp.json().get("data", {})
            new_emails = data.get("emails", [])

            existing_emails = cached.get("emails", []) if cached else []
            merged_emails = existing_emails + new_emails

            cache_entry = {
                "domain": data.get("domain", "") or (cached or {}).get("domain", ""),
                "pattern": data.get("pattern", "") or (cached or {}).get("pattern", ""),
                "emails": merged_emails,
                "exhausted": len(new_emails) < 10,
            }
            write_cache("hunter", company, cache_entry)

            return _pick_from_hunter_cache(cache_entry, exclude)

        except Exception as e:
            print(f"  [hunter] API error: {e}")
            return None

    @staticmethod
    def get_cached_pattern(company: str) -> tuple[str, str] | None:
        """Return (domain, pattern) from cache if available."""
        cached = read_cache("hunter", company, ttl_hours=HUNTER_TTL)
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
            return None

        for name, title in names:
            email = _apply_pattern(name, domain, pattern)
            if not email or email in exclude:
                continue
            result = verify_email_smtp(email)
            if result in ("valid", "catch_all"):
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
        return [tuple(p) for p in cached.get("people", [])]

    if not tavily_limiter.can_call():
        return []

    try:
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
            write_cache("tavily", cache_key, {"people": []})
            return []

        # Use LLM to extract names and titles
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
        write_cache("tavily", cache_key, {"people": people})
        return people

    except Exception as e:
        print(f"  [tavily-people] Error: {e}")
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
    company: str, target_role: str, contacted_emails: list[str]
) -> tuple[dict | None, str]:
    """Run the provider fallback chain.

    Returns (contact_dict, status) where status is 'pending' or 'no_lead_found'.
    """
    exclude = set(contacted_emails)

    # 1. Hunter (cache-first)
    contact = HunterProvider.find_contact(company, exclude)
    if contact:
        return contact, "pending"

    # 2. Check for Hunter-confirmed pattern (needed for providers 2 & 3)
    pattern_info = HunterProvider.get_cached_pattern(company)
    if not pattern_info:
        # No confirmed pattern — cannot generate emails safely
        return None, "no_lead_found"

    domain, pattern = pattern_info

    # 3. Tavily people search + confirmed pattern
    contact = TavilyPeopleProvider.find_contact(
        company, target_role, domain, pattern, exclude
    )
    if contact:
        return contact, "pending"

    return None, "no_lead_found"
