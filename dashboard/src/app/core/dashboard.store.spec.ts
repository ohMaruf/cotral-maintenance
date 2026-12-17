import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { EVENT_SOURCE_FACTORY } from './sse.service';
import { DashboardStore } from './dashboard.store';
import { ToastService } from './toast.service';
import { queueItem, routerState, runningStop, summary } from './testing';

describe('DashboardStore', () => {
  let store: DashboardStore;
  let http: HttpTestingController;
  let toasts: ToastService;

  const flushStart = (queue = [queueItem('a', 1), queueItem('b', 2), queueItem('c', 3)]) => {
    store.start();
    http.expectOne('/api/state').flush(routerState());
    http.expectOne('/api/queue').flush(queue);
    http.expectOne('/api/running').flush([]);
    http.expectOne((r) => r.url === '/api/explorations').flush([]);
    http.expectOne('/api/stops').flush([]);
  };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        {
          provide: EVENT_SOURCE_FACTORY,
          useValue: () => ({
            addEventListener: () => undefined,
            close: () => undefined,
            onopen: null,
            onerror: null,
          }),
        },
      ],
    });
    store = TestBed.inject(DashboardStore);
    http = TestBed.inject(HttpTestingController);
    toasts = TestBed.inject(ToastService);
  });

  afterEach(() => http.verify());

  it('loads state, queue, running and explorations', () => {
    flushStart();
    expect(store.state()?.concurrency).toBe(4);
    expect(store.queued().map((i) => i.stop_id)).toEqual(['a', 'b', 'c']);
  });

  it('applies SSE messages', () => {
    flushStart();
    store.onMessage('running', [runningStop('a')]);
    store.onMessage('queue', [queueItem('x', 1), queueItem('y', 2, { state: 'failed' })]);
    expect(store.running()).toHaveLength(1);
    expect(store.queued().map((i) => i.stop_id)).toEqual(['x']);
    expect(store.problems().map((i) => i.stop_id)).toEqual(['y']);
  });

  it('emits stop changes and refreshes explorations when a stop finishes', () => {
    flushStart();
    const changed: string[] = [];
    store.stopChanged.subscribe((id) => changed.push(id));
    store.onMessage('finished', { stop_id: 'a', status: 'found' });
    http.expectOne((r) => r.url === '/api/explorations').flush([summary('a')]);
    expect(changed).toEqual(['a']);
    expect(store.explorations()).toHaveLength(1);
  });

  it('reorders optimistically and keeps the order on success', async () => {
    flushStart();
    const done = store.reorder(['c', 'a', 'b']);
    expect(store.queued().map((i) => i.stop_id)).toEqual(['c', 'a', 'b']);
    const req = http.expectOne('/api/queue/order');
    expect(req.request.body).toEqual({ stop_ids: ['c', 'a', 'b'] });
    req.flush(null, { status: 204, statusText: 'No Content' });
    await done;
    expect(store.queued().map((i) => i.stop_id)).toEqual(['c', 'a', 'b']);
  });

  it('rolls back a failed reorder and shows the error', async () => {
    flushStart();
    const done = store.reorder(['c', 'a', 'b']);
    http
      .expectOne('/api/queue/order')
      .flush(
        { detail: 'view-only: the router is not running' },
        { status: 409, statusText: 'Conflict' },
      );
    await done;
    expect(store.queued().map((i) => i.stop_id)).toEqual(['a', 'b', 'c']);
    expect(toasts.toasts()[0].text).toBe('view-only: the router is not running');
  });

  it('removes optimistically and rolls back on error', async () => {
    flushStart();
    const done = store.remove(['b']);
    expect(store.queued().map((i) => i.stop_id)).toEqual(['a', 'c']);
    http.expectOne('/api/queue').error(new ProgressEvent('error'), { status: 500 });
    await done;
    expect(store.queued().map((i) => i.stop_id)).toEqual(['a', 'b', 'c']);
    expect(toasts.toasts()).toHaveLength(1);
  });

  it('moves selected items to the top in queue order', async () => {
    flushStart();
    const done = store.moveToTop(['c', 'b']);
    http.expectOne('/api/queue/order').flush(null, { status: 204, statusText: 'No Content' });
    await done;
    expect(store.queued().map((i) => i.stop_id)).toEqual(['b', 'c', 'a']);
  });

  it('clamps and rolls back the concurrency', async () => {
    flushStart();
    const done = store.setConcurrency(99);
    expect(store.state()?.concurrency).toBe(16);
    http
      .expectOne('/api/control/concurrency')
      .flush('x', { status: 500, statusText: 'Server Error' });
    await done;
    expect(store.state()?.concurrency).toBe(4);
  });

  it('does not toggle pause in view-only mode', async () => {
    store.start();
    http.expectOne('/api/state').flush(routerState({ router: false }));
    http.expectOne('/api/queue').flush([]);
    http.expectOne('/api/running').flush([]);
    http.expectOne((r) => r.url === '/api/explorations').flush([]);
    http.expectOne('/api/stops').flush([]);
    await store.togglePause();
    http.expectNone('/api/control/pause');
    expect(store.controllable()).toBe(false);
  });

  it('resumes when paused', async () => {
    flushStart();
    store.state.set(routerState({ paused: true }));
    const done = store.togglePause();
    http.expectOne('/api/control/resume').flush(routerState({ paused: false }));
    await done;
    expect(store.state()?.paused).toBe(false);
  });

  it('shows the pause at once, ignores a second press, and rolls back on failure', async () => {
    flushStart();
    const done = store.togglePause();
    expect(store.state()?.paused).toBe(true);
    expect(store.pausing()).toBe(true);
    await store.togglePause();
    http.expectOne('/api/control/pause').flush('x', { status: 500, statusText: 'Server Error' });
    await done;
    expect(store.state()?.paused).toBe(false);
    expect(store.pausing()).toBe(false);
  });

  it('returns the add report and reloads the queue', async () => {
    flushStart();
    const done = store.add('f1', false);
    http
      .expectOne('/api/queue')
      .flush({ queued: ['f1'], unknown: [], explored: [], already_queued: [], not_ingested: [] });
    const report = await done;
    http.expectOne('/api/queue').flush([]);
    expect(report?.queued).toEqual(['f1']);
  });

  it('shows an error when adding fails', async () => {
    flushStart();
    const done = store.add('f1', false);
    http.expectOne('/api/queue').flush({ detail: 'boom' }, { status: 500, statusText: 'x' });
    expect(await done).toBeNull();
    expect(toasts.toasts()[0].text).toBe('boom');
    expect(HttpErrorResponse).toBeDefined();
  });
});
