import { CdkDrag, CdkDragDrop, CdkDragHandle, CdkDropList } from '@angular/cdk/drag-drop';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import {
  LucideArrowUpToLine,
  LucideGripVertical,
  LucidePlus,
  LucideRotateCw,
  LucideTrash2,
} from '@lucide/angular';
import { QueueItem } from '../../core/api.types';
import { DashboardStore } from '../../core/dashboard.store';
import { haversine, meters } from '../../core/format';
import { UiService } from '../../core/ui.service';

export interface Hint {
  text: string;
  blocked: boolean;
}

export function spacingHint(
  item: QueueItem,
  running: { stop_id: string; name: string; lat: number; lon: number }[],
): Hint | null {
  let best: { id: string; distance: number; sameName: boolean } | null = null;
  for (const r of running) {
    const distance = haversine(item.lat, item.lon, r.lat, r.lon);
    const sameName = r.name === item.name;
    if (!best || distance < best.distance) best = { id: r.stop_id, distance, sameName };
    if (sameName) return { text: `same name as ${r.stop_id}`, blocked: true };
  }
  if (!best) return null;
  return {
    text: `${meters(best.distance)} from ${best.id}`,
    blocked: best.distance < 500,
  };
}

@Component({
  selector: 'app-queue-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    CdkDropList,
    CdkDrag,
    CdkDragHandle,
    RouterLink,
    LucideArrowUpToLine,
    LucideGripVertical,
    LucidePlus,
    LucideRotateCw,
    LucideTrash2,
  ],
  templateUrl: './queue-panel.html',
  styleUrl: './queue-panel.scss',
})
export class QueuePanel {
  protected readonly store = inject(DashboardStore);
  protected readonly ui = inject(UiService);
  protected readonly selected = signal<ReadonlySet<string>>(new Set());
  protected readonly queued = this.store.queued;
  protected readonly problems = this.store.problems;
  protected readonly selectedCount = computed(
    () => this.queued().filter((i) => this.selected().has(i.stop_id)).length,
  );
  protected readonly allSelected = computed(
    () => this.queued().length > 0 && this.selectedCount() === this.queued().length,
  );
  protected readonly problemIds = computed(() => this.problems().map((i) => i.stop_id));
  protected readonly hints = computed(() => {
    const running = this.store.running();
    const map = new Map<string, Hint | null>();
    for (const item of this.queued()) map.set(item.stop_id, spacingHint(item, running));
    return map;
  });

  protected toggle(id: string): void {
    this.selected.update((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  protected toggleAll(): void {
    this.selected.set(
      this.allSelected() ? new Set() : new Set(this.queued().map((i) => i.stop_id)),
    );
  }

  protected drop(event: CdkDragDrop<QueueItem[]>): void {
    if (event.previousIndex === event.currentIndex) return;
    this.move(event.previousIndex, event.currentIndex);
  }

  protected move(from: number, to: number): void {
    const ids = this.queued().map((i) => i.stop_id);
    if (to < 0 || to >= ids.length) return;
    const [id] = ids.splice(from, 1);
    ids.splice(to, 0, id);
    void this.store.reorder(ids);
  }

  protected handleKey(event: KeyboardEvent, index: number): void {
    if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      event.preventDefault();
      const to = index + (event.key === 'ArrowUp' ? -1 : 1);
      this.move(index, to);
      queueMicrotask(() => {
        const handles = document.querySelectorAll<HTMLElement>('.queue .handle');
        handles[Math.max(0, Math.min(handles.length - 1, to))]?.focus();
      });
    }
  }

  protected async removeSelected(): Promise<void> {
    const ids = [...this.selected()];
    this.selected.set(new Set());
    await this.store.remove(ids);
  }

  protected async toTop(): Promise<void> {
    await this.store.moveToTop([...this.selected()]);
  }

  protected removeOne(id: string): void {
    this.selected.update((s) => {
      const next = new Set(s);
      next.delete(id);
      return next;
    });
    void this.store.remove([id]);
  }
}
