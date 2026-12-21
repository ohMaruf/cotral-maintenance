export type QueueState = 'queued' | 'running' | 'scoring' | 'failed' | 'cancelled';
export type ExploreStatus = 'found' | 'not_found' | 'no_imagery' | 'error';

export interface RouterState {
  router: boolean;
  paused: boolean;
  pause_reason: string | null;
  concurrency: number;
  max_concurrency: number;
  capture: { connected: boolean; slots: number } | null;
  counts: {
    queued: number;
    running: number;
    scoring: number;
    failed: number;
    cancelled: number;
    explored: number;
    found: number;
    not_found: number;
    no_imagery: number;
    error: number;
  };
}

export interface QueueItem {
  stop_id: string;
  name: string;
  lat: number;
  lon: number;
  rank: number;
  state: QueueState;
  added_at: string;
  started_at: string | null;
  finished_at: string | null;
  reason: string | null;
  cancelling: boolean;
}

export interface AddReport {
  queued: string[];
  unknown: string[];
  explored: string[];
  already_queued: string[];
  not_ingested: string[];
}

export interface Photo {
  index: number;
  url: string;
  pano_id: string | null;
  date: string | null;
  heading: number | null;
  fov: number | null;
  pitch: number | null;
  width: number | null;
  height: number | null;
  lat: number | null;
  lon: number | null;
  along: number | null;
  toward: string | null;
  stop_photo: boolean;
  sky_photo: boolean;
}

export type AgentEventKind = 'turn' | 'confirm' | 'scan' | 'error' | 'end' | 'other';

export interface AgentEvent {
  at: string | null;
  kind: AgentEventKind;
  turn: number | null;
  title: string;
  detail: string | null;
  photos: number[];
}

export interface RunningStop {
  stop_id: string;
  name: string;
  lat: number;
  lon: number;
  started_at: string | null;
  turns: number;
  photos: number;
  last_photo_url: string | null;
  last_event: AgentEvent | null;
  cancelling: boolean;
  agents: AgentSettings | null;
}

export interface ExplorationSummary {
  stop_id: string;
  name: string;
  status: ExploreStatus;
  reason: string | null;
  lat: number | null;
  lon: number | null;
  gtfs_lat: number;
  gtfs_lon: number;
  evidence: string | null;
  turns: number | null;
  seconds: number | null;
  finished_at: string | null;
  photos: number;
  cover_url: string | null;
}

export interface ResultRow {
  stop_id: string;
  name: string;
  status: ExploreStatus;
  condition: number | null;
  level: string | null;
  missing: string[];
  needs_review: boolean;
  review_reason: string | null;
  from_gtfs_m: number | null;
  finished_at: string | null;
  seconds: number | null;
}

export interface StopOutcome {
  status: string;
  reason: string | null;
  lat: number | null;
  lon: number | null;
  evidence: string | null;
  plate_text: string | null;
}

export interface ElementScore {
  key: string;
  label: string;
  points: number | null;
  level: string | null;
  absent: boolean;
}

export interface StopScore {
  condition: number;
  level: string;
  elements: ElementScore[];
  missing: string[];
  needs_review: boolean;
  review_reason: string | null;
}

export interface StopSummary {
  scan_date: string | null;
  position_exact: boolean;
  maps_url: string;
  street_view_url: string;
  score: StopScore | null;
}

export interface StopDetail {
  stop_id: string;
  name: string;
  gtfs_lat: number;
  gtfs_lon: number;
  start: { source: 'osm' | 'places' | 'gtfs'; lat: number; lon: number } | null;
  queue: QueueItem | null;
  live: boolean;
  result: ExplorationSummary | null;
  outcome: StopOutcome | null;
  photos: Photo[];
  events: AgentEvent[];
  aerial_url: string | null;
  map_urls: string[];
  summary: StopSummary | null;
}

export interface StopHit {
  stop_id: string;
  name: string;
  lat: number;
  lon: number;
  in_queue: QueueState | null;
  explored: ExploreStatus | null;
}

export interface FinishedEvent {
  stop_id: string;
  status: string;
}

export interface StopEvent {
  stop_id: string;
}

export type StopRow = [stop_id: string, name: string, lat: number, lon: number];

export type CliId = 'claude-code' | 'codex' | 'agy';
export type AgentRole = 'explorer' | 'scorer';

export interface AgentSettings {
  cli: CliId;
  explorer_model: string;
  scorer_model: string;
  max_turns: number;
}

export interface CliOption {
  id: CliId;
  name: string;
  app: string;
  label: string;
}

export interface ModelOption {
  id: string;
  cli: CliId;
  label: string;
  description: string;
  tier: 'light' | 'strong' | 'top';
  recommended_for: AgentRole[];
}

export interface TurnLimits {
  min: number;
  max: number;
  default: number;
  search_limit_m: number;
  reach_m: Record<string, number>;
}

export interface SettingsView {
  configured: boolean;
  current: AgentSettings;
  defaults: AgentSettings;
  clis: CliOption[];
  models: ModelOption[];
  turns: TurnLimits;
  live: boolean;
  running_with_other_settings: number;
  extension_dir: string;
}

export interface CliStatus {
  cli: CliId;
  installed: boolean;
  logged_in: boolean | null;
  detail: string;
  models: string[] | null;
  checked_at: string;
}
