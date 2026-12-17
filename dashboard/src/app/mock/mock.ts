import {
  HttpErrorResponse,
  HttpEvent,
  HttpInterceptorFn,
  HttpResponse,
} from '@angular/common/http';
import { inject } from '@angular/core';
import { Observable, delay, of, throwError } from 'rxjs';
import { EventSourceFactory, EventSourceLike } from '../core/sse.service';
import { MockBackend } from './mock-backend';

export const mockInterceptor: HttpInterceptorFn = (req, next) => {
  if (!req.url.startsWith('/api/')) return next(req);
  const backend = inject(MockBackend);
  const [path, search = ''] = req.url.split('?');
  const query = new URLSearchParams(search);
  req.params.keys().forEach((k) => query.set(k, req.params.get(k) ?? ''));
  const response = backend.handle(
    req.method,
    path,
    query,
    (req.body ?? {}) as Record<string, unknown>,
  );
  const wait = response.delay ?? (req.method === 'GET' ? 120 : 700);
  const result: Observable<HttpEvent<unknown>> =
    response.status >= 400
      ? throwError(
          () =>
            new HttpErrorResponse({ status: response.status, error: response.body, url: req.url }),
        )
      : of(new HttpResponse({ status: response.status, body: response.body }));
  return result.pipe(delay(wait));
};

export function mockEventSourceFactory(backend: MockBackend): EventSourceFactory {
  return () => {
    const listeners = new Map<string, ((e: MessageEvent<string>) => void)[]>();
    const source: EventSourceLike = {
      onopen: null,
      onerror: null,
      addEventListener: (type, listener) => {
        listeners.set(type, [...(listeners.get(type) ?? []), listener]);
      },
      close: () => subscription.unsubscribe(),
    };
    const dispatch = (type: string, data: unknown) => {
      const event = { data: JSON.stringify(data) } as MessageEvent<string>;
      listeners.get(type)?.forEach((l) => l(event));
    };
    const subscription = backend.events.subscribe(({ type, data }) => dispatch(type, data));
    setTimeout(() => {
      source.onopen?.(new Event('open'));
      backend.snapshot().forEach(({ type, data }) => dispatch(type, data));
    }, 150);
    return source;
  };
}
