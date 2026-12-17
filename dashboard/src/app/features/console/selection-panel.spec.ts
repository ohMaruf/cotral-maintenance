import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { DashboardStore } from '../../core/dashboard.store';
import { SelectionService } from '../../core/selection.service';
import { queueItem, routerState } from '../../core/testing';
import { StopRow } from '../../core/api.types';
import { SelectionPanel } from './selection-panel';

const report = (queued: string[]) => ({
  queued,
  unknown: [],
  explored: [],
  already_queued: [],
  not_ingested: [],
});

describe('SelectionPanel', () => {
  let fixture: ComponentFixture<SelectionPanel>;
  let el: HTMLElement;
  let http: HttpTestingController;
  let store: DashboardStore;
  let selection: SelectionService;

  const rows: StopRow[] = [
    ['u1', 'Uno', 41.4, 12.9],
    ['u2', 'Due', 41.41, 12.9],
    ['e1', 'Explored', 41.42, 12.9],
    ['q1', 'Queued', 41.43, 12.9],
    ['t1', 'Twin', 41.44, 12.9],
    ['t2', 'Twin', 41.44012, 12.9001],
  ];

  const button = (text: string) =>
    [...el.querySelectorAll('button')].find((b) =>
      b.textContent?.includes(text),
    ) as HTMLButtonElement;
  const flush = async () => {
    await fixture.whenStable();
    fixture.detectChanges();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    store = TestBed.inject(DashboardStore);
    selection = TestBed.inject(SelectionService);
    store.state.set(routerState());
    store.stopRows.set(rows);
    store.queue.set([queueItem('q1', 1)]);
    store.explorations.set([
      {
        stop_id: 'e1',
        name: 'Explored',
        status: 'found',
        reason: null,
        lat: null,
        lon: null,
        gtfs_lat: 41.42,
        gtfs_lon: 12.9,
        evidence: null,
        turns: 1,
        seconds: 1,
        finished_at: null,
        photos: 0,
        cover_url: null,
      },
    ]);
    fixture = TestBed.createComponent(SelectionPanel);
    el = fixture.nativeElement;
  });

  it('is hidden until something is selected', () => {
    fixture.detectChanges();
    expect(el.querySelector('.panel')).toBeNull();
  });

  it('shows the breakdown and adds the not explored ones', async () => {
    selection.select(['u1', 'u2', 'e1', 'q1'], 'replace');
    fixture.detectChanges();
    expect(el.querySelector('h2')?.textContent).toBe(
      '4 selected: 2 not explored, 1 found, 1 queued',
    );
    button('Add 2 not explored').click();
    const req = http.expectOne('/api/queue');
    expect(req.request.body).toEqual({ text: 'u1\nu2', again: false });
    req.flush(report(['u1', 'u2']));
    await flush();
    http.expectOne('/api/queue').flush([]);
    await flush();
    expect(el.textContent).toContain('2 stop ids checked');
  });

  it('sends explored stops in a second request when asked to re-explore', async () => {
    selection.select(['u1', 'e1'], 'replace');
    fixture.detectChanges();
    el.querySelector<HTMLInputElement>('.opt input')!.click();
    fixture.detectChanges();
    button('Add 1 not explored').click();
    const first = http.expectOne('/api/queue');
    expect(first.request.body).toEqual({ text: 'u1', again: false });
    first.flush(report(['u1']));
    await flush();
    const pending = http.match('/api/queue');
    pending.find((r) => r.request.method === 'GET')!.flush([]);
    const second = pending.find((r) => r.request.method === 'POST')!;
    expect(second.request.body).toEqual({ text: 'e1', again: true });
    second.flush(report(['e1']));
    await flush();
    http.expectOne('/api/queue').flush([]);
  });

  it('removes the queued ones', async () => {
    selection.select(['u1', 'q1'], 'replace');
    fixture.detectChanges();
    button('Remove 1 from queue').click();
    const req = http.expectOne('/api/queue');
    expect(req.request.method).toBe('DELETE');
    expect(req.request.body).toEqual({ stop_ids: ['q1'] });
    req.flush({ removed: 1 });
    await flush();
  });

  it('includes the other side of a stop on request', () => {
    selection.select(['t1'], 'replace');
    fixture.detectChanges();
    expect(el.textContent).toContain('Include the other side of each stop (1)');
    expect(button('Add 1 not explored')).toBeTruthy();
    el.querySelector<HTMLInputElement>('.opt input')!.click();
    fixture.detectChanges();
    expect(button('Add 2 not explored')).toBeTruthy();
  });

  it('asks for a second click above the batch limit', async () => {
    const many: StopRow[] = Array.from({ length: 60 }, (_, i) => [
      `m${i}`,
      `Many ${i}`,
      41.5 + i * 0.01,
      12.9,
    ]);
    store.stopRows.set([...rows, ...many]);
    selection.select(
      many.map((r) => r[0]),
      'replace',
    );
    fixture.detectChanges();
    button('Add 60 not explored').click();
    fixture.detectChanges();
    http.expectNone('/api/queue');
    expect(el.querySelector('.confirm')?.textContent).toContain('Add 60 stops?');
    expect(el.querySelector('.confirm')?.textContent).toContain('looked up first');
    button('Yes, add 60').click();
    const req = http.expectOne('/api/queue');
    expect((req.request.body as { text: string }).text.split('\n')).toHaveLength(60);
    req.flush(report([]));
    await flush();
    http.expectOne('/api/queue').flush([]);
  });

  it('does not ask for confirmation for small batches', () => {
    selection.select(['u1'], 'replace');
    fixture.detectChanges();
    button('Add 1 not explored').click();
    expect(http.expectOne('/api/queue').request.method).toBe('POST');
  });

  it('hides actions in view-only mode but keeps the list', () => {
    store.state.set(routerState({ router: false }));
    selection.select(['u1'], 'replace');
    fixture.detectChanges();
    expect(el.querySelector('.actions')).toBeNull();
    expect(el.querySelector('.panel')).not.toBeNull();
  });

  it('clears the selection', () => {
    selection.select(['u1'], 'replace');
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('header button')!.click();
    fixture.detectChanges();
    expect(selection.ids().size).toBe(0);
  });
});
