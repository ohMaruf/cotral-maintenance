import argparse
import json
import logging
import sys

from .errors import ApiError, CotralMaintenanceError
from .logging_setup import setup_logging
from .settings import (CLI_DIALECTS, DEFAULT_RUN, MAX_TURNS, MIN_TURNS, MODELS, AgentSettings, Paths, SettingsStore,
                       model_info, recommended)
from .stops import is_cotral_stop, load_stops, sample_order, select_stops

logger = logging.getLogger(__name__)

EXIT_OK, EXIT_ERROR, EXIT_INTERRUPTED = 0, 1, 130


def _positive(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cotral", description="Cotral bus stop maintenance pipeline.")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    sub = parser.add_subparsers(dest="command", required=True)

    inputs = sub.add_parser("inputs", help="the dataset (inputs/dataset.toml): check it, fetch what is missing")
    inputs.add_argument("action", choices=["check", "fetch"],
                        help="check: every file against its sha256; fetch: download what is missing from its url "
                             "(refused if the bytes differ), then unzip the GTFS feed once")

    osm = sub.add_parser("osm", help="the local OSM store, from the dataset's extracts")
    osm.add_argument("action", choices=["build", "download"],
                     help="build: the store from the extracts; download: replace the extracts with their newest "
                          "copies (for a new dataset: then update the manifest's sha256)")

    run = sub.add_parser("run", help="run the pipeline on a run directory (created if new)")
    run.add_argument("run_id", nargs="?", default=DEFAULT_RUN,
                     help=f"the run's name: its directory under the runs directory (default {DEFAULT_RUN})")
    selection = run.add_mutually_exclusive_group(required=True)
    selection.add_argument("--limit", type=int, metavar="N",
                           help="the first N stops of the seeded sample (raising N later extends the same sample)")
    selection.add_argument("--stop-id", action="append", dest="stop_ids", metavar="ID", help="this stop (repeatable)")
    selection.add_argument("--all", action="store_true", help="every stop in scope")
    selection.add_argument("--resume", action="store_true", help="the stops already in the run")
    run.add_argument("--seed", type=int, default=0, help="seed of the sample order (default 0)")
    run.add_argument("--include-shared", action="store_true",
                     help="also stops without an 'f<digits>' id (shared with other operators, depots, legacy)")
    models = [m.id for m in MODELS]
    run.add_argument("--cli", choices=CLI_DIALECTS, default=None,
                     help="the AI service for exploring and scoring: claude-code, codex or agy (default: the last "
                          "used, or the service of the model named)")
    run.add_argument("--explorer", choices=models, default=None, metavar="MODEL",
                     help=f"the model that explores, confirms and scans: {', '.join(models)} (default: the last used)")
    run.add_argument("--scorer", choices=models, default=None, metavar="MODEL",
                     help="the model that scores (default: the last used)")
    run.add_argument("--phases", default="ingest,explore,score",
                     help="comma-separated subset of ingest,explore,score (default: all)")
    run.add_argument("--chunk", type=_positive, default=50, help="stops explored before scoring them (default 50)")
    run.add_argument("--force", action="append", default=[], choices=["ingest", "explore", "score"],
                     help="redo this phase (and the later ones) for the selected stops")
    run.add_argument("--allow-new-gtfs", action="store_true", help="accept a GTFS feed that changed since the run began")
    run.add_argument("--max-turns", type=int, default=None, metavar="N",
                     help=f"end each stop's search after N explorer turns, {MIN_TURNS}-{MAX_TURNS} (default: the "
                          f"last used)")
    run.add_argument("--allow-mixed", action="store_true",
                     help="add scores of this code's version to a run scored by another (ingest and explore "
                          "always mix)")
    run.add_argument("--allow-stale", action="store_true",
                     help="run even if this checkout is behind its remote or inputs/ is not at the pinned commit")

    for name, text in (("status", "what a run has done"), ("export", "rewrite results.csv")):
        p = sub.add_parser(name, help=text)
        p.add_argument("run_id", nargs="?", default=DEFAULT_RUN)

    merge = sub.add_parser("merge", help="a new run from several: per stop, a found row wins, then the later run")
    merge.add_argument("run_id", help="the new run")
    merge.add_argument("sources", nargs="+", help="the runs to merge, oldest first")

    start = sub.add_parser("start", help="set up what is missing (data, road map, builds of changed sources) and open the dashboard")
    start.add_argument("--run", default=f"runs/{DEFAULT_RUN}", help=f"run directory (default runs/{DEFAULT_RUN})")
    start.add_argument("--port", type=int, default=8765, help="the dashboard's port (default 8765)")
    start.add_argument("--no-router", action="store_true", help="view only: no explorations")
    start.add_argument("--no-update", action="store_true", help="do not pull the latest code first")
    start.add_argument("--no-browser", action="store_true", help="do not open the browser")

    sub.add_parser("publish-builds", help="build the dashboard and the extension from the last commit and upload "
                                          "them to the 'prebuilt' GitHub release, for first starts without Node")

    return parser


def select(args: argparse.Namespace, paths: Paths):
    if args.resume:
        return None
    stops = load_stops(paths.gtfs / "stops.txt")
    if args.stop_ids:
        return select_stops(stops, args.stop_ids)
    in_scope = stops if args.include_shared else [s for s in stops if is_cotral_stop(s)]
    ordered = sample_order(in_scope, args.seed)
    return ordered if args.all else ordered[: args.limit]


def agent_settings(args: argparse.Namespace, store: SettingsStore) -> AgentSettings:
    last = store.load()
    named = args.explorer or args.scorer
    cli = args.cli or (model_info(named).cli if named else last.cli)

    def pick(model: str | None, previous: str, role: str) -> str:
        if model is not None:
            return model
        return previous if model_info(previous).cli == cli else recommended(role, cli).id

    return AgentSettings(cli, pick(args.explorer, last.explorer_model, "explorer"),
                         pick(args.scorer, last.scorer_model, "scorer"),
                         last.max_turns if args.max_turns is None else args.max_turns).validated()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = Paths.from_env()
    level = getattr(logging, args.log_level)
    if args.command == "run":
        setup_logging(paths.runs / args.run_id / "logs" / "pipeline.log", level)
    else:
        setup_logging(paths.cache / "logs" / "cotral.log", level)
    try:
        return COMMANDS[args.command](args, paths)
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED
    except ApiError as error:
        logger.error("Google rejected the request: %s", error)
    except (CotralMaintenanceError, OSError, ValueError, RuntimeError) as error:
        logger.error("%s", error)
    return EXIT_ERROR


def cmd_osm(args, paths: Paths) -> int:
    from .osm_build import build, download

    sources = paths.dataset.of("osm")
    if args.action == "download":
        for entry in download(sources):
            print(json.dumps(entry))
        print("Now update these sources' sha256 (and dates) in the manifest:", paths.dataset_manifest)
    else:
        logger.info("Built %s: %s", paths.osm_store, build(sources, paths.osm_store, paths.gtfs / "stops.txt"))
    return EXIT_OK


def cmd_inputs(args, paths: Paths) -> int:
    from .dataset import fetch

    dataset = paths.dataset
    if args.action == "fetch":
        print(json.dumps(fetch(dataset, paths.gtfs), indent=1))
        return EXIT_OK
    bad = 0
    for source, state in dataset.check():
        bad += state != "ok"
        print(f"{state:12s} {source.role:10s} {source.file}")
    print(f"dataset {dataset.name}: {'all files verified' if not bad else f'{bad} not verified'} ({dataset.manifest})")
    return EXIT_OK if not bad else EXIT_ERROR


def cmd_run(args, paths: Paths) -> int:
    from .freshness import check_up_to_date
    from .pipeline.run import RunRequest, run_pipeline

    if args.allow_stale:
        logger.warning("--allow-stale: not checking that this checkout is up to date")
    else:
        check_up_to_date()
    phases = tuple(p.strip() for p in args.phases.split(",") if p.strip())
    unknown = set(phases) - {"ingest", "explore", "score"}
    if unknown:
        raise ValueError(f"unknown phases: {', '.join(sorted(unknown))}")
    store = SettingsStore(paths.settings_file(args.run_id))
    agents = store.save(agent_settings(args, store))
    logger.info("Agents: %s explores in %d turns, %s scores, on %s", agents.explorer_model, agents.max_turns,
                agents.scorer_model, agents.cli)
    req = RunRequest(run_id=args.run_id, agents=agents, stops=select(args, paths), phases=phases, chunk=args.chunk,
                     force=tuple(args.force), allow_new_gtfs=args.allow_new_gtfs, allow_mixed=args.allow_mixed)
    counts = run_pipeline(req, paths)
    print(json.dumps(counts, indent=1))
    return EXIT_OK


def cmd_status(args, paths: Paths) -> int:
    from .runstore import RunStore

    with RunStore(paths.runs / args.run_id) as run:
        print(json.dumps({"run": str(run.root), **run.summary(), "versions": run.versions_summary(),
                          "invocations": [dict(r) for r in run.query(
                              "SELECT seq, started_at, finished_at, status, versions, counts FROM invocations "
                              "ORDER BY seq")]},
                         indent=1))
    return EXIT_OK


def cmd_export(args, paths: Paths) -> int:
    from .pipeline.export import write_results
    from .runstore import RunStore

    with RunStore(paths.runs / args.run_id) as run:
        path, n = write_results(run)
    print(f"{path}: {n} stops")
    return EXIT_OK


def cmd_merge(args, paths: Paths) -> int:
    from .pipeline.merge import merge

    print(json.dumps(merge(paths.runs / args.run_id, [paths.runs / s for s in args.sources]), indent=1))
    return EXIT_OK


def cmd_start(args, paths: Paths) -> int:
    from .launcher import start

    return start(args.run, args.port, args.no_router, not args.no_update, not args.no_browser)


def cmd_publish_builds(args, paths: Paths) -> int:
    from .launcher import publish_prebuilt

    return publish_prebuilt()


COMMANDS = {"start": cmd_start, "publish-builds": cmd_publish_builds, "inputs": cmd_inputs, "osm": cmd_osm, "run": cmd_run, "status": cmd_status, "export": cmd_export,
            "merge": cmd_merge}

if __name__ == "__main__":
    sys.exit(main())
