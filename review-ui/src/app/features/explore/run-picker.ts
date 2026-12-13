import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
} from '@angular/core';
import { LucideChevronDown, LucideChevronLeft, LucideChevronRight } from '@lucide/angular';
import { ApiError } from '../../core/api/api-error';
import { ExplorationSummary } from '../../core/api/api.types';
import { StateMessage } from '../../shared/state-message/state-message';
import { RunList } from './run-list';

export interface VersionOption {
  version: string;
  label: string;
  runs: number;
}

@Component({
  selector: 'app-run-picker',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideChevronDown, LucideChevronLeft, LucideChevronRight, RunList, StateMessage],
  host: {
    '(document:click)': 'onDocumentClick($event)',
    '(document:keydown.escape)': 'open.set(false)',
  },
  templateUrl: './run-picker.html',
  styleUrl: './run-picker.scss',
})
export class RunPicker {
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  readonly runs = input.required<ExplorationSummary[]>();
  readonly total = input(0);
  readonly selectedId = input<string | null>(null);
  readonly harness = input<string | null>(null);
  readonly versions = input<VersionOption[]>([]);
  readonly loading = input(false);
  readonly error = input<ApiError | null>(null);

  readonly harnessChange = output<string>();
  readonly step = output<1 | -1>();
  readonly retry = output<void>();

  protected readonly open = signal(false);
  protected readonly liveCount = computed(() => this.runs().filter((r) => r.live).length);
  protected readonly position = computed(() => {
    const i = this.runs().findIndex((r) => r.run_id === this.selectedId());
    return i < 0 ? null : `${i + 1} / ${this.runs().length}`;
  });

  constructor() {
    effect(() => {
      this.selectedId();
      untracked(() => this.open.set(false));
    });
  }

  protected onDocumentClick(event: MouseEvent): void {
    if (this.open() && !this.host.nativeElement.contains(event.target as Node))
      this.open.set(false);
  }
}
