
from typing import Any, Literal

from pydantic import BaseModel, Field

LatLon = tuple[float, float]
PositionKind = Literal["gtfs", "places", "verified", "estimate"]
ShapeVerdictValue = Literal["on_route", "off_route", "unclear"]
BudgetUnit = Literal["images", "sweeps", "photos"]


class Position(BaseModel):
    kind: PositionKind
    lat: float
    lon: float
    label: str
    error_m: float | None


UNVERSIONED = "unversioned"
StartKind = Literal["osm_ref", "osm_nearest", "places", "gtfs"]


class Harness(BaseModel):

    version: str
    git_commit: str | None = None
    git_dirty: bool | None = None
    prompt_sha256: str | None = None
    explorer_model: str | None = None
    confirmer_model: str | None = None


class HarnessVersion(BaseModel):
    version: str
    runs: int


class ExplorationSummary(BaseModel):
    run_id: str
    stop_id: str
    name: str
    outcome: str
    outcome_reason: str | None
    model: str | None
    turns: int
    seconds: float
    scan_date: str | None
    photos: int
    max_photos: int
    budget_unit: BudgetUnit
    budget_used: int
    budget_max: int
    zooms_used: int
    confirms_used: int
    billed_used: int | None = None
    stop_photos_used: int = 0
    harness: Harness
    billed_static: int
    billed_tiles: int
    tiles_used: int | None = None
    tiles_max: int | None = None
    start_kind: str | None = None
    events: int
    err_gtfs_m: float | None
    err_found_m: float | None
    started_at: str
    finished_at: str
    live: bool = False


class ExplorationPhoto(BaseModel):
    index: int
    url: str
    pano_id: str
    lat: float
    lon: float
    date: str | None
    heading: float
    fov: float
    pitch: float
    along_m: float
    right_m: float
    toward: str
    opening: bool
    copyright: str | None
    width: int | None = None
    height: int | None = None
    shot: int = 0
    parent: int | None = None
    source: Literal["static", "tiles"] = "static"
    tiles: int = 0
    billed: bool | None = None


class RawExchange(BaseModel):
    request: Any
    response: Any


class ExplorationEvent(BaseModel):
    seq: int
    kind: str
    summary: str
    error: str | None
    photos: list[int]
    photos_used: int
    budget_used: int
    raw: RawExchange
    images: list[str] = []
    pending: bool = False


class ExplorationCandidate(BaseModel):
    index: int
    kind: str
    lat: float
    lon: float
    along_m: float
    right_m: float
    status: str
    evidence: str | None
    basis: str
    checklist: dict[str, str]
    confirmer_note: str = ""
    confirm_photo: int | None = None


class AlongLimits(BaseModel):
    along_from: float
    along_to: float


class OsmFeature(BaseModel):

    id: str
    kind: str
    lat: float
    lon: float
    ref: str
    name: str
    operator: str


class Exploration(ExplorationSummary):
    positions: list[Position]
    osm_features: list[OsmFeature]
    limits: AlongLimits
    path: list[LatLon]
    candidates: list[ExplorationCandidate]
    report: str | None
    photo_list: list[ExplorationPhoto]
    event_list: list[ExplorationEvent]
    transcript: list[Any]
    stop_photos: list[int] = []
    close_up: int | None = None


class ShapeArrow(BaseModel):
    lat: float
    lon: float
    bearing: float


class ShapeRoute(BaseModel):
    shape: str
    trips: int
    points: list[LatLon]
    arrows: list[ShapeArrow]
    truth_m: float
    truth_side: Literal["right", "left"]
    gtfs_m: float
    prev: list[str]
    next: list[str]
    matched: list[list[LatLon]] | None
    truth_path_m: float | None
    truth_path_side: Literal["right", "left"] | None


class Neighbour(BaseModel):
    id: str
    name: str
    lat: float
    lon: float


class ShapeStop(BaseModel):
    id: str
    name: str
    offset_m: float
    flags: list[str] = Field(min_length=1)
    has_sign: str
    comments: str
    gtfs: LatLon
    truth: LatLon
    places: LatLon | None
    osm_features: list[OsmFeature]
    routes: list[ShapeRoute]
    neighbours: list[Neighbour]


class ShapeCheck(BaseModel):
    generated_at: str
    min_offset_m: float
    stops: list[ShapeStop]


class ShapeVerdict(BaseModel):
    stop_id: str
    verdict: ShapeVerdictValue | None
    note: str
    rater: str | None
    updated_at: str


class ShapeVerdictIn(BaseModel):
    verdict: ShapeVerdictValue | None
    note: str = Field(max_length=2000)
    rater: str | None = Field(default=None, max_length=80)
