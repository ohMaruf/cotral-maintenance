import asyncio
import json
import shutil

from cotral_dashboard.broadcast import Broadcaster, event_stream

from .conftest import store_exploration, wait_for, write_live


def parse(chunk: str) -> tuple[str, object]:
    lines = chunk.strip().splitlines()
    return lines[0].removeprefix("event: "), json.loads(lines[1].removeprefix("data: "))


async def take(stream, n):
    return [await anext(stream) for _ in range(n)]


def test_initial_burst_is_state_queue_running(view_service, run):
    store_exploration(run)

    async def scenario():
        broadcaster = Broadcaster(view_service, poll_seconds=0.05)
        await broadcaster.start()
        stream = event_stream(broadcaster, ping_seconds=0.05)
        burst = [parse(c) for c in await take(stream, 3)]
        assert broadcaster.subscriber_count == 1
        ping = await anext(stream)
        await stream.aclose()
        assert broadcaster.subscriber_count == 0
        await broadcaster.stop()
        return burst, ping

    burst, ping = asyncio.run(scenario())
    assert [name for name, _ in burst] == ["state", "queue", "running"]
    assert burst[0][1]["router"] is False and burst[0][1]["counts"]["found"] == 1
    assert burst[1][1] == [] and burst[2][1] == []
    assert ping == ": ping\n\n"


async def until(stream, predicate, seen):
    while True:
        item = parse(await asyncio.wait_for(anext(stream), 5))
        seen.append(item)
        if predicate(item):
            return


def test_view_only_emits_running_stop_and_finished(view_service, run):
    async def scenario():
        broadcaster = Broadcaster(view_service, poll_seconds=0.05)
        await broadcaster.start()
        stream = event_stream(broadcaster, ping_seconds=5)
        await take(stream, 3)
        seen = []
        folder = write_live(run.root, "s1", photos=1, lines=1)
        await until(stream, lambda i: i == ("stop", {"stop_id": "s1"}), seen)
        with (folder / "transcript.jsonl").open("a") as out:
            out.write(json.dumps({"turn": 2, "error": "x"}) + "\n")
        await until(stream, lambda i: i[0] == "running" and i[1] and i[1][0]["turns"] == 2, seen)
        store_exploration(run, "s1")
        shutil.rmtree(folder)
        await until(stream, lambda i: i[0] == "finished", seen)
        await stream.aclose()
        await broadcaster.stop()
        return seen

    seen = asyncio.run(scenario())
    assert any(n == "running" and d and d[0]["stop_id"] == "s1" for n, d in seen)
    assert seen[-1] == ("finished", {"stop_id": "s1", "status": "found"})
    assert ("stop", {"stop_id": "s1"}) in seen[-3:]


def test_events_only_on_change(view_service, run):
    async def scenario():
        broadcaster = Broadcaster(view_service, poll_seconds=0.02)
        await broadcaster.start()
        subscriber = broadcaster.subscribe()
        assert subscriber.qsize() == 3
        while not subscriber.empty():
            subscriber.get_nowait()
        await asyncio.sleep(0.2)
        quiet = subscriber.qsize()
        broadcaster.unsubscribe(subscriber)
        await broadcaster.stop()
        return quiet

    assert asyncio.run(scenario()) == 0


def test_router_events_reach_subscribers(router_service):
    async def scenario():
        broadcaster = Broadcaster(router_service, poll_seconds=30)
        await broadcaster.start()
        subscriber = broadcaster.subscribe()
        while not subscriber.empty():
            subscriber.get_nowait()
        await asyncio.get_running_loop().run_in_executor(None, router_service.add, ["s0", "s1"], False)
        message = await asyncio.wait_for(subscriber.get(), 3)
        names = [message.event]
        while not subscriber.empty():
            names.append(subscriber.get_nowait().event)
        queue = json.loads(broadcaster.last["queue"].data)
        broadcaster.unsubscribe(subscriber)
        await broadcaster.stop()
        return names, queue

    names, queue = asyncio.run(scenario())
    assert "queue" in names and "state" in names
    assert [q["stop_id"] for q in queue] == ["s0", "s1"]


def test_router_finished_event(router_service, gate):
    async def scenario():
        broadcaster = Broadcaster(router_service, poll_seconds=0.05)
        await broadcaster.start()
        subscriber = broadcaster.subscribe()
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, router_service.add, ["s0"], False)
        await loop.run_in_executor(None, router_service.resume)
        await loop.run_in_executor(None, lambda: wait_for(lambda: router_service.running()))
        gate.set()
        seen = []
        while ("finished" not in [n for n, _ in seen]):
            message = await asyncio.wait_for(subscriber.get(), 5)
            seen.append((message.event, json.loads(message.data)))
        broadcaster.unsubscribe(subscriber)
        await broadcaster.stop()
        return seen

    seen = asyncio.run(scenario())
    assert ("finished", {"stop_id": "s0", "status": "found"}) in seen
    assert ("stop", {"stop_id": "s0"}) in seen


def test_events_endpoint_streams_the_initial_burst(view_client):
    with view_client.stream("GET", "/api/events") as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        lines = []
        for line in response.iter_lines():
            if line.startswith("event: "):
                lines.append(line.removeprefix("event: "))
            if len(lines) == 3:
                break
    assert lines == ["state", "queue", "running"]
