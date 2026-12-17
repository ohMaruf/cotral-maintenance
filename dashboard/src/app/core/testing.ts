import {
  AgentEvent,
  CliStatus,
  ExplorationSummary,
  Photo,
  QueueItem,
  RouterState,
  RunningStop,
  SettingsView,
} from './api.types';
import { mockSettingsView } from '../mock/mock-settings';

export function routerState(over: Partial<RouterState> = {}): RouterState {
  return {
    router: true,
    paused: false,
    pause_reason: null,
    concurrency: 4,
    max_concurrency: 16,
    capture: { connected: true, slots: 4 },
    counts: {
      queued: 0,
      running: 0,
      scoring: 0,
      failed: 0,
      cancelled: 0,
      explored: 0,
      found: 0,
      not_found: 0,
      no_imagery: 0,
      error: 0,
    },
    ...over,
  };
}

export function queueItem(id: string, rank: number, over: Partial<QueueItem> = {}): QueueItem {
  return {
    stop_id: id,
    name: `Stop ${id}`,
    lat: 41.4,
    lon: 12.9,
    rank,
    state: 'queued',
    added_at: '2026-12-15T10:00:00Z',
    started_at: null,
    finished_at: null,
    reason: null,
    cancelling: false,
    ...over,
  };
}

export function event(title: string, over: Partial<AgentEvent> = {}): AgentEvent {
  return { at: null, kind: 'turn', turn: 1, title, detail: null, photos: [], ...over };
}

export function runningStop(id: string, over: Partial<RunningStop> = {}): RunningStop {
  return {
    stop_id: id,
    name: `Stop ${id}`,
    lat: 41.4,
    lon: 12.9,
    started_at: new Date(Date.now() - 65000).toISOString(),
    turns: 4,
    photos: 7,
    last_photo_url: '/api/live/x/1.jpg',
    last_event: event('sweep(along=10)'),
    cancelling: false,
    agents: null,
    ...over,
  };
}

export function photo(index: number, over: Partial<Photo> = {}): Photo {
  return {
    index,
    url: `/api/media/${index}`,
    pano_id: null,
    date: null,
    heading: 90,
    fov: 60,
    pitch: 0,
    width: 1280,
    height: 1280,
    lat: null,
    lon: null,
    along: null,
    toward: 'sweep',
    stop_photo: false,
    sky_photo: false,
    ...over,
  };
}

export function summary(id: string, over: Partial<ExplorationSummary> = {}): ExplorationSummary {
  return {
    stop_id: id,
    name: `Stop ${id}`,
    status: 'found',
    reason: null,
    lat: null,
    lon: null,
    gtfs_lat: 41.4,
    gtfs_lon: 12.9,
    evidence: null,
    turns: 5,
    seconds: 100,
    finished_at: '2026-12-15T10:00:00Z',
    photos: 3,
    cover_url: null,
    ...over,
  };
}

export function settingsView(over: Partial<SettingsView> = {}): SettingsView {
  return { ...mockSettingsView(), ...over };
}

export function cliStatus(cli: CliStatus['cli'], over: Partial<CliStatus> = {}): CliStatus {
  return {
    cli,
    installed: true,
    logged_in: true,
    detail: '',
    models: null,
    checked_at: '2026-12-17T10:00:00Z',
    ...over,
  };
}
