import contextlib
import mimetypes
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractContextManager, AsyncExitStack
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from .api import control, events, explorations, media, queue, results, settings
from .broadcast import Broadcaster
from .service import InvalidSettings, Service, ViewOnly

Opener = Callable[[], AbstractContextManager[Service]]


def mount_frontend(app: FastAPI, dist: Path) -> None:
    for kind, suffixes in (("text/javascript", (".js", ".mjs")), ("text/css", (".css",)),
                           ("image/svg+xml", (".svg",)), ("application/json", (".json",)), ("application/manifest+json", (".webmanifest",))):
        for suffix in suffixes:
            mimetypes.add_type(kind, suffix)
    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "not found")
        root, index = dist.resolve(), dist.resolve() / "index.html"
        if not index.is_file():
            raise HTTPException(404, "the frontend is not built")
        candidate = (root / path).resolve()
        if path and candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(opener: Opener, frontend_dist: Path | None = None, poll_seconds: float = 1.0) -> FastAPI:
    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            manager = opener()
            service = await run_in_threadpool(manager.__enter__)
            stack.push_async_callback(lambda: run_in_threadpool(manager.__exit__, None, None, None))
            broadcaster = Broadcaster(service, poll_seconds)
            await broadcaster.start()
            stack.push_async_callback(broadcaster.stop)
            app.state.service = service
            app.state.broadcaster = broadcaster
            yield

    app = FastAPI(title="Cotral dashboard", docs_url="/docs", openapi_url="/api/openapi.json", lifespan=lifespan)

    @app.exception_handler(ViewOnly)
    async def view_only(_: Request, error: ViewOnly) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.exception_handler(InvalidSettings)
    async def invalid_settings(_: Request, error: InvalidSettings) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=422)

    for module in (control, queue, explorations, media, events, results, settings):
        app.include_router(module.router)
    if frontend_dist is not None:
        mount_frontend(app, frontend_dist)
    return app
