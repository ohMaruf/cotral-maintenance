import { ChangeDetectionStrategy, Component, input, output, signal } from '@angular/core';
import { LucideChevronRight } from '@lucide/angular';
import { AgentEvent } from '../../core/api.types';

@Component({
  selector: 'app-timeline',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideChevronRight],
  template: `
    <ol>
      @for (e of events(); track $index) {
        <li [class]="e.kind">
          <button
            type="button"
            class="head"
            [attr.aria-expanded]="e.detail ? isOpen($index) : null"
            [disabled]="!e.detail"
            (click)="toggle($index)"
          >
            <svg
              lucideChevronRight
              size="14"
              class="caret"
              [class.open]="isOpen($index)"
              aria-hidden="true"
            ></svg>
            <span class="turn mono muted">{{ e.turn ?? '' }}</span>
            <span class="title">{{ e.title }}</span>
          </button>
          @if (e.photos.length > 0) {
            <span class="chips">
              @for (n of e.photos; track n) {
                <button
                  type="button"
                  class="chip mono"
                  [attr.aria-label]="'Open photo ' + n"
                  (click)="photo.emit(n)"
                >
                  {{ n }}
                </button>
              }
            </span>
          }
          @if (e.detail && isOpen($index)) {
            <pre class="detail">{{ e.detail }}</pre>
          }
        </li>
      } @empty {
        <li class="none muted">No events yet.</li>
      }
    </ol>
  `,
  styleUrl: './timeline.scss',
})
export class Timeline {
  readonly events = input.required<AgentEvent[]>();
  readonly photo = output<number>();
  private readonly opened = signal<ReadonlySet<number>>(new Set());

  protected isOpen(i: number): boolean {
    return this.opened().has(i);
  }

  protected toggle(i: number): void {
    this.opened.update((s) => {
      const next = new Set(s);
      if (next.has(i)) next.delete(i);
      else next.add(i);
      return next;
    });
  }
}
