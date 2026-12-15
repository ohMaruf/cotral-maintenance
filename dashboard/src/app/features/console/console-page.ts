import { ChangeDetectionStrategy, Component } from '@angular/core';
import { AgentGrid } from './agent-grid';
import { FinishedList } from './finished-list';
import { QueuePanel } from './queue-panel';
import { StopMap } from './stop-map';
import { Topbar } from './topbar';

@Component({
  selector: 'app-console-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Topbar, AgentGrid, StopMap, QueuePanel, FinishedList],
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
      grid-template-rows: minmax(0, 3fr) minmax(0, 2fr);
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
export class ConsolePage {}
