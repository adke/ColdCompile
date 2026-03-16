import json
import os
from datetime import datetime, timezone

from cache import CACHE_DIR

USAGE_PATH = os.path.join(CACHE_DIR, "api_usage.json")


class RateLimiter:
    def __init__(self, provider_name: str, monthly_limit: int):
        self.provider = provider_name
        self.limit = monthly_limit

    def _load(self) -> dict:
        if not os.path.exists(USAGE_PATH):
            return {}
        try:
            with open(USAGE_PATH) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}

    def _save(self, data: dict) -> None:
        os.makedirs(os.path.dirname(USAGE_PATH), exist_ok=True)
        with open(USAGE_PATH, "w") as f:
            json.dump(data, f, indent=2)

    def _month_key(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def _get_entry(self, data: dict) -> dict:
        month = self._month_key()
        return data.setdefault(month, {}).setdefault(self.provider, {
            "used": 0,
            "limit": self.limit,
        })

    def can_call(self, count: int = 1) -> bool:
        data = self._load()
        entry = self._get_entry(data)
        return entry["used"] + count <= entry["limit"]

    def record_call(self, count: int = 1) -> None:
        data = self._load()
        entry = self._get_entry(data)
        entry["used"] += count
        self._save(data)

    def remaining(self) -> int:
        data = self._load()
        entry = self._get_entry(data)
        return max(0, entry["limit"] - entry["used"])
