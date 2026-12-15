import { TestBed } from '@angular/core/testing';
import { EVENT_SOURCE_FACTORY, EventSourceLike, SseMessage, SseService } from './sse.service';

class FakeSource implements EventSourceLike {
  onopen: ((e: Event) => void) | null = null;
  onerror: ((e: Event) => void) | null = null;
  closed = false;
  private readonly listeners = new Map<string, ((e: MessageEvent<string>) => void)[]>();

  addEventListener(type: string, listener: (e: MessageEvent<string>) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  close(): void {
    this.closed = true;
  }

  emit(type: string, data: string): void {
    this.listeners.get(type)?.forEach((l) => l({ data } as MessageEvent<string>));
  }
}

describe('SseService', () => {
  let sources: FakeSource[];
  let sse: SseService;

  beforeEach(() => {
    vi.useFakeTimers();
    sources = [];
    TestBed.configureTestingModule({
      providers: [
        {
          provide: EVENT_SOURCE_FACTORY,
          useValue: () => {
            const s = new FakeSource();
            sources.push(s);
            return s;
          },
        },
      ],
    });
    sse = TestBed.inject(SseService);
  });

  afterEach(() => {
    sse.disconnect();
    vi.useRealTimers();
  });

  it('is open after the source opens and parses named events', () => {
    const got: SseMessage[] = [];
    sse.messages.subscribe((m) => got.push(m));
    sse.connect();
    expect(sse.connection()).toBe('connecting');
    sources[0].onopen?.(new Event('open'));
    expect(sse.connection()).toBe('open');
    sources[0].emit('stop', '{"stop_id":"f1"}');
    expect(got).toEqual([{ type: 'stop', data: { stop_id: 'f1' } }]);
  });

  it('ignores malformed payloads', () => {
    const got: SseMessage[] = [];
    sse.messages.subscribe((m) => got.push(m));
    sse.connect();
    sources[0].emit('state', 'not json');
    expect(got).toEqual([]);
  });

  it('reconnects with backoff after an error and announces it', () => {
    const got: SseMessage[] = [];
    sse.messages.subscribe((m) => got.push(m));
    sse.connect();
    sources[0].onopen?.(new Event('open'));
    sources[0].onerror?.(new Event('error'));
    expect(sse.connection()).toBe('reconnecting');
    expect(sources[0].closed).toBe(true);
    expect(sources).toHaveLength(1);
    vi.advanceTimersByTime(500);
    expect(sources).toHaveLength(2);
    sources[1].onopen?.(new Event('open'));
    expect(sse.connection()).toBe('open');
    expect(got.some((m) => m.type === 'reconnected')).toBe(true);
  });

  it('backs off longer on repeated failures', () => {
    sse.connect();
    sources[0].onerror?.(new Event('error'));
    vi.advanceTimersByTime(500);
    sources[1].onerror?.(new Event('error'));
    vi.advanceTimersByTime(500);
    expect(sources).toHaveLength(2);
    vi.advanceTimersByTime(500);
    expect(sources).toHaveLength(3);
  });

  it('stops reconnecting after disconnect', () => {
    sse.connect();
    sources[0].onerror?.(new Event('error'));
    sse.disconnect();
    vi.advanceTimersByTime(10000);
    expect(sources).toHaveLength(1);
  });
});
