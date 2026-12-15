from fastapi import APIRouter, HTTPException, Response

from .. import schemas
from ..textparse import parse_stop_ids
from .deps import ServiceDep

router = APIRouter(prefix="/api")


@router.get("/queue")
def get_queue(service: ServiceDep) -> list[schemas.QueueItem]:
    return service.queue()


@router.post("/queue")
def add_to_queue(body: schemas.AddRequest, service: ServiceDep) -> schemas.AddReport:
    return service.add(parse_stop_ids(body.text), body.again)


@router.delete("/queue")
def remove_from_queue(body: schemas.StopIds, service: ServiceDep) -> schemas.Removed:
    return schemas.Removed(removed=service.remove(body.stop_ids))


@router.post("/queue/order", status_code=204)
def reorder_queue(body: schemas.StopIds, service: ServiceDep) -> Response:
    service.reorder(body.stop_ids)
    return Response(status_code=204)


@router.post("/queue/retry")
def retry_queue(body: schemas.StopIds, service: ServiceDep) -> schemas.Retried:
    return schemas.Retried(retried=service.retry(body.stop_ids))


@router.get("/running")
def get_running(service: ServiceDep) -> list[schemas.RunningStop]:
    return service.running()


@router.post("/running/{stop_id}/cancel", status_code=204)
def cancel_running(stop_id: str, service: ServiceDep, body: schemas.CancelRequest | None = None) -> Response:
    if not service.cancel(stop_id, body.requeue if body else False):
        raise HTTPException(404, f"{stop_id} is not running")
    return Response(status_code=204)
