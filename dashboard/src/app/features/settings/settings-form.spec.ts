import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { cliStatus, settingsView } from '../../core/testing';
import { SettingsForm } from './settings-form';

describe('SettingsForm', () => {
  let fixture: ComponentFixture<SettingsForm>;
  let http: HttpTestingController;
  const el = () => fixture.nativeElement as HTMLElement;

  const create = async (view = settingsView(), statuses = [cliStatus('claude-code')]) => {
    fixture = TestBed.createComponent(SettingsForm);
    fixture.componentRef.setInput('view', view);
    fixture.detectChanges();
    http.expectOne((r) => r.url === '/api/settings/clis').flush(statuses);
    await fixture.whenStable();
    fixture.detectChanges();
  };

  const radio = (name: string, value: string) =>
    el().querySelector<HTMLInputElement>(`input[name="${name}"][value="${value}"]`)!;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('prefills the current choices and marks the recommended models', async () => {
    await create();
    expect(radio('service', 'claude-code').checked).toBe(true);
    expect(radio('explorer-model', 'haiku').checked).toBe(true);
    expect(radio('scorer-model', 'sonnet').checked).toBe(true);
    expect(el().textContent).toContain('Recommended');
  });

  it('offers the top model of each service tagged as not recommended', async () => {
    await create();
    expect(radio('scorer-model', 'opus')).not.toBeNull();
    expect(el().textContent).toContain('Not recommended');
    expect(el().textContent).toContain('much heavier on your Claude usage limits');
  });

  it('moves both roles to the recommended models when the service changes', async () => {
    await create();
    radio('service', 'codex').click();
    fixture.detectChanges();
    expect(radio('explorer-model', 'gpt-6-luna').checked).toBe(true);
    expect(radio('scorer-model', 'gpt-6.1-terra').checked).toBe(true);
    expect(el().querySelector('input[name="scorer-model"][value="opus"]')).toBeNull();
  });

  it('shows a logo with alt text for each service and app', async () => {
    await create();
    const alts = Array.from(el().querySelectorAll('img')).map((i) => i.alt);
    expect(alts).toEqual(
      expect.arrayContaining([
        'Claude logo',
        'Claude Code logo',
        'ChatGPT logo',
        'Codex logo',
        'Gemini logo',
        'Antigravity logo',
      ]),
    );
  });

  it('tells how to fix an app that is not signed in', async () => {
    await create(settingsView(), [cliStatus('claude-code', { logged_in: false })]);
    expect(el().textContent).toContain('Open Claude Code and sign in.');
  });

  it('warns when the plan may lack the chosen model', async () => {
    await create(settingsView(), [cliStatus('agy', { models: ['gemini-4-hydrogen-low'] })]);
    radio('service', 'agy').click();
    fixture.detectChanges();
    expect(el().textContent).toContain('plan may not include this model');
  });

  it('checks the apps again on request', async () => {
    await create();
    el().querySelector<HTMLButtonElement>('app-service-picker button')!.click();
    const req = http.expectOne((r) => r.url === '/api/settings/clis');
    expect(req.request.params.get('refresh')).toBe('true');
    req.flush([]);
  });

  it('shows the reach of the turns live and the limit', async () => {
    await create();
    const reach = () => el().querySelector('.meters')!.textContent!.trim();
    expect(reach()).toBe('~220 m');
    const range = el().querySelector<HTMLInputElement>('input[type="range"]')!;
    range.value = '5';
    range.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(reach()).toBe('~100 m');
    expect(el().textContent).toContain('Real searches often stop earlier');
    range.value = '30';
    range.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(reach()).toBe('~600 m');
    expect(el().textContent).toContain('more turns will not search any further');
  });

  it('explains live changes and how many stops use older settings', async () => {
    await create(settingsView({ live: true, running_with_other_settings: 2 }));
    expect(el().textContent).toContain('finish with the old settings');
    expect(el().textContent).toContain('2 stops are still using older settings');
  });

  it('saves the draft and announces it', async () => {
    await create();
    let saved = false;
    fixture.componentInstance.saved.subscribe(() => (saved = true));
    const range = el().querySelector<HTMLInputElement>('input[type="range"]')!;
    range.value = '15';
    range.dispatchEvent(new Event('input'));
    el().querySelector('form')!.dispatchEvent(new Event('submit'));
    const req = http.expectOne((r) => r.method === 'PUT');
    expect(req.request.body).toEqual({
      cli: 'claude-code',
      explorer_model: 'haiku',
      scorer_model: 'sonnet',
      max_turns: 15,
    });
    req.flush(settingsView({ configured: true }));
    await fixture.whenStable();
    expect(saved).toBe(true);
  });

  it('shows the 422 message inline', async () => {
    await create();
    el().querySelector('form')!.dispatchEvent(new Event('submit'));
    http
      .expectOne((r) => r.method === 'PUT')
      .flush({ detail: 'Turns must be between 5 and 30.' }, { status: 422, statusText: 'x' });
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el().querySelector('[role="alert"]')?.textContent).toContain('between 5 and 30');
  });
});
