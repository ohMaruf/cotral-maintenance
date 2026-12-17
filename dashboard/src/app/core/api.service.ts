import { HttpClient, HttpErrorResponse, HttpParams, HttpResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import {
  AddReport,
  AgentSettings,
  CliStatus,
  ExploreStatus,
  ExplorationSummary,
  QueueItem,
  ResultRow,
  RouterState,
  RunningStop,
  SettingsView,
  StopDetail,
  StopHit,
  StopRow,
} from './api.types';

export function errorMessage(error: unknown): string {
  if (error instanceof HttpErrorResponse) {
    const detail = (error.error as { detail?: unknown } | null)?.detail;
    if (typeof detail === 'string') return detail;
    if (error.status === 0) return 'The server is not reachable';
    return `${error.status} ${error.statusText}`.trim();
  }
  return error instanceof Error ? error.message : String(error);
}

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  state(): Observable<RouterState> {
    return this.http.get<RouterState>('/api/state');
  }

  queue(): Observable<QueueItem[]> {
    return this.http.get<QueueItem[]>('/api/queue');
  }

  running(): Observable<RunningStop[]> {
    return this.http.get<RunningStop[]>('/api/running');
  }

  explorations(
    options: { status?: ExploreStatus; q?: string; limit?: number } = {},
  ): Observable<ExplorationSummary[]> {
    let params = new HttpParams();
    for (const [key, value] of Object.entries(options)) {
      if (value !== undefined && value !== '') params = params.set(key, String(value));
    }
    return this.http.get<ExplorationSummary[]>('/api/explorations', { params });
  }

  allStops(): Observable<StopRow[]> {
    return this.http.get<StopRow[]>('/api/stops');
  }

  searchStops(q: string): Observable<StopHit[]> {
    return this.http.get<StopHit[]>('/api/stops/search', { params: { q } });
  }

  stop(stopId: string): Observable<StopDetail> {
    return this.http.get<StopDetail>(`/api/stops/${encodeURIComponent(stopId)}`);
  }

  addToQueue(text: string, again: boolean): Observable<AddReport> {
    return this.http.post<AddReport>('/api/queue', { text, again });
  }

  removeFromQueue(stopIds: string[]): Observable<{ removed: number }> {
    return this.http.delete<{ removed: number }>('/api/queue', { body: { stop_ids: stopIds } });
  }

  reorderQueue(stopIds: string[]): Observable<void> {
    return this.http.post<void>('/api/queue/order', { stop_ids: stopIds });
  }

  retry(stopIds: string[]): Observable<{ retried: number }> {
    return this.http.post<{ retried: number }>('/api/queue/retry', { stop_ids: stopIds });
  }

  cancel(stopId: string, requeue: boolean): Observable<void> {
    return this.http.post<void>(`/api/running/${encodeURIComponent(stopId)}/cancel`, { requeue });
  }

  pause(): Observable<RouterState> {
    return this.http.post<RouterState>('/api/control/pause', {});
  }

  resume(): Observable<RouterState> {
    return this.http.post<RouterState>('/api/control/resume', {});
  }

  setConcurrency(concurrency: number): Observable<RouterState> {
    return this.http.put<RouterState>('/api/control/concurrency', { concurrency });
  }

  results(): Observable<ResultRow[]> {
    return this.http.get<ResultRow[]>('/api/results');
  }

  exportExcel(): Observable<HttpResponse<Blob>> {
    return this.http.get('/api/results.xlsx', { responseType: 'blob', observe: 'response' });
  }

  settings(): Observable<SettingsView> {
    return this.http.get<SettingsView>('/api/settings');
  }

  saveSettings(settings: AgentSettings): Observable<SettingsView> {
    return this.http.put<SettingsView>('/api/settings', settings);
  }

  cliStatus(refresh: boolean): Observable<CliStatus[]> {
    return this.http.get<CliStatus[]>('/api/settings/clis', {
      params: { refresh: String(refresh) },
    });
  }
}
