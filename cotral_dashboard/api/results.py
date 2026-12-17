from datetime import date

from fastapi import APIRouter, Response
from starlette.concurrency import run_in_threadpool

from .. import schemas
from .deps import ServiceDep

router = APIRouter(prefix="/api")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/results")
async def list_results(service: ServiceDep) -> list[schemas.ResultRow]:
    return await run_in_threadpool(service.results)


@router.get("/results.xlsx", response_class=Response, responses={200: {"content": {XLSX: {}}}})
async def download_results(service: ServiceDep) -> Response:
    content = await run_in_threadpool(service.results_xlsx)
    filename = f"cotral-{service.run_name}-{date.today().isoformat()}.xlsx"
    return Response(content, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
