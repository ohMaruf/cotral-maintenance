import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { Router } from '@angular/router';
import { LucideLoaderCircle } from '@lucide/angular';
import { AddReport } from '../../core/api.types';
import { DashboardStore } from '../../core/dashboard.store';
import { ACTION_LABEL, StopAction, actionsFor, reportSummary, twinOf } from '../../core/stop-state';
import { StatusBadge } from '../../shared/status-badge';

type CancelStep = 'idle' | 'choose' | 'confirm';

@Component({
  selector: 'app-stop-popup',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideLoaderCircle, StatusBadge],
  host: { '(keydown.escape)': 'closed.emit()' },
  templateUrl: './stop-popup.html',
  styleUrl: './stop-popup.scss',
})
export class StopPopup {
  private readonly store = inject(DashboardStore);
  private readonly router = inject(Router);

  readonly stopId = input.required<string>();
  readonly closed = output<void>();

  protected readonly label = ACTION_LABEL;
  protected readonly busy = signal(false);
  protected readonly pending = signal<StopAction | null>(null);
  protected readonly message = signal<string | null>(null);
  protected readonly step = signal<CancelStep>('idle');
  protected readonly requeue = signal(false);

  protected readonly stop = computed(() => this.store.stopsById().get(this.stopId()) ?? null);
  protected readonly twin = computed(() => {
    const s = this.stop();
    return s ? twinOf(s, this.store.mapStops()) : null;
  });
  protected readonly actions = computed(() => {
    const s = this.stop();
    return s ? actionsFor(s.state, this.store.controllable(), this.twin()) : [];
  });

  protected async run(action: StopAction): Promise<void> {
    const s = this.stop();
    if (!s) return;
    const twin = this.twin();
    this.message.set(null);
    if (action !== 'open' && action !== 'cancel') this.pending.set(action);
    switch (action) {
      case 'open':
        void this.router.navigate(['/stops', s.id]);
        this.closed.emit();
        return;
      case 'cancel':
        this.step.set('choose');
        return;
      case 'add':
        return this.add(s.id, false);
      case 'reexplore':
        return this.add(s.id, true);
      case 'add_both':
        return this.add(twin ? `${s.id}\n${twin.id}` : s.id, false);
      case 'add_twin':
        return twin ? this.add(twin.id, false) : undefined;
      case 'move_top':
        return this.work(() => this.store.moveToTop([s.id]));
      case 'remove':
        return this.work(() => this.store.remove([s.id]));
      case 'retry':
        return this.work(() => this.store.retry([s.id]));
    }
  }

  protected choose(requeue: boolean): void {
    this.requeue.set(requeue);
    this.step.set('confirm');
  }

  protected async confirm(): Promise<void> {
    const s = this.stop();
    this.step.set('idle');
    if (s) await this.work(() => this.store.cancel(s.id, this.requeue()));
  }

  private async add(text: string, again: boolean): Promise<void> {
    this.busy.set(true);
    const report: AddReport | null = await this.store.add(text, again);
    this.busy.set(false);
    this.pending.set(null);
    if (report) this.message.set(reportSummary(report));
  }

  private async work(call: () => Promise<unknown>): Promise<void> {
    this.busy.set(true);
    await call();
    this.busy.set(false);
    this.pending.set(null);
  }
}
