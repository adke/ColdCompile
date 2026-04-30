import logging

from jobspy import scrape_jobs

from .domain_utils import normalize_email_domain
from .job_filters import job_filter_reason
from .scraper_config import SCRAPER_CONFIG

logger = logging.getLogger(__name__)


def _parse_domain(url: str) -> str:
    """Extract the likely company email domain from a URL."""
    return normalize_email_domain(url)


def _jobspy_site_strings(requested: list[str]) -> list[str]:
    """Keep only site names supported by the installed python-jobspy `Site` enum."""
    from jobspy.scrapers import Site  # type: ignore[import-untyped]

    allowed = {m.name.lower() for m in Site}
    normalized = [str(s).strip().lower().replace("-", "_") for s in requested]
    kept = [s for s in normalized if s in allowed]
    dropped = sorted({s for s in normalized if s not in allowed})
    if dropped:
        logger.warning(
            "[scraper] Dropping unsupported site(s) for this JobSpy build: %s (supported: %s)",
            dropped,
            sorted(allowed),
        )
    if not kept:
        fallback = sorted(allowed)
        logger.warning("[scraper] No valid sites in config; using %s", fallback)
        return fallback
    return kept


def scrape_new_grad_jobs(config: dict | None = None) -> list[dict]:
    """Scrape jobs from all configured sources and filter for software roles.

    Returns a list of normalized job dicts.
    """
    cfg = config or SCRAPER_CONFIG
    queries = cfg.get("search_queries", SCRAPER_CONFIG["search_queries"])
    sites = _jobspy_site_strings(cfg.get("sites", SCRAPER_CONFIG["sites"]))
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
            employment_type = str(rd.get("job_type") or rd.get("employment_type") or "").strip()
            rejection_reason = job_filter_reason(title, description, employment_type)
            if rejection_reason:
                logger.info(
                    "[scraper] Filtered out %s at %s: %s",
                    title,
                    company,
                    rejection_reason,
                )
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
                "job_type": employment_type,
            }
            all_jobs.append(job)

    logger.info("[scraper] Total filtered jobs: %d", len(all_jobs))
    return all_jobs
