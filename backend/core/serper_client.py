import logging
import os

import requests as http_requests

from .cache import read_cache, write_cache, run_stats

logger = logging.getLogger(__name__)

SERPER_TTL = 168  # 7 days
SERPER_URL = "https://google.serper.dev/search"


def serper_search(query: str, num: int = 10) -> list[dict]:
    """Run a Serper Google search. Returns the `organic` results list.

    Results are cached for 7 days per exact query string.
    """
    cached = read_cache("serper", query, ttl_hours=SERPER_TTL)
    if cached is not None:
        return cached.get("organic", [])

    api_key = os.environ.get("SERPER_API_KEY")
    if not api_key:
        logger.warning("[serper] SERPER_API_KEY not set; skipping search")
        return []

    try:
        logger.info("[serper] API call -> '%s' (num=%d)", query, num)
        run_stats["serper_api_calls"] += 1
        resp = http_requests.post(
            SERPER_URL,
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "num": num},
            timeout=15,
        )

        if resp.status_code == 429:
            logger.warning("[serper] Rate-limited by API for '%s'", query)
            return []

        if resp.status_code == 400:
            logger.error(
                "[serper] Bad request for '%s': %s",
                query,
                resp.text[:500],
            )
            return []

        resp.raise_for_status()
        organic = resp.json().get("organic", []) or []
        write_cache("serper", query, {"organic": organic})
        return organic
    except Exception as e:
        logger.error("[serper] Error for '%s': %s", query, e)
        return []
