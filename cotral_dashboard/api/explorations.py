from typing import Annotated

import gzip

from fastapi import APIRouter, HTTPException, Query, Request, Response

from .. import schemas
from ..live import STOP_ID
from ..service import UnknownStop
from .deps import ServiceDep

router = APIRouter(prefix="/api")


@router.get("/explorations")
def list_explorations(service: ServiceDep, status: schemas.ExploreStatus | None = None, q: str | None = None,
                      limit: Annotated[int, Query(ge=1, le=5000)] = 200) -> list[schemas.ExplorationSummary]:
    return service.explorations(status, q, limit)


@router.get("/stops")
def all_stops(service: ServiceDep, request: Request) -> Response:
    headers = {"Cache-Control": "max-age=3600", "Vary": "Accept-Encoding"}
    if "gzip" in request.headers.get("accept-encoding", ""):
        return Response(service.stops_gzip, media_type="application/json", headers={**headers, "Content-Encoding": "gzip"})
    return Response(gzip.decompress(service.stops_gzip), media_type="application/json", headers=headers)


@router.get("/stops/search")
def search_stops(service: ServiceDep, q: Annotated[str, Query(min_length=2)]) -> list[schemas.StopHit]:
    return service.search(q)


@router.get("/stops/{stop_id}")
def get_stop(stop_id: str, service: ServiceDep) -> schemas.StopDetail:
    if not STOP_ID.fullmatch(stop_id):
        raise HTTPException(404, f"unknown stop {stop_id}")
    try:
        return service.detail(stop_id)
    except UnknownStop as error:
        raise HTTPException(404, f"unknown stop {stop_id}") from error
