import { ChangeDetectionStrategy, Component, computed, inject, input, model } from '@angular/core';
import { LucideCheck, LucideCircleAlert } from '@lucide/angular';
import { AgentRole, AgentSettings, SettingsView } from '../../core/api.types';
import { SettingsStore } from '../../core/settings.store';
import { modelsFor, planMayLack, tagOf } from '../../core/settings-text';

interface RoleCopy {
  role: AgentRole;
  title: string;
  text: string;
}

const ROLES: RoleCopy[] = [
  {
    role: 'explorer',
    title: 'For exploring',
    text: 'Looks around the street photos near each stop to find where its sign really is.',
  },
  {
    role: 'scorer',
    title: 'For scoring',
    text: 'Studies the photos of a stop it found and judges how much the stop needs maintenance.',
  },
];

@Component({
  selector: 'app-model-picker',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideCheck, LucideCircleAlert],
  template: `
    @for (copy of roles; track copy.role) {
      <fieldset [attr.aria-describedby]="copy.role + '-hint'">
        <legend>{{ copy.title }}</legend>
        <p class="hint" [id]="copy.role + '-hint'">{{ copy.text }}</p>
        <div class="choices">
          @for (option of options(copy.role); track option.model.id) {
            <label class="choice">
              <input
                type="radio"
                [name]="copy.role + '-model'"
                [value]="option.model.id"
                [checked]="chosen(copy.role) === option.model.id"
                (change)="choose(copy.role, option.model.id)"
              />
              <span class="mark" aria-hidden="true"><svg lucideCheck size="12"></svg></span>
              <span class="name">
                {{ option.model.label }}
                <span class="tag" [class]="option.tag.kind">{{ option.tag.text }}</span>
                @if (option.recommended) {
                  <span class="tag reco">Recommended</span>
                }
              </span>
              <span class="sub">{{ option.model.description }}</span>
            </label>
          }
        </div>
        @if (lacksPlan(copy.role)) {
          <p class="note">
            <svg lucideCircleAlert size="15" aria-hidden="true"></svg>
            Your plan may not include this model. It could fail when it runs.
          </p>
        }
      </fieldset>
    }
  `,
  styleUrls: ['./choice.scss', './model-picker.scss'],
})
export class ModelPicker {
  private readonly settings = inject(SettingsStore);

  readonly view = input.required<SettingsView>();
  readonly draft = model.required<AgentSettings>();
  protected readonly roles = ROLES;

  private readonly models = computed(() => modelsFor(this.view().models, this.draft().cli));

  protected chosen(role: AgentRole): string {
    return this.draft()[`${role}_model`];
  }

  protected options(role: AgentRole) {
    return this.models().map((m) => ({
      model: m,
      tag: tagOf(m),
      recommended: m.recommended_for.includes(role),
    }));
  }

  protected choose(role: AgentRole, id: string): void {
    this.draft.update((d) => ({ ...d, [`${role}_model`]: id }));
  }

  protected lacksPlan(role: AgentRole): boolean {
    const status = this.settings.clis()?.find((s) => s.cli === this.draft().cli);
    return planMayLack(
      status,
      this.view().models.find((m) => m.id === this.chosen(role)),
    );
  }
}
