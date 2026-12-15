import { Injectable, signal } from '@angular/core';
import { LegendKey, SelectMode, applySelection, toggleId } from './selection';

@Injectable({ providedIn: 'root' })
export class SelectionService {
  readonly ids = signal<ReadonlySet<string>>(new Set());
  readonly tool = signal(false);
  readonly includeTwins = signal(false);
  readonly hidden = signal<ReadonlySet<LegendKey>>(new Set());

  select(ids: readonly string[], mode: SelectMode): void {
    this.ids.set(applySelection(this.ids(), ids, mode));
  }

  toggle(id: string): void {
    this.ids.set(toggleId(this.ids(), id));
  }

  remove(id: string): void {
    this.ids.set(applySelection(this.ids(), [id], 'remove'));
  }

  clear(): void {
    this.ids.set(new Set());
  }

  toggleTool(): void {
    this.tool.update((v) => !v);
  }

  toggleHidden(key: LegendKey): void {
    this.hidden.update((h) => toggleId(h as ReadonlySet<string>, key) as Set<LegendKey>);
  }
}
