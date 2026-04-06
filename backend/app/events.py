"""SSE event bus — lightweight in-memory pub/sub for server-sent events."""

import asyncio
import json
import logging
from typing import Any

logger = logging.getLogger("coonet.events")


class EventBus:
    """Broadcasts JSON events to all connected SSE clients."""

    def __init__(self) -> None:
        self._subscribers: list[asyncio.Queue[str]] = []

    def subscribe(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue()
        self._subscribers.append(queue)
        logger.debug("SSE client connected (%d total)", len(self._subscribers))
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self._subscribers = [q for q in self._subscribers if q is not queue]
        logger.debug("SSE client disconnected (%d remaining)", len(self._subscribers))

    def publish(self, event: str, data: dict[str, Any] | None = None) -> None:
        """Broadcast an event to all subscribers."""
        payload = f"event: {event}\ndata: {json.dumps(data or {})}\n\n"
        dead: list[asyncio.Queue[str]] = []
        for queue in self._subscribers:
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                dead.append(queue)
        # Drop clients that can't keep up
        for q in dead:
            self._subscribers = [s for s in self._subscribers if s is not q]


# Singleton shared across the app
event_bus = EventBus()
