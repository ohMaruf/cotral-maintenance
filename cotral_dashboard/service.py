import gzip
import json
import threading
import time
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Any

from cotral_maintenance.errors import ConfigError
from cotral_maintenance.explorer.agent import cli_statuses
from cotral_maintenance.explorer.session import max_reach_m
from cotral_maintenance.explorer.world import SEARCH_M
from cotral_maintenance.models import Stop
from cotral_maintenance.pipeline.export import rows as result_rows
from cotral_maintenance.pipeline.export_xlsx import workbook_bytes
from cotral_maintenance.provenance import utc_now
from cotral_maintenance.runstore import RunStore
from cotral_maintenance import settings as S

from . import explorations as stored
from .config import REPO_ROOT
from .live import LiveSnapshot, LiveWork, live_url
from .schemas import (
    AddReport, AgentSettings, Capture, CliOption, CliStatus, Counts, ExplorationSummary, ModelOption, Photo,
    QueueItem, ResultRow, RouterState, RunningStop, SettingsView, StartPosition, StopDetail, StopHit, TurnLimits,
)
from .summary import result_rows as summary_rows, stop_summary
from .transcript import events_of, parse_lines, turn_count

if TYPE_CHECKING:
    from cotral_maintenance.pipeline.router import Router

Record = dict[str, Any]
SEARCH_LIMIT = 30
CLI_STATUS_TTL_S = 30.0
QUEUE_STATES = ("queued", "running", "scoring", "failed", "cancelled")


class ViewOnly(Exception):
    pass


class UnknownStop(Exception):
    pass


class InvalidSettings(Exception):
    pass


@dataclass(frozen=True)
class Collected:
    state: RouterState
    queue: list[QueueItem]
    running: list[RunningStop]
    signatures: dict[str, Any]


class Service:
    def __init__(self, run: RunStore, run_name: str, all_stops: dict[str, Stop], live: LiveWork,
                 router: "Router | None" = None, settings: S.SettingsStore | None = None) -> None:
        self.run = run
        self.run_name = run_name
        self.all_stops = all_stops
        self.live = live
        self.router = router
        self.settings_store = settings
        self._settings_lock = threading.Lock()
        self._cli_status: tuple[float, list[CliStatus]] | None = None

    def _store(self) -> S.SettingsStore:
        if self.settings_store is None:
            raise ViewOnly("no settings file is configured")
        return self.settings_store

    def _agents(self) -> S.AgentSettings:
        return self.router.agents if self.router is not None else self._store().load()

    def settings(self) -> SettingsView:
        store = self._store()
        current = self._agents()
        running = self._snapshot()
        others = sum(1 for a in (running or {}).get("running_agents", {}).values() if a != current.to_json())
        clis = [CliOption(id=c.id, name=c.name, app=c.app, label=f"{c.name}, via {c.app}") for c in S.CLIS]
        models = [ModelOption(id=m.id, cli=m.cli, label=m.label, description=m.description, tier=m.tier,
                              recommended_for=[r for r in S.ROLES if S.RECOMMENDED_TIER[r] == m.tier])
                  for m in S.MODELS]
        return SettingsView(
            configured=store.saved() is not None, current=AgentSettings(**current.to_json()),
            defaults=AgentSettings(**S.DEFAULT_SETTINGS.to_json()), clis=clis, models=models,
            turns=TurnLimits(min=S.MIN_TURNS, max=S.MAX_TURNS, default=S.DEFAULT_TURNS,
                             search_limit_m=int(SEARCH_M),
                             reach_m={str(n): round(max_reach_m(n)) for n in range(S.MIN_TURNS, S.MAX_TURNS + 1)}),
            live=self.router is not None, running_with_other_settings=others,
            extension_dir=str(REPO_ROOT / "capture-extension" / "dist"))

    def put_settings(self, body: AgentSettings) -> SettingsView:
        with self._settings_lock:
            try:
                agents = S.AgentSettings.from_json(body.model_dump())
            except ConfigError as error:
                raise InvalidSettings(str(error)) from None
            self._store().save(agents)
            if self.router is not None:
                self.router.set_agents(agents)
        return self.settings()

    def cli_status(self, refresh: bool = False) -> list[CliStatus]:
        with self._settings_lock:
            cached = self._cli_status
        if cached and not refresh and time.monotonic() - cached[0] < CLI_STATUS_TTL_S:
            return cached[1]
        at = utc_now()
        statuses = [CliStatus(cli=s.cli, installed=s.installed, logged_in=s.logged_in, detail=s.detail,
                              models=s.models, checked_at=at) for s in cli_statuses()]
        with self._settings_lock:
            self._cli_status = (time.monotonic(), statuses)
        return statuses

    @cached_property
    def stops_gzip(self) -> bytes:
        rows = [[s.stop_id, s.name, round(s.lat, 6), round(s.lon, 6)]
                for s in sorted(self.all_stops.values(), key=lambda s: s.stop_id)]
        return gzip.compress(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)

    def _require_router(self) -> "Router":
        if self.router is None:
            raise ViewOnly("view-only: the router is not running")
        return self.router

    def add(self, stop_ids: list[str], again: bool) -> AddReport:
        return AddReport(**self._require_router().add(stop_ids, again))

    def remove(self, stop_ids: list[str]) -> int:
        return self._require_router().remove(stop_ids)

    def retry(self, stop_ids: list[str]) -> int:
        return self._require_router().retry(stop_ids)

    def reorder(self, stop_ids: list[str]) -> None:
        self._require_router().reorder(stop_ids)

    def cancel(self, stop_id: str, requeue: bool) -> bool:
        return self._require_router().cancel(stop_id, requeue)

    def pause(self) -> RouterState:
        self._require_router().pause()
        return self.state()

    def resume(self) -> RouterState:
        self._require_router().resume()
        return self.state()

    def set_concurrency(self, n: int) -> RouterState:
        self._require_router().set_concurrency(n)
        return self.state()

    def state(self) -> RouterState:
        snapshot = self._snapshot()
        return self._state(snapshot, len(self._running(snapshot)))

    def queue(self) -> list[QueueItem]:
        return self._queue(self._snapshot())

    def running(self) -> list[RunningStop]:
        return self._running(self._snapshot())

    def collect(self) -> Collected:
        snapshot = self._snapshot()
        running = self._running(snapshot)
        signatures = {}
        for item in running:
            live = self.live.snapshot(item.stop_id)
            signatures[item.stop_id] = (live.signature if live else None, item.cancelling)
        return Collected(self._state(snapshot, len(running)), self._queue(snapshot), running, signatures)

    def finished_status(self, stop_id: str) -> str:
        return stored.statuses(self.run).get(stop_id, "interrupted")

    def explorations(self, status: str | None, q: str | None, limit: int) -> list[ExplorationSummary]:
        return stored.summaries(self.run, status, q, limit)

    def results(self) -> list[ResultRow]:
        return summary_rows(self.run)

    def results_xlsx(self) -> bytes:
        return workbook_bytes(result_rows(self.run))

    def search(self, q: str) -> list[StopHit]:
        needle = q.strip().lower()
        matches = [s for s in self.all_stops.values() if needle in s.stop_id.lower() or needle in s.name.lower()]
        matches.sort(key=lambda s: (s.stop_id.lower() != needle, not s.stop_id.lower().startswith(needle),
                                    s.name.lower(), s.stop_id))
        queued = {i.stop_id: i.state for i in self.queue()}
        explored = stored.statuses(self.run)
        return [StopHit(stop_id=s.stop_id, name=s.name, lat=s.lat, lon=s.lon, in_queue=queued.get(s.stop_id),
                        explored=explored.get(s.stop_id)) for s in matches[:SEARCH_LIMIT]]

    def detail(self, stop_id: str) -> StopDetail:
        name, gtfs_lat, gtfs_lon = self._gtfs(stop_id)
        item = next((i for i in self.queue() if i.stop_id == stop_id), None)
        snapshot = self.live.snapshot(stop_id)
        live = (item is not None and item.state == "running") if self.router is not None else snapshot is not None
        result = stored.summary(self.run, stop_id)
        start = self.run.start(stop_id)
        base = dict(
            stop_id=stop_id, name=name, gtfs_lat=gtfs_lat, gtfs_lon=gtfs_lon, queue=item, live=live, result=result,
            summary=stop_summary(self.run, stop_id),
            start=StartPosition(source=start["source"], lat=start["lat"], lon=start["lon"]) if start else None)
        if live:
            return StopDetail(**base, **self._live_parts(stop_id, snapshot))
        return StopDetail(**base, **self._stored_parts(stop_id))

    def _live_parts(self, stop_id: str, snapshot: LiveSnapshot | None) -> dict[str, Any]:
        if snapshot is None:
            return dict(outcome=None, photos=[], events=[], aerial_url=None, map_urls=[])
        record = snapshot.record or {}
        chosen = set((record.get("outcome") or {}).get("stop_photos") or [])
        sky = stored.sky_of(record)
        photos = [Photo(index=p["index"], url=live_url(stop_id, p["file"]), pano_id=p.get("pano_id"), date=p.get("date"),
                        heading=p.get("heading"), fov=p.get("fov"), pitch=p.get("pitch"), width=p.get("width"),
                        height=p.get("height"), lat=p.get("lat"), lon=p.get("lon"), along=p.get("along"),
                        toward=p.get("toward"), stop_photo=p.get("file") in chosen, sky_photo=p.get("file") in sky)
                  for p in snapshot.photos if isinstance(p.get("file"), str)]
        aerial = record.get("aerial") or ("aerial.jpg" if self.live.file(stop_id, "aerial.jpg") else None)
        return dict(outcome=stored.outcome_of(record), photos=sorted(photos, key=lambda p: p.index),
                    events=snapshot.events,
                    aerial_url=live_url(stop_id, aerial) if isinstance(aerial, str) and not stored.SHA.fullmatch(aerial) else None,
                    map_urls=[live_url(stop_id, m) for m in self.live.maps(stop_id)])

    def _stored_parts(self, stop_id: str) -> dict[str, Any]:
        row = self.run.exploration(stop_id)
        if row is None:
            return dict(outcome=None, photos=[], events=[], aerial_url=None, map_urls=[])
        transcript = self.run.query("SELECT lines FROM transcripts WHERE stop_id = ?", (stop_id,))
        lines = parse_lines(transcript[0]["lines"]) if transcript else []
        photos = stored.stored_photos(self.run, stop_id, set(row["stop_photos"]), stored.sky_of(row["record"]))
        aerial = stored.aerial_sha(row["record"])
        return dict(outcome=stored.outcome_of(row["record"]), photos=photos,
                    events=events_of(lines, {p.index for p in photos} or None),
                    aerial_url=stored.media_url(aerial) if aerial else None, map_urls=[])

    def _gtfs(self, stop_id: str) -> tuple[str, float, float]:
        rows = self.run.query("SELECT name, gtfs_lat, gtfs_lon FROM stops WHERE stop_id = ?", (stop_id,))
        if rows:
            return rows[0]["name"], rows[0]["gtfs_lat"], rows[0]["gtfs_lon"]
        stop = self.all_stops.get(stop_id)
        if stop is None:
            raise UnknownStop(stop_id)
        return stop.name, stop.lat, stop.lon

    def _position(self, stop_id: str) -> tuple[str, float, float] | None:
        rows = self.run.query("SELECT s.name, COALESCE(st.lat, s.gtfs_lat) AS lat, COALESCE(st.lon, s.gtfs_lon) AS lon "
                              "FROM stops s LEFT JOIN starts st USING (stop_id) WHERE s.stop_id = ?", (stop_id,))
        if rows:
            return rows[0]["name"], rows[0]["lat"], rows[0]["lon"]
        stop = self.all_stops.get(stop_id)
        return (stop.name, stop.lat, stop.lon) if stop else None

    def _snapshot(self) -> Record | None:
        return self.router.snapshot() if self.router is not None else None

    def _queue(self, snapshot: Record | None) -> list[QueueItem]:
        if snapshot is None:
            return []
        cancelling = set(snapshot["cancelling"])
        return [QueueItem(stop_id=r["stop_id"], name=r["name"], lat=r["lat"], lon=r["lon"], rank=r["rank"],
                          state=r["state"], added_at=r["added_at"], started_at=r["started_at"],
                          finished_at=r["finished_at"], reason=r["reason"],
                          cancelling=r["state"] == "running" and r["stop_id"] in cancelling)
                for r in snapshot["queue"]]

    def _running(self, snapshot: Record | None) -> list[RunningStop]:
        if snapshot is not None:
            cancelling = set(snapshot["cancelling"])
            agents = snapshot.get("running_agents", {})
            return [self._running_stop(r["stop_id"], r["name"], r["lat"], r["lon"], r["started_at"],
                                       r["stop_id"] in cancelling, agents.get(r["stop_id"]))
                    for r in snapshot["queue"] if r["state"] == "running"]
        running = []
        for stop_id in self.live.stop_ids():
            position = self._position(stop_id)
            if position is not None:
                running.append(self._running_stop(stop_id, *position, None, False))
        return running

    def _running_stop(self, stop_id: str, name: str, lat: float, lon: float, started_at: str | None,
                      cancelling: bool, agents: dict | None = None) -> RunningStop:
        live = self.live.snapshot(stop_id)
        photos = live.photos if live else []
        seen = live.last_seen if live else None
        return RunningStop(
            stop_id=stop_id, name=name, lat=lat, lon=lon,
            started_at=started_at or (live.started_at if live else None),
            turns=turn_count(live.lines) if live else 0, photos=len(photos),
            last_photo_url=live_url(stop_id, seen) if seen else None,
            last_event=live.events[-1] if live and live.events else None, cancelling=cancelling,
            agents=AgentSettings(**agents) if agents else None)

    def _state(self, snapshot: Record | None, running: int) -> RouterState:
        by_status = stored.status_counts(self.run)
        queued = {s: 0 for s in QUEUE_STATES}
        for row in (snapshot or {}).get("queue", []):
            queued[row["state"]] += 1
        if snapshot is None:
            queued["running"] = running
        counts = Counts(**queued, explored=sum(by_status.values()), found=by_status.get("found", 0),
                        not_found=by_status.get("not_found", 0), no_imagery=by_status.get("no_imagery", 0),
                        error=by_status.get("error", 0))
        capture = (snapshot or {}).get("capture")
        return RouterState(
            router=snapshot is not None, run=self.run_name, paused=bool(snapshot and snapshot["paused"]),
            pause_reason=snapshot["pause_reason"] if snapshot else None,
            concurrency=snapshot["concurrency"] if snapshot else 0,
            max_concurrency=snapshot["max_concurrency"] if snapshot else 0,
            capture=Capture(**capture) if capture else None, counts=counts)
