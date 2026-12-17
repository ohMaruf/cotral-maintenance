import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import {
  LucideEye,
  LucideFileSpreadsheet,
  LucideLoaderCircle,
  LucideMinus,
  LucideOctagonAlert,
  LucidePause,
  LucidePlay,
  LucidePlus,
  LucideSettings,
  LucideUnplug,
  LucidePlugZap,
} from '@lucide/angular';
import { ApiService, errorMessage } from '../../core/api.service';
import { DashboardStore } from '../../core/dashboard.store';
import { ToastService } from '../../core/toast.service';
import { UiService } from '../../core/ui.service';

@Component({
  selector: 'app-topbar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    LucideEye,
    LucideFileSpreadsheet,
    LucideLoaderCircle,
    LucideMinus,
    LucideOctagonAlert,
    LucidePause,
    LucidePlay,
    LucidePlus,
    LucideSettings,
    LucideUnplug,
    LucidePlugZap,
  ],
  templateUrl: './topbar.html',
  styleUrl: './topbar.scss',
})
export class Topbar {
  private readonly api = inject(ApiService);
  private readonly toasts = inject(ToastService);
  protected readonly store = inject(DashboardStore);
  protected readonly exporting = signal(false);
  protected readonly ui = inject(UiService);
  protected readonly state = this.store.state;
  protected readonly blocked = computed(() => {
    const capture = this.state()?.capture;
    return capture !== null && capture !== undefined && !capture.connected;
  });

  protected step(delta: number): void {
    const s = this.state();
    if (s) void this.store.setConcurrency(s.concurrency + delta);
  }

  protected async export(): Promise<void> {
    if (this.exporting()) return;
    this.exporting.set(true);
    try {
      const response = await firstValueFrom(this.api.exportExcel());
      const name = /filename="?([^";]+)"?/.exec(
        response.headers.get('content-disposition') ?? '',
      )?.[1];
      const url = URL.createObjectURL(response.body as Blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = name ?? 'results.xlsx';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (error) {
      this.toasts.error(`The Excel file could not be made. ${errorMessage(error)}`);
    } finally {
      this.exporting.set(false);
    }
  }
}
