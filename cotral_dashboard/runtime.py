from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from cotral_maintenance.models import Stop
from cotral_maintenance.pipeline.router import Router
from cotral_maintenance.pipeline.run import RunRequest, open_run, prepare
from cotral_maintenance.runstore import RunStoreError
from cotral_maintenance.settings import SETTINGS_FILE, Paths, SettingsStore
from cotral_maintenance.stops import load_stops

from .config import Settings, repo_path
from .live import LiveWork
from .readonly import ReadOnlyRunStore
from .service import Service


def load_all_stops(paths: Paths) -> dict[str, Stop]:
    return {s.stop_id: s for s in load_stops(paths.gtfs / "stops.txt")}


def run_root(settings: Settings, paths: Paths) -> Path:
    return (repo_path(settings.run) if settings.run is not None else paths.default_run).resolve()


@contextmanager
def open_view_only(settings: Settings, paths: Paths) -> Iterator[Service]:
    root = run_root(settings, paths)
    run = ReadOnlyRunStore(root)
    try:
        yield Service(run, root.name, load_all_stops(paths), LiveWork(root), None, SettingsStore(root / SETTINGS_FILE))
    finally:
        run.close()


@contextmanager
def open_with_router(settings: Settings, paths: Paths) -> Iterator[Service]:
    root = run_root(settings, paths)
    if (paths.runs / root.name).resolve() != root:
        raise RunStoreError(f"{root} is not inside the runs directory {paths.runs}")
    store = SettingsStore(root / SETTINGS_FILE)
    request = RunRequest(run_id=root.name, agents=store.load(), stops=None, phases=("ingest", "explore"))
    opened = open_run(request, paths)
    status = "error"
    router: Router | None = None
    try:
        prepare(opened, [])
        router = Router(opened, settings.concurrency)
        router.start()
        yield Service(opened.run, root.name, opened.all_stops, LiveWork(root), router, store)
        status = "ok"
    finally:
        if router is not None:
            router.close()
        opened.close(status, {})


def open_service(settings: Settings):
    paths = Paths.from_env()
    return open_with_router(settings, paths) if settings.router else open_view_only(settings, paths)
