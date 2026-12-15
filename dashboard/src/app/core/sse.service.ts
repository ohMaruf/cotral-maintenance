import { Injectable, InjectionToken, OnDestroy, inject, signal } from '@angular/core';
import { Subject } from 'rxjs';

export type SseConnection = 'connecting' | 'open' | 'reconnecting';

export interface SseMessage {
  type: string;
  data: unknown;
}

export interface EventSourceLike {
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void): void;
  onopen: ((event: Event) => void) | null;
  onerror: ((event: Event) => void) | null;
  close(): void;
}

export type EventSourceFactory = (url: string) => EventSourceLike;

export const EVENT_SOURCE_FACTORY = new InjectionToken<EventSourceFactory>('EVENT_SOURCE_FACTORY', {
  providedIn: 'root',
  factory: () => (url: string) => new EventSource(url),
});

export const SSE_EVENT_TYPES = ['state', 'queue', 'running', 'stop', 'finished'] as const;
export const SSE_BACKOFF_MS = [500, 1000, 2000, 4000, 8000];

@Injectable({ providedIn: 'root' })
export class SseService implements OnDestroy {
  private readonly factory = inject(EVENT_SOURCE_FACTORY);
  private source: EventSourceLike | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private attempts = 0;
  private stopped = true;

  readonly connection = signal<SseConnection>('connecting');
  readonly reconnects = signal(0);
  readonly messages = new Subject<SseMessage>();

  connect(): void {
    if (!this.stopped) return;
    this.stopped = false;
    this.open();
  }

  disconnect(): void {
    this.stopped = true;
    this.clear();
  }

  ngOnDestroy(): void {
    this.disconnect();
  }

  private open(): void {
    this.connection.set(this.attempts === 0 ? 'connecting' : 'reconnecting');
    const source = this.factory('/api/events');
    this.source = source;
    source.onopen = () => {
      if (this.attempts > 0) {
        this.reconnects.update((n) => n + 1);
        this.messages.next({ type: 'reconnected', data: null });
      }
      this.attempts = 0;
      this.connection.set('open');
    };
    source.onerror = () => {
      this.clear();
      this.connection.set('reconnecting');
      const delay = SSE_BACKOFF_MS[Math.min(this.attempts, SSE_BACKOFF_MS.length - 1)];
      this.attempts += 1;
      this.timer = setTimeout(() => {
        this.timer = null;
        if (!this.stopped) this.open();
      }, delay);
    };
    for (const type of SSE_EVENT_TYPES) {
      source.addEventListener(type, (event) => {
        try {
          this.messages.next({ type, data: JSON.parse(event.data) });
        } catch {
          return;
        }
      });
    }
  }

  private clear(): void {
    this.source?.close();
    this.source = null;
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }
}
