import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from pydantic_core import to_jsonable_python
from starlette.concurrency import run_in_threadpool

from .service import Collected, Service

logger = logging.getLogger(__name__)

QUEUE_SIZE = 512
SNAPSHOT_EVENTS = ("state", "queue", "running")


@dataclass(frozen=True)
class Message:
    event: str
    data: str

    def encode(self) -> str:
        return f"event: {self.event}\ndata: {self.data}\n\n"


def message(event: str, payload: Any) -> Message:
    return Message(event, json.dumps(to_jsonable_python(payload), ensure_ascii=False, separators=(",", ":")))


def _offer(subscriber: "asyncio.Queue[Message]", item: Message) -> None:
    while True:
        try:
            subscriber.put_nowait(item)
            return
        except asyncio.QueueFull:
            subscriber.get_nowait()


class Broadcaster:
    def __init__(self, service: Service, poll_seconds: float = 1.0) -> None:
        self.service = service
        self.poll_seconds = poll_seconds
        self.last: dict[str, Message] = {}
        self._subscribers: set[asyncio.Queue[Message]] = set()
        self._wake = asyncio.Event()
        self._finished: list[dict[str, str]] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._running: set[str] = set()
        self._signatures: dict[str, Any] = {}

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        await self.refresh([])
        if self.service.router is not None:
            self.service.router.subscribe(self._on_router_event)
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self.service.router is not None:
            self.service.router.unsubscribe(self._on_router_event)
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    def subscribe(self) -> "asyncio.Queue[Message]":
        subscriber: asyncio.Queue[Message] = asyncio.Queue(QUEUE_SIZE)
        for event in SNAPSHOT_EVENTS:
            if event in self.last:
                subscriber.put_nowait(self.last[event])
        self._subscribers.add(subscriber)
        return subscriber

    def unsubscribe(self, subscriber: "asyncio.Queue[Message]") -> None:
        self._subscribers.discard(subscriber)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def _on_router_event(self, event: dict) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._handle, event)

    def _handle(self, event: dict) -> None:
        if event.get("type") == "finished":
            self._finished.append({"stop_id": event["stop_id"], "status": event["status"]})
        self._wake.set()

    def publish(self, item: Message) -> None:
        for subscriber in list(self._subscribers):
            _offer(subscriber, item)

    def _publish_if_changed(self, event: str, payload: Any) -> None:
        item = message(event, payload)
        if self.last.get(event) != item:
            self.last[event] = item
            self.publish(item)

    async def _run(self) -> None:
        while True:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), self.poll_seconds)
            self._wake.clear()
            finished, self._finished = self._finished, []
            try:
                await self.refresh(finished)
            except Exception:
                logger.exception("Refreshing the dashboard events failed")

    async def refresh(self, finished: list[dict[str, str]]) -> None:
        collected: Collected = await run_in_threadpool(self.service.collect)
        self._publish_if_changed("state", collected.state)
        self._publish_if_changed("queue", collected.queue)
        self._publish_if_changed("running", collected.running)
        changed = [i for i, sig in collected.signatures.items() if self._signatures.get(i) != sig]
        gone = [i for i in self._running if i not in collected.signatures]
        if self.service.router is None:
            for stop_id in gone:
                status = await run_in_threadpool(self.service.finished_status, stop_id)
                finished.append({"stop_id": stop_id, "status": status})
        self._running = set(collected.signatures)
        self._signatures = dict(collected.signatures)
        announced: set[str] = set()
        for stop_id in changed:
            announced.add(stop_id)
            self.publish(message("stop", {"stop_id": stop_id}))
        for item in finished:
            if item["stop_id"] not in announced:
                self.publish(message("stop", {"stop_id": item["stop_id"]}))
            self.publish(message("finished", item))


async def event_stream(broadcaster: Broadcaster, ping_seconds: float = 15.0) -> AsyncIterator[str]:
    subscriber = broadcaster.subscribe()
    try:
        while True:
            try:
                item = await asyncio.wait_for(subscriber.get(), ping_seconds)
            except TimeoutError:
                yield ": ping\n\n"
                continue
            yield item.encode()
    finally:
        broadcaster.unsubscribe(subscriber)
