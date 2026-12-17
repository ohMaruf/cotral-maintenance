import { Bounds } from './stop-cluster';
import { MapStop, StopState, TWIN_METERS, isExplored } from './stop-state';
import { haversine } from './format';

export type SelectMode = 'replace' | 'add' | 'remove';

export const LARGE_BATCH = 50;

export type LegendKey =
  | 'running'
  | 'scoring'
  | 'queued'
  | 'failed'
  | 'found'
  | 'not_found'
  | 'no_imagery'
  | 'error'
  | 'unexplored'
  | 'cluster';

export const LEGEND_KEYS: LegendKey[] = [
  'running',
  'scoring',
  'queued',
  'failed',
  'found',
  'not_found',
  'no_imagery',
  'error',
  'unexplored',
  'cluster',
];

export const LEGEND_LABEL: Record<LegendKey, string> = {
  running: 'Running',
  scoring: 'Scoring',
  queued: 'Queued',
  failed: 'Failed or cancelled',
  found: 'Found',
  not_found: 'Not found',
  no_imagery: 'No imagery',
  error: 'Error',
  unexplored: 'Not explored',
  cluster: 'Group of stops',
};

export function legendKeyOf(state: StopState): LegendKey {
  return state === 'cancelled' ? 'failed' : state;
}

export function isStateVisible(state: StopState, hidden: ReadonlySet<LegendKey>): boolean {
  return !hidden.has(legendKeyOf(state));
}

export function countByLegend(stops: readonly MapStop[]): Record<LegendKey, number> {
  const counts = Object.fromEntries(LEGEND_KEYS.map((k) => [k, 0])) as Record<LegendKey, number>;
  for (const s of stops) counts[legendKeyOf(s.state)] += 1;
  return counts;
}

export function stopsInBounds(
  stops: readonly MapStop[],
  bounds: Bounds,
  visible: (stop: MapStop) => boolean = () => true,
): MapStop[] {
  const [west, south, east, north] = bounds;
  return stops.filter(
    (s) => s.lon >= west && s.lon <= east && s.lat >= south && s.lat <= north && visible(s),
  );
}

export function applySelection(
  current: ReadonlySet<string>,
  ids: readonly string[],
  mode: SelectMode,
): Set<string> {
  if (mode === 'replace') return new Set(ids);
  const next = new Set(current);
  for (const id of ids) {
    if (mode === 'add') next.add(id);
    else next.delete(id);
  }
  return next;
}

export function toggleId(current: ReadonlySet<string>, id: string): Set<string> {
  const next = new Set(current);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  return next;
}

export function modeFor(event: { shiftKey: boolean; altKey: boolean }): SelectMode {
  if (event.altKey) return 'remove';
  return event.shiftKey ? 'add' : 'replace';
}

export type Breakdown = Partial<Record<StopState, number>>;

export function breakdown(stops: readonly MapStop[]): Breakdown {
  const out: Breakdown = {};
  for (const s of stops) out[s.state] = (out[s.state] ?? 0) + 1;
  return out;
}

const BREAKDOWN_ORDER: [StopState, string][] = [
  ['unexplored', 'not explored'],
  ['found', 'found'],
  ['not_found', 'not found'],
  ['no_imagery', 'no imagery'],
  ['error', 'error'],
  ['queued', 'queued'],
  ['running', 'running'],
  ['scoring', 'scoring'],
  ['failed', 'failed'],
  ['cancelled', 'cancelled'],
];

export function breakdownText(stops: readonly MapStop[]): string {
  const counts = breakdown(stops);
  const parts = BREAKDOWN_ORDER.filter(([s]) => counts[s]).map(
    ([s, label]) => `${counts[s]} ${label}`,
  );
  return `${stops.length} selected${parts.length ? `: ${parts.join(', ')}` : ''}`;
}

export function twinIndex(all: readonly MapStop[]): Map<string, MapStop[]> {
  const byName = new Map<string, MapStop[]>();
  for (const s of all) {
    const list = byName.get(s.name);
    if (list) list.push(s);
    else byName.set(s.name, [s]);
  }
  return byName;
}

export function expandTwins(
  selected: readonly MapStop[],
  byName: ReadonlyMap<string, readonly MapStop[]>,
  meters = TWIN_METERS,
): MapStop[] {
  const have = new Set(selected.map((s) => s.id));
  const added = new Map<string, MapStop>();
  for (const s of selected) {
    for (const other of byName.get(s.name) ?? []) {
      if (have.has(other.id) || added.has(other.id) || other.state !== 'unexplored') continue;
      if (haversine(s.lat, s.lon, other.lat, other.lon) <= meters) added.set(other.id, other);
    }
  }
  return [...added.values()];
}

export interface Plan {
  add: string[];
  reexplore: string[];
  remove: string[];
}

export function plan(selected: readonly MapStop[], twins: readonly MapStop[] = []): Plan {
  const add: string[] = [];
  const reexplore: string[] = [];
  const remove: string[] = [];
  for (const s of [...selected, ...twins]) {
    if (s.state === 'unexplored') add.push(s.id);
    else if (isExplored(s.state)) reexplore.push(s.id);
    else if (s.state === 'queued') remove.push(s.id);
  }
  return { add, reexplore, remove };
}

export function needsConfirm(count: number): boolean {
  return count > LARGE_BATCH;
}
