import hashlib
import json
import os
from datetime import datetime, timezone
from functools import wraps

CACHE_DIR = os.path.join(os.path.dirname(__file__), ".cache")


def _cache_path(namespace: str, key: str) -> str:
    hashed = hashlib.sha256(key.lower().strip().encode()).hexdigest()
    return os.path.join(CACHE_DIR, namespace, f"{hashed}.json")


def read_cache(namespace: str, key: str, ttl_hours: int = 168) -> dict | None:
    path = _cache_path(namespace, key)
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            entry = json.load(f)
        ts = datetime.fromisoformat(entry["timestamp"])
        age_hours = (datetime.now(timezone.utc) - ts).total_seconds() / 3600
        if age_hours > ttl_hours:
            return None
        return entry["data"]
    except (json.JSONDecodeError, KeyError):
        return None


def write_cache(namespace: str, key: str, data: dict) -> None:
    path = _cache_path(namespace, key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }
    with open(path, "w") as f:
        json.dump(entry, f, indent=2)


def cached(namespace: str, ttl_hours: int = 168):
    """Decorator that caches the return value of a function.

    The first argument to the decorated function is used as the cache key.
    """
    def decorator(func):
        @wraps(func)
        def wrapper(key, *args, **kwargs):
            hit = read_cache(namespace, key, ttl_hours)
            if hit is not None:
                return hit
            result = func(key, *args, **kwargs)
            if result is not None:
                write_cache(namespace, key, result)
            return result
        return wrapper
    return decorator
