import {
  LARGE_BATCH,
  applySelection,
  breakdown,
  breakdownText,
  countByLegend,
  expandTwins,
  isStateVisible,
  modeFor,
  needsConfirm,
  plan,
  stopsInBounds,
  toggleId,
  twinIndex,
} from './selection';
import { MapStop } from './stop-state';

const s = (id: string, state: MapStop['state'], over: Partial<MapStop> = {}): MapStop => ({
  id,
  name: `Stop ${id}`,
  lat: 41.4,
  lon: 12.9,
  state,
  ...over,
});

describe('selection logic', () => {
  const stops = [
    s('a', 'unexplored', { lat: 41.4, lon: 12.9 }),
    s('b', 'found', { lat: 41.41, lon: 12.91 }),
    s('c', 'queued', { lat: 41.5, lon: 13.0 }),
    s('d', 'unexplored', { lat: 41.405, lon: 12.905 }),
  ];

  it('finds the stops inside a box, edges included', () => {
    expect(stopsInBounds(stops, [12.89, 41.39, 12.91, 41.41]).map((x) => x.id)).toEqual([
      'a',
      'b',
      'd',
    ]);
  });

  it('respects the visibility filter', () => {
    const hidden = new Set(['found' as const]);
    const found = stopsInBounds(stops, [12.89, 41.39, 12.91, 41.41], (x) =>
      isStateVisible(x.state, hidden),
    );
    expect(found.map((x) => x.id)).toEqual(['a', 'd']);
  });

  it('replaces, adds and removes', () => {
    const current = new Set(['a', 'b']);
    expect([...applySelection(current, ['c'], 'replace')]).toEqual(['c']);
    expect([...applySelection(current, ['c', 'a'], 'add')].sort()).toEqual(['a', 'b', 'c']);
    expect([...applySelection(current, ['a', 'z'], 'remove')]).toEqual(['b']);
    expect([...current]).toEqual(['a', 'b']);
  });

  it('toggles a single id without mutating', () => {
    const current = new Set(['a']);
    expect([...toggleId(current, 'b')].sort()).toEqual(['a', 'b']);
    expect([...toggleId(current, 'a')]).toEqual([]);
    expect([...current]).toEqual(['a']);
  });

  it('maps modifier keys to a mode', () => {
    expect(modeFor({ shiftKey: false, altKey: false })).toBe('replace');
    expect(modeFor({ shiftKey: true, altKey: false })).toBe('add');
    expect(modeFor({ shiftKey: false, altKey: true })).toBe('remove');
    expect(modeFor({ shiftKey: true, altKey: true })).toBe('remove');
  });

  it('breaks the selection down by state', () => {
    expect(breakdown(stops)).toEqual({ unexplored: 2, found: 1, queued: 1 });
    expect(breakdownText(stops)).toBe('4 selected: 2 not explored, 1 found, 1 queued');
    expect(breakdownText([])).toBe('0 selected');
  });

  it('counts legend rows, merging failed and cancelled', () => {
    const counts = countByLegend([s('a', 'failed'), s('b', 'cancelled'), s('c', 'found')]);
    expect(counts.failed).toBe(2);
    expect(counts.found).toBe(1);
    expect(counts.unexplored).toBe(0);
  });

  it('plans adds, re-explores and queue removals', () => {
    const p = plan([
      s('a', 'unexplored'),
      s('b', 'found'),
      s('c', 'queued'),
      s('d', 'error'),
      s('e', 'running'),
    ]);
    expect(p).toEqual({ add: ['a'], reexplore: ['b', 'd'], remove: ['c'] });
  });

  it('flags batches above the limit for confirmation', () => {
    expect(needsConfirm(LARGE_BATCH)).toBe(false);
    expect(needsConfirm(LARGE_BATCH + 1)).toBe(true);
  });
});

describe('expandTwins', () => {
  const all = [
    s('a', 'unexplored', { name: 'Same' }),
    s('b', 'unexplored', { name: 'Same', lat: 41.40012 }),
    s('c', 'found', { name: 'Same', lat: 41.40014 }),
    s('d', 'unexplored', { name: 'Same', lat: 41.5 }),
    s('e', 'unexplored', { name: 'Other', lat: 41.40012 }),
  ];
  const byName = twinIndex(all);

  it('adds unexplored same-name stops within 50 m that are not selected', () => {
    expect(expandTwins([all[0]], byName).map((x) => x.id)).toEqual(['b']);
  });

  it('adds nothing when the twin is already selected', () => {
    expect(expandTwins([all[0], all[1]], byName)).toEqual([]);
  });

  it('does not duplicate a twin reached from two selected stops', () => {
    const extra = [...all, s('f', 'unexplored', { name: 'Same', lat: 41.40001 })];
    const out = expandTwins([extra[0], extra[4 + 1]], twinIndex(extra));
    expect(new Set(out.map((x) => x.id)).size).toBe(out.length);
  });
});
