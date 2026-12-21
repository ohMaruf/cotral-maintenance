import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { CliStatus } from '../../core/api.types';
import { DashboardStore } from '../../core/dashboard.store';
import { cliStatus, routerState, settingsView } from '../../core/testing';
import { SetupWizard } from './setup-wizard';

describe('SetupWizard', () => {
  let fixture: ComponentFixture<SetupWizard>;
  let http: HttpTestingController;
  const el = () => fixture.nativeElement as HTMLElement;

  const create = async (statuses: CliStatus[] = [cliStatus('claude-code')]) => {
    fixture = TestBed.createComponent(SetupWizard);
    fixture.componentRef.setInput('view', settingsView());
    fixture.detectChanges();
    http.expectOne((r) => r.url === '/api/settings/clis').flush(statuses);
    await fixture.whenStable();
    fixture.detectChanges();
  };

  const submit = () => {
    el().querySelector('form')!.dispatchEvent(new Event('submit'));
    fixture.detectChanges();
  };
  const click = (text: string) => {
    Array.from(el().querySelectorAll<HTMLButtonElement>('button'))
      .find((b) => b.textContent!.trim().startsWith(text))!
      .click();
    fixture.detectChanges();
  };
  const heading = () => el().querySelector('h2')!.textContent!.trim();

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.match((r) => r.url === '/api/settings/clis').forEach((r) => r.flush([]));
    http.verify();
  });

  it('walks the five steps with Next and Back', async () => {
    await create();
    expect(heading()).toBe('Choose your AI');
    expect(el().querySelector('[aria-current="step"]')?.textContent).toContain('Your AI');
    expect(el().textContent).not.toContain('Back');
    click('Next');
    expect(heading()).toBe('Choose the models');
    click('Next');
    expect(heading()).toBe('Choose the turns per stop');
    click('Next');
    expect(heading()).toBe('Add the Chrome extension');
    click('Next');
    expect(heading()).toBe('Check and start');
    expect(el().textContent).toContain('Save and start');
    click('Back');
    expect(heading()).toBe('Add the Chrome extension');
  });

  it('submits with Enter to go forward, and lets earlier steps be reopened', async () => {
    await create();
    submit();
    expect(heading()).toBe('Choose the models');
    el().querySelector<HTMLButtonElement>('nav button')!.click();
    fixture.detectChanges();
    expect(heading()).toBe('Choose your AI');
  });

  it('preselects the service that is ready', async () => {
    await create([
      cliStatus('claude-code', { installed: false, logged_in: null }),
      cliStatus('codex'),
    ]);
    expect(
      el().querySelector<HTMLInputElement>('input[name="service"][value="codex"]')!.checked,
    ).toBe(true);
    click('Next');
    expect(
      el().querySelector<HTMLInputElement>('input[name="scorer-model"][value="gpt-6.1-terra"]')!
        .checked,
    ).toBe(true);
  });

  it('warns but does not block when the chosen app is not ready', async () => {
    await create([cliStatus('claude-code', { logged_in: false })]);
    expect(el().textContent).toContain('Claude Code is not ready yet');
    click('Next');
    expect(heading()).toBe('Choose the models');
  });

  it('reviews the choices and saves them', async () => {
    await create();
    click('Next');
    el().querySelector<HTMLInputElement>('input[name="scorer-model"][value="opus"]')!.click();
    fixture.detectChanges();
    click('Next');
    click('Next');
    click('Next');
    expect(el().querySelector('.review')!.textContent).toContain('Claude Opus');
    expect(el().querySelector('.review')!.textContent).toContain('Not recommended');
    expect(el().querySelector('.review')!.textContent).toContain('~220 m');
    submit();
    const req = http.expectOne((r) => r.method === 'PUT');
    expect(req.request.body).toEqual({
      cli: 'claude-code',
      explorer_model: 'haiku',
      scorer_model: 'opus',
      max_turns: 10,
    });
    req.flush(settingsView({ configured: true }));
    await fixture.whenStable();
  });

  describe('extension step', () => {
    const open = async () => {
      await create();
      click('Next');
      click('Next');
      click('Next');
    };
    const status = () => el().querySelector('.link')!.textContent!;

    it('shows the instructions and the folder', async () => {
      await open();
      expect(heading()).toBe('Add the Chrome extension');
      expect(el().textContent).toContain('chrome://extensions');
      expect(el().textContent).toContain('Developer mode');
      expect(el().textContent).toContain('Load unpacked');
      expect(el().textContent).toContain(settingsView().extension_dir);
    });

    it('copies the folder to the clipboard', async () => {
      const writeText = vi.fn().mockResolvedValue(undefined);
      vi.stubGlobal('navigator', { clipboard: { writeText } });
      await open();
      click('Copy');
      await fixture.whenStable();
      fixture.detectChanges();
      expect(writeText).toHaveBeenCalledWith(settingsView().extension_dir);
      expect(el().textContent).toContain('Copied');
      vi.unstubAllGlobals();
    });

    it('switches from waiting to connected by itself', async () => {
      const store = TestBed.inject(DashboardStore);
      store.state.set(routerState({ capture: { connected: false, slots: 0 } }));
      await open();
      expect(status()).toContain('Waiting for the extension');
      expect(el().textContent).toContain('finish this later');
      store.state.set(routerState({ capture: { connected: true, slots: 4 } }));
      fixture.detectChanges();
      expect(status()).toContain('Connected');
      expect(el().textContent).not.toContain('finish this later');
    });

    it('stays neutral when the dashboard cannot explore', async () => {
      TestBed.inject(DashboardStore).state.set(routerState({ capture: null }));
      await open();
      expect(status()).toContain('only be checked while the dashboard can explore');
    });

    it('does not block Next', async () => {
      TestBed.inject(DashboardStore).state.set(
        routerState({ capture: { connected: false, slots: 0 } }),
      );
      await open();
      click('Next');
      expect(heading()).toBe('Check and start');
    });
  });

  it('shows the 422 message on the review step', async () => {
    await create();
    click('Next');
    click('Next');
    click('Next');
    click('Next');
    submit();
    http
      .expectOne((r) => r.method === 'PUT')
      .flush({ detail: 'No.' }, { status: 422, statusText: 'x' });
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect(el().querySelector('[role="alert"]')?.textContent).toContain('No.');
  });
});
