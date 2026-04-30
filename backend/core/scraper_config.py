"""Scraper configuration.

- **Defaults** are defined here (`_DEFAULTS`, keyword lists) and copied into
  `SCRAPER_CONFIG` / `POSITIVE_KEYWORDS` / `NEGATIVE_KEYWORDS` at import time.
- **Disk** (`backend/data/scraper_config.json`): call `load_from_disk()` once at
  process startup (FastAPI lifespan in `app.main`, and the outreach CLI) to
  overlay saved values onto those defaults. Missing file = keep defaults.
- **Saves** (`save_to_disk`): the UI writes JSON and updates the same in-memory
  dicts in place so running code sees changes without restarting.
"""

from __future__ import annotations

import json
import logging

from .paths import SCRAPER_CONFIG_PATH

logger = logging.getLogger(__name__)

_DEFAULTS: dict = {
    # Multiple queries × sites × results_per_query grows the raw pool before the same
    # software/full-time filters in job_filters.py. Prefer SWE-shaped phrases that
    # match titles users want (new grad / entry / campus), not broad "engineer" terms.
    "search_queries": [
        "software engineer new grad",
        "new grad software developer 2026",
        "entry level software engineer",
        "junior software engineer",
        "associate software engineer",
        "graduate software engineer",
        "early career software engineer",
        "university software engineer",
        "campus hire software engineer",
        "SDE new graduate",
        "software development engineer I",
    ],
    "location": "San Francisco, California",
    "sites": ["linkedin", "indeed", "glassdoor", "zip_recruiter"],
    "interval_minutes": 30,
    # JobSpy applies this per site; higher values pull more rows per query before dedup.
    "results_per_query": 30,
    # Wider recency window pulls more distinct postings; relevance is unchanged.
    "hours_old": 168,
    "target_role": "University Recruiter",
    # Raise cap so cycles can persist more passes after filtering (was leaving matches unused).
    "max_jobs_per_cycle": 20,
}

_DEFAULT_POSITIVE_KEYWORDS: list[str] = [
    "new grad", "new graduate", "entry level", "entry-level",
    "junior", "early career", "university", "recent graduate",
    "associate software", "associate engineer",
    "0-2 years", "0-1 years", "1-2 years",
    "2025", "2026",
    "campus", "intern to full", "rotational",
]

_DEFAULT_NEGATIVE_KEYWORDS: list[str] = [
    "senior", "staff", "principal", "lead", "architect",
    "director", "manager", "head of", "vp ",
    "7+", "8+", "10+", "5+ years", "7+ years", "10+ years",
    "distinguished",
]

SCRAPER_CONFIG: dict = dict(_DEFAULTS)
POSITIVE_KEYWORDS: list[str] = list(_DEFAULT_POSITIVE_KEYWORDS)
NEGATIVE_KEYWORDS: list[str] = list(_DEFAULT_NEGATIVE_KEYWORDS)


def _apply(data: dict) -> None:
    """Mutate module-level state from a config dict."""
    for key in _DEFAULTS:
        if key in data:
            SCRAPER_CONFIG[key] = data[key]

    positive = data.get("positive_keywords")
    if isinstance(positive, list):
        POSITIVE_KEYWORDS.clear()
        POSITIVE_KEYWORDS.extend(str(k) for k in positive)

    negative = data.get("negative_keywords")
    if isinstance(negative, list):
        NEGATIVE_KEYWORDS.clear()
        NEGATIVE_KEYWORDS.extend(str(k) for k in negative)


def load_from_disk() -> None:
    """(Re)load scraper_config.json into module-level state. Silent on missing."""
    if not SCRAPER_CONFIG_PATH.exists():
        return
    try:
        data = json.loads(SCRAPER_CONFIG_PATH.read_text())
        if isinstance(data, dict):
            _apply(data)
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("[scraper_config] Failed to load %s: %s", SCRAPER_CONFIG_PATH, e)


def save_to_disk(new_config: dict) -> dict:
    """Atomically write new config values and refresh the in-memory dict.

    `new_config` may include any subset of the ScraperConfig fields plus
    `positive_keywords` / `negative_keywords`. Unknown keys are ignored.
    """
    merged: dict = {**SCRAPER_CONFIG}
    for key in _DEFAULTS:
        if key in new_config:
            merged[key] = new_config[key]
    merged["positive_keywords"] = (
        list(new_config["positive_keywords"])
        if isinstance(new_config.get("positive_keywords"), list)
        else list(POSITIVE_KEYWORDS)
    )
    merged["negative_keywords"] = (
        list(new_config["negative_keywords"])
        if isinstance(new_config.get("negative_keywords"), list)
        else list(NEGATIVE_KEYWORDS)
    )

    SCRAPER_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SCRAPER_CONFIG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, indent=2))
    tmp.replace(SCRAPER_CONFIG_PATH)

    _apply(merged)
    return get_full_config()


def get_full_config() -> dict:
    """Return the complete ScraperConfig including keyword lists."""
    return {
        **SCRAPER_CONFIG,
        "positive_keywords": list(POSITIVE_KEYWORDS),
        "negative_keywords": list(NEGATIVE_KEYWORDS),
    }
