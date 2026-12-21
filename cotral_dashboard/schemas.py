from typing import Literal

from pydantic import BaseModel, Field

CliId = Literal["claude-code", "codex", "agy"]
Role = Literal["explorer", "scorer"]
QueueStateName = Literal["queued", "running", "scoring", "failed", "cancelled"]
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
    scoring: int = 0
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
    sky_photo: bool = False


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
    agents: "AgentSettings | None" = None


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


class ResultRow(BaseModel):
    stop_id: str
    name: str
    status: ExploreStatus
    condition: int | None
    level: str | None
    missing: list[str]
    needs_review: bool
    review_reason: str | None
    from_gtfs_m: float | None
    finished_at: str | None
    seconds: float | None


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


class ElementScore(BaseModel):
    key: str
    label: str
    points: int | None
    level: str | None
    absent: bool


class StopScore(BaseModel):
    condition: int
    level: str
    elements: list[ElementScore]
    missing: list[str]
    needs_review: bool
    review_reason: str | None


class StopSummary(BaseModel):
    scan_date: str | None
    position_exact: bool
    maps_url: str
    street_view_url: str
    score: StopScore | None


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
    summary: StopSummary | None = None


class StopHit(BaseModel):
    stop_id: str
    name: str
    lat: float
    lon: float
    in_queue: QueueStateName | None
    explored: ExploreStatus | None


class AgentSettings(BaseModel):
    cli: CliId
    explorer_model: str
    scorer_model: str
    max_turns: int


class CliOption(BaseModel):
    id: CliId
    name: str
    app: str
    label: str


class ModelOption(BaseModel):
    id: str
    cli: CliId
    label: str
    description: str
    tier: Literal["light", "strong", "top"]
    recommended_for: list[Role]


class TurnLimits(BaseModel):
    min: int
    max: int
    default: int
    search_limit_m: int
    reach_m: dict[str, int]


class SettingsView(BaseModel):
    configured: bool
    current: AgentSettings
    defaults: AgentSettings
    clis: list[CliOption]
    models: list[ModelOption]
    turns: TurnLimits
    live: bool
    running_with_other_settings: int
    extension_dir: str


class CliStatus(BaseModel):
    cli: CliId
    installed: bool
    logged_in: bool | None
    detail: str
    models: list[str] | None
    checked_at: str


RunningStop.model_rebuild()
