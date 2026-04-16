import logging
import re
from urllib.parse import urlparse

from jobspy import scrape_jobs

from scraper_config import SCRAPER_CONFIG, POSITIVE_KEYWORDS, NEGATIVE_KEYWORDS

_NEGATIVE_TITLE_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(kw.strip()) for kw in NEGATIVE_KEYWORDS) + r")\b",
    re.IGNORECASE,
)

logger = logging.getLogger(__name__)


def _parse_domain(url: str) -> str:
    """Extract clean hostname from a URL (mirrors nodes._parse_host)."""
    if not url or not isinstance(url, str):
        return ""
    try:
        parsed = urlparse(url)
        host = parsed.hostname or ""
        if host.startswith("www."):
            host = host[4:]
        return host if "." in host else ""
    except Exception:
        return ""


def _keyword_score(title: str, description: str) -> int:
    """Score a job by positive/negative keyword matches. Higher = more likely new-grad."""
    title_lower = title.lower()
    desc_lower = (description or "")[:2000].lower()
    text = f"{title_lower} {desc_lower}"

    score = 0
    for kw in POSITIVE_KEYWORDS:
        if kw in title_lower:
            score += 10
        elif kw in desc_lower:
            score += 3

    for kw in NEGATIVE_KEYWORDS:
        if kw in title_lower:
            score -= 20
        elif kw in desc_lower:
            score -= 5

    return score


def _passes_filter(title: str, description: str) -> bool:
    """Return True if the job looks like a new-grad / entry-level role."""
    return not _NEGATIVE_TITLE_RE.search(title)


def scrape_new_grad_jobs(config: dict | None = None) -> list[dict]:
    """Scrape jobs from all configured sources and filter for new-grad roles.

    Returns a list of normalized job dicts.
    """
    cfg = config or SCRAPER_CONFIG
    queries = cfg.get("search_queries", SCRAPER_CONFIG["search_queries"])
    sites = cfg.get("sites", SCRAPER_CONFIG["sites"])
    results_per_query = cfg.get("results_per_query", 25)
    hours_old = cfg.get("hours_old", 72)
    location = cfg.get("location", "")

    all_jobs: list[dict] = []
    seen_urls: set[str] = set()

    for query in queries:
        logger.info("[scraper] Searching: '%s' on %s", query, sites)
        try:
            df = scrape_jobs(
                site_name=sites,
                search_term=query,
                location=location if location else None,
                hours_old=hours_old,
                results_wanted=results_per_query,
                country_indeed="USA",
            )
        except Exception as e:
            logger.error("[scraper] JobSpy error for query '%s': %s", query, e)
            continue

        if df is None or df.empty:
            logger.info("[scraper] No results for '%s'", query)
            continue

        logger.info("[scraper] Got %d raw results for '%s'", len(df), query)

        for _, row in df.iterrows():
            rd = row.to_dict()
            title = str(rd.get("title") or "").strip()
            company = str(rd.get("company") or "").strip()
            job_url = str(rd.get("job_url") or "").strip()

            if not title or not company or not job_url:
                continue
            if job_url in seen_urls:
                continue
            seen_urls.add(job_url)

            description = str(row.get("description") or "").strip()
            if not _passes_filter(title, description):
                print(f"Filtered out: {title} at {company}")
                continue

            company_url_direct = str(row.get("company_url_direct") or "").strip()
            domain = _parse_domain(company_url_direct)

            job = {
                "title": title,
                "company": company,
                "location": str(row.get("location") or "").strip(),
                "job_url": job_url,
                "description": description[:5000],
                "source": str(row.get("site") or "").strip(),
                "date_posted": str(row.get("date_posted") or "").strip(),
                "company_domain": domain,
            }
            all_jobs.append(job)

    logger.info("[scraper] Total filtered jobs: %d", len(all_jobs))
    return all_jobs
