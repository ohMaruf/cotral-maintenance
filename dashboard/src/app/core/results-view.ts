import { ExploreStatus, ResultRow } from './api.types';
import { outcomeWords } from './outcome-text';

export type SortKey = 'condition' | 'name' | 'id' | 'date';
export type SortDir = 'asc' | 'desc';

export interface ResultsView {
  q: string;
  status: ExploreStatus | null;
  review: boolean;
  missing: AmenityKey | null;
  sort: SortKey;
  dir: SortDir;
}

export const DEFAULT_VIEW: ResultsView = {
  q: '',
  status: null,
  review: false,
  missing: null,
  sort: 'condition',
  dir: 'asc',
};

export type AmenityKey = 'shelter' | 'seating' | 'lamp';
export type AmenityState = 'present' | 'missing' | 'unknown';

export interface Amenity {
  key: AmenityKey;
  name: string;
}

export const AMENITIES: Amenity[] = [
  { key: 'shelter', name: 'Shelter' },
  { key: 'seating', name: 'Seating' },
  { key: 'lamp', name: 'Street lamp' },
];

export function amenityState(row: ResultRow, amenity: Amenity): AmenityState {
  if (row.condition === null) return 'unknown';
  return row.missing.includes(amenity.name) ? 'missing' : 'present';
}

export function amenityLabel(state: AmenityState, amenity: Amenity): string {
  const name = amenity.name.toLowerCase();
  if (state === 'missing') return `No ${name}`;
  if (state === 'present') return `Has a ${name}`;
  return `${amenity.name}: not known yet`;
}

export const STATUSES: ExploreStatus[] = ['found', 'not_found', 'no_imagery', 'error'];
const SORTS: SortKey[] = ['condition', 'name', 'id', 'date'];

export function statusWords(status: ExploreStatus): string {
  return outcomeWords(status, null, null, false).headline;
}

export function viewFromQuery(get: (key: string) => string | null): ResultsView {
  const status = get('status') as ExploreStatus | null;
  const sort = get('sort') as SortKey | null;
  return {
    q: get('q') ?? '',
    status: status && STATUSES.includes(status) ? status : null,
    review: get('review') === '1',
    missing: AMENITIES.find((a) => a.key === get('missing'))?.key ?? null,
    sort: sort && SORTS.includes(sort) ? sort : DEFAULT_VIEW.sort,
    dir: get('dir') === 'desc' ? 'desc' : get('dir') === 'asc' ? 'asc' : DEFAULT_VIEW.dir,
  };
}

export function viewToQuery(view: ResultsView): Record<string, string | null> {
  return {
    q: view.q.trim() || null,
    status: view.status,
    review: view.review ? '1' : null,
    missing: view.missing,
    sort: view.sort === DEFAULT_VIEW.sort ? null : view.sort,
    dir: view.dir === DEFAULT_VIEW.dir ? null : view.dir,
  };
}

export function isFiltered(view: ResultsView): boolean {
  return view.q.trim() !== '' || view.status !== null || view.review || view.missing !== null;
}

export function filterResults(rows: ResultRow[], view: ResultsView): ResultRow[] {
  const needle = view.q.trim().toLowerCase();
  return rows.filter(
    (r) =>
      (!needle ||
        r.name.toLowerCase().includes(needle) ||
        r.stop_id.toLowerCase().includes(needle)) &&
      (view.status === null || r.status === view.status) &&
      (!view.review || r.needs_review) &&
      (view.missing === null ||
        r.missing.includes(AMENITIES.find((a) => a.key === view.missing)!.name)),
  );
}

function sortValue(r: ResultRow, key: SortKey): string | number | null {
  switch (key) {
    case 'condition':
      return r.condition;
    case 'name':
      return r.name.toLowerCase();
    case 'id':
      return r.stop_id.toLowerCase();
    case 'date':
      return r.finished_at;
  }
}

export function sortResults(rows: ResultRow[], view: ResultsView): ResultRow[] {
  const sign = view.dir === 'asc' ? 1 : -1;
  return [...rows].sort((a, b) => {
    const x = sortValue(a, view.sort);
    const y = sortValue(b, view.sort);
    if (x === null && y === null) return a.name.localeCompare(b.name);
    if (x === null) return 1;
    if (y === null) return -1;
    const order = x < y ? -1 : x > y ? 1 : 0;
    return order * sign || a.name.localeCompare(b.name);
  });
}

export function nextSort(view: ResultsView, key: SortKey): ResultsView {
  if (view.sort === key) return { ...view, dir: view.dir === 'asc' ? 'desc' : 'asc' };
  return { ...view, sort: key, dir: key === 'date' ? 'desc' : 'asc' };
}

export interface ResultsStats {
  found: number;
  notFound: number;
  averageSeconds: number | null;
}

export function resultsStats(rows: ResultRow[]): ResultsStats {
  const times = rows.filter((r) => r.seconds !== null).map((r) => r.seconds as number);
  return {
    found: rows.filter((r) => r.status === 'found').length,
    notFound: rows.filter((r) => r.status === 'not_found').length,
    averageSeconds: times.length ? times.reduce((a, b) => a + b, 0) / times.length : null,
  };
}
