import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { DashboardStore } from '../../core/dashboard.store';
import { haversine } from '../../core/format';
import { AgentCard } from './agent-card';

@Component({
  selector: 'app-agent-grid',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [AgentCard],
  template: `
    <section aria-label="Running agents">
      <div class="grid">
        @for (agent of agents(); track agent.stop_id) {
          <app-agent-card
            [stop]="agent"
            [nearest]="nearest().get(agent.stop_id) ?? null"
            [canControl]="store.controllable()"
            (cancelRequested)="store.cancel(agent.stop_id, $event)"
          />
        }
        @for (slot of idle(); track slot) {
          <div class="idle">
            <span>Idle slot</span>
            <span class="muted">{{ idleHint() }}</span>
          </div>
        }
      </div>
    </section>
  `,
  styles: `
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(235px, 1fr));
      gap: 12px;
    }
    .idle {
      display: flex;
      flex-direction: column;
      gap: 4px;
      align-items: center;
      justify-content: center;
      min-height: 120px;
      padding: 12px;
      border: 1px dashed var(--line-strong);
      border-radius: var(--radius-lg);
      color: var(--ink-3);
      text-align: center;
      font-size: 13px;
    }
  `,
})
export class AgentGrid {
  protected readonly store = inject(DashboardStore);
  protected readonly agents = this.store.running;

  protected readonly idle = computed(() => {
    const count = Math.max(0, (this.store.state()?.concurrency ?? 0) - this.agents().length);
    return Array.from({ length: Math.min(count, 16) }, (_, i) => i);
  });

  protected readonly idleHint = computed(() => {
    const s = this.store.state();
    if (!s) return '';
    if (s.capture && !s.capture.connected) return 'Blocked: no capture extension';
    if (s.paused) return 'Router paused';
    if (this.store.queued().length === 0) return 'Queue is empty';
    return 'Waiting for a queued stop that is 500 m from the running ones';
  });

  protected readonly nearest = computed(() => {
    const list = this.agents();
    const result = new Map<string, { id: string; distance: number }>();
    for (const a of list) {
      let best: { id: string; distance: number } | null = null;
      for (const b of list) {
        if (a === b) continue;
        const distance = haversine(a.lat, a.lon, b.lat, b.lon);
        if (!best || distance < best.distance) best = { id: b.stop_id, distance };
      }
      if (best) result.set(a.stop_id, best);
    }
    return result;
  });
}
