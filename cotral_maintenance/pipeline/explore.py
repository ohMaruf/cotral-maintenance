import hashlib
import json
import logging
import queue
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
from ..caches import BudgetExhausted, MetadataCache, UsageLedger
from ..explorer import HARNESS_VERSION
from ..explorer.agent import BACKENDS, CliExplorer, cli_version, vision_client
from ..explorer.aerial import EsriTiles, draw_aerial, place_found, place_sightings
from ..explorer.drawing import draw_map
from ..explorer.llm import MAX_TURNS, ChatClient, Explorer, LlmConfirmer, LlmScanner
from ..explorer.session import MAX_IMAGES, MAX_SCAN_TILES, MAX_TILES, Session
from ..explorer.tileviews import TileViews
from ..explorer.world import build_world
from ..models import Stop, View
from ..osm_store import OsmStore
from ..provenance import git_state, utc_now
from ..routes import Service, load_shapes
from ..runstore import RunStore
from ..settings import GoogleKey, ModelSpec, Paths
from ..streetview import StreetViewClient
from ..tiles import MapTilesClient

logger = logging.getLogger(__name__)

PROMPT = Path(__file__).resolve().parents[1] / "explorer" / "prompt.md"
SIGHTINGS_DEG = 0.012
ROOT = Path(__file__).resolve().parents[2]
CLI_DIALECTS = tuple(BACKENDS)


@dataclass
class ExploreContext:
    run: RunStore
    paths: Paths
    google: GoogleKey
    key_id: str
    spec: ModelSpec
    all_stops: dict[str, Stop]
    osm: OsmStore
    metadata: MetadataCache
    ledger: UsageLedger
    stop_event: threading.Event = field(default_factory=threading.Event)
    stop_reason: str = ""
    max_turns: int | None = None
    capturer: CaptureServer | None = None

    @property
    def images(self) -> str:
        return "browser" if self.capturer else "google"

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
    described = {**spec.describe(), "confirmer": "same model, fresh call"}
    if spec.dialect in CLI_DIALECTS:
        described["cli"] = cli_version(spec.dialect)
    return described


def slot_pairs(spec: ModelSpec) -> queue.Queue:
    slots: queue.Queue = queue.Queue()
    for worker in range(spec.concurrency):
        slots.put((2 * worker, 2 * worker + 1) if spec.dialect == "llamacpp" else (None, None))
    return slots


def explore_one(ctx: ExploreContext, row: dict, shapes: dict, slots: queue.Queue,
                cancel: threading.Event | None = None) -> str:
    stop_id = row["stop_id"]
    reservation = None if ctx.capturer else \
        ctx.ledger.reserve(ctx.key_id, {"static": MAX_IMAGES, "tiles": MAX_TILES + MAX_SCAN_TILES})
    slot_pair = slots.get()
    billed = {"static": 0, "tiles": 0}
    try:
        return explore_stop(ctx, row, shapes, slot_pair, billed, cancel)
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
    finally:
        slots.put(slot_pair)
        if reservation is not None:
            ctx.ledger.settle(reservation, billed)
            for api, n in billed.items():
                ctx.run.add_usage(reservation.month, ctx.key_id, api, n)


def explore(ctx: ExploreContext, stop_ids: list[str], on_done: Callable[[str, str], None] | None = None) -> dict:
    rows = {i: ctx.run.stop(i) for i in stop_ids}
    shape_ids = {s["shape_id"] for r in rows.values() for s in r["services"]}
    shapes = load_shapes(ctx.paths.gtfs, shape_ids) if shape_ids else {}
    slots = slot_pairs(ctx.spec)
    counts: dict[str, int] = {}
    budget_out = threading.Event()

    def task(stop_id: str) -> str:
        if ctx.stop_event.is_set() or budget_out.is_set():
            return "skipped"
        try:
            return explore_one(ctx, rows[stop_id], shapes, slots)
        except BudgetExhausted as error:
            if not budget_out.is_set():
                logger.warning("Google budget: %s. No more stops are started; re-run next month (or raise the cap).",
                               error)
            budget_out.set()
            return "skipped"

    with ThreadPoolExecutor(ctx.spec.concurrency, thread_name_prefix="explore") as pool:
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


def explore_stop(ctx: ExploreContext, row: dict, shapes: dict, slots: tuple[int | None, int | None],
                 billed: dict[str, int], cancel: threading.Event | None = None) -> str:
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
            with live.open("a") as out:
                out.write(json.dumps(line) + "\n")
        progress_line(stop_id, entry)

    started_at, t0 = utc_now(), time.monotonic()
    if ctx.capturer:
        sv, tiles_client, tiles = None, None, BrowserViews(ctx.capturer)
    else:
        sv = StreetViewClient(ctx.google.api_key, 20.0, ctx.google.referrer)
        tiles_client = MapTilesClient(ctx.google.api_key, ctx.paths.cache / "tiles", 20.0, ctx.google.referrer)
        tiles = TileViews(tiles_client)
    explorer_slot, confirmer_slot = slots
    spec = ctx.spec
    cli = spec.dialect in CLI_DIALECTS
    client = vision_client(spec.dialect, spec.model, ROOT) if cli else \
        ChatClient(spec.server.url, spec.model, spec.dialect, spec.sampling, spec.template, spec.max_tokens,
                   request=spec.request)
    confirmer = LlmConfirmer(client, ctx.paths.reference_sign, ctx.paths.lookalikes, log, confirmer_slot)
    scanner = LlmScanner(client, ctx.paths.reference_sign, log, confirmer_slot)
    base = {"stop_id": stop_id, "explorer": {**explorer_description(spec), "images": ctx.images},
            "harness": ctx.harness, "started_at": started_at}
    session: Session | None = None
    stored = False
    try:
        made = make_session(ctx, row, shapes, work, sv, tiles, confirmer, scanner)
        if isinstance(made, tuple):
            return _store_without_search(ctx, base, *made, t0, transcript)
        session = made
        references = [ctx.paths.reference_sign, *ctx.paths.lookalikes]
        if cli:
            agent = CliExplorer(spec.dialect, spec.model, PROMPT.read_text(), references, draw_map, ROOT,
                                ctx.max_turns or MAX_TURNS, should_stop=should_stop)
            ended, turns = agent.run(session, work, log, client)
        else:
            agent = Explorer(client, PROMPT.read_text(), references, draw_map, explorer_slot,
                             should_stop=should_stop)
            if ctx.max_turns:
                agent.max_turns = ctx.max_turns
            ended, turns = agent.run(session, log)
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
        if session is not None:
            billed.update(session.billed_requests())
        if sv is not None:
            sv.close()
            tiles_client.close()
        if cli:
            client.close()
        if stored or session is None:
            shutil.rmtree(work, ignore_errors=True)
        else:
            kept = ctx.run.root / "interrupted" / f"{stop_id}-{started_at[:19].replace(':', '')}"
            kept.parent.mkdir(exist_ok=True)
            shutil.move(work, kept)
            logger.warning("%s: not stored; its photos and transcript are kept in %s", stop_id, kept)


def make_session(ctx: ExploreContext, row: dict, shapes: dict, work: Path, sv: StreetViewClient | None,
                 tiles: TileViews,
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

    def fetch(pano_id: str, heading: float, fov: float, pitch: float, width: int, height: int) -> bytes:
        return sv.get_image(pano_id, heading, View("agent", pitch=pitch, fov=fov, size=f"{width}x{height}"))

    if isinstance(tiles, BrowserViews):
        fetch, image_cache = tiles.photo, ctx.paths.cache / "browser_images"
    else:
        image_cache = ctx.paths.cache / "streetview_images"
    return Session(world, work, image_cache, ctx.metadata, fetch, confirmer, tiles,
                   {k: v for k, v in ctx.harness.items() if k != "git"}, aerial=aerial, scanner=scanner,
                   free_images=isinstance(tiles, BrowserViews))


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
            shas[str(path.relative_to(work))] = ctx.run.put_media(path.read_bytes())
    record = session.record()
    record = json.loads(json.dumps(record), object_hook=lambda d: _rewrite(d, shas))
    outcome = record["outcome"] or {}
    photos = [{"idx": p["index"], "media": p["file"], "toward": p["toward"], "pano_id": p["pano_id"],
               "date": p["date"], "heading": p["heading"], "fov": p["fov"], "pitch": p["pitch"], "width": p["width"],
               "height": p["height"], "lat": p["lat"], "lon": p["lon"]} for p in record["photos"]]
    billed = {"static": 0, "tiles": 0} if ctx.capturer else session.billed_requests()
    ctx.run.put_exploration({
        **base, "status": outcome.get("status", "not_found"), "reason": outcome.get("reason") or ended,
        "lat": outcome.get("lat"), "lon": outcome.get("lon"), "position_basis": outcome.get("position_basis"),
        "evidence": outcome.get("evidence"), "plate_text": outcome.get("plate_text"),
        "scan_date": outcome.get("scan_date"), "stop_photos": outcome.get("stop_photos") or [],
        "billed_static": billed["static"], "billed_tiles": billed["tiles"], "turns": turns,
        "seconds": round(time.monotonic() - t0, 1), "finished_at": utc_now(), "record": record,
    }, photos, transcript)


def _rewrite(d: dict, shas: dict[str, str]) -> dict:
    for k, v in d.items():
        if isinstance(v, str) and v in shas:
            d[k] = shas[v]
        elif isinstance(v, list):
            d[k] = [shas.get(x, x) if isinstance(x, str) else x for x in v]
    return d
