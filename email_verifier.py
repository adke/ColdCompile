import logging
import os
import time

import requests as http_requests

from cache import read_cache, write_cache, run_stats

logger = logging.getLogger(__name__)

VERIFY_TTL_HOURS = 720  # 30 days
BASE = "https://client.myemailverifier.com/verifier"


def verify_email(email: str) -> str:
    """Return one of: 'valid', 'invalid', 'catch_all', 'unknown'.

    Backed by the MyEmailVerifier single-validation endpoint. Results are
    cached for 30 days per address.
    """
    cached = read_cache("email_verify", email, ttl_hours=VERIFY_TTL_HOURS)
    if cached is not None:
        return cached.get("result", "unknown")

    api_key = os.environ.get("MYEMAILVERIFIER_API_KEY")
    if not api_key:
        logger.error("[verify] MYEMAILVERIFIER_API_KEY not set; returning 'unknown'")
        return "unknown"

    url = f"{BASE}/validate_single/{email}/{api_key}"

    try:
        run_stats["myemailverifier_api_calls"] += 1
        resp = http_requests.get(url, timeout=15)

        if resp.status_code == 429:
            try:
                wait = int(resp.json().get("retryAfter", 60))
            except Exception:
                wait = 60
            logger.warning("[verify] Rate-limited by MyEmailVerifier, sleeping %ds", wait)
            time.sleep(wait)
            resp = http_requests.get(url, timeout=15)

        try:
            data = resp.json() if resp.content else {}
        except ValueError:
            logger.warning("[verify] Non-JSON response for %s: %s", email, resp.text[:200])
            return "unknown"

        if data.get("status") is False:
            logger.warning("[verify] API error for %s: %s", email, data.get("message"))
            return "unknown"

        result = _map_status(data)
        write_cache("email_verify", email, {"result": result, "raw": data})
        return result

    except Exception as e:
        logger.warning("[verify] Error verifying %s: %s", email, e)
        return "unknown"


def _map_status(data: dict) -> str:
    catch_all = str(data.get("catch_all", "")).lower() == "true"
    status = (data.get("Status") or "").strip().lower()
    if catch_all:
        return "catch_all"
    if status == "valid":
        return "valid"
    if status == "invalid":
        return "invalid"
    return "unknown"


def get_credits() -> int | None:
    """Return remaining MyEmailVerifier credits, or None on failure."""
    api_key = os.environ.get("MYEMAILVERIFIER_API_KEY")
    if not api_key:
        return None
    try:
        resp = http_requests.get(f"{BASE}/getcredits/{api_key}", timeout=10)
        resp.raise_for_status()
        return int(resp.json().get("Credits", "0"))
    except Exception as e:
        logger.debug("[verify] get_credits error: %s", e)
        return None
