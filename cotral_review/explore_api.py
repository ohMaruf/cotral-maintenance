
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from . import explore_schemas as schemas
from .explore_state import Explore
from .explorations import UnknownLayout, UnknownRun
from .live import media_type
from .media import sniffed_type

router = APIRouter(prefix="/api/explorations")


@router.get("")
def list_explorations(state: Explore, harness: str | None = None) -> list[schemas.ExplorationSummary]:
    return state.explorations.list(harness)


@router.get("/harness-versions")
def list_harness_versions(state: Explore) -> list[schemas.HarnessVersion]:
    return state.explorations.harness_versions()


@router.get("/{run_id}")
def get_exploration(run_id: str, state: Explore) -> schemas.Exploration:
    try:
        return state.explorations.get(run_id)
    except UnknownRun as error:
        raise HTTPException(404, f"unknown exploration {run_id}") from error
    except UnknownLayout as error:
        raise HTTPException(422, str(error)) from error


@router.get("/{run_id}/photos/{file}", response_class=FileResponse, responses={200: {"content": {"image/jpeg": {}}}})
def get_exploration_photo(run_id: str, file: str, state: Explore) -> FileResponse:
    try:
        path = state.explorations.photo_path(run_id, file)
    except UnknownRun as error:
        raise HTTPException(404, f"unknown photo {file}") from error
    if path is None:
        raise HTTPException(404, f"unknown photo {file}")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/{run_id}/media/{file}", response_class=FileResponse, responses={200: {"content": {"image/*": {}}}})
def get_exploration_media(run_id: str, file: str, state: Explore) -> FileResponse:
    try:
        path = state.explorations.media_path(run_id, file)
    except UnknownRun as error:
        raise HTTPException(404, f"unknown image {file}") from error
    if path is None:
        raise HTTPException(404, f"unknown image {file}")
    return FileResponse(path, media_type=sniffed_type(path), headers={"Cache-Control": "public, max-age=86400"})


@router.get("/{run_id}/live/{file:path}", response_class=FileResponse, responses={200: {"content": {"image/*": {}}}})
def get_live_image(run_id: str, file: str, state: Explore) -> FileResponse:
    path = state.explorations.live_file(run_id, file)
    if path is None:
        raise HTTPException(404, f"unknown image {file}")
    return FileResponse(path, media_type=media_type(path), headers={"Cache-Control": "no-cache"})
