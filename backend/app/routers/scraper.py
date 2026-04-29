"""Scraper API: config and one-off cycle trigger."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException

from backend.core import scraper_config as scraper_cfg

from ..deps import get_cycle_service
from ..schemas import ScraperConfigModel
from ..services.cycle_service import CycleService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/config", response_model=ScraperConfigModel)
def get_config():
    return scraper_cfg.get_full_config()


@router.put("/config", response_model=ScraperConfigModel)
def put_config(config: ScraperConfigModel):
    saved = scraper_cfg.save_to_disk(config.model_dump())
    return saved


@router.post("/trigger", status_code=202)
async def trigger(cycle_service: CycleService = Depends(get_cycle_service)):
    try:
        asyncio.create_task(cycle_service.trigger())
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return cycle_service.state()
