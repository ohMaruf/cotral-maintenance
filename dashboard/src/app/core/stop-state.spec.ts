import { StopRow } from './api.types';
import { queueItem, runningStop, summary } from './testing';
import { MapStop, actionsFor, joinStops, reportSummary, sameMapStops, twinOf } from './stop-state';

const rows: StopRow[] = [
  ['a', 'Alpha', 41.4, 12.9],
  ['b', 'Alpha', 41.40012, 12.9001],
  ['c', 'Gamma', 41.5, 12.9],
  ['d', 'Delta', 41.6, 12.9],
  ['e', 'Eps', 41.7, 12.9],
];

const stop = (id: string, state: MapStop['state'], over: Partial<MapStop> = {}): MapStop => ({
  id,
  name: 'n',
  lat: 41.4,
  lon: 12.9,
  state,
  ...over,
});

describe('joinStops', () => {
  it('marks every row unexplored by default', () => {
    const joined = joinStops(rows, [], [], []);
    expect(joined).toHaveLength(5);
    expect(joined.every((s) => s.state === 'unexplored')).toBe(true);
  });

  it('applies explored status with the found position when there is one', () => {
    const joined = joinStops(
      rows,
      [],
      [],
      [
        summary('c', { status: 'found', lat: 41.51, lon: 12.91 }),
        summary('d', { status: 'no_imagery', gtfs_lat: 41.61, gtfs_lon: 12.92 }),
      ],
    );
    const c = joined.find((s) => s.id === 'c')!;
    const d = joined.find((s) => s.id === 'd')!;
    expect([c.state, c.lat, c.lon]).toEqual(['found', 41.51, 12.91]);
    expect([d.state, d.lat]).toEqual(['no_imagery', 41.61]);
  });

  it('lets the queue override an explored stop and running override the queue', () => {
    const joined = joinStops(
      rows,
      [queueItem('c', 1), queueItem('d', 2, { state: 'failed' }), queueItem('e', 3)],
      [runningStop('e')],
      [summary('c', { status: 'found' })],
    );
    const state = (id: string) => joined.find((s) => s.id === id)!.state;
    expect(state('c')).toBe('queued');
    expect(state('d')).toBe('failed');
    expect(state('e')).toBe('running');
  });

  it('includes known stops that are not in the rows, and keeps the row name', () => {
    const joined = joinStops([['a', 'Row name', 1, 2]], [queueItem('x', 1)], [], [summary('a')]);
    expect(joined.map((s) => s.id).sort()).toEqual(['a', 'x']);
    expect(joined.find((s) => s.id === 'a')!.name).toBe('Row name');
  });

  it('compares lists by id, state and position', () => {
    const a = [stop('a', 'queued')];
    expect(sameMapStops(a, [stop('a', 'queued')])).toBe(true);
    expect(sameMapStops(a, [stop('a', 'found')])).toBe(false);
    expect(sameMapStops(a, [])).toBe(false);
  });
});

describe('twinOf', () => {
  const all = joinStops(rows, [], [], []);

  it('finds the same-name stop within 50 m', () => {
    expect(twinOf(all[0], all)?.id).toBe('b');
  });

  it('ignores same-name stops that are far away or other names', () => {
    const far = [...all, stop('z', 'unexplored', { name: 'Alpha', lat: 41.5 })];
    expect(twinOf(far[2], far)).toBeNull();
    expect(twinOf(far[0], far)?.id).toBe('b');
  });
});

describe('actionsFor', () => {
  const free = stop('t', 'unexplored');

  it('only offers Open in view-only mode', () => {
    expect(actionsFor('unexplored', false, free)).toEqual(['open']);
    expect(actionsFor('running', false, null)).toEqual(['open']);
  });

  it('only offers Open while a stop is being scored', () => {
    expect(actionsFor('scoring', true, null)).toEqual(['open']);
  });

  it('offers adding for unexplored stops, both sides when the twin is free', () => {
    expect(actionsFor('unexplored', true, null)).toEqual(['add', 'open']);
    expect(actionsFor('unexplored', true, free)).toEqual(['add', 'add_both', 'open']);
    expect(actionsFor('unexplored', true, stop('t', 'queued'))).toEqual(['add', 'open']);
  });

  it('offers re-explore for explored stops and the other side when free', () => {
    for (const s of ['found', 'not_found', 'no_imagery', 'error'] as const) {
      expect(actionsFor(s, true, null)).toEqual(['reexplore', 'open']);
    }
    expect(actionsFor('found', true, free)).toEqual(['reexplore', 'add_twin', 'open']);
  });

  it('offers queue actions for queued, failed, cancelled and running stops', () => {
    expect(actionsFor('queued', true, null)).toEqual(['move_top', 'remove', 'open']);
    expect(actionsFor('failed', true, null)).toEqual(['retry', 'remove', 'open']);
    expect(actionsFor('cancelled', true, null)).toEqual(['retry', 'remove', 'open']);
    expect(actionsFor('running', true, null)).toEqual(['cancel', 'open']);
  });
});

describe('reportSummary', () => {
  it('summarises what happened', () => {
    const base = { queued: [], unknown: [], explored: [], already_queued: [], not_ingested: [] };
    expect(reportSummary({ ...base, queued: ['a', 'b'] })).toBe('Queued 2');
    expect(reportSummary({ ...base, already_queued: ['a'] })).toBe('already queued');
    expect(reportSummary(base)).toBe('Nothing to add');
  });
});
