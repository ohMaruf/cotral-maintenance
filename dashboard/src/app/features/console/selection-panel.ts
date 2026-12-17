import {
  CdkFixedSizeVirtualScroll,
  CdkVirtualForOf,
  CdkVirtualScrollViewport,
} from '@angular/cdk/scrolling';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { LucideLoaderCircle, LucideX } from '@lucide/angular';
import { AddReport } from '../../core/api.types';
import { DashboardStore } from '../../core/dashboard.store';
import { breakdownText, expandTwins, needsConfirm, plan, twinIndex } from '../../core/selection';
import { SelectionService } from '../../core/selection.service';
import { MapStop } from '../../core/stop-state';
import { AddReportView, mergeReports } from '../../shared/add-report';
import { StatusBadge } from '../../shared/status-badge';

@Component({
  selector: 'app-selection-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    AddReportView,
    CdkFixedSizeVirtualScroll,
    CdkVirtualForOf,
    CdkVirtualScrollViewport,
    FormsModule,
    LucideLoaderCircle,
    LucideX,
    RouterLink,
    StatusBadge,
  ],
  templateUrl: './selection-panel.html',
  styleUrl: './selection-panel.scss',
})
export class SelectionPanel {
  protected readonly store = inject(DashboardStore);
  protected readonly selection = inject(SelectionService);

  protected readonly reexplore = signal(false);
  protected readonly confirming = signal(false);
  protected readonly busy = signal(false);
  protected readonly removing = signal(false);
  protected readonly report = signal<AddReport | null>(null);

  protected readonly selected = computed<MapStop[]>(() => {
    const byId = this.store.stopsById();
    const out: MapStop[] = [];
    for (const id of this.selection.ids()) {
      const s = byId.get(id);
      if (s) out.push(s);
    }
    return out;
  });
  private readonly byName = computed(() => twinIndex(this.store.mapStops()));
  protected readonly twinCandidates = computed(() => expandTwins(this.selected(), this.byName()));
  protected readonly twins = computed(() =>
    this.selection.includeTwins() ? this.twinCandidates() : [],
  );
  protected readonly summary = computed(() => breakdownText(this.selected()));
  protected readonly plan = computed(() => plan(this.selected(), this.twins()));
  protected readonly sendCount = computed(
    () => this.plan().add.length + (this.reexplore() ? this.plan().reexplore.length : 0),
  );
  protected readonly canAdd = computed(() => this.sendCount() > 0);
  protected readonly addLabel = computed(() => {
    const p = this.plan();
    const parts: string[] = [];
    if (p.add.length) parts.push(`Add ${p.add.length} not explored to queue`);
    if (this.reexplore() && p.reexplore.length)
      parts.push(
        p.add.length ? `and re-explore ${p.reexplore.length}` : `Re-explore ${p.reexplore.length}`,
      );
    return parts.join(' ') || 'Nothing to add';
  });
  protected readonly names = computed(
    () => new Map(this.store.mapStops().map((s) => [s.id, s.name] as const)),
  );
  protected readonly visible = computed(
    () => this.selection.ids().size > 0 || this.report() !== null,
  );

  protected trackId(_: number, stop: MapStop): string {
    return stop.id;
  }

  protected addClick(): void {
    if (!this.canAdd() || this.busy()) return;
    if (needsConfirm(this.sendCount()) && !this.confirming()) {
      this.confirming.set(true);
      return;
    }
    void this.run();
  }

  protected async run(): Promise<void> {
    this.confirming.set(false);
    this.busy.set(true);
    const p = this.plan();
    let merged: AddReport | null = null;
    const part = (r: AddReport | null) => {
      if (r) merged = merged ? mergeReports(merged, r) : r;
    };
    if (p.add.length) part(await this.store.add(p.add.join('\n'), false));
    if (this.reexplore() && p.reexplore.length)
      part(await this.store.add(p.reexplore.join('\n'), true));
    this.busy.set(false);
    if (merged) this.report.set(merged);
  }

  protected async removeQueued(): Promise<void> {
    this.busy.set(true);
    this.removing.set(true);
    await this.store.remove(this.plan().remove);
    this.removing.set(false);
    this.busy.set(false);
  }

  protected clear(): void {
    this.selection.clear();
    this.report.set(null);
    this.confirming.set(false);
  }
}
