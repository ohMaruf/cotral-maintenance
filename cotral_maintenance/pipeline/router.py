import logging
import math
import threading
from collections.abc import Callable
from dataclasses import dataclass

from ..geo import distance_m
from ..provenance import utc_now
from ..routes import load_shapes
from ..scorer.cli import ScorerError
from ..settings import EXPLORE_CONCURRENCY, AgentSettings
from .explore import explore_one
from .run import Opened
from .score import make_scorer, score_stamp, score_stop

logger = logging.getLogger(__name__)

SCORE_FAILED = "scoring failed"
SPREAD_M = 500.0
TWIN_M = 1000.0
MAX_CONCURRENCY = 16
STORED = {"found", "not_found", "no_imagery", "error"}
STATES = ("queued", "running", "scoring", "failed", "cancelled")

QUEUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS queue (
    stop_id      TEXT PRIMARY KEY REFERENCES stops(stop_id),
    rank         REAL NOT NULL,
    state        TEXT NOT NULL CHECK (state IN ('queued', 'running', 'scoring', 'failed', 'cancelled')),
    added_at     TEXT NOT NULL,
    started_at   TEXT,
    finished_at  TEXT,
    reason       TEXT
);
"""


@dataclass(frozen=True)
class Spot:
    stop_id: str
    name: str
    lat: float
    lon: float


def twins(a: Spot, b: Spot) -> bool:
    return a.name.strip().lower() == b.name.strip().lower() and distance_m(a.lat, a.lon, b.lat, b.lon) < TWIN_M


def gap_m(spot: Spot, running: list[Spot]) -> float:
    return min((distance_m(spot.lat, spot.lon, r.lat, r.lon) for r in running), default=math.inf)


def pick(queued: list[Spot], running: list[Spot]) -> Spot | None:
    free = [q for q in queued if not any(twins(q, r) for r in running)]
    if not free:
        return None
    spread = [q for q in free if gap_m(q, running) >= SPREAD_M]
    return spread[0] if spread else max(free, key=lambda q: gap_m(q, running))


class Router:
    def __init__(self, opened: Opened, concurrency: int | None = None) -> None:
        if opened.ctx is None:
            raise ValueError("the router needs the explore phase")
        self.opened = opened
        self.ctx = opened.ctx
        self.run = opened.run
        self.max_concurrency = MAX_CONCURRENCY
        self.run.query(QUEUE_SCHEMA)
        self._allow_scoring_state()
        self.run.query("UPDATE queue SET state = 'queued', started_at = NULL WHERE state = 'running'")
        self.concurrency = self._clamp(concurrency or self.run.get_meta("router:concurrency", EXPLORE_CONCURRENCY))
        self.paused = bool(self.run.get_meta("router:paused", False))
        self.pause_reason: str | None = None
        self._cond = threading.Condition()
        self._ingesting = threading.Lock()
        self._running: dict[str, tuple[threading.Event, threading.Thread, AgentSettings]] = {}
        self._scoring: dict[str, threading.Thread] = {}
        self._requeue: set[str] = set()
        self._listeners: list[Callable[[dict], None]] = []
        self._shapes: dict[str, list] = {}
        self._closing = False
        self._dispatcher = threading.Thread(target=self._dispatch, name="router", daemon=True)

    def _allow_scoring_state(self) -> None:
        sql = self.run.query("SELECT sql FROM sqlite_master WHERE name = 'queue'")[0]["sql"]
        if "'scoring'" in sql:
            return
        with self.run.transaction() as c:
            c.execute("ALTER TABLE queue RENAME TO queue_old")
            c.execute(QUEUE_SCHEMA)
            c.execute("INSERT INTO queue SELECT * FROM queue_old")
            c.execute("DROP TABLE queue_old")

    def _clamp(self, n: int) -> int:
        return max(1, min(int(n), self.max_concurrency))

    def start(self) -> None:
        with self._cond:
            for r in self.run.query("SELECT stop_id FROM queue WHERE state = 'scoring'"):
                self._start_scoring(r["stop_id"], self.ctx.agents)
        self._dispatcher.start()

    def close(self) -> None:
        with self._cond:
            self._closing = True
            for stop_id, (cancel, _, _) in self._running.items():
                self._requeue.add(stop_id)
                cancel.set()
            threads = [t for _, t, _ in self._running.values()]
            self._cond.notify_all()
            scoring = list(self._scoring.values())
        for t in threads:
            t.join()
        for t in scoring:
            t.join(timeout=3)
        self._dispatcher.join(timeout=5)

    def subscribe(self, listener: Callable[[dict], None]) -> None:
        with self._cond:
            self._listeners.append(listener)

    def unsubscribe(self, listener: Callable[[dict], None]) -> None:
        with self._cond:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def _emit(self, event: dict) -> None:
        with self._cond:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception:
                logger.exception("A router listener failed")

    def add(self, stop_ids: list[str], again: bool = False) -> dict:
        ids = list(dict.fromkeys(i.strip() for i in stop_ids if i.strip()))
        known = self.opened.all_stops
        report: dict[str, list[str]] = {"queued": [], "unknown": [], "explored": [], "already_queued": [],
                                        "not_ingested": []}
        report["unknown"] = [i for i in ids if i not in known]
        ids = [i for i in ids if i in known]
        with self._ingesting:
            self.opened.select([known[i] for i in ids])
            self.opened.ingest(ids)
        started = {r["stop_id"] for r in self.run.query("SELECT stop_id FROM starts")}
        explored = {r["stop_id"] for r in self.run.query("SELECT stop_id FROM explorations")}
        with self._cond:
            states = {r["stop_id"]: r["state"] for r in self.run.query("SELECT stop_id, state FROM queue")}
            with self.run.transaction() as c:
                rank = c.execute("SELECT COALESCE(MAX(rank), -1) + 1 FROM queue").fetchone()[0]
                for i in ids:
                    if states.get(i) in ("queued", "running", "scoring"):
                        report["already_queued"].append(i)
                    elif i not in started:
                        report["not_ingested"].append(i)
                    elif i in explored and not again:
                        report["explored"].append(i)
                    else:
                        c.execute("INSERT OR REPLACE INTO queue (stop_id, rank, state, added_at) "
                                  "VALUES (?, ?, 'queued', ?)", (i, rank, utc_now()))
                        rank += 1
                        report["queued"].append(i)
            self._cond.notify_all()
        self._emit({"type": "queue"})
        return report

    def remove(self, stop_ids: list[str]) -> int:
        with self._cond:
            with self.run.transaction() as c:
                n = sum(c.execute("DELETE FROM queue WHERE stop_id = ? AND state NOT IN ('running', 'scoring')", (i,)).rowcount
                        for i in stop_ids)
        self._emit({"type": "queue"})
        return n

    def retry(self, stop_ids: list[str]) -> int:
        with self._cond:
            failed = {r["stop_id"] for r in self.run.query("SELECT stop_id FROM queue WHERE state = 'failed'")}
            rescore = [i for i in stop_ids if i in failed and i not in self._scoring and self._score_failed(i)]
            with self.run.transaction() as c:
                n = sum(c.execute("UPDATE queue SET state = 'queued', reason = NULL, finished_at = NULL "
                                  "WHERE stop_id = ? AND state IN ('failed', 'cancelled')", (i,)).rowcount
                        for i in stop_ids if i not in rescore)
                for i in rescore:
                    n += c.execute("UPDATE queue SET state = 'scoring', reason = NULL, finished_at = NULL, "
                                   "started_at = ? WHERE stop_id = ?", (utc_now(), i)).rowcount
            for i in rescore:
                self._start_scoring(i, self.ctx.agents)
            self._cond.notify_all()
        self._emit({"type": "queue"})
        return n

    def reorder(self, stop_ids: list[str]) -> None:
        with self._cond:
            rows = self.run.query("SELECT stop_id FROM queue WHERE state = 'queued' ORDER BY rank")
            queued = [r["stop_id"] for r in rows]
            moved = [i for i in dict.fromkeys(stop_ids) if i in set(queued)]
            order = moved + [i for i in queued if i not in set(moved)]
            with self.run.transaction() as c:
                for rank, i in enumerate(order):
                    c.execute("UPDATE queue SET rank = ? WHERE stop_id = ?", (rank, i))
            self._cond.notify_all()
        self._emit({"type": "queue"})

    def cancel(self, stop_id: str, requeue: bool = False) -> bool:
        with self._cond:
            entry = self._running.get(stop_id)
            if entry is None:
                return False
            if requeue:
                self._requeue.add(stop_id)
            entry[0].set()
        self._emit({"type": "cancelling", "stop_id": stop_id})
        return True

    def pause(self, reason: str | None = None) -> None:
        with self._cond:
            self.paused, self.pause_reason = True, reason
            self.run.set_meta("router:paused", True)
        self._emit({"type": "state"})

    def resume(self) -> None:
        with self._cond:
            self.paused, self.pause_reason = False, None
            self.run.set_meta("router:paused", False)
            self._cond.notify_all()
        self._emit({"type": "state"})

    def set_concurrency(self, n: int) -> int:
        with self._cond:
            self.concurrency = self._clamp(n)
            self.run.set_meta("router:concurrency", self.concurrency)
            self._cond.notify_all()
        self._emit({"type": "state"})
        return self.concurrency

    @property
    def agents(self) -> AgentSettings:
        return self.ctx.agents

    def set_agents(self, agents: AgentSettings) -> AgentSettings:
        with self._cond:
            self.ctx.agents = agents.validated()
            self._cond.notify_all()
        self._emit({"type": "state"})
        return agents

    def snapshot(self) -> dict:
        capturer = self.ctx.capturer
        with self._cond:
            rows = self.run.query(
                "SELECT q.*, s.name, COALESCE(st.lat, s.gtfs_lat) AS lat, COALESCE(st.lon, s.gtfs_lon) AS lon "
                "FROM queue q JOIN stops s USING (stop_id) LEFT JOIN starts st USING (stop_id) ORDER BY q.rank")
            return {
                "paused": self.paused, "pause_reason": self.pause_reason, "concurrency": self.concurrency,
                "max_concurrency": self.max_concurrency, "running": len(self._running),
                "cancelling": sorted(i for i, (e, _, _) in self._running.items() if e.is_set()),
                "agents": self.ctx.agents.to_json(),
                "running_agents": {i: a.to_json() for i, (_, _, a) in self._running.items()},
                "capture": {"connected": capturer.connected, "slots": capturer.slot_count},
                "queue": [dict(r) for r in rows],
            }

    def _spots(self, state: str) -> list[Spot]:
        rows = self.run.query(
            "SELECT q.stop_id, s.name, COALESCE(st.lat, s.gtfs_lat) AS lat, COALESCE(st.lon, s.gtfs_lon) AS lon "
            "FROM queue q JOIN stops s USING (stop_id) LEFT JOIN starts st USING (stop_id) "
            "WHERE q.state = ? ORDER BY q.rank", (state,))
        return [Spot(r["stop_id"], r["name"], r["lat"], r["lon"]) for r in rows]

    def _dispatch(self) -> None:
        while True:
            started: list[str] = []
            with self._cond:
                if self._closing:
                    return
                while not (self.paused or self.ctx.stop_event.is_set()) and len(self._running) < self.concurrency:
                    choice = pick(self._spots("queued"), self._spots("running"))
                    if choice is None:
                        break
                    self._launch(choice.stop_id)
                    started.append(choice.stop_id)
                if not started:
                    self._cond.wait(timeout=5)
            for stop_id in started:
                self._emit({"type": "started", "stop_id": stop_id})

    def _launch(self, stop_id: str) -> None:
        self.run.query("UPDATE queue SET state = 'running', started_at = ?, finished_at = NULL, reason = NULL "
                       "WHERE stop_id = ?", (utc_now(), stop_id))
        cancel = threading.Event()
        agents = self.ctx.agents
        thread = threading.Thread(target=self._work, args=(stop_id, cancel, agents), name=f"explore-{stop_id}",
                                  daemon=True)
        self._running[stop_id] = (cancel, thread, agents)
        thread.start()

    def _shapes_for(self, row: dict) -> dict:
        wanted = {s["shape_id"] for s in row["services"]}
        missing = wanted - set(self._shapes)
        if missing:
            self._shapes.update(load_shapes(self.opened.paths.gtfs, missing))
        return {k: self._shapes[k] for k in wanted if k in self._shapes}

    def _scorable(self, stop_id: str) -> bool:
        return bool(self.run.query("SELECT 1 FROM explorations WHERE stop_id = ? AND status = 'found' "
                                   "AND stop_photos != '[]'", (stop_id,)))

    def _score_failed(self, stop_id: str) -> bool:
        reason = self.run.query("SELECT reason FROM queue WHERE stop_id = ?", (stop_id,))[0]["reason"] or ""
        return reason.startswith(SCORE_FAILED) and self._scorable(stop_id)

    def _start_scoring(self, stop_id: str, agents: AgentSettings) -> None:
        thread = threading.Thread(target=self._score_work, args=(stop_id, agents), name=f"score-{stop_id}",
                                  daemon=True)
        self._scoring[stop_id] = thread
        thread.start()

    def _score_work(self, stop_id: str, agents: AgentSettings) -> None:
        reason = None
        try:
            spec = agents.spec("scorer")
            stamp = score_stamp(self.run, spec, self.opened.seq)
            self.run.forget("score", [stop_id])
            scorer = make_scorer(spec)
            try:
                score_stop(self.run, scorer, stop_id, stamp)
            finally:
                scorer.close()
        except (ScorerError, OSError, ValueError, KeyError, RuntimeError) as error:
            logger.error("Scoring %s failed: %s", stop_id, error)
            reason = f"{SCORE_FAILED}: {error}"
        except Exception as error:
            logger.exception("Scoring %s crashed", stop_id)
            reason = f"{SCORE_FAILED}: {error}"
        with self._cond:
            self._scoring.pop(stop_id, None)
            if reason is None:
                self.run.query("DELETE FROM queue WHERE stop_id = ?", (stop_id,))
            elif self._closing:
                self.run.query("UPDATE queue SET state = 'scoring' WHERE stop_id = ?", (stop_id,))
            else:
                self.run.query("UPDATE queue SET state = 'failed', finished_at = ?, reason = ? WHERE stop_id = ?",
                               (utc_now(), reason, stop_id))
            self._cond.notify_all()
        logger.info("%s: %s", stop_id, "scored" if reason is None else reason)
        self._emit({"type": "finished", "stop_id": stop_id, "status": "scored" if reason is None else "score_failed"})

    def _work(self, stop_id: str, cancel: threading.Event, agents: AgentSettings) -> None:
        status, reason = "crashed", None
        try:
            row = self.run.stop(stop_id)
            status = explore_one(self.ctx, row, self._shapes_for(row), cancel, agents)
        except Exception as error:
            logger.exception("Exploring %s failed", stop_id)
            reason = str(error)
        with self._cond:
            self._running.pop(stop_id, None)
            requeue = stop_id in self._requeue
            self._requeue.discard(stop_id)
            if status == "found" and not requeue and self._scorable(stop_id):
                self.run.query("UPDATE queue SET state = 'scoring', finished_at = NULL, reason = NULL "
                               "WHERE stop_id = ?", (stop_id,))
                self._start_scoring(stop_id, agents)
            elif status in STORED:
                self.run.query("DELETE FROM queue WHERE stop_id = ?", (stop_id,))
            elif requeue or (self.ctx.stop_event.is_set() and not cancel.is_set()):
                self.run.query("UPDATE queue SET state = 'queued', started_at = NULL WHERE stop_id = ?", (stop_id,))
            else:
                state = "cancelled" if cancel.is_set() else "failed"
                self.run.query("UPDATE queue SET state = ?, finished_at = ?, reason = ? WHERE stop_id = ?",
                               (state, utc_now(), reason or status, stop_id))
            stopped = self.ctx.stop_event.is_set()
            if stopped and not self.paused:
                self.paused, self.pause_reason = True, self.ctx.stop_reason or "exploration stopped"
                self.run.set_meta("router:paused", True)
            if stopped and not self._running:
                self.ctx.stop_event.clear()
                self.ctx.stop_reason = ""
            self._cond.notify_all()
        logger.info("%s: %s", stop_id, status)
        self._emit({"type": "finished", "stop_id": stop_id, "status": status})
