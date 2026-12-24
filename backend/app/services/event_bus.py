"""In-process signal telling open event streams that a job has new rows to read.

It carries no data: the database is the record. One backend process is assumed.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[None]]] = defaultdict(set)

    def subscribe(self, job_id: str) -> asyncio.Queue[None]:
        queue: asyncio.Queue[None] = asyncio.Queue()
        self._subscribers[job_id].add(queue)
        return queue

    def unsubscribe(self, job_id: str, queue: asyncio.Queue[None]) -> None:
        self._subscribers[job_id].discard(queue)
        if not self._subscribers[job_id]:
            del self._subscribers[job_id]

    def publish(self, job_id: str) -> None:
        for queue in list(self._subscribers.get(job_id, ())):
            queue.put_nowait(None)


event_bus = EventBus()
