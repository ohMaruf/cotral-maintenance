import hashlib
import json
import logging
import shutil
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from ..browser.server import CaptureError, CaptureServer
from ..browser.views import BrowserViews
from ..errors import ApiError, CotralMaintenanceError
from ..caches import MetadataCache
from ..explorer import HARNESS_VERSION
from ..explorer.agent import CliExplorer, cli_version, vision_client
from ..explorer.aerial import EsriTiles, draw_aerial, place_found, place_sightings
from ..explorer.drawing import draw_map
from ..explorer.llm import LlmConfirmer, LlmScanner
from ..explorer.session import Session
from ..explorer.world import build_world
from ..models import Stop
from ..osm_store import OsmStore
from ..provenance import git_state, utc_now
from ..routes import Service, load_shapes
from ..runstore import RunStore
from ..settings import EXPLORE_CONCURRENCY, AgentSettings, ModelSpec, Paths
from .. import versions as V

logger = logging.getLogger(__name__)

PROMPT = Path(__file__).resolve().parents[1] / "explorer" / "prompt.md"
SIGHTINGS_DEG = 0.012
ROOT = Path(__file__).resolve().parents[2]


@dataclass
class ExploreContext:
    run: RunStore
    paths: Paths
    agents: AgentSettings
    all_stops: dict[str, Stop]
    osm: OsmStore
    metadata: MetadataCache
    capturer: CaptureServer
    stop_event: threading.Event = field(default_factory=threading.Event)
    stop_reason: str = ""

    def stop(self, reason: str) -> None:
        if not self.stop_event.is_set():
            self.stop_reason = reason
        self.stop_event.set()

    @property
    def harness(self) -> dict:
        return harness(self.paths)


def harness(paths: Paths) -> dict:
    prompt = PROMPT.read_bytes()
    refs = hashlib.sha256()
    for path in [paths.reference_sign, *paths.lookalikes]:
        if path.is_file():
            refs.update(path.name.encode() + b"\0" + path.read_bytes())
    return {"version": HARNESS_VERSION, "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
            "references_sha256": refs.hexdigest(), "git": git_state()}


def explorer_description(spec: ModelSpec) -> dict:
    return {**spec.describe(), "confirmer": "same model, fresh call", "cli": cli_version(spec.dialect)}


def explore_version(ctx: ExploreContext, explorer: dict) -> str:
    detail = V.explore_detail(ctx.harness, explorer)
    version = V.fingerprint(detail)
    ctx.run.add_version(version, detail, ctx.run.stamp.get("explore", (None, None))[1])
    return version


def explore_one(ctx: ExploreContext, row: dict, shapes: dict, cancel: threading.Event | None = None,
                agents: AgentSettings | None = None) -> str:
    stop_id = row["stop_id"]
    try:
        return explore_stop(ctx, row, shapes, cancel, agents)
    except ApiError as error:
        if error.fatal:
            ctx.stop(f"Google refused a request: {error}")
            raise
        logger.warning("%s: a Google request failed (%s); not stored, explored again next run", stop_id, error)
        return "failed"
    except CaptureError as error:
        ctx.stop(f"the browser capture failed: {error}")
        logger.error("%s: the browser capture failed (%s); not stored, explored again next run. Stopping: "
                     "keep the display on and the capture window visible", stop_id, error)
        return "failed"
    except CotralMaintenanceError as error:
        logger.warning("%s: %s; not stored, explored again next run", stop_id, error)
        return "failed"


def explore(ctx: ExploreContext, stop_ids: list[str], on_done: Callable[[str, str], None] | None = None) -> dict:
    rows = {i: ctx.run.stop(i) for i in stop_ids}
    shape_ids = {s["shape_id"] for r in rows.values() for s in r["services"]}
    shapes = load_shapes(ctx.paths.gtfs, shape_ids) if shape_ids else {}
    counts: dict[str, int] = {}

    def task(stop_id: str) -> str:
        if ctx.stop_event.is_set():
            return "skipped"
        return explore_one(ctx, rows[stop_id], shapes)

    with ThreadPoolExecutor(EXPLORE_CONCURRENCY, thread_name_prefix="explore") as pool:
        futures = {pool.submit(task, i): i for i in stop_ids}
        try:
            for done, future in enumerate(as_completed(futures), 1):
                stop_id = futures[future]
                try:
                    status = future.result()
                except Exception:
                    logger.exception("Exploring %s failed", stop_id)
                    status = "crashed"
                counts[status] = counts.get(status, 0) + 1
                if status != "skipped":
                    logger.info("[%d/%d] %s: %s", done, len(stop_ids), stop_id, status)
                if on_done:
                    on_done(stop_id, status)
        except KeyboardInterrupt:
            ctx.stop_event.set()
            for f in futures:
                f.cancel()
            logger.warning("Interrupted: waiting for the stops in flight to stop (they are not stored)")
            raise
    return counts


def progress_line(stop_id: str, entry: dict) -> None:
    if "tool_calls" in entry:
        calls = ", ".join(f"{c['name']}({c['arguments'][:80]})" for c in entry["tool_calls"]) or "no tool call"
        if "timings" not in entry:
            logger.info("%s turn %d: %s", stop_id, entry["turn"], calls)
            return
        timings = entry.get("timings") or {}
        logger.info("%s turn %d: %s (%.0f s, %s prompt tokens new, %s generated)", stop_id, entry["turn"], calls,
                    entry.get("seconds") or 0, timings.get("prompt_n"), timings.get("predicted_n"))
    elif "error" in entry and "turn" in entry:
        logger.warning("%s turn %d: %s", stop_id, entry["turn"], entry["error"][:200])
    elif "confirm" in entry:
        logger.info("%s confirmer: %s on %s", stop_id, entry.get("status"), entry.get("photo"))
    elif "scan" in entry:
        logger.info("%s scan: %s on %s", stop_id, entry.get("status"), entry.get("piece"))


def explore_stop(ctx: ExploreContext, row: dict, shapes: dict, cancel: threading.Event | None = None,
                 agents: AgentSettings | None = None) -> str:
    stop_id = row["stop_id"]

    def should_stop() -> bool:
        return ctx.stop_event.is_set() or (cancel is not None and cancel.is_set())

    work = ctx.run.root / "work" / stop_id
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    transcript: list[dict] = []
    lock = threading.Lock()

    live = work / "transcript.jsonl"

    def log(entry: dict) -> None:
        line = {"at": utc_now(), **entry}
        with lock:
            transcript.append(line)
            with live.open("a", encoding="utf-8") as out:
                out.write(json.dumps(line) + "\n")
        progress_line(stop_id, entry)

    started_at, t0 = utc_now(), time.monotonic()
    agents = agents or ctx.agents
    spec = agents.spec("explorer")
    client = vision_client(spec.dialect, spec.model, ROOT)
    confirmer = LlmConfirmer(client, ctx.paths.reference_sign, ctx.paths.lookalikes, log)
    scanner = LlmScanner(client, ctx.paths.reference_sign, log)
    explorer = explorer_description(spec)
    base = {"stop_id": stop_id, "explorer": {**explorer, "images": "browser", "max_turns": agents.max_turns},
            "harness": ctx.harness, "started_at": started_at, "version": explore_version(ctx, explorer)}
    session: Session | None = None
    stored = False
    try:
        made = make_session(ctx, row, shapes, work, BrowserViews(ctx.capturer), confirmer, scanner)
        if isinstance(made, tuple):
            return _store_without_search(ctx, base, *made, t0, transcript)
        session = made
        references = [ctx.paths.reference_sign, *ctx.paths.lookalikes]
        agent = CliExplorer(spec.dialect, spec.model, PROMPT.read_text(encoding="utf-8"), references, draw_map, ROOT,
                            agents.max_turns, should_stop=should_stop)
        ended, turns = agent.run(session, work, log, client)
        if ended == "interrupted":
            return "interrupted"
        if ended.startswith("server unreachable"):
            ctx.stop(f"the explorer server is unreachable ({ended})")
            logger.error("The explorer is unreachable (%s); stopping", ended)
            return "server_down"
        session.finish(f"the explorer ended: {ended}")
        _store(ctx, base, session, ended, turns, t0, transcript, work)
        stored = True
        return session.outcome["status"]
    finally:
        client.close()
        if stored or session is None:
            shutil.rmtree(work, ignore_errors=True)
        else:
            kept = ctx.run.root / "interrupted" / f"{stop_id}-{started_at[:19].replace(':', '')}"
            kept.parent.mkdir(exist_ok=True)
            shutil.move(work, kept)
            logger.warning("%s: not stored; its photos and transcript are kept in %s", stop_id, kept)


def make_session(ctx: ExploreContext, row: dict, shapes: dict, work: Path, views: BrowserViews,
                 confirmer, scanner) -> Session | tuple[str, str]:
    stop_id = row["stop_id"]
    stop = ctx.all_stops.get(stop_id) or Stop(stop_id, row["name"], row["gtfs_lat"], row["gtfs_lon"])
    services = [Service(s["shape_id"], s["trips"], tuple(s["previous"]), tuple(s["next"])) for s in row["services"]]
    start = ctx.run.start(stop_id) or {}
    places = (start["lat"], start["lon"]) if start.get("source") == "places" else None
    try:
        world = build_world(stop, services, shapes, ctx.all_stops, places, ctx.osm, ctx.metadata)
    except ValueError as error:
        return "error", f"world: {error}"
    if not world.panoramas:
        return "no_imagery", "no Street View from 2024 on along the path"
    world.found = place_found(world, [(r["stop_id"], r["name"], r["lat"], r["lon"]) for r in ctx.run.query(
        "select e.stop_id, s.name, e.lat, e.lon from explorations e join stops s using (stop_id) "
        "where e.status = 'found' and e.lat is not null and e.stop_id != ?", (stop_id,))])
    world.sightings = place_sightings(world, [(r["stop_id"], s) for r in ctx.run.query(
        "select e.stop_id, json_extract(e.record, '$.sightings') as seen from explorations e join stops s "
        "using (stop_id) where e.stop_id != ? and abs(s.gtfs_lat - ?) < ? and abs(s.gtfs_lon - ?) < ?",
        (stop_id, stop.lat, SIGHTINGS_DEG, stop.lon, SIGHTINGS_DEG * 1.4)) if r["seen"]
        for s in json.loads(r["seen"])])
    aerial = None
    esri = EsriTiles(ctx.paths.cache / "street_map")
    try:
        aerial = draw_aerial(world, work / "aerial.jpg", esri)
    except Exception as error:
        logger.warning("%s: no aerial map (%s)", stop_id, error)
    finally:
        esri.close()

    return Session(world, work, ctx.paths.cache / "browser_images", ctx.metadata, views.photo, confirmer, views,
                   {k: v for k, v in ctx.harness.items() if k != "git"}, aerial=aerial, scanner=scanner)


def _store_without_search(ctx: ExploreContext, base: dict, status: str, reason: str, t0: float,
                          transcript: list[dict]) -> str:
    ctx.run.put_exploration({**base, "status": status, "reason": reason, "billed_static": 0, "billed_tiles": 0,
                             "turns": 0, "seconds": round(time.monotonic() - t0, 1), "finished_at": utc_now(),
                             "record": {"outcome": {"status": status, "reason": reason}}}, [], transcript)
    return status


def _store(ctx: ExploreContext, base: dict, session: Session, ended: str, turns: int, t0: float,
           transcript: list[dict], work: Path) -> None:
    shas: dict[str, str] = {}
    for path in sorted(work.rglob("*")):
        if path.is_file() and path.suffix.lower() in (".jpg", ".jpeg", ".png"):
            shas[path.relative_to(work).as_posix()] = ctx.run.put_media(path.read_bytes())
    record = session.record()
    record = json.loads(json.dumps(record), object_hook=lambda d: _rewrite(d, shas))
    outcome = record["outcome"] or {}
    photos = [{"idx": p["index"], "media": p["file"], "toward": p["toward"], "pano_id": p["pano_id"],
               "date": p["date"], "heading": p["heading"], "fov": p["fov"], "pitch": p["pitch"], "width": p["width"],
               "height": p["height"], "lat": p["lat"], "lon": p["lon"]} for p in record["photos"]]
    ctx.run.put_exploration({
        **base, "status": outcome.get("status", "not_found"), "reason": outcome.get("reason") or ended,
        "lat": outcome.get("lat"), "lon": outcome.get("lon"), "position_basis": outcome.get("position_basis"),
        "evidence": outcome.get("evidence"), "plate_text": outcome.get("plate_text"),
        "scan_date": outcome.get("scan_date"), "stop_photos": outcome.get("stop_photos") or [],
        "billed_static": 0, "billed_tiles": 0, "turns": turns,
        "seconds": round(time.monotonic() - t0, 1), "finished_at": utc_now(), "record": record,
    }, photos, transcript)


def _rewrite(d: dict, shas: dict[str, str]) -> dict:
    for k, v in d.items():
        if isinstance(v, str) and v in shas:
            d[k] = shas[v]
        elif isinstance(v, list):
            d[k] = [shas.get(x, x) if isinstance(x, str) else x for x in v]
    return d
