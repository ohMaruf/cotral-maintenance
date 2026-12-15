import { ChangeDetectionStrategy, Component, computed, inject, input, signal } from '@angular/core';
import { LucideChevronDown, LucideChevronUp, LucideLayers } from '@lucide/angular';
import { DashboardStore } from '../../core/dashboard.store';
import { LEGEND_KEYS, LEGEND_LABEL, countByLegend } from '../../core/selection';
import { SelectionService } from '../../core/selection.service';

const KEY = 'dashboard.legend.collapsed';

function load(): boolean {
  try {
    return localStorage.getItem(KEY) === '1';
  } catch {
    return false;
  }
}

function save(value: boolean): void {
  try {
    localStorage.setItem(KEY, value ? '1' : '0');
  } catch {
    return;
  }
}

@Component({
  selector: 'app-map-legend',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideChevronDown, LucideChevronUp, LucideLayers],
  templateUrl: './map-legend.html',
  styleUrl: './map-legend.scss',
})
export class MapLegend {
  private readonly store = inject(DashboardStore);
  protected readonly selection = inject(SelectionService);

  readonly clusters = input(0);

  protected readonly collapsed = signal(load());
  protected readonly keys = LEGEND_KEYS;
  protected readonly label = LEGEND_LABEL;
  protected readonly counts = computed(() => ({
    ...countByLegend(this.store.mapStops()),
    cluster: this.clusters(),
  }));
  protected readonly hiddenCount = computed(() => this.selection.hidden().size);

  protected toggleCollapsed(): void {
    this.collapsed.update((v) => !v);
    save(this.collapsed());
  }
}
