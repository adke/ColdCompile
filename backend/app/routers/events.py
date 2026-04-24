"""Server-Sent Events endpoints."""

from __future__ import annotations

import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, Depends, Request
from sse_starlette.sse import EventSourceResponse

from ..deps import get_bus
from ..services.bus import GLOBAL_TOPIC, EventBus, run_topic

logger = logging.getLogger(__name__)

router = APIRouter()


async def _stream(
    request: Request, bus: EventBus, topic: str, *, replay: bool
) -> AsyncIterator[dict]:
    async for event in bus.subscribe(topic, replay=replay):
        if await request.is_disconnected():
            break
        yield {"data": json.dumps(event)}


@router.get("")
async def global_stream(request: Request, bus: EventBus = Depends(get_bus)):
    return EventSourceResponse(
        _stream(request, bus, GLOBAL_TOPIC, replay=True),
        ping=15,
    )


@router.get("/runs/{run_id}")
async def run_stream(
    run_id: str, request: Request, bus: EventBus = Depends(get_bus)
):
    return EventSourceResponse(
        _stream(request, bus, run_topic(run_id), replay=True),
        ping=15,
    )
