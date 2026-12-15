import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { DashboardStore } from '../../core/dashboard.store';
import { queueItem, routerState } from '../../core/testing';
import { StopPopup } from './stop-popup';

describe('StopPopup', () => {
  let fixture: ComponentFixture<StopPopup>;
  let el: HTMLElement;
  let http: HttpTestingController;
  let store: DashboardStore;

  const buttons = () => [...el.querySelectorAll('button')].map((b) => b.textContent?.trim());

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    store = TestBed.inject(DashboardStore);
    store.state.set(routerState());
    store.stopRows.set([
      ['a', 'Alpha', 41.4, 12.9],
      ['b', 'Alpha', 41.40012, 12.9001],
    ]);
    fixture = TestBed.createComponent(StopPopup);
    el = fixture.nativeElement;
    fixture.componentRef.setInput('stopId', 'a');
    fixture.detectChanges();
  });

  it('offers add actions for an unexplored stop with a free twin', () => {
    expect(buttons()).toEqual(['Add to queue', 'Add both sides', 'Open']);
  });

  it('adds both sides with one request and reports the outcome', async () => {
    el.querySelectorAll('button')[1].click();
    const req = http.expectOne('/api/queue');
    expect(req.request.body).toEqual({ text: 'a\nb', again: false });
    req.flush({
      queued: ['a', 'b'],
      unknown: [],
      explored: [],
      already_queued: [],
      not_ingested: [],
    });
    await fixture.whenStable();
    http.expectOne('/api/queue').flush([]);
    fixture.detectChanges();
    expect(el.textContent).toContain('Queued 2');
  });

  it('follows the stop when its state changes', () => {
    store.queue.set([queueItem('a', 1)]);
    fixture.detectChanges();
    expect(buttons()).toEqual(['Move to top', 'Remove from queue', 'Open']);
  });

  it('shows only Open in view-only mode', () => {
    store.state.set(routerState({ router: false }));
    fixture.detectChanges();
    expect(buttons()).toEqual(['Open']);
  });
});
