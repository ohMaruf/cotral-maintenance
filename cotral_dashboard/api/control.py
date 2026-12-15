from fastapi import APIRouter

from .. import schemas
from .deps import ServiceDep

router = APIRouter(prefix="/api")


@router.get("/health")
def health() -> schemas.Health:
    return schemas.Health()


@router.get("/state")
def get_state(service: ServiceDep) -> schemas.RouterState:
    return service.state()


@router.post("/control/pause")
def pause(service: ServiceDep) -> schemas.RouterState:
    return service.pause()


@router.post("/control/resume")
def resume(service: ServiceDep) -> schemas.RouterState:
    return service.resume()


@router.put("/control/concurrency")
def set_concurrency(body: schemas.ConcurrencyRequest, service: ServiceDep) -> schemas.RouterState:
    return service.set_concurrency(body.concurrency)
