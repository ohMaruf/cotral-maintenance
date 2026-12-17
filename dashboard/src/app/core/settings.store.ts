import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { ApiService, errorMessage } from './api.service';
import { AgentSettings, CliStatus, SettingsView } from './api.types';
import { ToastService } from './toast.service';

export function saveErrorMessage(error: unknown): string {
  if (error instanceof HttpErrorResponse && error.status === 422) {
    const detail = (error.error as { detail?: unknown } | null)?.detail;
    if (typeof detail === 'string') return detail;
    return 'Some of these choices are not valid. Please check them and try again.';
  }
  return errorMessage(error);
}

@Injectable({ providedIn: 'root' })
export class SettingsStore {
  private readonly api = inject(ApiService);
  private readonly toasts = inject(ToastService);
  private loading = false;

  readonly view = signal<SettingsView | null>(null);
  readonly failed = signal(false);
  readonly clis = signal<CliStatus[] | null>(null);
  readonly checking = signal(false);

  readonly ready = computed(() => this.view() !== null || this.failed());
  readonly needsSetup = computed(() => this.view()?.configured === false);

  load(): void {
    if (this.loading) return;
    this.loading = true;
    if (this.view() === null) this.failed.set(false);
    this.api.settings().subscribe({
      next: (view) => {
        this.view.set(view);
        this.failed.set(false);
        this.loading = false;
      },
      error: (error) => {
        this.failed.set(this.view() === null);
        this.loading = false;
        this.toasts.error(errorMessage(error));
      },
    });
  }

  async checkClis(refresh: boolean): Promise<void> {
    this.checking.set(true);
    try {
      this.clis.set(await firstValueFrom(this.api.cliStatus(refresh)));
    } catch (error) {
      this.toasts.error(errorMessage(error));
    } finally {
      this.checking.set(false);
    }
  }

  async save(settings: AgentSettings): Promise<string | null> {
    try {
      this.view.set(await firstValueFrom(this.api.saveSettings(settings)));
      return null;
    } catch (error) {
      return saveErrorMessage(error);
    }
  }
}
