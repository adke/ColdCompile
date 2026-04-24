"""Central filesystem layout for the backend.

All data/config/secret paths are resolved from BACKEND_ROOT so the code works
regardless of the current working directory (uvicorn, tests, CLIs).
"""

from __future__ import annotations

import pathlib

BACKEND_ROOT: pathlib.Path = pathlib.Path(__file__).resolve().parent.parent

DATA_DIR: pathlib.Path = BACKEND_ROOT / "data"
CACHE_DIR: pathlib.Path = DATA_DIR / ".cache"

JOB_STORE_PATH: pathlib.Path = DATA_DIR / "scraped_jobs.json"
CONTACTED_PATH: pathlib.Path = DATA_DIR / "contacted.json"
CYCLES_PATH: pathlib.Path = DATA_DIR / "cycles.json"
SCRAPER_CONFIG_PATH: pathlib.Path = DATA_DIR / "scraper_config.json"
SETTINGS_PATH: pathlib.Path = DATA_DIR / "settings.json"
TARGETS_CSV_PATH: pathlib.Path = DATA_DIR / "targets.csv"
RESUME_PATH: pathlib.Path = DATA_DIR / "resume.pdf"

CREDENTIALS_PATH: pathlib.Path = BACKEND_ROOT / "credentials.json"
TOKEN_PATH: pathlib.Path = BACKEND_ROOT / "token.json"
ENV_PATH: pathlib.Path = BACKEND_ROOT / ".env"


def ensure_dirs() -> None:
    """Create data directories if missing. Safe to call at startup."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
