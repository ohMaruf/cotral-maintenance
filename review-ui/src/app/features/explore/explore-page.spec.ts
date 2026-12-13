import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { Exploration } from '../../core/api/api.types';
import { event, exploration, summary } from './explore-testing';
import { ExplorePage } from './explore-page';

function press(key: string): void {
  document.body.dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }),
  );
}

describe('ExplorePage', () => {
  let fixture: ComponentFixture<ExplorePage>;
  let http: HttpTestingController;
  let navigate: ReturnType<typeof vi.spyOn>;
  let el: HTMLElement;

  const runs = [summary('f1'), summary('f2', { outcome: 'no_imagery' })];

  async function settle(): Promise<void> {
    await fixture.whenStable();
    fixture.detectChanges();
  }

  async function open(
    opts: { runId?: string; event?: string; run?: Exploration; runs?: unknown } = {},
  ): Promise<void> {
    fixture = TestBed.createComponent(ExplorePage);
    el = fixture.nativeElement;
    if (opts.runId) fixture.componentRef.setInput('runId', opts.runId);
    if (opts.event) fixture.componentRef.setInput('event', opts.event);
    fixture.detectChanges();
    TestBed.tick();
    await new Promise((r) => setTimeout(r));
    http.expectOne('/api/explorations').flush(opts.runs ?? runs);
    if (opts.runId) {
      http.expectOne(`/api/explorations/${opts.runId}`).flush(opts.run ?? exploration(opts.runId));
    }
    await settle();
  }

  const q = (sel: string) => el.querySelector<HTMLElement>(sel);
  const qa = (sel: string) => [...el.querySelectorAll<HTMLElement>(sel)];
  const focusedSeqs = () =>
    qa('.bubble.focused').map((b) => b.closest<HTMLElement>('.row')!.dataset['seq']);

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    http = TestBed.inject(HttpTestingController);
    navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  it('opens the first run when none is in the URL', async () => {
    await open();
    expect(navigate).toHaveBeenCalledWith(['/explore', 'f1'], { replaceUrl: true });
  });

  it('lists the runs in a drawer that opens from the bar', async () => {
    await open({ runId: 'f2' });
    expect(q('app-run-list')).toBeNull();
    q('.toggle')!.click();
    await settle();
    const items = qa('app-run-list .run');
    expect(items).toHaveLength(2);
    expect(items[1].getAttribute('aria-current')).toBe('true');
    expect(items[1].textContent).toContain('No imagery');
  });

  it('shows the run in the bar with the map, media and conversation around it', async () => {
    await open({ runId: 'f1' });
    expect(q('app-run-header')!.textContent).toContain('Stop f1');
    expect(q('app-map-panel app-geo-map')).not.toBeNull();
    expect(q('app-media-panel .frame img')).not.toBeNull();
    expect(q('app-chat-panel')!.textContent).toContain('begin()');
    expect(q('app-chat-panel input, app-chat-panel textarea')).toBeNull();
  });

  it('renders calls on the AI side and results on the system side', async () => {
    await open({ runId: 'f1' });
    const rows = qa('app-chat-panel .row');
    expect(rows.some((r) => r.classList.contains('ai') && r.textContent?.includes('look('))).toBe(
      true,
    );
    expect(
      rows.some((r) => r.classList.contains('system') && r.textContent?.includes('second line')),
    ).toBe(true);
    expect(qa('.bubble.danger').length).toBeGreaterThan(0);
    expect(q('.bubble.outcome')!.textContent).toContain('Found');
  });

  it('focuses the event in the URL and shows its photo', async () => {
    await open({ runId: 'f1', event: '3' });
    expect(focusedSeqs()).toContain('3');
    expect(q('app-media-panel .caption')!.textContent).toContain('Photo 3');
    expect(q('app-media-panel .thumb[aria-current="true"]')!.dataset['photo']).toBe('3');
  });

  it('keeps the last image on a thought', async () => {
    await open({ runId: 'f1', event: '2' });
    expect(q('app-media-panel .note')).not.toBeNull();
  });

  it('puts the clicked message in the URL', async () => {
    await open({ runId: 'f1' });
    qa('.bubble.thought')[0].click();
    expect(navigate).toHaveBeenCalledWith(['/explore', 'f1'], {
      queryParams: { event: 2 },
      replaceUrl: true,
    });
  });

  it('goes to the message that took a photo when its thumbnail is picked', async () => {
    await open({ runId: 'f1' });
    q('app-media-panel .thumb[data-photo="3"]')!.click();
    expect(navigate).toHaveBeenCalledWith(['/explore', 'f1'], {
      queryParams: { event: 3 },
      replaceUrl: true,
    });
  });

  it('steps events and runs with the keyboard', async () => {
    await open({ runId: 'f1', event: '2' });
    press('ArrowRight');
    expect(navigate).toHaveBeenLastCalledWith(['/explore', 'f1'], {
      queryParams: { event: 3 },
      replaceUrl: true,
    });
    press(']');
    expect(navigate).toHaveBeenLastCalledWith(['/explore', 'f2']);
  });

  it('toggles raw request and response under a message', async () => {
    await open({ runId: 'f1' });
    expect(q('.raw')).toBeNull();
    q('.raw-toggle')!.click();
    await settle();
    expect(q('.raw')!.textContent).toContain('response');
  });

  it('shows a typing indicator for a pending call and follows live runs', async () => {
    const live = exploration('f1', {
      live: true,
      event_list: [
        event(1, { kind: 'begin', raw: { request: {}, response: 'STOP' } }),
        event(2, {
          kind: 'zoom',
          pending: true,
          summary: 'running…',
          raw: { request: { photo: 1 }, response: null },
        }),
      ],
    });
    await open({ runId: 'f1', run: live });
    expect(q('.typing')!.textContent).toContain('running');
    expect(q('.bubble.outcome')).toBeNull();
    expect(q('app-chat-panel .live-mark')).not.toBeNull();
    expect(focusedSeqs()).toContain('2');
  });
});
