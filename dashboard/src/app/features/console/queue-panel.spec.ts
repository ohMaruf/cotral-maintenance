import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { DashboardStore } from '../../core/dashboard.store';
import { queueItem, routerState, runningStop } from '../../core/testing';
import { QueuePanel, spacingHint } from './queue-panel';

describe('QueuePanel', () => {
  let fixture: ComponentFixture<QueuePanel>;
  let el: HTMLElement;
  let http: HttpTestingController;
  let store: DashboardStore;

  const names = () =>
    [...el.querySelectorAll('.queue .item .who a')].map((a) => a.textContent?.trim());

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    store = TestBed.inject(DashboardStore);
    store.state.set(routerState());
    store.queue.set([
      queueItem('a', 1),
      queueItem('b', 2),
      queueItem('c', 3),
      queueItem('d', 4, { state: 'failed', reason: 'capture failed' }),
    ]);
    fixture = TestBed.createComponent(QueuePanel);
    el = fixture.nativeElement;
    fixture.detectChanges();
  });

  it('lists queued items in rank order and failed ones separately with the reason', () => {
    expect(names()).toEqual(['Stop a', 'Stop b', 'Stop c']);
    expect(el.querySelector('.problems')?.textContent).toContain('capture failed');
  });

  it('moves an item with the keyboard and posts the full new order', () => {
    const handle = el.querySelectorAll<HTMLButtonElement>('.handle')[0];
    handle.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true, cancelable: true }),
    );
    const req = http.expectOne('/api/queue/order');
    expect(req.request.body).toEqual({ stop_ids: ['b', 'a', 'c'] });
    req.flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();
    expect(names()).toEqual(['Stop b', 'Stop a', 'Stop c']);
  });

  it('applies a drop event as a reorder', () => {
    fixture.componentInstance['drop']({ previousIndex: 2, currentIndex: 0 } as never);
    const req = http.expectOne('/api/queue/order');
    expect(req.request.body).toEqual({ stop_ids: ['c', 'a', 'b'] });
    req.flush(null, { status: 204, statusText: 'No Content' });
  });

  it('removes the selection and moves it to the top', () => {
    const boxes = el.querySelectorAll<HTMLInputElement>('.item input[type=checkbox]');
    boxes[2].click();
    fixture.detectChanges();
    expect(el.querySelector('.bulk')?.textContent).toContain('1 selected');
    const bulk = [...el.querySelectorAll<HTMLButtonElement>('.bulk button')];
    bulk.find((b) => b.textContent?.includes('Move to top'))!.click();
    http.expectOne('/api/queue/order').flush(null, { status: 204, statusText: 'No Content' });
    bulk.find((b) => b.textContent?.includes('Remove'))!.click();
    const del = http.expectOne('/api/queue');
    expect(del.request.method).toBe('DELETE');
    expect(del.request.body).toEqual({ stop_ids: ['c'] });
    del.flush({ removed: 1 });
  });

  it('hides reorder controls in view-only mode', () => {
    store.state.set(routerState({ router: false }));
    fixture.detectChanges();
    expect(el.querySelector('.handle')).toBeNull();
  });
});

describe('spacingHint', () => {
  it('flags a queued stop within 500 m of a running one', () => {
    const near = queueItem('q', 1, { lat: 41.4, lon: 12.9 });
    const hint = spacingHint(near, [runningStop('r', { lat: 41.402, lon: 12.9 })]);
    expect(hint?.blocked).toBe(true);
  });

  it('flags the same name as blocked even far away', () => {
    const q = queueItem('q', 1, { name: 'Same', lat: 41.5 });
    expect(spacingHint(q, [runningStop('r', { name: 'Same' })])?.blocked).toBe(true);
  });

  it('is clear when far from everything', () => {
    const q = queueItem('q', 1, { lat: 41.5 });
    expect(spacingHint(q, [runningStop('r')])?.blocked).toBe(false);
  });
});
