"""Dependency-injected accessors for the FastAPI app state singletons."""

from __future__ import annotations

from fastapi import Request

from .services.bus import EventBus
from .services.pipeline import PipelineService
from .services.cycle_service import CycleService


def get_bus(request: Request) -> EventBus:
    return request.app.state.bus


def get_pipeline(request: Request) -> PipelineService:
    return request.app.state.pipeline


def get_cycle_service(request: Request) -> CycleService:
    return request.app.state.cycle_service
