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
    fixture.componentRef.setInput('submitLabel', 'Save and start');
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
    expect(radio('explorer-service', 'claude-code').checked).toBe(true);
    expect(radio('explorer-model', 'claude-haiku').checked).toBe(true);
    expect(radio('scorer-model', 'claude-sonnet').checked).toBe(true);
    expect(el().textContent).toContain('Recommended');
  });

  it('moves to the recommended model when the service changes', async () => {
    await create();
    radio('scorer-service', 'codex').click();
    fixture.detectChanges();
    expect(radio('scorer-model', 'gpt-terra').checked).toBe(true);
    expect(el().querySelector('input[name="scorer-model"][value="claude-opus"]')).toBeNull();
  });

  it('tells how to fix an app that is not signed in', async () => {
    await create(settingsView(), [cliStatus('claude-code', { logged_in: false })]);
    expect(el().textContent).toContain('Open Claude Code and sign in.');
  });

  it('warns when the Gemini plan may lack the model', async () => {
    await create(settingsView(), [cliStatus('agy', { models: ['gemini-flash'] })]);
    radio('scorer-service', 'agy').click();
    fixture.detectChanges();
    expect(el().textContent).toContain('plan may not include this model');
  });

  it('checks the apps again on request', async () => {
    await create();
    el().querySelector<HTMLButtonElement>('.head button')!.click();
    const req = http.expectOne((r) => r.url === '/api/settings/clis');
    expect(req.request.params.get('refresh')).toBe('true');
    req.flush([]);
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
    expect(req.request.body.max_turns).toBe(15);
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
