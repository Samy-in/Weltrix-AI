"""Event bus for alert/action fan-out.

The API used to broadcast straight from an in-process list, so a second replica
saw none of the first's events — and the publish channel was a WebSocket any
browser could write to. Publishing through a bus fixes both: the scraper is the
only publisher, and every API replica receives every message.

InMemoryBus is the default and works for a single replica. RedisBus is what
makes `replicas: 2` possible.
"""
from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator, Protocol

CHANNEL = "weltrix:events"


class EventBus(Protocol):
    async def publish(self, event: dict) -> None: ...
    def subscribe(self) -> AsyncIterator[dict]: ...
    async def close(self) -> None: ...


class InMemoryBus:
    """Process-local fan-out. Each subscriber gets its own queue."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict]] = set()

    async def publish(self, event: dict) -> None:
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass  # slow consumer: drop rather than stall the publisher

    async def subscribe(self) -> AsyncIterator[dict]:
        queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=256)
        self._subscribers.add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self._subscribers.discard(queue)

    async def close(self) -> None:
        self._subscribers.clear()


class RedisBus:
    """Cross-process fan-out via Redis pub/sub."""

    def __init__(self, url: str) -> None:
        import redis.asyncio as aioredis

        self._redis = aioredis.from_url(url, decode_responses=True)

    async def publish(self, event: dict) -> None:
        await self._redis.publish(CHANNEL, json.dumps(event))

    async def subscribe(self) -> AsyncIterator[dict]:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(CHANNEL)
        try:
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    yield json.loads(message["data"])
                except (ValueError, TypeError):
                    continue
        finally:
            await pubsub.unsubscribe(CHANNEL)
            await pubsub.aclose()

    async def close(self) -> None:
        await self._redis.aclose()


def build_bus(redis_url: str | None) -> EventBus:
    if redis_url:
        return RedisBus(redis_url)
    return InMemoryBus()
