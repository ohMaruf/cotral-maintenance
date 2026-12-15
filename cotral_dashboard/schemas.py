from typing import Literal

from pydantic import BaseModel, Field

QueueStateName = Literal["queued", "running", "failed", "cancelled"]
ExploreStatus = Literal["found", "not_found", "no_imagery", "error"]
EventKind = Literal["turn", "confirm", "scan", "error", "end", "other"]


class Health(BaseModel):
    ok: bool = True


class Capture(BaseModel):
    connected: bool
    slots: int


class Counts(BaseModel):
    queued: int = 0
    running: int = 0
    failed: int = 0
    cancelled: int = 0
    explored: int = 0
    found: int = 0
    not_found: int = 0
    no_imagery: int = 0
    error: int = 0


class RouterState(BaseModel):
    router: bool
    run: str
    paused: bool
    pause_reason: str | None
    concurrency: int
    max_concurrency: int
    profile: str | None
    images: Literal["browser", "google"] | None
    capture: Capture | None
    counts: Counts


class QueueItem(BaseModel):
    stop_id: str
    name: str
    lat: float
    lon: float
    rank: float
    state: QueueStateName
    added_at: str
    started_at: str | None
    finished_at: str | None
    reason: str | None
    cancelling: bool


class AddReport(BaseModel):
    queued: list[str] = Field(default_factory=list)
    unknown: list[str] = Field(default_factory=list)
    explored: list[str] = Field(default_factory=list)
    already_queued: list[str] = Field(default_factory=list)
    not_ingested: list[str] = Field(default_factory=list)


class AddRequest(BaseModel):
    text: str
    again: bool = False


class StopIds(BaseModel):
    stop_ids: list[str]


class CancelRequest(BaseModel):
    requeue: bool = False


class ConcurrencyRequest(BaseModel):
    concurrency: int


class Removed(BaseModel):
    removed: int


class Retried(BaseModel):
    retried: int


class Photo(BaseModel):
    index: int
    url: str
    pano_id: str | None = None
    date: str | None = None
    heading: float | None = None
    fov: float | None = None
    pitch: float | None = None
    width: int | None = None
    height: int | None = None
    lat: float | None = None
    lon: float | None = None
    along: float | None = None
    toward: str | None = None
    stop_photo: bool = False


class AgentEvent(BaseModel):
    at: str | None
    kind: EventKind
    turn: int | None
    title: str
    detail: str | None
    photos: list[int] = Field(default_factory=list)


class RunningStop(BaseModel):
    stop_id: str
    name: str
    lat: float
    lon: float
    started_at: str | None
    turns: int
    photos: int
    last_photo_url: str | None
    last_event: AgentEvent | None
    cancelling: bool


class ExplorationSummary(BaseModel):
    stop_id: str
    name: str
    status: ExploreStatus
    reason: str | None
    lat: float | None
    lon: float | None
    gtfs_lat: float
    gtfs_lon: float
    evidence: str | None
    turns: int | None
    seconds: float | None
    finished_at: str | None
    photos: int
    cover_url: str | None


class StartPosition(BaseModel):
    source: Literal["osm", "places", "gtfs"]
    lat: float
    lon: float


class Outcome(BaseModel):
    status: str
    reason: str | None = None
    lat: float | None = None
    lon: float | None = None
    evidence: str | None = None
    plate_text: str | None = None


class StopDetail(BaseModel):
    stop_id: str
    name: str
    gtfs_lat: float
    gtfs_lon: float
    start: StartPosition | None
    queue: QueueItem | None
    live: bool
    result: ExplorationSummary | None
    outcome: Outcome | None
    photos: list[Photo]
    events: list[AgentEvent]
    aerial_url: str | None
    map_urls: list[str]


class StopHit(BaseModel):
    stop_id: str
    name: str
    lat: float
    lon: float
    in_queue: QueueStateName | None
    explored: ExploreStatus | None
