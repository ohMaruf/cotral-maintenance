import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ApiService, errorMessage } from './api.service';
import { settingsView } from './testing';

describe('ApiService', () => {
  let api: ApiService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    api = TestBed.inject(ApiService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('posts the pasted text with the again flag', () => {
    api.addToQueue('f1', true).subscribe();
    const req = http.expectOne('/api/queue');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ text: 'f1', again: true });
    req.flush({});
  });

  it('deletes with the stop ids in the body', () => {
    api.removeFromQueue(['f1', 'f2']).subscribe();
    const req = http.expectOne('/api/queue');
    expect(req.request.method).toBe('DELETE');
    expect(req.request.body).toEqual({ stop_ids: ['f1', 'f2'] });
    req.flush({ removed: 2 });
  });

  it('posts the full order', () => {
    api.reorderQueue(['f2', 'f1']).subscribe();
    const req = http.expectOne('/api/queue/order');
    expect(req.request.body).toEqual({ stop_ids: ['f2', 'f1'] });
    req.flush(null, { status: 204, statusText: 'No Content' });
  });

  it('cancels with the requeue flag and encodes the id', () => {
    api.cancel('f1', true).subscribe();
    const req = http.expectOne('/api/running/f1/cancel');
    expect(req.request.body).toEqual({ requeue: true });
    req.flush(null, { status: 204, statusText: 'No Content' });
  });

  it('sets concurrency with PUT', () => {
    api.setConcurrency(6).subscribe();
    const req = http.expectOne('/api/control/concurrency');
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual({ concurrency: 6 });
    req.flush({});
  });

  it('passes exploration filters as query params and skips empty ones', () => {
    api.explorations({ status: 'found', q: '', limit: 50 }).subscribe();
    const req = http.expectOne((r) => r.url === '/api/explorations');
    expect(req.request.params.get('status')).toBe('found');
    expect(req.request.params.has('q')).toBe(false);
    expect(req.request.params.get('limit')).toBe('50');
    req.flush([]);
  });

  it('reads the detail message from an error', () => {
    const error = new HttpErrorResponse({
      status: 409,
      error: { detail: 'view-only: the router is not running' },
    });
    expect(errorMessage(error)).toBe('view-only: the router is not running');
    expect(errorMessage(new HttpErrorResponse({ status: 0 }))).toBe('The server is not reachable');
  });

  it('reads and saves the settings', () => {
    api.settings().subscribe();
    http.expectOne('/api/settings').flush({});
    const settings = settingsView().current;
    api.saveSettings(settings).subscribe();
    const req = http.expectOne('/api/settings');
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual(settings);
    req.flush({});
  });

  it('asks for a fresh app check only when told to', () => {
    api.cliStatus(true).subscribe();
    http
      .expectOne((r) => r.url === '/api/settings/clis' && r.params.get('refresh') === 'true')
      .flush([]);
    api.cliStatus(false).subscribe();
    http
      .expectOne((r) => r.url === '/api/settings/clis' && r.params.get('refresh') === 'false')
      .flush([]);
  });
});
