import asyncio
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class QueuedAlert:
    """Internal queue payload combining WS broadcast JSON and notification details."""

    ws_message: dict[str, Any]
    camera_name: str
    zone_name: str
    annotated_jpeg: bytes | None = None


class EventBus:
    """Async internal event queue bridging worker threads and FastAPI async dispatchers."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[QueuedAlert] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Bind the running FastAPI asyncio loop and initialize the queue."""
        self._loop = loop
        self._queue = asyncio.Queue()

    async def publish(self, item: QueuedAlert) -> None:
        """Publish an event from within the asyncio event loop."""
        if self._queue is None:
            self._queue = asyncio.Queue()
        await self._queue.put(item)

    def publish_threadsafe(self, item: QueuedAlert) -> None:
        """Publish an event safely from a synchronous worker thread."""
        if self._loop is not None and self._queue is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._queue.put_nowait, item)

    async def get(self) -> QueuedAlert:
        if self._queue is None:
            self._queue = asyncio.Queue()
        return await self._queue.get()


event_bus = EventBus()
