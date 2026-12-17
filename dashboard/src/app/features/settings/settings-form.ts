import {
  ChangeDetectionStrategy,
  Component,
  inject,
  input,
  linkedSignal,
  output,
  signal,
} from '@angular/core';
import { LucideCircleAlert, LucideLoaderCircle } from '@lucide/angular';
import { AgentSettings, SettingsView } from '../../core/api.types';
import { SettingsStore } from '../../core/settings.store';
import { pluralStops } from '../../core/settings-text';
import { ModelPicker } from './model-picker';
import { ServicePicker } from './service-picker';
import { TurnsPicker } from './turns-picker';

@Component({
  selector: 'app-settings-form',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideCircleAlert, LucideLoaderCircle, ModelPicker, ServicePicker, TurnsPicker],
  template: `
    <form (submit)="submit($event)" novalidate>
      <section aria-labelledby="service-title">
        <h2 id="service-title">Your AI</h2>
        <p class="hint">
          Pick the AI you already pay for. It works through an app on this computer, using your own
          subscription.
        </p>
        <app-service-picker [view]="view()" [(draft)]="draft" />
      </section>
      <section aria-labelledby="models-title">
        <h2 id="models-title">Models</h2>
        <app-model-picker [view]="view()" [(draft)]="draft" />
      </section>
      <section aria-labelledby="turns-title">
        <h2 id="turns-title">Turns per stop</h2>
        <p class="hint">
          How many steps the AI may take to find one stop. It starts at the stop's expected position
          and widens its search as it looks around, so more turns let it search further. More turns
          also take longer and use more of your subscription.
        </p>
        <app-turns-picker [view]="view()" [(draft)]="draft" />
      </section>

      @if (view().live) {
        <p class="live">
          <svg lucideCircleAlert size="15" aria-hidden="true"></svg>
          <span>
            Stops being searched right now finish with the old settings. New stops use the new ones.
            @if (view().running_with_other_settings > 0) {
              {{ stopsText(view().running_with_other_settings) }} still using older settings.
            }
          </span>
        </p>
      }

      @if (error(); as message) {
        <p class="error" role="alert">
          <svg lucideCircleAlert size="16" aria-hidden="true"></svg>
          {{ message }}
        </p>
      }

      <div class="actions">
        <button type="button" class="btn big" (click)="cancelled.emit()">Cancel</button>
        <button type="submit" class="btn primary big" [disabled]="busy()">
          @if (busy()) {
            <svg lucideLoaderCircle size="15" class="spin" aria-hidden="true"></svg>
          }
          Save
        </button>
      </div>
    </form>
  `,
  styleUrl: './settings-form.scss',
})
export class SettingsForm {
  private readonly settings = inject(SettingsStore);

  readonly view = input.required<SettingsView>();
  readonly saved = output<void>();
  readonly cancelled = output<void>();

  protected readonly draft = linkedSignal<AgentSettings>(() =>
    structuredClone(this.view().current),
  );
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);

  protected stopsText(count: number): string {
    return pluralStops(count);
  }

  protected async submit(event: Event): Promise<void> {
    event.preventDefault();
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    const problem = await this.settings.save(this.draft());
    this.busy.set(false);
    if (problem) this.error.set(problem);
    else this.saved.emit();
  }
}
