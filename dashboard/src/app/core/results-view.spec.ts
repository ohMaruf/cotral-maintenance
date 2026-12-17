import { ResultRow } from './api.types';
import {
  AMENITIES,
  DEFAULT_VIEW,
  ResultsView,
  amenityLabel,
  amenityState,
  filterResults,
  nextSort,
  resultsStats,
  sortResults,
  viewFromQuery,
  viewToQuery,
} from './results-view';

function row(over: Partial<ResultRow>): ResultRow {
  return {
    stop_id: 'f1',
    name: 'Alpha',
    status: 'found',
    condition: 50,
    level: 'Fair',
    missing: [],
    needs_review: false,
    review_reason: null,
    from_gtfs_m: 10,
    finished_at: '2026-12-01T10:00:00Z',
    seconds: 120,
    ...over,
  };
}

const ROWS = [
  row({ stop_id: 'f3', name: 'Charlie', condition: 80 }),
  row({ stop_id: 'f1', name: 'Alpha', condition: 20, needs_review: true }),
  row({ stop_id: 'f2', name: 'Bravo', condition: null, status: 'not_found', needs_review: true }),
  row({ stop_id: 'f4', name: 'Delta', condition: 20, status: 'no_imagery', finished_at: null }),
];

const view = (over: Partial<ResultsView> = {}): ResultsView => ({ ...DEFAULT_VIEW, ...over });

describe('results view', () => {
  it('sorts worst condition first by default and puts unscored stops last', () => {
    expect(sortResults(ROWS, view()).map((r) => r.stop_id)).toEqual(['f1', 'f4', 'f3', 'f2']);
  });

  it('keeps unscored stops last when the order is reversed', () => {
    expect(sortResults(ROWS, view({ dir: 'desc' })).map((r) => r.stop_id)).toEqual([
      'f3',
      'f1',
      'f4',
      'f2',
    ]);
  });

  it('sorts by name, id and date', () => {
    expect(sortResults(ROWS, view({ sort: 'name', dir: 'desc' }))[0].name).toBe('Delta');
    expect(sortResults(ROWS, view({ sort: 'id' }))[0].stop_id).toBe('f1');
    expect(sortResults(ROWS, view({ sort: 'date', dir: 'desc' })).at(-1)?.stop_id).toBe('f4');
  });

  it('filters by name or stop id, ignoring case', () => {
    expect(filterResults(ROWS, view({ q: ' brav' })).map((r) => r.stop_id)).toEqual(['f2']);
    expect(filterResults(ROWS, view({ q: 'F3' })).map((r) => r.stop_id)).toEqual(['f3']);
  });

  it('filters by status and by needs review, and combines them', () => {
    expect(filterResults(ROWS, view({ status: 'no_imagery' }))).toHaveLength(1);
    expect(filterResults(ROWS, view({ review: true }))).toHaveLength(2);
    expect(
      filterResults(ROWS, view({ review: true, status: 'found' })).map((r) => r.stop_id),
    ).toEqual(['f1']);
  });

  it('toggles the direction on the same column and picks a sensible one on a new column', () => {
    expect(nextSort(view(), 'condition').dir).toBe('desc');
    expect(nextSort(view(), 'name')).toMatchObject({ sort: 'name', dir: 'asc' });
    expect(nextSort(view(), 'date')).toMatchObject({ sort: 'date', dir: 'desc' });
  });

  it('round-trips through the URL query and leaves defaults out', () => {
    expect(viewToQuery(DEFAULT_VIEW)).toEqual({
      q: null,
      status: null,
      review: null,
      missing: null,
      sort: null,
      dir: null,
    });
    const v = view({
      q: 'latina',
      status: 'found',
      review: true,
      missing: 'seating',
      sort: 'name',
      dir: 'desc',
    });
    const query = viewToQuery(v) as Record<string, string>;
    expect(viewFromQuery((k) => query[k] ?? null)).toEqual(v);
  });

  it('ignores unknown query values', () => {
    const query: Record<string, string> = { status: 'bogus', sort: 'x', dir: 'up' };
    expect(viewFromQuery((k) => query[k] ?? null)).toEqual(DEFAULT_VIEW);
  });

  it('counts found and not found and averages the search time', () => {
    expect(resultsStats(ROWS)).toMatchObject({ found: 2, notFound: 1, averageSeconds: 120 });
    expect(resultsStats([]).averageSeconds).toBeNull();
  });

  it('marks amenities present, missing or unknown and filters by a missing one', () => {
    const shelter = AMENITIES[0];
    const scored = row({ missing: ['Shelter'] });
    expect(amenityState(scored, shelter)).toBe('missing');
    expect(amenityState(scored, AMENITIES[1])).toBe('present');
    expect(amenityState(row({ condition: null }), shelter)).toBe('unknown');
    expect(amenityLabel('missing', shelter)).toBe('No shelter');
    const view = { ...DEFAULT_VIEW, missing: 'shelter' as const };
    expect(filterResults([scored, row({ stop_id: 'x' })], view).map((r) => r.stop_id)).toEqual([
      'f1',
    ]);
    expect(viewFromQuery((k) => (k === 'missing' ? 'lamp' : null)).missing).toBe('lamp');
  });
});
