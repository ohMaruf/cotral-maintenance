import { ChangeDetectionStrategy, Component, input } from '@angular/core';

export interface Stat {
  label: string;
  value: string;
  tone?: 'found' | 'bad';
}

@Component({
  selector: 'app-stat-cards',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <dl [attr.aria-label]="label()">
      @for (s of stats(); track s.label) {
        <div class="card">
          <dt>{{ s.label }}</dt>
          <dd [class]="s.tone ?? ''">{{ s.value }}</dd>
        </div>
      }
    </dl>
  `,
  styles: `
    dl {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(80px, 1fr));
      gap: 8px;
      margin: 0;
    }
    .card {
      padding: 8px 12px;
      border: 1px solid var(--line);
      border-radius: var(--radius-lg);
      background: var(--surface);
    }
    dt {
      color: var(--ink-3);
      font-size: 12px;
    }
    dd {
      margin: 0;
      font-family: var(--font-mono);
      font-size: 20px;
      font-weight: 600;
    }
    .found {
      color: var(--found);
    }
    .bad {
      color: var(--error);
    }
  `,
})
export class StatCards {
  readonly stats = input.required<Stat[]>();
  readonly label = input('Summary');
}
