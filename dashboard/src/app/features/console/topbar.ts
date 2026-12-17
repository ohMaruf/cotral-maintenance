import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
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
  LucideTable,
  LucideUnplug,
  LucidePlugZap,
} from '@lucide/angular';
import { ExportService } from '../../core/export.service';
import { DashboardStore } from '../../core/dashboard.store';
import { UiService } from '../../core/ui.service';

@Component({
  selector: 'app-topbar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    RouterLink,
    LucideEye,
    LucideFileSpreadsheet,
    LucideLoaderCircle,
    LucideMinus,
    LucideOctagonAlert,
    LucidePause,
    LucidePlay,
    LucidePlus,
    LucideSettings,
    LucideTable,
    LucideUnplug,
    LucidePlugZap,
  ],
  templateUrl: './topbar.html',
  styleUrl: './topbar.scss',
})
export class Topbar {
  protected readonly exporter = inject(ExportService);
  protected readonly store = inject(DashboardStore);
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
}
