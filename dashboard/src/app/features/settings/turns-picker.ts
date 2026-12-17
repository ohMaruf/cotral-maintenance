import { ChangeDetectionStrategy, Component, computed, input, model } from '@angular/core';
import { AgentSettings, SettingsView } from '../../core/api.types';
import { reachFor } from '../../core/settings-text';

@Component({
  selector: 'app-turns-picker',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="slider">
      <input
        type="range"
        id="turns"
        aria-label="Turns per stop"
        [attr.aria-valuetext]="valueText()"
        [min]="limits().min"
        [max]="limits().max"
        step="1"
        [value]="draft().max_turns"
        (input)="set($any($event.target).value)"
      />
      <output for="turns" class="turns-value">{{ draft().max_turns }}</output>
    </div>
    <div class="ends" aria-hidden="true">
      <span>{{ limits().min }}, quicker</span>
      <span>{{ limits().max }}, wider</span>
    </div>

    <div class="reach" role="group" aria-labelledby="reach-title">
      <p id="reach-title" class="reach-title">
        Searches up to <strong class="meters">~{{ reach() }} m</strong> from the expected position
      </p>
      <div class="road" aria-hidden="true">
        <span class="line"></span>
        <span class="span" [style.transform]="'scaleX(' + share() + ')'"></span>
        <span class="cap left"
          ><i></i><b>{{ limits().search_limit_m }} m limit</b></span
        >
        <span class="cap right"
          ><i></i><b>{{ limits().search_limit_m }} m limit</b></span
        >
        <span class="pin"><i></i><b>Expected position</b></span>
      </div>
      <p class="reach-note">
        @if (atLimit()) {
          This is the {{ limits().search_limit_m }} m limit: more turns will not search any further.
        } @else {
          The distance is measured along the bus route, in both directions.
        }
        Real searches often stop earlier, as soon as the stop is found. Based on a search that
        starts 50 m out, the usual case.
      </p>
    </div>
  `,
  styleUrl: './turns-picker.scss',
})
export class TurnsPicker {
  readonly view = input.required<SettingsView>();
  readonly draft = model.required<AgentSettings>();

  protected readonly limits = computed(() => this.view().turns);
  protected readonly reach = computed(() => reachFor(this.limits(), this.draft().max_turns));
  protected readonly share = computed(() => this.reach() / this.limits().search_limit_m);
  protected readonly atLimit = computed(() => this.reach() >= this.limits().search_limit_m);
  protected readonly valueText = computed(
    () => `${this.draft().max_turns} turns, searches up to about ${this.reach()} metres`,
  );

  protected set(value: string): void {
    this.draft.update((d) => ({ ...d, max_turns: Number(value) }));
  }
}
