"""Async pub/sub hub for pipeline + scheduler events.

Two types of topics:

- `global`  - scheduler heartbeats, cycle lifecycle, job created/updated.
- `run:<id>` - per-pipeline-run lifecycle (`node_start`, `node_complete`, ...).

The bus is designed to be safe to `publish` from background threads via
`loop.call_soon_threadsafe(bus.publish, ...)`. The FastAPI lifespan captures
the running loop so `publish_threadsafe` can be called from any thread.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from dataclasses import dataclass, field
from typing import AsyncIterator, Optional

logger = logging.getLogger(__name__)

GLOBAL_TOPIC = "global"
RUN_TOPIC_PREFIX = "run:"
RUN_HISTORY_LIMIT = 200
GLOBAL_HISTORY_LIMIT = 50


def run_topic(run_id: str) -> str:
    return f"{RUN_TOPIC_PREFIX}{run_id}"


@dataclass
class _TopicState:
    subscribers: set[asyncio.Queue] = field(default_factory=set)
    history: deque = field(default_factory=lambda: deque(maxlen=RUN_HISTORY_LIMIT))
    closed: bool = False


class EventBus:
    def __init__(self) -> None:
        self._topics: dict[str, _TopicState] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Capture the running loop for thread-safe publishing."""
        self._loop = loop

    def _get(self, topic: str) -> _TopicState:
        state = self._topics.get(topic)
        if state is None:
            state = _TopicState(
                history=deque(
                    maxlen=GLOBAL_HISTORY_LIMIT if topic == GLOBAL_TOPIC else RUN_HISTORY_LIMIT
                )
            )
            self._topics[topic] = state
        return state

    def publish(self, topic: str, event: dict) -> None:
        """Publish synchronously from the event loop thread."""
        state = self._get(topic)
        state.history.append(event)
        dead: list[asyncio.Queue] = []
        for queue in state.subscribers:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:  # pragma: no cover
                dead.append(queue)
        for q in dead:
            state.subscribers.discard(q)

    def publish_threadsafe(self, topic: str, event: dict) -> None:
        """Schedule publish on the captured loop. Safe from any thread."""
        if self._loop is None or self._loop.is_closed():
            logger.debug("[bus] publish_threadsafe dropped event (no loop): %s", event)
            return
        self._loop.call_soon_threadsafe(self.publish, topic, event)

    def close(self, topic: str) -> None:
        """Signal end-of-stream for a topic (subscribers receive None sentinel)."""
        state = self._topics.get(topic)
        if state is None:
            return
        state.closed = True
        for queue in list(state.subscribers):
            try:
                queue.put_nowait(None)
            except asyncio.QueueFull:  # pragma: no cover
                pass

    def close_threadsafe(self, topic: str) -> None:
        if self._loop is None or self._loop.is_closed():
            return
        self._loop.call_soon_threadsafe(self.close, topic)

    def history(self, topic: str) -> list[dict]:
        state = self._topics.get(topic)
        return list(state.history) if state else []

    async def subscribe(
        self, topic: str, *, replay: bool = True, maxsize: int = 256
    ) -> AsyncIterator[dict]:
        """Async generator yielding events for this topic.

        When `replay=True`, all buffered history is flushed first; the caller
        may then receive duplicates if they've already seen those events.
        """
        state = self._get(topic)
        queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        state.subscribers.add(queue)
        try:
            if replay:
                for past in list(state.history):
                    yield past
                if state.closed:
                    return
            while True:
                event = await queue.get()
                if event is None:
                    return
                yield event
        finally:
            state.subscribers.discard(queue)
