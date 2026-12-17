import { ChangeDetectionStrategy, Component, computed, inject, input, model } from '@angular/core';
import {
  LucideCheck,
  LucideCircleAlert,
  LucideCircleCheck,
  LucideLoaderCircle,
  LucideRefreshCw,
} from '@lucide/angular';
import { AgentSettings, CliId, SettingsView } from '../../core/api.types';
import { SettingsStore } from '../../core/settings.store';
import { nextStep, readiness, readinessLabel, withService } from '../../core/settings-text';
import { AiLogo, SERVICE_LOGO } from './ai-logo';

@Component({
  selector: 'app-service-picker',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    AiLogo,
    LucideCheck,
    LucideCircleAlert,
    LucideCircleCheck,
    LucideLoaderCircle,
    LucideRefreshCw,
  ],
  template: `
    <div class="head">
      <button type="button" class="btn small" [disabled]="checking()" (click)="recheck()">
        <svg lucideRefreshCw size="13" aria-hidden="true" [class.spin]="checking()"></svg>
        Check again
      </button>
    </div>
    <fieldset class="choices" aria-label="AI service" aria-live="polite">
      @for (row of rows(); track row.cli.id) {
        <label class="choice">
          <input
            type="radio"
            name="service"
            [value]="row.cli.id"
            [checked]="draft().cli === row.cli.id"
            (change)="choose(row.cli.id)"
          />
          <span class="mark" aria-hidden="true"><svg lucideCheck size="12"></svg></span>
          <span class="name">
            <app-ai-logo [name]="row.logos.service" [size]="26" />
            {{ row.cli.name }}
          </span>
          <span class="via">
            <app-ai-logo [name]="row.logos.app" [size]="16" />
            through {{ row.cli.app }}
          </span>
          <span class="state" [class]="row.state">
            @switch (row.state) {
              @case ('ready') {
                <svg lucideCircleCheck size="15" aria-hidden="true"></svg>
              }
              @case ('checking') {
                <svg lucideLoaderCircle size="15" class="spin" aria-hidden="true"></svg>
              }
              @default {
                <svg lucideCircleAlert size="15" aria-hidden="true"></svg>
              }
            }
            {{ row.label }}
          </span>
          @if (row.step) {
            <span class="sub">{{ row.step }}</span>
          }
        </label>
      }
    </fieldset>
  `,
  styleUrls: ['./choice.scss', './service-picker.scss'],
})
export class ServicePicker {
  private readonly settings = inject(SettingsStore);

  readonly view = input.required<SettingsView>();
  readonly draft = model.required<AgentSettings>();
  protected readonly checking = this.settings.checking;

  protected readonly rows = computed(() => {
    const statuses = this.settings.clis();
    return this.view().clis.map((cli) => {
      const state = readiness(statuses?.find((s) => s.cli === cli.id));
      return {
        cli,
        state,
        label: readinessLabel(state),
        step: nextStep(state, cli),
        logos: SERVICE_LOGO[cli.id],
      };
    });
  });

  constructor() {
    void this.settings.checkClis(false);
  }

  protected choose(cli: CliId): void {
    this.draft.update((d) => withService(this.view(), d, cli));
  }

  protected recheck(): void {
    void this.settings.checkClis(true);
  }
}
