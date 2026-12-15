import argparse
import logging
import sys
from pathlib import Path

from .config import DEFAULT_DIST, Settings, repo_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cotral_dashboard")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="serve the dashboard API and the built frontend")
    serve.add_argument("--run", type=Path, required=True, help="run directory, runs/<RUN>")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--profile", default=None, help="model profile (default: $COTRAL_PROFILE or the default one)")
    serve.add_argument("--images", choices=["browser", "google"], default="browser")
    serve.add_argument("--concurrency", type=int, default=None)
    serve.add_argument("--max-turns", type=int, default=None)
    serve.add_argument("--no-router", action="store_true", help="view-only: do not host the router")
    serve.add_argument("--frontend-dist", type=Path, default=DEFAULT_DIST)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    import uvicorn

    from .app import create_app
    from .runtime import open_service

    settings = Settings(run=args.run, host=args.host, port=args.port, profile=args.profile, images=args.images,
                        concurrency=args.concurrency, max_turns=args.max_turns, router=not args.no_router,
                        frontend_dist=args.frontend_dist)
    app = create_app(lambda: open_service(settings), repo_path(settings.frontend_dist))
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info", timeout_graceful_shutdown=3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
