import json
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from cotral_dashboard.app import create_app
from cotral_dashboard.live import LiveWork
from cotral_dashboard.service import Service
from cotral_maintenance.models import Stop
from cotral_maintenance.pipeline import router as R
from cotral_maintenance.pipeline.router import Router
from cotral_maintenance.runstore import RunStore
from cotral_maintenance.settings import DEFAULT_SETTINGS, SettingsStore

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
ROWS = [{"stop_id": f"s{i}", "name": f"Stop {i}", "gtfs_lat": 41.9 + i * 0.01, "gtfs_lon": 12.5, "services": []}
        for i in range(6)]
EXPLORED = "s5"


def wait_for(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def all_stops() -> dict[str, Stop]:
    return {r["stop_id"]: Stop(r["stop_id"], r["name"], r["gtfs_lat"], r["gtfs_lon"]) for r in ROWS}


def store_exploration(run: RunStore, stop_id: str = EXPLORED, status: str = "found") -> dict[str, str]:
    shas = {name: run.put_media(JPEG + name.encode()) for name in ("p1", "p2", "aerial")}
    record = {
        "aerial": shas["aerial"],
        "photos": [{"index": 1, "file": shas["p1"]}, {"index": 2, "file": shas["p2"]}],
        "outcome": {"status": status, "reason": None, "lat": 41.95, "lon": 12.5, "evidence": "cotral_sign",
                    "plate_text": "", "stop_photos": [shas["p2"]]},
    }
    photos = [{"idx": i, "media": shas[f"p{i}"], "toward": "sweep", "pano_id": f"pano{i}", "date": "2025-05",
               "heading": 10.0 * i, "fov": 90.0, "pitch": 0.0, "width": 640, "height": 640, "lat": 41.9, "lon": 12.5}
              for i in (1, 2)]
    transcript = [
        {"at": "2026-01-01T00:00:00+00:00", "turn": 1, "finish": "tool_calls",
         "tool_calls": [{"name": "sweep", "arguments": '{"along": 120, "side": "right"}'}]},
        {"at": "2026-01-01T00:00:01+00:00", "turn": 2, "tool": "sweep", "result": "Sweep taken.\nmore",
         "images": ["01_a.jpg", "02_b.jpg"]},
        {"at": "2026-01-01T00:00:02+00:00", "turn": 3, "finish": "stop", "content": "Found it."},
    ]
    run.put_exploration(
        {"stop_id": stop_id, "status": status, "reason": None, "lat": 41.95, "lon": 12.5, "evidence": "cotral_sign",
         "stop_photos": [shas["p2"]], "explorer": {"model": "m"}, "harness": {"version": "1"}, "billed_static": 0,
         "billed_tiles": 0, "turns": 3, "seconds": 12.5, "started_at": "2026-01-01T00:00:00+00:00",
         "finished_at": "2026-01-01T00:01:00+00:00", "record": record}, photos, transcript)
    return shas


def write_live(root: Path, stop_id: str, photos: int = 2, lines: int = 3) -> Path:
    folder = root / "work" / stop_id
    (folder / "photos").mkdir(parents=True, exist_ok=True)
    (folder / "maps").mkdir(exist_ok=True)
    records = [{"index": i, "file": f"photos/{i:02d}_x.jpg", "pano_id": f"p{i}", "date": "2025-05", "along": 5.0 * i,
                "heading": 1.0, "fov": 90.0, "pitch": 0.0, "toward": "sweep", "lat": 41.9, "lon": 12.5,
                "width": 640, "height": 640} for i in range(1, photos + 1)]
    for r in records:
        (folder / r["file"]).write_bytes(JPEG)
    (folder / "aerial.jpg").write_bytes(JPEG)
    (folder / "maps" / "m1.jpg").write_bytes(JPEG)
    (folder / "record.json").write_text(json.dumps({
        "started_at": "2026-01-01T00:00:00+00:00", "stop": {"stop_id": stop_id, "name": f"Stop {stop_id}"},
        "photos": records, "aerial": "aerial.jpg", "events": [], "outcome": None}))
    entries = [{"at": f"2026-01-01T00:00:0{n}+00:00", "turn": n, "finish": "tool_calls",
                "tool_calls": [{"name": "sweep", "arguments": json.dumps({"along": n})}]} for n in range(1, lines + 1)]
    (folder / "transcript.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))
    return folder


@pytest.fixture
def run(tmp_path):
    store = RunStore(tmp_path / "run", create=True)
    store.add_stops(ROWS)
    yield store
    store.close()


@pytest.fixture
def settings_store(tmp_path):
    return SettingsStore(tmp_path / "settings.json")


@pytest.fixture
def view_service(run, settings_store):
    return Service(run, "run", all_stops(), LiveWork(run.root), None, settings_store)


@pytest.fixture
def view_client(view_service):
    with TestClient(create_app(lambda: nullcontext(view_service), poll_seconds=0.05)) as client:
        yield client


class FakeOpened:
    def __init__(self, run: RunStore):
        self.run = run
        self.all_stops = all_stops()
        self.ctx = SimpleNamespace(agents=DEFAULT_SETTINGS, capturer=SimpleNamespace(connected=True, slot_count=4),
                                   stop_event=threading.Event(), stop_reason="")
        self.paths = SimpleNamespace(gtfs=run.root)

    def select(self, stops):
        ids = {s.stop_id for s in stops}
        return self.run.add_stops([r for r in ROWS if r["stop_id"] in ids])

    def ingest(self, stop_ids):
        for i in stop_ids:
            if i != "s4" and self.run.start(i) is None:
                self.run.query("INSERT INTO starts (stop_id, source, lat, lon, ingested_at) SELECT stop_id, 'gtfs', "
                               "gtfs_lat, gtfs_lon, 't' FROM stops WHERE stop_id = ?", (i,))
        return {}


@pytest.fixture
def gate(monkeypatch):
    event = threading.Event()

    def explore_one(ctx, row, shapes, cancel, agents):
        while not event.is_set():
            if cancel.is_set():
                return "interrupted"
            time.sleep(0.01)
        return "found"

    monkeypatch.setattr(R, "explore_one", explore_one)
    yield event
    event.set()


@pytest.fixture
def router_service(run, gate, settings_store):
    opened = FakeOpened(run)
    router = Router(opened, concurrency=2)
    router.pause()
    router.start()
    yield Service(run, "run", opened.all_stops, LiveWork(run.root), router, settings_store)
    gate.set()
    router.close()


@pytest.fixture
def router_client(router_service):
    with TestClient(create_app(lambda: nullcontext(router_service), poll_seconds=0.05)) as client:
        yield client
