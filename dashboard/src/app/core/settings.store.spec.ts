import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { SettingsStore, saveErrorMessage } from './settings.store';
import { cliStatus, settingsView } from './testing';

describe('SettingsStore', () => {
  let store: SettingsStore;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    store = TestBed.inject(SettingsStore);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('asks for setup until the settings are configured', () => {
    expect(store.ready()).toBe(false);
    store.load();
    http.expectOne('/api/settings').flush(settingsView({ configured: false }));
    expect(store.ready()).toBe(true);
    expect(store.needsSetup()).toBe(true);
  });

  it('lets the app show when the settings cannot be loaded', () => {
    store.load();
    http.expectOne('/api/settings').flush({}, { status: 500, statusText: 'Server Error' });
    expect(store.ready()).toBe(true);
    expect(store.needsSetup()).toBe(false);
  });

  it('keeps the saved view and ends the setup', async () => {
    store.view.set(settingsView({ configured: false }));
    const done = store.save(settingsView().current);
    http.expectOne('/api/settings').flush(settingsView({ configured: true }));
    expect(await done).toBeNull();
    expect(store.needsSetup()).toBe(false);
  });

  it('returns the readable 422 message', async () => {
    const done = store.save(settingsView().current);
    http
      .expectOne('/api/settings')
      .flush({ detail: 'Pick a model.' }, { status: 422, statusText: 'Unprocessable' });
    expect(await done).toBe('Pick a model.');
  });

  it('turns a schema error into plain words', () => {
    const error = new HttpErrorResponse({ status: 422, error: { detail: [{ msg: 'x' }] } });
    expect(saveErrorMessage(error)).toMatch(/not valid/);
  });

  it('stores the app check', async () => {
    const done = store.checkClis(true);
    http.expectOne((r) => r.url === '/api/settings/clis').flush([cliStatus('claude-code')]);
    await done;
    expect(store.clis()).toHaveLength(1);
    expect(store.checking()).toBe(false);
  });
});
