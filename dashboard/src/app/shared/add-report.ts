import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { AddReport } from '../core/api.types';

interface ReportGroup {
  key: keyof AddReport;
  label: string;
  tone: string;
}

export const REPORT_GROUPS: ReportGroup[] = [
  { key: 'queued', label: 'Queued', tone: 'queued' },
  { key: 'already_queued', label: 'Already queued', tone: '' },
  { key: 'explored', label: 'Already explored, not queued', tone: 'not_found' },
  { key: 'unknown', label: 'Unknown stop ids', tone: 'error' },
  { key: 'not_ingested', label: 'Not ingested, no start position', tone: 'error' },
];

export function mergeReports(a: AddReport, b: AddReport): AddReport {
  return {
    queued: [...a.queued, ...b.queued],
    unknown: [...a.unknown, ...b.unknown],
    explored: [...a.explored, ...b.explored],
    already_queued: [...a.already_queued, ...b.already_queued],
    not_ingested: [...a.not_ingested, ...b.not_ingested],
  };
}

@Component({
  selector: 'app-add-report',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <p class="summary">{{ total() }} stop ids checked.</p>
    @for (g of groups; track g.key) {
      @if (report()[g.key].length > 0) {
        <section class="group">
          <h3>
            <span class="badge" [class]="'badge ' + g.tone">{{ report()[g.key].length }}</span>
            {{ g.label }}
          </h3>
          <ul [class.long]="report()[g.key].length > 12">
            @for (id of report()[g.key]; track id) {
              <li>
                <span class="mono">{{ id }}</span>
                <span class="muted">{{ names().get(id) ?? '' }}</span>
              </li>
            }
          </ul>
        </section>
      }
    }
  `,
  styles: `
    :host {
      display: block;
    }
    .summary {
      font-weight: 500;
      margin-bottom: 8px;
    }
    .group {
      margin-bottom: 8px;
    }
    h3 {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 14px;
      margin-bottom: 4px;
    }
    li {
      padding: 2px 0 2px 4px;
      display: flex;
      gap: 10px;
    }
    ul.long {
      max-height: 160px;
      overflow-y: auto;
    }
  `,
})
export class AddReportView {
  readonly report = input.required<AddReport>();
  readonly names = input<ReadonlyMap<string, string>>(new Map());
  protected readonly groups = REPORT_GROUPS;
  protected readonly total = computed(() =>
    REPORT_GROUPS.reduce((n, g) => n + this.report()[g.key].length, 0),
  );
}
