import { Injectable } from '@angular/core';
import { Subject } from 'rxjs';
import {
  AddReport,
  AgentEvent,
  ExploreStatus,
  ExplorationSummary,
  Photo,
  QueueItem,
  ResultRow,
  RouterState,
  RunningStop,
  StopDetail,
  SettingsView,
  StopHit,
} from '../core/api.types';
import { mockCliStatus, mockSettingsView, validateSettings } from './mock-settings';
import { haversine, parseIdPreview } from '../core/format';
import {
  IMAGE_COUNT,
  MOCK_STOPS,
  MockStop,
  mockEvent,
  mockOutcome,
  mockPhoto,
  rng,
  seedOf,
} from './mock-data';

interface Agent {
  stop: MockStop;
  startedAt: string;
  photos: Photo[];
  events: AgentEvent[];
  turns: number;
  finishAt: number;
  cancelling: boolean;
}

interface Stored {
  summary: ExplorationSummary;
  photos: Photo[];
  events: AgentEvent[];
}

export interface MockResponse {
  status: number;
  body: unknown;
  delay?: number;
}

const RUNNING_IDS = ['f2100', 'f2106', 'f2128', 'f2158'];

const STATUS_BY_STOP: ExploreStatus[] = [
  'found',
  'found',
  'not_found',
  'no_imagery',
  'found',
  'error',
];

@Injectable({ providedIn: 'root' })
export class MockBackend {
  readonly events = new Subject<{ type: string; data: unknown }>();
  private readonly stops = new Map(MOCK_STOPS.map((s) => [s.stop_id, s]));
  private readonly random = rng(11);
  private queue: QueueItem[] = [];
  private agents: Agent[] = [];
  private settings: SettingsView = mockSettingsView();
  private explored = new Map<string, Stored>();
  private paused = false;
  private pauseReason: string | null = null;
  private concurrency = 4;
  private capture = { connected: true, slots: 4 };
  private router = true;

  constructor() {
    const now = Date.now();
    MOCK_STOPS.slice(40, 56).forEach((stop, i) => {
      const status = STATUS_BY_STOP[i % STATUS_BY_STOP.length];
      this.explored.set(stop.stop_id, this.makeStored(stop, status, now - (i + 1) * 340000));
    });
    const queued = MOCK_STOPS.slice(0, 40).filter((s) => !RUNNING_IDS.includes(s.stop_id));
    queued.slice(0, 22).forEach((stop, i) => this.queue.push(this.queueItem(stop, i + 1)));
    for (const id of RUNNING_IDS) this.startAgent(this.stops.get(id)!, true);
    const failed = this.queueItem(MOCK_STOPS[56], 90, 'failed');
    failed.reason = 'the browser capture failed: slot 3 closed its window';
    const cancelled = this.queueItem(MOCK_STOPS[57], 91, 'cancelled');
    cancelled.reason = 'cancelled by the operator';
    this.queue.push(failed, cancelled);
    setInterval(() => this.tick(), 1000);
    (window as unknown as { __mock: unknown }).__mock = {
      capture: (connected: boolean) => this.setCapture(connected),
      autoPause: (reason: string) => this.autoPause(reason),
      viewOnly: (on: boolean) => {
        this.router = !on;
        this.emitState();
      },
    };
  }

  handle(
    method: string,
    path: string,
    query: URLSearchParams,
    body: Record<string, unknown>,
  ): MockResponse {
    const m = (re: RegExp) => re.exec(path);
    if (method === 'GET' && path === '/api/health') return ok({ ok: true });
    if (method === 'GET' && path === '/api/state') return ok(this.stateOf());
    if (method === 'GET' && path === '/api/queue') return ok(this.queueSorted());
    if (method === 'GET' && path === '/api/settings') return ok(this.settings);
    if (method === 'GET' && path === '/api/settings/clis')
      return { ...ok(mockCliStatus()), delay: query.get('refresh') === 'true' ? 1500 : 150 };
    if (method === 'PUT' && path === '/api/settings') return this.saveSettings(body);
    if (method === 'GET' && path === '/api/results') return ok(this.results());
    if (method === 'GET' && path === '/api/results.xlsx')
      return { status: 200, body: new Blob(['mock']), delay: 1500 };
    if (method === 'GET' && path === '/api/running') return ok(this.runningStops());
    if (method === 'GET' && path === '/api/explorations') return ok(this.explorations(query));
    if (method === 'GET' && path === '/api/stops')
      return ok(MOCK_STOPS.map((s) => [s.stop_id, s.name, s.lat, s.lon]));
    if (method === 'GET' && path === '/api/stops/search')
      return ok(this.search(query.get('q') ?? ''));
    let match = m(/^\/api\/stops\/([^/]+)$/);
    if (method === 'GET' && match) return this.detail(decodeURIComponent(match[1]));
    if (!this.router && method !== 'GET') return fail(409, 'view-only: the router is not running');
    if (method === 'POST' && path === '/api/queue') return { ...ok(this.add(body)), delay: 1800 };
    if (method === 'DELETE' && path === '/api/queue')
      return ok(this.remove(body['stop_ids'] as string[]));
    if (method === 'POST' && path === '/api/queue/order')
      return this.reorder(body['stop_ids'] as string[]);
    if (method === 'POST' && path === '/api/queue/retry')
      return ok(this.retry(body['stop_ids'] as string[]));
    match = m(/^\/api\/running\/([^/]+)\/cancel$/);
    if (method === 'POST' && match)
      return this.cancel(decodeURIComponent(match[1]), body['requeue'] === true);
    if (method === 'POST' && path === '/api/control/pause') {
      this.paused = true;
      this.pauseReason = null;
      this.emitState();
      return ok(this.stateOf());
    }
    if (method === 'POST' && path === '/api/control/resume') {
      this.paused = false;
      this.pauseReason = null;
      this.emitState();
      return ok(this.stateOf());
    }
    if (method === 'PUT' && path === '/api/control/concurrency') {
      this.concurrency = Math.max(1, Math.min(16, Number(body['concurrency'])));
      this.emitState();
      return ok(this.stateOf());
    }
    return fail(404, 'not found');
  }

  private saveSettings(body: Record<string, unknown>): MockResponse {
    const problem = validateSettings(body, this.settings);
    if (problem) return fail(422, problem);
    this.settings = {
      ...this.settings,
      configured: true,
      current: body as unknown as SettingsView['current'],
      live: this.agents.length > 0,
      running_with_other_settings: this.agents.length,
    };
    this.emitState();
    return ok(this.settings);
  }

  private setCapture(connected: boolean): void {
    this.capture = { connected, slots: connected ? 4 : 0 };
    this.emitState();
  }

  private autoPause(reason: string): void {
    this.paused = true;
    this.pauseReason = reason;
    this.emitState();
  }

  private queueItem(stop: MockStop, rank: number, state: QueueItem['state'] = 'queued'): QueueItem {
    return {
      stop_id: stop.stop_id,
      name: stop.name,
      lat: stop.lat,
      lon: stop.lon,
      rank,
      state,
      added_at: new Date(Date.now() - rank * 60000).toISOString(),
      started_at: null,
      finished_at: state === 'queued' ? null : new Date().toISOString(),
      reason: null,
      cancelling: false,
    };
  }

  private queueSorted(): QueueItem[] {
    return [...this.queue].sort((a, b) => a.rank - b.rank);
  }

  private renumber(): void {
    this.queue = this.queueSorted().map((q, i) => ({ ...q, rank: i + 1 }));
  }

  private stateOf(): RouterState {
    const statuses = [...this.explored.values()].map((e) => e.summary.status);
    const count = (s: ExploreStatus) => statuses.filter((x) => x === s).length;
    return {
      router: this.router,
      paused: this.paused,
      pause_reason: this.pauseReason,
      concurrency: this.concurrency,
      max_concurrency: 16,
      capture: this.capture,
      counts: {
        queued: this.queue.filter((q) => q.state === 'queued').length,
        running: this.agents.length,
        scoring: this.queue.filter((q) => q.state === 'scoring').length,
        failed: this.queue.filter((q) => q.state === 'failed').length,
        cancelled: this.queue.filter((q) => q.state === 'cancelled').length,
        explored: this.explored.size,
        found: count('found'),
        not_found: count('not_found'),
        no_imagery: count('no_imagery'),
        error: count('error'),
      },
    };
  }

  private emitState(): void {
    this.events.next({ type: 'state', data: this.stateOf() });
  }

  private emitQueue(): void {
    this.events.next({ type: 'queue', data: this.queueSorted() });
  }

  private emitRunning(): void {
    this.events.next({ type: 'running', data: this.runningStops() });
  }

  snapshot(): { type: string; data: unknown }[] {
    return [
      { type: 'state', data: this.stateOf() },
      { type: 'queue', data: this.queueSorted() },
      { type: 'running', data: this.runningStops() },
    ];
  }

  private runningStops(): RunningStop[] {
    return this.agents.map((a) => ({
      stop_id: a.stop.stop_id,
      name: a.stop.name,
      lat: a.stop.lat,
      lon: a.stop.lon,
      started_at: a.startedAt,
      turns: a.turns,
      photos: a.photos.length,
      last_photo_url: a.photos.at(-1)?.url ?? null,
      last_event: a.events.at(-1) ?? null,
      cancelling: a.cancelling,
      agents: this.settings.current,
    }));
  }

  private makeStored(stop: MockStop, status: ExploreStatus, finishedAt: number): Stored {
    const random = rng(seedOf(stop.stop_id));
    const count = status === 'no_imagery' ? 0 : 8 + Math.floor(random() * 26);
    const photos: Photo[] = [];
    const events: AgentEvent[] = [];
    let turn = 0;
    for (let i = 1; i <= count; i++) {
      const p = mockPhoto(stop.stop_id, i, random);
      photos.push(p);
      if (i % 2 === 1 || i === count) {
        turn += 1;
        events.push(
          mockEvent(
            turn,
            [i, Math.min(count, i + 1)],
            random,
            new Date(finishedAt - (count - i) * 4000).toISOString(),
          ),
        );
      }
    }
    if (status === 'found') {
      for (const i of [Math.max(1, count - 3), Math.max(1, count - 2)])
        photos[i - 1].stop_photo = true;
      for (const i of [Math.max(1, count - 1), count]) photos[i - 1].sky_photo = true;
    }
    events.push({
      at: new Date(finishedAt).toISOString(),
      kind: 'end',
      turn: turn + 1,
      title: `finished: ${status}`,
      detail: status === 'error' ? 'the agent ran out of turns without a verdict' : null,
      photos: [],
    });
    const cover = photos.find((p) => p.stop_photo) ?? photos.at(-1);
    return {
      summary: {
        stop_id: stop.stop_id,
        name: stop.name,
        status,
        reason:
          status === 'error'
            ? 'the agent ran out of turns'
            : status === 'no_imagery'
              ? 'no street view within 60 m'
              : null,
        lat: status === 'found' ? stop.lat + 0.00005 : null,
        lon: status === 'found' ? stop.lon - 0.00004 : null,
        gtfs_lat: stop.lat,
        gtfs_lon: stop.lon,
        evidence: status === 'found' ? 'Cotral plate and shelter visible on photo set' : null,
        turns: turn + 1,
        seconds: 90 + Math.floor(random() * 200),
        finished_at: new Date(finishedAt).toISOString(),
        photos: count,
        cover_url: cover?.url ?? null,
      },
      photos,
      events,
    };
  }

  private explorations(query: URLSearchParams): ExplorationSummary[] {
    const status = query.get('status');
    const q = (query.get('q') ?? '').toLowerCase();
    return [...this.explored.values()]
      .map((e) => e.summary)
      .filter(
        (s) =>
          (!status || s.status === status) &&
          (!q || `${s.stop_id} ${s.name}`.toLowerCase().includes(q)),
      )
      .sort((a, b) => (b.finished_at ?? '').localeCompare(a.finished_at ?? ''))
      .slice(0, Number(query.get('limit') ?? 200));
  }

  private results(): ResultRow[] {
    const missing = ['Shelter', 'Seating', 'Waiting area', 'Accessibility'];
    return [...this.explored.values()].map(({ summary: e }) => {
      const random = rng(seedOf(e.stop_id));
      const scored = e.status === 'found' && random() > 0.15;
      const condition = scored ? Math.round(5 + random() * 90) : null;
      const level =
        condition === null
          ? null
          : condition < 25
            ? 'Very poor'
            : condition < 45
              ? 'Poor'
              : condition < 65
                ? 'Fair'
                : condition < 85
                  ? 'Good'
                  : 'Very good';
      const unseen = scored && random() > 0.9;
      return {
        stop_id: e.stop_id,
        name: e.name,
        status: e.status,
        condition,
        level,
        missing: scored ? missing.filter(() => random() < 0.3) : [],
        needs_review: !scored || unseen,
        review_reason:
          e.status === 'found'
            ? scored
              ? 'the scorer does not see the stop in its photos'
              : 'not scored yet'
            : e.status === 'not_found'
              ? 'the explorer did not find the stop'
              : e.status === 'no_imagery'
                ? 'no recent Street View'
                : 'the search failed',
        from_gtfs_m:
          e.lat === null || e.lon === null
            ? null
            : Math.round(haversine(e.gtfs_lat, e.gtfs_lon, e.lat, e.lon) * 10) / 10,
        finished_at: e.finished_at,
        seconds: e.seconds ?? null,
      };
    });
  }

  private search(q: string): StopHit[] {
    const needle = q.toLowerCase();
    return MOCK_STOPS.filter((s) => `${s.stop_id} ${s.name}`.toLowerCase().includes(needle))
      .slice(0, 30)
      .map((s) => ({
        stop_id: s.stop_id,
        name: s.name,
        lat: s.lat,
        lon: s.lon,
        in_queue:
          this.queue.find((q) => q.stop_id === s.stop_id)?.state ??
          (this.agents.some((a) => a.stop.stop_id === s.stop_id) ? 'running' : null),
        explored: this.explored.get(s.stop_id)?.summary.status ?? null,
      }));
  }

  private detail(stopId: string): MockResponse {
    const stop = this.stops.get(stopId);
    if (!stop) return fail(404, 'unknown stop');
    const agent = this.agents.find((a) => a.stop.stop_id === stopId);
    const stored = this.explored.get(stopId);
    const queueItem = this.queue.find((q) => q.stop_id === stopId) ?? null;
    const photos = agent ? agent.photos : (stored?.photos ?? []);
    const events = agent ? agent.events : (stored?.events ?? []);
    const detail: StopDetail = {
      stop_id: stopId,
      name: stop.name,
      gtfs_lat: stop.lat,
      gtfs_lon: stop.lon,
      start: { source: 'osm', lat: stop.lat + 0.00003, lon: stop.lon + 0.00002 },
      queue: agent
        ? {
            ...this.queueItem(stop, 0, 'running'),
            started_at: agent.startedAt,
            cancelling: agent.cancelling,
          }
        : queueItem,
      live: !!agent,
      result: stored?.summary ?? null,
      outcome: stored
        ? {
            status: stored.summary.status,
            reason: stored.summary.reason,
            lat: stored.summary.lat,
            lon: stored.summary.lon,
            evidence: stored.summary.evidence,
            plate_text: stored.summary.status === 'found' ? 'CO.TRA.L' : null,
          }
        : null,
      photos,
      events,
      aerial_url: agent || stored ? `/mock-assets/p${IMAGE_COUNT}.jpg` : null,
      map_urls: agent ? [`/mock-assets/p${IMAGE_COUNT}.jpg`] : [],
      summary: stored
        ? {
            scan_date: '2025-05',
            position_exact: stored.summary.status === 'found',
            maps_url: `https://www.google.com/maps/search/?api=1&query=${stop.lat},${stop.lon}`,
            street_view_url: `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${stop.lat},${stop.lon}`,
            score: null,
          }
        : null,
    };
    return ok(detail);
  }

  private add(body: Record<string, unknown>): AddReport {
    const report: AddReport = {
      queued: [],
      unknown: [],
      explored: [],
      already_queued: [],
      not_ingested: [],
    };
    const again = body['again'] === true;
    for (const id of parseIdPreview(String(body['text'] ?? '')).ids) {
      const stop = this.stops.get(id);
      if (!stop) report.unknown.push(id);
      else if (
        this.queue.some((q) => q.stop_id === id && q.state === 'queued') ||
        this.agents.some((a) => a.stop.stop_id === id)
      )
        report.already_queued.push(id);
      else if (this.explored.has(id) && !again) report.explored.push(id);
      else if (id.endsWith('9')) report.not_ingested.push(id);
      else {
        this.queue = this.queue.filter((q) => q.stop_id !== id);
        this.queue.push(this.queueItem(stop, this.queue.length + 1));
        report.queued.push(id);
      }
    }
    this.renumber();
    this.emitQueue();
    this.emitState();
    return report;
  }

  private remove(ids: string[]): { removed: number } {
    const before = this.queue.length;
    this.queue = this.queue.filter((q) => !ids.includes(q.stop_id) || q.state === 'running');
    this.renumber();
    this.emitQueue();
    this.emitState();
    return { removed: before - this.queue.length };
  }

  private reorder(ids: string[]): MockResponse {
    const queued = this.queueSorted().filter((q) => q.state === 'queued');
    const front = ids
      .map((id) => queued.find((q) => q.stop_id === id))
      .filter((q): q is QueueItem => !!q);
    const rest = this.queueSorted().filter((q) => !front.includes(q));
    this.queue = [...front, ...rest].map((q, i) => ({ ...q, rank: i + 1 }));
    this.emitQueue();
    return { status: 204, body: null };
  }

  private retry(ids: string[]): { retried: number } {
    let retried = 0;
    this.queue = this.queue.map((q) => {
      if (ids.includes(q.stop_id) && (q.state === 'failed' || q.state === 'cancelled')) {
        retried += 1;
        return { ...q, state: 'queued' as const, reason: null, finished_at: null };
      }
      return q;
    });
    this.emitQueue();
    this.emitState();
    return { retried };
  }

  private cancel(stopId: string, requeue: boolean): MockResponse {
    const agent = this.agents.find((a) => a.stop.stop_id === stopId);
    if (!agent) return fail(404, 'not running');
    agent.cancelling = true;
    this.emitRunning();
    setTimeout(() => {
      this.agents = this.agents.filter((a) => a !== agent);
      if (requeue) this.queue.push(this.queueItem(agent.stop, this.queue.length + 1));
      else {
        const item = this.queueItem(agent.stop, this.queue.length + 1, 'cancelled');
        item.reason = 'cancelled by the operator';
        this.queue.push(item);
      }
      this.renumber();
      this.events.next({ type: 'finished', data: { stop_id: stopId, status: 'interrupted' } });
      this.emitQueue();
      this.emitRunning();
      this.emitState();
    }, 1500);
    return { status: 204, body: null };
  }

  private startAgent(stop: MockStop, instant = false): void {
    const finishIn = (instant ? 40 + this.random() * 200 : 90 + this.random() * 120) * 1000;
    const agent: Agent = {
      stop,
      startedAt: new Date(Date.now() - (instant ? this.random() * 60000 : 0)).toISOString(),
      photos: [],
      events: [],
      turns: 0,
      finishAt: Date.now() + finishIn,
      cancelling: false,
    };
    const seedTurns = instant ? 3 + Math.floor(this.random() * 6) : 0;
    for (let i = 0; i < seedTurns; i++) this.agentTurn(agent, true);
    this.agents.push(agent);
  }

  private agentTurn(agent: Agent, silent = false): void {
    agent.turns += 1;
    const newPhotos: number[] = [];
    const n = this.random() < 0.7 ? 1 + Math.floor(this.random() * 3) : 0;
    for (let i = 0; i < n; i++) {
      const index = agent.photos.length + 1;
      agent.photos.push(mockPhoto(agent.stop.stop_id, index, this.random));
      newPhotos.push(index);
    }
    agent.events.push(mockEvent(agent.turns, newPhotos, this.random, new Date().toISOString()));
    if (!silent) this.events.next({ type: 'stop', data: { stop_id: agent.stop.stop_id } });
  }

  private tick(): void {
    const now = Date.now();
    let changed = false;
    for (const agent of [...this.agents]) {
      if (agent.cancelling) continue;
      if (now >= agent.finishAt) {
        this.finish(agent);
        changed = true;
      } else if (this.random() < 0.45) {
        this.agentTurn(agent);
        changed = true;
      }
    }
    if (this.schedule()) changed = true;
    if (changed) this.emitRunning();
  }

  private finish(agent: Agent): void {
    const status = mockOutcome(this.random);
    const stored = this.makeStored(agent.stop, status, Date.now());
    stored.photos = agent.photos.length ? agent.photos : stored.photos;
    if (status === 'found' && agent.photos.length) {
      for (const p of stored.photos.slice(-4, -2)) p.stop_photo = true;
      for (const p of stored.photos.slice(-2)) p.sky_photo = true;
    }
    stored.summary.photos = stored.photos.length;
    stored.summary.cover_url =
      (stored.photos.find((p) => p.stop_photo) ?? stored.photos.at(-1))?.url ?? null;
    stored.events = [...agent.events, stored.events.at(-1)!];
    this.explored.set(agent.stop.stop_id, stored);
    this.agents = this.agents.filter((a) => a !== agent);
    this.queue = this.queue.filter((q) => q.stop_id !== agent.stop.stop_id);
    this.events.next({ type: 'finished', data: { stop_id: agent.stop.stop_id, status } });
    this.emitState();
  }

  private schedule(): boolean {
    if (this.paused || !this.capture.connected || !this.router) return false;
    if (this.agents.length >= this.concurrency) return false;
    const candidate = this.queueSorted().find(
      (q) =>
        q.state === 'queued' &&
        this.agents.every(
          (a) => haversine(a.stop.lat, a.stop.lon, q.lat, q.lon) >= 500 && a.stop.name !== q.name,
        ),
    );
    if (!candidate) return false;
    this.queue = this.queue.filter((q) => q !== candidate);
    this.renumber();
    this.startAgent(this.stops.get(candidate.stop_id)!);
    this.emitQueue();
    this.emitState();
    return true;
  }
}

function ok(body: unknown): MockResponse {
  return { status: 200, body };
}

function fail(status: number, detail: string): MockResponse {
  return { status, body: { detail } };
}
