import logging
import os
import platform
import shutil
import socket
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..browser.lookup import WebsitePanoLookup
from ..browser.server import CaptureServer
from ..caches import UsageLedger, key_id, open_metadata_cache, this_month
from ..errors import CotralMaintenanceError
from ..fileutils import RawStore
from ..models import Stop
from ..osm_store import OsmStore
from ..places import PlacesClient
from ..provenance import sha256_file
from ..runstore import RunStore
from .. import google_usage
from .. import versions as V
from ..servers import ManagedServer
from ..settings import GoogleKey, Paths, Profile
from ..streetview import StreetViewClient
from .explore import ExploreContext, explore, explorer_description, harness
from .export import write_results
from .ingest import ingest, select_into_run
from .score import make_scorer, score, scorable

logger = logging.getLogger(__name__)

PHASES = ("ingest", "explore", "score")


@dataclass
class RunRequest:
    run_id: str
    profile: Profile
    stops: list[Stop] | None
    phases: tuple[str, ...] = PHASES
    chunk: int = 50
    force: tuple[str, ...] = ()
    caps: dict[str, int] = field(default_factory=dict)
    allow_new_gtfs: bool = False
    allow_mixed: bool = False
    max_turns: int | None = None
    local_usage: bool = False
    images: str = "google"


class MixedVersions(ValueError):
    pass


class Servers:
    def __init__(self, profile: Profile, paths: Paths, logs: Path) -> None:
        self.specs = {"explorer": profile.explorer.server, "scorer": profile.scorer.server}
        self.paths = paths
        self.logs = logs
        self.current: tuple[str, ManagedServer] | None = None

    def ensure(self, role: str) -> None:
        if self.current and self.current[0] == role:
            return
        if self.specs[role].kind == "none":
            self.stop()
            return
        self.stop()
        server = ManagedServer(role, self.specs[role], self.paths.models, self.logs / f"{role}-server.log")
        server.__enter__()
        self.current = (role, server)

    def stop(self) -> None:
        if self.current:
            self.current[1].stop()
            self.current = None


def host_info() -> dict:
    info = {"hostname": socket.gethostname(), "platform": platform.platform(), "python": platform.python_version(),
            "cpus": os.cpu_count()}
    if shutil.which("nvidia-smi"):
        try:
            info["gpu"] = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                                          "--format=csv,noheader"], capture_output=True, text=True,
                                         timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return info


@dataclass
class Opened:
    req: RunRequest
    paths: Paths
    run: RunStore
    seq: int
    all_stops: dict[str, Stop]
    servers: Servers
    google: GoogleKey | None = None
    kid: str | None = None
    ledger: UsageLedger | None = None
    osm: OsmStore | None = None
    ctx: ExploreContext | None = None

    def select(self, stops: list[Stop]) -> int:
        return select_into_run(self.run, stops, self.paths.gtfs)

    def ingest(self, stop_ids: list[str]) -> dict:
        todo = self.run.pending("ingest", stop_ids)
        if not todo:
            return {}
        logger.info("Ingest: %d stops", len(todo))
        google = self.google
        counts = ingest(self.run, todo, list(self.all_stops.values()), self.osm, RawStore(self.paths.cache / "places_raw"),
                        lambda: PlacesClient(google.api_key, 20.0, google.referrer), self.ledger, self.kid)
        self.run.add_usage(this_month(), self.kid, "places", counts.get("places_fetched", 0))
        return counts

    def close(self, status: str, counts: dict) -> None:
        self.servers.stop()
        if self.ctx and self.ctx.capturer:
            self.ctx.capturer.close()
        self.run.end_invocation(self.seq, status, counts)
        self.run.close()


def open_run(req: RunRequest, paths: Paths) -> Opened:
    stops_file = paths.gtfs / "stops.txt"
    all_stops = {s.stop_id: s for s in _load_all_stops(stops_file)}
    run = RunStore(paths.runs / req.run_id, create=True)
    code = V.pipeline()
    seq = run.begin_invocation(host_info(), {"run_id": req.run_id, "profile": req.profile.name,
                                             "phases": list(req.phases), "chunk": req.chunk, "force": list(req.force),
                                             "allow_mixed": req.allow_mixed, "max_turns": req.max_turns, "images": req.images,
                                             "stops": None if req.stops is None else len(req.stops)}, code["git"],
                               {"package": code["package"]})
    opened = Opened(req, paths, run, seq, all_stops, Servers(req.profile, paths, run.logs_dir))
    try:
        _check_inputs(run, stops_file, req.allow_new_gtfs)
        run.set_meta(f"profile:{seq}", {"name": req.profile.name, "description": req.profile.description,
                                        "explorer": req.profile.explorer.describe(),
                                        "scorer": req.profile.scorer.describe()})
    except BaseException:
        opened.close("error", {})
        raise
    return opened


def prepare(opened: Opened, targets: list[str]) -> None:
    req, paths, run = opened.req, opened.paths, opened.run
    google = GoogleKey.from_env() if {"ingest", "explore"} & set(req.phases) else None
    kid = key_id(google.api_key) if google else None
    ledger = UsageLedger(paths.cache / "usage.sqlite", req.caps)
    if google and not req.local_usage:
        reported = google_usage.fetch()
        elsewhere = ledger.account_for(kid, reported.used)
        logger.info("Google usage this month (project %s): %s; not counted on this machine: %s; left: %s",
                    reported.project, reported.used, elsewhere, ledger.remaining(kid))
    elif google:
        logger.warning("--local-usage: counting only this machine's requests (left: %s)", ledger.remaining(kid))
    osm = OsmStore(paths.osm_store)
    if not paths.osm_store.is_file():
        raise FileNotFoundError(f"no OSM store at {paths.osm_store}: run `cotral osm download` and "
                                f"`cotral osm build` first")
    _stamp_versions(run, opened.seq, req, paths, osm, V.pipeline()["package"], targets)
    opened.google, opened.kid, opened.ledger, opened.osm = google, kid, ledger, osm

    if "explore" not in req.phases:
        return
    if req.images == "browser":
        metadata = open_metadata_cache(paths.cache, WebsitePanoLookup().get_metadata,
                                       "streetview_metadata_website.sqlite")
    else:
        lookup_client = StreetViewClient(google.api_key, 20.0, google.referrer)
        metadata = open_metadata_cache(paths.cache, lookup_client.get_metadata)
    capturer = CaptureServer() if req.images == "browser" else None
    if capturer:
        capturer.start()
    opened.ctx = ExploreContext(run, paths, google, kid, req.profile.explorer, opened.all_stops, osm, metadata, ledger,
                                max_turns=req.max_turns, capturer=capturer)


def run_pipeline(req: RunRequest, paths: Paths) -> dict:
    opened = open_run(req, paths)
    run = opened.run
    counts: dict = {}
    status = "error"
    try:
        if req.stops is not None:
            counts["selected"] = opened.select(req.stops)
        targets = [s.stop_id for s in req.stops] if req.stops is not None else run.stop_ids()
        for phase in req.force:
            run.forget(phase, targets)
        prepare(opened, targets)
        if "ingest" in req.phases:
            ingested = opened.ingest(targets)
            if ingested:
                counts["ingest"] = ingested

        ctx = opened.ctx
        scorer = make_scorer(req.profile.scorer, paths) if "score" in req.phases else None
        budget_left = True
        step = max(req.chunk, 1)
        for start in range(0, len(targets), step):
            chunk = targets[start:start + step]
            ingested = {r["stop_id"] for r in run.query("SELECT stop_id FROM starts")}
            to_explore = [i for i in run.pending("explore", chunk) if i in ingested]
            if ctx and budget_left and to_explore:
                opened.servers.ensure("explorer")
                c = explore(ctx, to_explore)
                _add(counts, "explore", c)
                budget_left = not c.get("skipped")
                if ctx.stop_event.is_set():
                    raise RuntimeError(f"exploration stopped (see the log): {ctx.stop_reason or 'stopped'}")
            to_score = scorable(run, chunk)
            if scorer and to_score:
                opened.servers.ensure("scorer")
                _add(counts, "score", score(run, scorer, chunk))
            if to_explore or to_score:
                path, n = write_results(run)
                logger.info("Results: %s (%d stops). %s", path, n, run.summary())
        path, n = write_results(run)
        counts["results"] = path
        status = "ok"
        logger.info("Done. %s", run.summary())
        return counts
    except KeyboardInterrupt:
        status = "interrupted"
        logger.warning("Interrupted. Re-run the same command to resume; finished stops are kept.")
        raise
    finally:
        opened.close(status, counts)


def phase_versions(req: RunRequest, paths: Paths, osm: OsmStore, gtfs_sha256: str) -> dict[str, dict]:
    return {"ingest": V.ingest_detail(osm.meta(), gtfs_sha256),
            "explore": V.explore_detail(harness(paths), explorer_description(req.profile.explorer)),
            "score": V.score_detail(req.profile.scorer.describe())}


MIXABLE = ("ingest", "explore")


def _stamp_versions(run: RunStore, seq: int, req: RunRequest, paths: Paths, osm: OsmStore, package: str | None,
                    targets: list[str]) -> None:
    details = phase_versions(req, paths, osm, sha256_file(paths.gtfs / "stops.txt"))
    versions = {phase: V.fingerprint(d) for phase, d in details.items()}
    mixed = []
    for phase in req.phases:
        rescored = scorable(run, targets, versions[phase]) if phase == "score" else []
        will_write = (rescored or run.pending("explore", targets)) if phase == "score" \
            else run.pending(phase, targets)
        if not will_write:
            continue
        replaced = set(rescored)
        kept = None if phase != "score" else [r["stop_id"] for r in run.query("SELECT stop_id FROM scores")
                                              if r["stop_id"] not in replaced]
        others = {v: n for v, n in run.versions_in(phase, kept).items() if v != versions[phase]}
        unknown = others.pop(None, 0)
        if unknown:
            logger.warning("%s: %d rows were made before versions were recorded (version unknown)", phase, unknown)
        if others and phase in MIXABLE:
            logger.info("%s: adding rows of %s beside %s", phase, versions[phase],
                        ", ".join(f"{n} rows of {v}" for v, n in others.items()))
        elif others:
            mixed.append(f"{phase}: this code is version {versions[phase]}, the run has "
                         + ", ".join(f"{n} rows of {v}" for v, n in others.items()))
    if mixed and not req.allow_mixed:
        raise MixedVersions("the run would mix versions (see `cotral status RUN`):\n  " + "\n  ".join(mixed)
                            + "\nRedo the phase for the run's stops (--force PHASE --resume), use a new run, or "
                              "pass --allow-mixed")
    for phase, detail in details.items():
        run.add_version(versions[phase], detail, seq)
        run.stamp[phase] = (versions[phase], seq)
    try:
        dataset = paths.dataset.identity()
    except (CotralMaintenanceError, OSError) as error:
        dataset = {"error": str(error)}
    run.set_invocation_versions(seq, {"package": package, "dataset": dataset, **versions})


def _add(counts: dict, phase: str, c: dict) -> None:
    total = counts.setdefault(phase, {})
    for k, v in c.items():
        total[k] = total.get(k, 0) + v


def _check_inputs(run: RunStore, stops_file: Path, allow_new: bool) -> None:
    digest = sha256_file(stops_file)
    known = run.get_meta("gtfs_stops_sha256")
    if known is None:
        run.set_meta("gtfs_stops_sha256", digest)
    elif known != digest and not allow_new:
        raise ValueError(f"{stops_file} changed since this run started; use a new run, or pass --allow-new-gtfs")


def _load_all_stops(stops_file: Path) -> list[Stop]:
    from ..stops import load_stops

    return load_stops(stops_file)
