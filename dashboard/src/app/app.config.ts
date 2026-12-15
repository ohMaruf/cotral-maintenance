import { provideHttpClient, withFetch, withInterceptors } from '@angular/common/http';
import {
  ApplicationConfig,
  Provider,
  inject,
  provideBrowserGlobalErrorListeners,
} from '@angular/core';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { provideLucideConfig } from '@lucide/angular';
import { environment } from '../environments/environment';
import { EVENT_SOURCE_FACTORY } from './core/sse.service';
import { MockBackend } from './mock/mock-backend';
import { mockEventSourceFactory, mockInterceptor } from './mock/mock';
import { routes } from './app.routes';

const mockProviders: Provider[] = [
  {
    provide: EVENT_SOURCE_FACTORY,
    useFactory: () => mockEventSourceFactory(inject(MockBackend)),
  },
];

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideHttpClient(withFetch(), withInterceptors(environment.mock ? [mockInterceptor] : [])),
    provideRouter(routes, withComponentInputBinding()),
    provideLucideConfig({ size: 16, strokeWidth: 1.75, color: 'currentColor' }),
    ...(environment.mock ? mockProviders : []),
  ],
};
