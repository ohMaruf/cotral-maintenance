import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, Subject, firstValueFrom } from 'rxjs';
import { ApiService, errorMessage } from './api.service';
import {
  AddReport,
  ExplorationSummary,
  FinishedEvent,
  QueueItem,
  RouterState,
  RunningStop,
  StopEvent,
  StopRow,
} from './api.types';
import { MapStop, joinStops, sameMapStops } from './stop-state';
import { SseService } from './sse.service';
import { ToastService } from './toast.service';

@Injectable({ providedIn: 'root' })
export class DashboardStore {
  private readonly api = inject(ApiService);
  private readonly sse = inject(SseService);
  private readonly toasts = inject(ToastService);
  private started = false;

  readonly state = signal<RouterState | null>(null);
  readonly queue = signal<QueueItem[]>([]);
  readonly running = signal<RunningStop[]>([]);
  readonly explorations = signal<ExplorationSummary[]>([]);
  readonly pausing = signal(false);
  readonly connection = this.sse.connection;
  readonly stopChanged = new Subject<string>();
  readonly finished = new Subject<FinishedEvent>();

  readonly stopRows = signal<StopRow[]>([]);
  readonly mapStops = computed(
    () => joinStops(this.stopRows(), this.queue(), this.running(), this.explorations()),
    { equal: sameMapStops },
  );
  readonly stopsById = computed(
    () => new Map<string, MapStop>(this.mapStops().map((s) => [s.id, s])),
  );

  readonly queued = computed(() => this.queue().filter((i) => i.state === 'queued'));
  readonly problems = computed(() =>
    this.queue().filter((i) => i.state === 'failed' || i.state === 'cancelled'),
  );
  readonly controllable = computed(() => this.state()?.router === true);
  readonly slots = computed(() => {
    const s = this.state();
    return s ? Math.max(0, s.concurrency - this.running().length) : 0;
  });

  start(): void {
    if (this.started) return;
    this.started = true;
    this.sse.messages.subscribe(({ type, data }) => this.onMessage(type, data));
    this.sse.connect();
    this.load(this.api.state(), (s) => this.state.set(s));
    this.load(this.api.queue(), (q) => this.queue.set(q));
    this.load(this.api.running(), (r) => this.running.set(r));
    this.refreshExplorations();
    this.api.allStops().subscribe({
      next: (rows) => this.stopRows.set(rows),
      error: (error) => {
        if (error?.status !== 404) this.toasts.error(errorMessage(error));
      },
    });
  }

  refreshExplorations(): void {
    this.load(this.api.explorations({ limit: 200 }), (e) => this.explorations.set(e));
  }

  onMessage(type: string, data: unknown): void {
    switch (type) {
      case 'state':
        this.state.set(data as RouterState);
        break;
      case 'queue':
        this.queue.set(data as QueueItem[]);
        break;
      case 'running':
        this.running.set(data as RunningStop[]);
        break;
      case 'reconnected':
        this.refreshExplorations();
        this.stopChanged.next('*');
        break;
      case 'stop':
        this.stopChanged.next((data as StopEvent).stop_id);
        break;
      case 'finished':
        this.finished.next(data as FinishedEvent);
        this.stopChanged.next((data as FinishedEvent).stop_id);
        this.refreshExplorations();
        break;
    }
  }

  async pause(): Promise<void> {
    await this.setPaused(true);
  }

  async resume(): Promise<void> {
    await this.setPaused(false);
  }

  async togglePause(): Promise<void> {
    if (!this.controllable()) return;
    await this.setPaused(!this.state()?.paused);
  }

  private async setPaused(paused: boolean): Promise<void> {
    const before = this.state();
    if (!before || this.pausing()) return;
    this.pausing.set(true);
    this.state.set({ ...before, paused, pause_reason: null });
    const ok = await this.mutate(paused ? this.api.pause() : this.api.resume(), (s) =>
      this.state.set(s),
    );
    if (!ok) this.state.set(before);
    this.pausing.set(false);
  }

  async setConcurrency(value: number): Promise<void> {
    const s = this.state();
    if (!s) return;
    const next = Math.max(1, Math.min(s.max_concurrency, value));
    if (next === s.concurrency) return;
    this.state.set({ ...s, concurrency: next });
    const ok = await this.mutate(this.api.setConcurrency(next), (r) => this.state.set(r));
    if (!ok) this.state.set(s);
  }

  async reorder(orderedQueuedIds: string[]): Promise<void> {
    const before = this.queue();
    const byId = new Map(before.map((i) => [i.stop_id, i]));
    const front = orderedQueuedIds.filter((id) => byId.get(id)?.state === 'queued');
    const frontSet = new Set(front);
    const rest = before.filter((i) => !frontSet.has(i.stop_id));
    const queuedRest = rest.filter((i) => i.state === 'queued');
    const others = rest.filter((i) => i.state !== 'queued');
    const next = [...front.map((id) => byId.get(id)!), ...queuedRest, ...others].map((item, i) => ({
      ...item,
      rank: i + 1,
    }));
    this.queue.set(next);
    const ok = await this.mutate(this.api.reorderQueue(orderedQueuedIds), () => undefined);
    if (!ok) this.queue.set(before);
  }

  async moveToTop(ids: string[]): Promise<void> {
    const wanted = new Set(ids);
    const picked = this.queued()
      .filter((i) => wanted.has(i.stop_id))
      .map((i) => i.stop_id);
    if (picked.length > 0) await this.reorder(picked);
  }

  async remove(ids: string[]): Promise<boolean> {
    const before = this.queue();
    const gone = new Set(ids);
    this.queue.set(before.filter((i) => !gone.has(i.stop_id) || i.state === 'running'));
    const ok = await this.mutate(this.api.removeFromQueue(ids), () => undefined);
    if (!ok) this.queue.set(before);
    return ok;
  }

  async retry(ids: string[]): Promise<boolean> {
    const ok = await this.mutate(this.api.retry(ids), () => undefined);
    if (ok) this.load(this.api.queue(), (q) => this.queue.set(q));
    return ok;
  }

  async cancel(stopId: string, requeue: boolean): Promise<boolean> {
    return this.mutate(this.api.cancel(stopId, requeue), () => undefined);
  }

  async add(text: string, again: boolean): Promise<AddReport | null> {
    try {
      const report = await firstValueFrom(this.api.addToQueue(text, again));
      this.load(this.api.queue(), (q) => this.queue.set(q));
      return report;
    } catch (error) {
      this.toasts.error(errorMessage(error));
      return null;
    }
  }

  private async mutate<T>(call: Observable<T>, apply: (value: T) => void): Promise<boolean> {
    try {
      apply(await firstValueFrom(call));
      return true;
    } catch (error) {
      this.toasts.error(errorMessage(error));
      return false;
    }
  }

  private load<T>(call: Observable<T>, apply: (value: T) => void): void {
    call.subscribe({
      next: apply,
      error: (error) => this.toasts.error(errorMessage(error)),
    });
  }
}
