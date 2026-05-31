"""FastAPI application factory.

Run with:
    uvicorn backend.app.main:app --reload --port 8000

Env loading, settings overlay, and background services are all wired here.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

# Allow `uvicorn app.main:app` from `backend/` (repo root must be on sys.path for `backend.*`).
_repo_root = Path(__file__).resolve().parents[2]
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.core import scraper_config
from backend.core.paths import ENV_PATH, ensure_dirs

# Load .env first so anything reading os.environ at import time sees values.
load_dotenv(ENV_PATH)

from .routers import (  # noqa: E402  (imports after env load)
    contacts,
    csv_batch,
    dashboard,
    events,
    jobs,
    outreach,
    scraper,
    settings as settings_router,
)
from .services import settings_store  # noqa: E402
from .services.bus import EventBus  # noqa: E402
from .services.pipeline import PipelineService  # noqa: E402
from .services.cycle_service import CycleService  # noqa: E402

logger = logging.getLogger(__name__)

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    scraper_config.load_from_disk()
    settings_store.load()

    bus = EventBus()
    bus.bind_loop(asyncio.get_running_loop())
    pipeline = PipelineService(bus)
    cycle_service = CycleService(bus, pipeline)

    app.state.bus = bus
    app.state.pipeline = pipeline
    app.state.cycle_service = cycle_service
    app.state.started_at = datetime.now(timezone.utc).isoformat()

    await cycle_service.startup()
    logger.info("ColdCompile backend ready on FastAPI lifespan")
    try:
        yield
    finally:
        await cycle_service.shutdown()


def create_app() -> FastAPI:
    app = FastAPI(
        title="ColdCompile API",
        version="0.1.0",
        lifespan=lifespan,
    )

    cors_origins = os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in cors_origins if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
    app.include_router(contacts.router, prefix="/api/contacts", tags=["contacts"])
    app.include_router(outreach.router, prefix="/api/outreach", tags=["outreach"])
    app.include_router(csv_batch.router, prefix="/api/csv", tags=["csv"])
    app.include_router(scraper.router, prefix="/api/scraper", tags=["scraper"])
    app.include_router(settings_router.router, prefix="/api/settings", tags=["settings"])
    app.include_router(dashboard.router, prefix="/api/dashboard", tags=["dashboard"])
    app.include_router(events.router, prefix="/api/events", tags=["events"])

    @app.get("/api/health")
    def health():
        gmail = settings_store.gmail_status()
        return {
            "ok": True,
            "version": "0.1.0",
            "gmail": "connected" if gmail["connected"] else ("credentials_uploaded" if gmail["credentials_uploaded"] else "missing"),
            "started_at": getattr(app.state, "started_at", None),
        }

    return app


app = create_app()
