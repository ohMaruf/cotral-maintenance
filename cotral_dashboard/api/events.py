from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ..broadcast import event_stream
from .deps import BroadcasterDep

router = APIRouter(prefix="/api")


@router.get("/events")
async def events(broadcaster: BroadcasterDep) -> StreamingResponse:
    return StreamingResponse(
        event_stream(broadcaster), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})
