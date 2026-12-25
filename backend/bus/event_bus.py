"""backend/bus/event_bus.py — Bounded, observable, asyncio-native EventBus.

Design
------
- Backed by a bounded asyncio.Queue (default ``maxsize=1000``).
- Explicit overflow/backpressure policy (``drop_oldest``, ``drop_newest``, or ``block``).
- All subscriber tasks are tracked in ``_active_tasks`` (no untracked fire-and-forget).
- Subscriber exceptions are logged with ``event_id`` and ``trace_id`` and counted in metrics.
- Graceful ``shutdown()`` drains the queue, signals the dispatch loop, and cancels/awaits
  any remaining subscriber tasks.
- Wildcard support: ``raw.*`` matches ``raw.telemetry``, ``raw.cctv``, etc.; ``*`` matches all.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Coroutine
from typing import Any, Callable, Literal

from backend.bus.contracts import ensure_event_metadata

logger = logging.getLogger(__name__)

# A handler is an async callable that receives a single event dict.
Handler = Callable[[dict[str, Any]], Coroutine[Any, Any, None]]
OverflowPolicy = Literal["drop_oldest", "drop_newest", "block"]

_SENTINEL = object()  # signals the dispatch loop to stop


def _matches(subscription_topic: str, event_topic: str) -> bool:
    """Return True if *event_topic* matches *subscription_topic*."""
    if subscription_topic == "*":
        return True
    if subscription_topic.endswith(".*"):
        prefix = subscription_topic[:-2]
        return event_topic == prefix or event_topic.startswith(prefix + ".")
    return subscription_topic == event_topic


class EventBus:
    """Bounded, observable asyncio pub/sub bus."""

    def __init__(
        self,
        maxsize: int = 1000,
        overflow_policy: OverflowPolicy = "drop_oldest",
    ) -> None:
        if maxsize <= 0:
            raise ValueError("EventBus maxsize must be positive")
        self.maxsize = maxsize
        self.overflow_policy: OverflowPolicy = overflow_policy

        self._subscribers: dict[str, list[Handler]] = {}
        self._queue: asyncio.Queue[tuple[str, dict[str, Any], float] | object] = asyncio.Queue(
            maxsize=maxsize
        )
        self._dispatch_task: asyncio.Task[None] | None = None
        self._active_tasks: set[asyncio.Task[None]] = set()
        self._running = False

        # Observability metrics (bounded scalar counters)
        self._events_published = 0
        self._events_dispatched = 0
        self._dropped_events = 0
        self._subscriber_failures = 0
        self._last_error: str | None = None
        self._latency_total_ms = 0.0
        self._latency_samples = 0

    # ---------------------------------------------------------------------- #
    # Public API                                                               #
    # ---------------------------------------------------------------------- #

    async def subscribe(self, topic: str, handler: Handler) -> None:
        """Register *handler* to receive events published to *topic*."""
        handlers = self._subscribers.setdefault(topic, [])
        if handler not in handlers:
            handlers.append(handler)
            logger.debug("EventBus: subscribed handler '%s' to topic '%s'", handler.__name__, topic)

    async def unsubscribe(self, topic: str, handler: Handler) -> None:
        """Unregister *handler* from *topic* if present."""
        handlers = self._subscribers.get(topic)
        if handlers and handler in handlers:
            handlers.remove(handler)
            if not handlers:
                self._subscribers.pop(topic, None)

    async def publish(self, topic: str, event: dict[str, Any]) -> bool:
        """Validate/enrich and enqueue an event for asynchronous dispatch.

        Returns ``True`` if enqueued, ``False`` if dropped due to overflow policy.
        """
        enriched = ensure_event_metadata(topic, event)
        enqueued_at = time.perf_counter()
        item = (topic, enriched, enqueued_at)

        if self._queue.full():
            if self.overflow_policy == "drop_newest":
                self._dropped_events += 1
                logger.warning(
                    "EventBus overflow (drop_newest): dropped topic=%s event_id=%s trace_id=%s queue_depth=%d",
                    topic,
                    enriched["event_id"],
                    enriched["trace_id"],
                    self._queue.qsize(),
                )
                return False
            if self.overflow_policy == "drop_oldest":
                try:
                    dropped = self._queue.get_nowait()
                    if dropped is _SENTINEL:
                        # Never drop the shutdown sentinel
                        self._queue.put_nowait(_SENTINEL)
                        self._dropped_events += 1
                        return False
                    self._queue.task_done()
                    self._dropped_events += 1
                    logger.warning(
                        "EventBus overflow (drop_oldest): dropped oldest event queue_depth=%d maxsize=%d",
                        self._queue.qsize(),
                        self.maxsize,
                    )
                except asyncio.QueueEmpty:
                    pass
            else:
                await self._queue.put(item)
                self._events_published += 1
                return True

        try:
            self._queue.put_nowait(item)
            self._events_published += 1
            return True
        except asyncio.QueueFull:
            self._dropped_events += 1
            logger.warning(
                "EventBus overflow: queue full on topic=%s event_id=%s",
                topic,
                enriched["event_id"],
            )
            return False

    async def start(self) -> None:
        """Start the background dispatch loop. Call once from FastAPI lifespan."""
        if self._running:
            logger.warning("EventBus.start() called while already running — ignoring")
            return
        self._running = True
        self._dispatch_task = asyncio.create_task(
            self._dispatch_loop(), name="event_bus_dispatch"
        )
        logger.info(
            "EventBus: dispatch loop started (maxsize=%d, overflow_policy=%s)",
            self.maxsize,
            self.overflow_policy,
        )

    async def shutdown(self, timeout: float = 5.0) -> None:
        """Gracefully drain the queue, stop dispatch loop, and cancel/await tracked tasks."""
        if not self._running:
            return
        self._running = False

        # Place sentinel without deadlocking if the queue is completely full
        if self._queue.full():
            try:
                self._queue.get_nowait()
                self._queue.task_done()
                self._dropped_events += 1
            except asyncio.QueueEmpty:
                pass
        await self._queue.put(_SENTINEL)

        if self._dispatch_task is not None:
            try:
                await asyncio.wait_for(self._dispatch_task, timeout=timeout)
            except asyncio.TimeoutError:
                logger.warning("EventBus: dispatch loop did not stop in %.1fs — cancelling", timeout)
                self._dispatch_task.cancel()
                await asyncio.gather(self._dispatch_task, return_exceptions=True)
            self._dispatch_task = None

        # Await/cancel any in-flight subscriber tasks
        if self._active_tasks:
            pending = list(self._active_tasks)
            try:
                await asyncio.wait_for(
                    asyncio.gather(*pending, return_exceptions=True),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "EventBus: cancelling %d subscriber task(s) still running at shutdown",
                    len(pending),
                )
                for t in pending:
                    if not t.done():
                        t.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
            self._active_tasks.clear()

        logger.info("EventBus: shutdown complete (metrics=%s)", self.get_metrics())

    def get_metrics(self) -> dict[str, Any]:
        """Return bounded observability metrics snapshot."""
        avg_ms = (
            round(self._latency_total_ms / self._latency_samples, 3)
            if self._latency_samples > 0
            else 0.0
        )
        return {
            "running": self._running,
            "queue_depth": self._queue.qsize(),
            "max_queue_size": self.maxsize,
            "overflow_policy": self.overflow_policy,
            "events_published": self._events_published,
            "events_dispatched": self._events_dispatched,
            "dropped_events": self._dropped_events,
            "subscriber_failures": self._subscriber_failures,
            "active_tasks": len(self._active_tasks),
            "avg_dispatch_latency_ms": avg_ms,
            "last_error": self._last_error,
        }

    # ---------------------------------------------------------------------- #
    # Internal                                                                 #
    # ---------------------------------------------------------------------- #

    async def _dispatch_loop(self) -> None:
        """Pull items off the queue and fan them out to matching tracked subscriber tasks."""
        while True:
            item = await self._queue.get()
            if item is _SENTINEL:
                self._queue.task_done()
                break

            topic, event, enqueued_at = item  # type: ignore[misc]
            dispatch_latency_ms = (time.perf_counter() - enqueued_at) * 1000.0
            self._latency_total_ms += dispatch_latency_ms
            self._latency_samples += 1
            self._events_dispatched += 1

            matched = 0
            for sub_topic, handlers in list(self._subscribers.items()):
                if _matches(sub_topic, topic):
                    for handler in list(handlers):
                        task = asyncio.create_task(
                            self._safe_invoke(handler, topic, event),
                            name=f"bus_handler_{handler.__name__}",
                        )
                        self._active_tasks.add(task)
                        task.add_done_callback(self._active_tasks.discard)
                        matched += 1

            if matched == 0:
                logger.debug("EventBus: no subscribers for topic '%s'", topic)

            self._queue.task_done()

    async def _safe_invoke(
        self, handler: Handler, topic: str, event: dict[str, Any]
    ) -> None:
        """Invoke *handler*, record failures visibly, and isolate crashes."""
        try:
            await handler(event)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            self._subscriber_failures += 1
            self._last_error = f"{handler.__name__}@{topic}: {type(exc).__name__}: {exc}"
            logger.error(
                "EventBus: handler '%s' raised on topic='%s' event_id='%s' trace_id='%s': %s",
                handler.__name__,
                topic,
                event.get("event_id"),
                event.get("trace_id"),
                exc,
                exc_info=True,
            )


# Module-level singleton — bounded to 1000 queued events.
bus: EventBus = EventBus(maxsize=1000, overflow_policy="drop_oldest")


if __name__ == "__main__":
    async def _smoke_test() -> None:
        received: list[dict[str, Any]] = []

        async def collector(event: dict[str, Any]) -> None:
            received.append(event)

        await bus.subscribe("raw.*", collector)
        await bus.subscribe("risk.assessed", collector)
        await bus.start()

        await bus.publish("raw.telemetry", {"seq": 1, "source": "gas_sensor"})
        await bus.publish("raw.cctv", {"seq": 2, "source": "cctv"})
        await bus.publish("risk.assessed", {"seq": 3, "tier": "high"})

        await asyncio.sleep(0.1)
        assert len(received) == 3, f"Expected 3 events, got {len(received)}: {received}"
        assert all("trace_id" in r and "event_id" in r for r in received)
        await bus.shutdown()
        print("EventBus smoke test passed — 3/3 events received with trace_id")

    asyncio.run(_smoke_test())
