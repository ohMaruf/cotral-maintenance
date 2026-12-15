import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { LucideCamera, LucideLayers } from '@lucide/angular';
import { RunningStop } from '../../core/api.types';
import { Clock } from '../../core/clock.service';
import { elapsed, meters } from '../../core/format';

type CancelStep = 'idle' | 'choose' | 'confirm';

@Component({
  selector: 'app-agent-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, LucideCamera, LucideLayers],
  host: { '(keydown.escape)': 'escape()' },
  templateUrl: './agent-card.html',
  styleUrl: './agent-card.scss',
})
export class AgentCard {
  private readonly clock = inject(Clock);

  readonly stop = input.required<RunningStop>();
  readonly nearest = input<{ id: string; distance: number } | null>(null);
  readonly canControl = input(true);
  readonly cancelRequested = output<boolean>();

  protected readonly step = signal<CancelStep>('idle');
  protected readonly requeue = signal(false);
  protected readonly time = computed(() => elapsed(this.stop().started_at, this.clock.now()));
  protected readonly spacing = computed(() => {
    const n = this.nearest();
    return n ? `${meters(n.distance)} from ${n.id}` : null;
  });

  protected choose(requeue: boolean): void {
    this.requeue.set(requeue);
    this.step.set('confirm');
  }

  protected confirm(): void {
    this.cancelRequested.emit(this.requeue());
    this.step.set('idle');
  }

  protected escape(): void {
    this.step.set('idle');
  }
}
