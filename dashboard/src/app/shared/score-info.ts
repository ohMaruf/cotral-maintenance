import { ChangeDetectionStrategy, Component } from '@angular/core';
import { LucideInfo } from '@lucide/angular';

let next = 0;

@Component({
  selector: 'app-score-info',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideInfo],
  template: `
    <button
      type="button"
      class="info"
      [attr.popovertarget]="id"
      aria-label="How the condition is scored"
      title="How the condition is scored"
    >
      <svg lucideInfo size="15" aria-hidden="true"></svg>
    </button>
    <div class="pop" popover [id]="id" role="dialog" aria-label="How the condition is scored">
      <p class="lead">
        The scores rate the <strong>quality</strong> of what is at the stop, as the AI sees it in
        the Street View photos. A low score means the stop needs work sooner.
      </p>
      <dl>
        <dt>Shelter and seating</dt>
        <dd>From 0 (broken, cannot be used) to 4 (good condition). A missing one counts as 0.</dd>
        <dt>Waiting area</dt>
        <dd>
          The pavement or platform: its surface, cleanliness, litter, weeds and room to stand.
        </dd>
        <dt>Accessibility</dt>
        <dd>
          For wheelchairs and prams: a raised kerb or platform, step-free access and no obstacles.
        </dd>
        <dt>Street lamp</dt>
        <dd>A lamp within about 20 m counts as 4, none as 0.</dd>
      </dl>
      <p class="foot">
        The AI answers each on a 0 to 4 scale. The overall score is their average, shown from 0 to
        100.
      </p>
    </div>
  `,
  styles: `
    :host {
      display: inline-flex;
      vertical-align: middle;
    }
    .info {
      display: inline-grid;
      place-items: center;
      width: 24px;
      height: 24px;
      padding: 0;
      border: 0;
      border-radius: 50%;
      background: transparent;
      color: var(--ink-3);
      cursor: pointer;
    }
    .info:hover,
    .info:focus-visible {
      color: var(--ink);
      background: var(--surface-3);
    }
    .pop {
      width: min(380px, calc(100vw - 32px));
      margin: auto;
      padding: 16px 18px;
      border: 1px solid var(--line);
      border-radius: 12px;
      background: var(--surface);
      color: var(--ink-2);
      font-size: 13.5px;
      font-weight: 400;
      line-height: 1.5;
      text-align: left;
      box-shadow: 0 12px 32px rgb(0 0 0 / 0.35);
    }
    .lead {
      margin: 0 0 10px;
      color: var(--ink);
    }
    dl {
      margin: 0;
    }
    dt {
      margin-top: 8px;
      font-weight: 600;
      color: var(--ink);
    }
    dd {
      margin: 2px 0 0;
    }
    .foot {
      margin: 12px 0 0;
      color: var(--ink-3);
      font-size: 12.5px;
    }
  `,
})
export class ScoreInfo {
  protected readonly id = `score-info-${next++}`;
}
