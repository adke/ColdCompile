"""Scheduler API: state, config, start/stop/trigger."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException

from backend.core import scraper_config as scraper_cfg

from ..deps import get_scheduler
from ..schemas import ScraperConfigModel, SchedulerState
from ..services.scheduler_service import SchedulerService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/state", response_model=SchedulerState)
def get_state(scheduler: SchedulerService = Depends(get_scheduler)):
    return scheduler.state()


@router.get("/config", response_model=ScraperConfigModel)
def get_config():
    return scraper_cfg.get_full_config()


@router.put("/config", response_model=ScraperConfigModel)
def put_config(config: ScraperConfigModel):
    saved = scraper_cfg.save_to_disk(config.model_dump())
    return saved


@router.post("/start", response_model=SchedulerState)
async def start(scheduler: SchedulerService = Depends(get_scheduler)):
    await scheduler.start()
    return scheduler.state()


@router.post("/stop", response_model=SchedulerState)
async def stop(scheduler: SchedulerService = Depends(get_scheduler)):
    await scheduler.stop()
    return scheduler.state()


@router.post("/trigger", response_model=SchedulerState, status_code=202)
async def trigger(scheduler: SchedulerService = Depends(get_scheduler)):
    try:
        asyncio.create_task(scheduler.trigger())
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return scheduler.state()
