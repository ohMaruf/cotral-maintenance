import { ExplorationSummary, QueueItem, RunningStop, StopRow } from './api.types';
import { haversine } from './format';

export type StopState =
  | 'running'
  | 'scoring'
  | 'queued'
  | 'failed'
  | 'cancelled'
  | 'found'
  | 'not_found'
  | 'no_imagery'
  | 'error'
  | 'unexplored';

export interface MapStop {
  id: string;
  name: string;
  lat: number;
  lon: number;
  state: StopState;
}

export type StopAction =
  | 'add'
  | 'add_both'
  | 'add_twin'
  | 'reexplore'
  | 'open'
  | 'move_top'
  | 'remove'
  | 'retry'
  | 'cancel';

export const TWIN_METERS = 50;

export function joinStops(
  rows: readonly StopRow[],
  queue: readonly Pick<QueueItem, 'stop_id' | 'name' | 'lat' | 'lon' | 'state'>[],
  running: readonly Pick<RunningStop, 'stop_id' | 'name' | 'lat' | 'lon'>[],
  explorations: readonly Pick<
    ExplorationSummary,
    'stop_id' | 'name' | 'status' | 'lat' | 'lon' | 'gtfs_lat' | 'gtfs_lon'
  >[],
): MapStop[] {
  const byId = new Map<string, MapStop>();
  for (const [id, name, lat, lon] of rows)
    byId.set(id, { id, name, lat, lon, state: 'unexplored' });
  for (const e of explorations) {
    byId.set(e.stop_id, {
      id: e.stop_id,
      name: byId.get(e.stop_id)?.name ?? e.name,
      lat: e.lat ?? e.gtfs_lat,
      lon: e.lon ?? e.gtfs_lon,
      state: e.status,
    });
  }
  for (const q of queue) {
    const known = byId.get(q.stop_id);
    byId.set(q.stop_id, {
      id: q.stop_id,
      name: known?.name ?? q.name,
      lat: q.lat,
      lon: q.lon,
      state: q.state,
    });
  }
  for (const r of running) {
    const known = byId.get(r.stop_id);
    byId.set(r.stop_id, {
      id: r.stop_id,
      name: known?.name ?? r.name,
      lat: r.lat,
      lon: r.lon,
      state: 'running',
    });
  }
  return [...byId.values()];
}

export function sameMapStops(a: readonly MapStop[], b: readonly MapStop[]): boolean {
  if (a === b) return true;
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    const x = a[i];
    const y = b[i];
    if (x.id !== y.id || x.state !== y.state || x.lat !== y.lat || x.lon !== y.lon) return false;
  }
  return true;
}

export function twinOf(
  stop: MapStop,
  all: readonly MapStop[],
  meters = TWIN_METERS,
): MapStop | null {
  let best: MapStop | null = null;
  let bestDistance = Infinity;
  for (const other of all) {
    if (other.id === stop.id || other.name !== stop.name) continue;
    const d = haversine(stop.lat, stop.lon, other.lat, other.lon);
    if (d <= meters && d < bestDistance) {
      best = other;
      bestDistance = d;
    }
  }
  return best;
}

export function isExplored(state: StopState): boolean {
  return state === 'found' || state === 'not_found' || state === 'no_imagery' || state === 'error';
}

export function actionsFor(
  state: StopState,
  controllable: boolean,
  twin: MapStop | null,
): StopAction[] {
  if (!controllable) return ['open'];
  const twinFree = twin?.state === 'unexplored';
  if (state === 'unexplored') return twinFree ? ['add', 'add_both', 'open'] : ['add', 'open'];
  if (isExplored(state))
    return twinFree ? ['reexplore', 'add_twin', 'open'] : ['reexplore', 'open'];
  if (state === 'scoring') return ['open'];
  if (state === 'queued') return ['move_top', 'remove', 'open'];
  if (state === 'failed' || state === 'cancelled') return ['retry', 'remove', 'open'];
  return ['cancel', 'open'];
}

export const ACTION_LABEL: Record<StopAction, string> = {
  add: 'Add to queue',
  add_both: 'Add both sides',
  add_twin: 'Add other side',
  reexplore: 'Re-explore',
  open: 'Open',
  move_top: 'Move to top',
  remove: 'Remove from queue',
  retry: 'Retry',
  cancel: 'Cancel',
};

export function reportSummary(report: {
  queued: string[];
  unknown: string[];
  explored: string[];
  already_queued: string[];
  not_ingested: string[];
}): string {
  const parts: string[] = [];
  if (report.queued.length) parts.push(`Queued ${report.queued.length}`);
  if (report.already_queued.length) parts.push('already queued');
  if (report.explored.length) parts.push('already explored');
  if (report.not_ingested.length) parts.push('no start position yet');
  if (report.unknown.length) parts.push('unknown stop');
  return parts.length ? parts.join(', ') : 'Nothing to add';
}
