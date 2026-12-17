import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { DashboardStore } from '../../core/dashboard.store';
import { AgentGrid } from './agent-grid';
import { FinishedList } from './finished-list';
import { QueuePanel } from './queue-panel';
import { StopMap } from './stop-map';
import { Stat, StatCards } from '../../shared/stat-cards';
import { Topbar } from './topbar';

@Component({
  selector: 'app-console-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Topbar, AgentGrid, StopMap, QueuePanel, FinishedList, StatCards],
  template: `
    <app-topbar />
    <main>
      <div class="left">
        <app-agent-grid />
        <app-stop-map />
      </div>
      <aside class="right" aria-label="Queue and finished stops">
        <app-queue-panel />
        <app-finished-list />
        <app-stat-cards [stats]="stats()" label="Counts" />
      </aside>
    </main>
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      height: 100dvh;
    }
    main {
      flex: 1;
      min-height: 0;
      display: grid;
      grid-template-columns: minmax(0, 1fr) 400px;
      gap: 12px;
      padding: 12px;
    }
    .left {
      min-width: 0;
      min-height: 0;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 12px;
      padding-right: 2px;
    }
    .right {
      min-height: 0;
      display: grid;
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: minmax(0, 3fr) minmax(0, 2fr) auto;
      gap: 12px;
    }
    @media (max-width: 1000px) {
      :host {
        height: auto;
      }
      main {
        grid-template-columns: 1fr;
      }
      .left {
        overflow: visible;
      }
      .right {
        grid-template-rows: none;
      }
      .right > * {
        max-height: 70vh;
      }
    }
  `,
})
export class ConsolePage {
  private readonly store = inject(DashboardStore);
  protected readonly stats = computed<Stat[]>(() => {
    const c = this.store.state()?.counts;
    return [
      { label: 'Found', value: String(c?.found ?? 0), tone: 'found' },
      { label: 'Not found', value: String(c?.not_found ?? 0) },
      { label: 'In queue', value: String((c?.queued ?? 0) + (c?.running ?? 0)) },
      { label: 'Failed', value: String(c?.failed ?? 0), tone: c?.failed ? 'bad' : undefined },
    ];
  });
}
