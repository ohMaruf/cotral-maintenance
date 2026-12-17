from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from .. import schemas
from .deps import ServiceDep

router = APIRouter(prefix="/api")


@router.get("/settings")
def get_settings(service: ServiceDep) -> schemas.SettingsView:
    return service.settings()


@router.put("/settings")
def put_settings(body: schemas.AgentSettings, service: ServiceDep) -> schemas.SettingsView:
    return service.put_settings(body)


@router.get("/settings/clis")
async def get_cli_status(service: ServiceDep, refresh: bool = False) -> list[schemas.CliStatus]:
    return await run_in_threadpool(service.cli_status, refresh)
