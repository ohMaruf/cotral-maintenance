export type QueueState = 'queued' | 'running' | 'failed' | 'cancelled';
export type ExploreStatus = 'found' | 'not_found' | 'no_imagery' | 'error';

export interface RouterState {
  router: boolean;
  run: string;
  paused: boolean;
  pause_reason: string | null;
  concurrency: number;
  max_concurrency: number;
  profile: string | null;
  images: 'browser' | 'google' | null;
  capture: { connected: boolean; slots: number } | null;
  counts: {
    queued: number;
    running: number;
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

export interface StopOutcome {
  status: string;
  reason: string | null;
  lat: number | null;
  lon: number | null;
  evidence: string | null;
  plate_text: string | null;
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
