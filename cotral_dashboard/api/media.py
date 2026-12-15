import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..live import media_type
from .deps import ServiceDep

router = APIRouter(prefix="/api")
SHA = re.compile(r"[0-9a-f]{64}")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def sniffed_type(path) -> str:
    with path.open("rb") as handle:
        return "image/png" if handle.read(8) == PNG_MAGIC else "image/jpeg"


@router.get("/media/{sha}", response_class=FileResponse, responses={200: {"content": {"image/*": {}}}})
def get_media(sha: str, service: ServiceDep) -> FileResponse:
    path = service.run.media(sha) if SHA.fullmatch(sha) else None
    if path is None or not path.is_file():
        raise HTTPException(404, f"unknown image {sha}")
    return FileResponse(path, media_type=sniffed_type(path), headers={"Cache-Control": "public, max-age=86400"})


@router.get("/live/{stop_id}/{path:path}", response_class=FileResponse,
            responses={200: {"content": {"image/*": {}}}})
def get_live_image(stop_id: str, path: str, service: ServiceDep) -> FileResponse:
    found = service.live.file(stop_id, path)
    if found is None:
        raise HTTPException(404, f"unknown image {path}")
    return FileResponse(found, media_type=media_type(found), headers={"Cache-Control": "no-cache"})
