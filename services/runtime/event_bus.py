"""Event Bus — publish/subscribe for domain lifecycle events.

Provides an abstract EventBus interface and an InProcessEventBus concrete
implementation using asyncio. This is separate from services/runtime/bus.py
which handles approval signal/wait mechanics.

TBD distributed upgrade path: Redis Streams or NATS when scale demands it.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections import defaultdict
from typing import Awaitable, Callable

from services.runtime.events import Event

logger = logging.getLogger(__name__)

Handler = Callable[[Event], Awaitable[None]]


class EventBus(ABC):
    """Abstract event bus interface for domain lifecycle events."""

    @abstractmethod
    async def publish(self, event: Event) -> None:
        """Publish an event to all subscribers of its event_type."""
        ...

    @abstractmethod
    def subscribe(self, event_type: str, handler: Handler) -> None:
        """Subscribe a handler to a specific event_type."""
        ...


class InProcessEventBus(EventBus):
    """In-process event bus using asyncio for local delivery.

    Events are dispatched synchronously to all registered handlers for the
    event's type. Suitable for single-process deployments.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Handler]] = defaultdict(list)

    async def publish(self, event: Event) -> None:
        """Publish event to all subscribers. Logs every publish."""
        event_type = event.event_type
        logger.info("EventBus publish: %s (id=%s)", event_type, event.event_id)
        handlers = self._subscribers.get(event_type, [])
        for handler in handlers:
            try:
                await handler(event)
            except Exception:
                logger.exception("Handler error for event %s", event.event_id)

    def subscribe(self, event_type: str, handler: Handler) -> None:
        """Register a handler for an event type."""
        self._subscribers[event_type].append(handler)
        logger.debug("Subscribed handler to %s", event_type)


bus_v2 = InProcessEventBus()
