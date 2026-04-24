"""Dependency-injected accessors for the FastAPI app state singletons."""

from __future__ import annotations

from fastapi import Request

from .services.bus import EventBus
from .services.pipeline import PipelineService
from .services.scheduler_service import SchedulerService


def get_bus(request: Request) -> EventBus:
    return request.app.state.bus


def get_pipeline(request: Request) -> PipelineService:
    return request.app.state.pipeline


def get_scheduler(request: Request) -> SchedulerService:
    return request.app.state.scheduler
