import threading
import time
from types import SimpleNamespace

import pytest

from cotral_maintenance.models import Stop
from cotral_maintenance.pipeline import router as R
from cotral_maintenance.pipeline.router import Router, Spot, pick
from cotral_maintenance.runstore import RunStore
from cotral_maintenance.settings import DEFAULT_SETTINGS, AgentSettings

DEG_PER_100M = 100 / 111_320


def spot(stop_id, metres_north, name=None):
    return Spot(stop_id, name or stop_id, 41.9 + metres_north * DEG_PER_100M / 100, 12.5)


def test_pick_takes_queue_head_when_nothing_runs():
    assert pick([spot("a", 0), spot("b", 5000)], []).stop_id == "a"


def test_pick_keeps_queue_order_among_stops_beyond_500_m():
    running = [spot("r", 0)]
    assert pick([spot("near", 100), spot("first", 800), spot("far", 9000)], running).stop_id == "first"


def test_pick_takes_the_farthest_when_all_are_close():
    running = [spot("r", 0)]
    assert pick([spot("a", 100), spot("b", 300), spot("c", 200)], running).stop_id == "b"


def test_pick_never_runs_twins_together():
    running = [spot("r", 0, "Via Roma")]
    assert pick([spot("twin", 600, "VIA ROMA "), spot("other", 100)], running).stop_id == "other"
    assert pick([spot("twin", 600, "Via Roma")], running) is None


def test_pick_allows_same_name_far_away():
    running = [spot("r", 0, "Piazza")]
    assert pick([spot("p", 5000, "Piazza")], running).stop_id == "p"


ROWS = [{"stop_id": f"s{i}", "name": f"Stop {i}", "gtfs_lat": 41.9 + i * 0.01, "gtfs_lon": 12.5, "services": []}
        for i in range(6)]


class FakeOpened:
    def __init__(self, root):
        self.run = RunStore(root, create=True)
        self.all_stops = {r["stop_id"]: Stop(r["stop_id"], r["name"], r["gtfs_lat"], r["gtfs_lon"]) for r in ROWS}
        self.ctx = SimpleNamespace(agents=DEFAULT_SETTINGS, capturer=SimpleNamespace(connected=False, slot_count=1),
                                   stop_event=threading.Event(), stop_reason="")
        self.paths = SimpleNamespace(gtfs=root)
        self.seq = 1

    def select(self, stops):
        return self.run.add_stops([r for r in ROWS if r["stop_id"] in {s.stop_id for s in stops}])

    def ingest(self, stop_ids):
        for i in stop_ids:
            if self.run.start(i) is None:
                self.run.query("INSERT INTO starts (stop_id, source, lat, lon, ingested_at) SELECT stop_id, 'gtfs', "
                               "gtfs_lat, gtfs_lon, 't' FROM stops WHERE stop_id = ?", (i,))
        return {}


@pytest.fixture
def opened(tmp_path):
    o = FakeOpened(tmp_path / "run")
    yield o
    o.run.close()


def wait_for(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def stub_explore(monkeypatch, gate: threading.Event, result="found"):
    def explore_one(ctx, row, shapes, cancel, agents):
        while not gate.is_set():
            if cancel.is_set():
                return "interrupted"
            time.sleep(0.01)
        return result
    monkeypatch.setattr(R, "explore_one", explore_one)


def states(router):
    return {r["stop_id"]: r["state"] for r in router.snapshot()["queue"]}


def test_router_runs_up_to_concurrency_and_clears_stored_stops(opened, monkeypatch):
    gate = threading.Event()
    stub_explore(monkeypatch, gate)
    router = Router(opened, concurrency=2)
    report = router.add(["s0", "s1", "s2", "nope"])
    assert report["queued"] == ["s0", "s1", "s2"] and report["unknown"] == ["nope"]
    router.start()
    wait_for(lambda: list(states(router).values()).count("running") == 2)
    gate.set()
    wait_for(lambda: not states(router))
    router.close()


def test_cancel_marks_cancelled_and_retry_requeues(opened, monkeypatch):
    stub_explore(monkeypatch, threading.Event())
    router = Router(opened, concurrency=1)
    router.add(["s0"])
    router.pause()
    router.start()
    router.resume()
    wait_for(lambda: states(router) == {"s0": "running"})
    router.pause()
    assert router.cancel("s0")
    wait_for(lambda: states(router) == {"s0": "cancelled"})
    assert router.retry(["s0"]) == 1
    assert states(router) == {"s0": "queued"}
    router.close()


def test_reorder_and_explored_stops_need_again(opened, monkeypatch):
    stub_explore(monkeypatch, threading.Event())
    router = Router(opened)
    router.add(["s0", "s1", "s2"])
    router.reorder(["s2", "s0"])
    assert [r["stop_id"] for r in router.snapshot()["queue"]] == ["s2", "s0", "s1"]
    assert router.add(["s1"])["already_queued"] == ["s1"]
    assert router.remove(["s1"]) == 1


def test_capture_failure_pauses_and_requeues(opened, monkeypatch):
    def explore_one(ctx, row, shapes, cancel, agents):
        ctx.stop_event.set()
        ctx.stop_reason = "the browser capture failed"
        return "failed"
    monkeypatch.setattr(R, "explore_one", explore_one)
    router = Router(opened, concurrency=1)
    router.add(["s0"])
    router.start()
    wait_for(lambda: router.paused)
    assert router.pause_reason == "the browser capture failed"
    wait_for(lambda: states(router) == {"s0": "queued"})
    assert not opened.ctx.stop_event.is_set()
    router.close()


def test_running_rows_are_requeued_on_restart(opened):
    router = Router(opened)
    router.add(["s0"])
    opened.run.query("UPDATE queue SET state = 'running'")
    assert states(Router(opened)) == {"s0": "queued"}


def test_new_settings_apply_to_stops_started_after_the_change(opened, monkeypatch):
    gates = {i: threading.Event() for i in ("s0", "s1")}
    used = {}

    def explore_one(ctx, row, shapes, cancel, agents):
        used[row["stop_id"]] = agents
        gates[row["stop_id"]].wait(5)
        return "found"
    monkeypatch.setattr(R, "explore_one", explore_one)
    router = Router(opened, concurrency=1)
    router.add(["s0", "s1"])
    router.start()
    wait_for(lambda: "s0" in used)
    gemini = AgentSettings("agy", "gemini-4-hydrogen-low", "gemini-4-neon-low", 20)
    router.set_agents(gemini)
    snapshot = router.snapshot()
    assert snapshot["agents"] == gemini.to_json()
    assert snapshot["running_agents"] == {"s0": DEFAULT_SETTINGS.to_json()}
    gates["s0"].set()
    wait_for(lambda: "s1" in used)
    assert used == {"s0": DEFAULT_SETTINGS, "s1": gemini}
    gates["s1"].set()
    router.close()


def stub_scoring(monkeypatch, router, release: threading.Event, fail: set | None = None):
    scored, explored = [], []
    fail = fail if fail is not None else set()

    def explore_one(ctx, row, shapes, cancel, agents):
        explored.append(row["stop_id"])
        return "found"

    def score_stop(run, scorer, stop_id, stamp=None):
        release.wait(5)
        if stop_id in fail:
            raise R.ScorerError("no JSON answer")
        scored.append((stop_id, scorer.spec))

    monkeypatch.setattr(R, "explore_one", explore_one)
    monkeypatch.setattr(R, "make_scorer", lambda spec: SimpleNamespace(spec=spec, close=lambda: None))
    monkeypatch.setattr(R, "score_stamp", lambda run, spec, seq: ("v", seq))
    monkeypatch.setattr(R, "score_stop", score_stop)
    monkeypatch.setattr(router, "_scorable", lambda stop_id: True)
    return scored, explored


def test_a_found_stop_is_scored_right_away_with_the_settings_it_started_with(opened, monkeypatch):
    release = threading.Event()
    router = Router(opened, concurrency=1)
    scored, explored = stub_scoring(monkeypatch, router, release)
    router.add(["s0"])
    router.start()
    wait_for(lambda: states(router) == {"s0": "scoring"})
    assert router.snapshot()["running"] == 0
    router.set_agents(AgentSettings("codex", "gpt-6-luna", "gpt-6.1-terra", 10))
    release.set()
    wait_for(lambda: not states(router))
    assert [(i, s.model, s.dialect) for i, s in scored] == [("s0", "sonnet", "claude-code")]
    router.close()


def test_a_failed_score_is_retryable_without_exploring_again(opened, monkeypatch):
    release = threading.Event()
    release.set()
    fail = {"s0"}
    router = Router(opened, concurrency=1)
    scored, explored = stub_scoring(monkeypatch, router, release, fail)
    router.add(["s0"])
    router.start()
    wait_for(lambda: states(router) == {"s0": "failed"})
    row = router.snapshot()["queue"][0]
    assert row["reason"].startswith("scoring failed: no JSON answer")
    fail.clear()
    assert router.retry(["s0"]) == 1
    wait_for(lambda: not states(router))
    assert explored == ["s0"] and [i for i, _ in scored] == ["s0"]
    router.close()


def test_a_scoring_stop_cannot_be_removed_and_resumes_after_a_restart(opened, monkeypatch):
    release = threading.Event()
    router = Router(opened, concurrency=1)
    scored, _ = stub_scoring(monkeypatch, router, release)
    opened.select([opened.all_stops["s1"]])
    router.add(["s0"])
    router.start()
    wait_for(lambda: states(router) == {"s0": "scoring"})
    assert router.remove(["s0"]) == 0
    release.set()
    wait_for(lambda: not states(router))
    opened.run.query("INSERT INTO queue (stop_id, rank, state, added_at) VALUES ('s1', 5, 'scoring', 't')")
    again = Router(opened, concurrency=1)
    monkeypatch.setattr(again, "_scorable", lambda stop_id: True)
    again.start()
    wait_for(lambda: not states(again))
    assert [i for i, _ in scored] == ["s0", "s1"]
    again.close()
    router.close()


def test_an_old_queue_table_gains_the_scoring_state(tmp_path):
    o = FakeOpened(tmp_path / "old")
    o.run.add_stops(ROWS[:1])
    o.run.query(R.QUEUE_SCHEMA.replace("'running', 'scoring'", "'running'"))
    o.run.query("INSERT INTO queue (stop_id, rank, state, added_at) VALUES ('s0', 0, 'failed', 't')")
    Router(o, concurrency=1)
    o.run.query("UPDATE queue SET state = 'scoring' WHERE stop_id = 's0'")
    assert [r["state"] for r in o.run.query("SELECT state FROM queue")] == ["scoring"]
    o.run.close()
