import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  input,
  linkedSignal,
  output,
  signal,
} from '@angular/core';
import {
  LucideCircleAlert,
  LucideCircleCheck,
  LucideLoaderCircle,
  LucideRefreshCw,
  LucideTriangleAlert,
} from '@lucide/angular';
import { AgentRole, AgentSettings, CliId, SettingsView } from '../../core/api.types';
import { SettingsStore } from '../../core/settings.store';
import {
  modelsFor,
  nextStep,
  planMayLack,
  pluralStops,
  readiness,
  readinessLabel,
  recommendedFor,
} from '../../core/settings-text';

interface RoleCopy {
  role: AgentRole;
  title: string;
  text: string;
}

const ROLES: RoleCopy[] = [
  {
    role: 'explorer',
    title: 'Exploration agent',
    text: 'Looks around the street photos near each stop to find where its sign really is.',
  },
  {
    role: 'scorer',
    title: 'Scoring agent',
    text: 'Studies the photos of a stop it found and judges how much the stop needs maintenance.',
  },
];

@Component({
  selector: 'app-settings-form',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    LucideCircleAlert,
    LucideCircleCheck,
    LucideLoaderCircle,
    LucideRefreshCw,
    LucideTriangleAlert,
  ],
  templateUrl: './settings-form.html',
  styleUrl: './settings-form.scss',
})
export class SettingsForm {
  private readonly settings = inject(SettingsStore);

  readonly view = input.required<SettingsView>();
  readonly submitLabel = input('Save');
  readonly cancellable = input(false);
  readonly saved = output<void>();
  readonly cancelled = output<void>();

  protected readonly roles = ROLES;
  protected readonly draft = linkedSignal<AgentSettings>(() =>
    structuredClone(this.view().current),
  );
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly statuses = this.settings.clis;
  protected readonly checking = this.settings.checking;

  protected readonly rows = computed(() => {
    const statuses = this.statuses();
    return this.view().clis.map((cli) => {
      const state = readiness(statuses?.find((s) => s.cli === cli.id));
      return { cli, state, label: readinessLabel(state), step: nextStep(state, cli) };
    });
  });

  constructor() {
    void this.settings.checkClis(false);
  }

  protected modelsOf(role: AgentRole) {
    return modelsFor(this.view().models, this.draft()[role].cli);
  }

  protected isRecommended(role: AgentRole, recommended: AgentRole[]): boolean {
    return recommended.includes(role);
  }

  protected lacksPlan(role: AgentRole): boolean {
    const choice = this.draft()[role];
    const status = this.statuses()?.find((s) => s.cli === choice.cli);
    return planMayLack(
      status,
      this.view().models.find((m) => m.id === choice.model),
    );
  }

  protected stateOf(role: AgentRole) {
    const cli = this.draft()[role].cli;
    return this.rows().find((r) => r.cli.id === cli);
  }

  protected chooseService(role: AgentRole, cli: CliId): void {
    if (this.draft()[role].cli === cli) return;
    const model = recommendedFor(this.view().models, cli, role);
    this.draft.update((d) => ({ ...d, [role]: { cli, model } }));
  }

  protected chooseModel(role: AgentRole, model: string): void {
    this.draft.update((d) => ({ ...d, [role]: { ...d[role], model } }));
  }

  protected setTurns(value: string): void {
    this.draft.update((d) => ({ ...d, max_turns: Number(value) }));
  }

  protected recheck(): void {
    void this.settings.checkClis(true);
  }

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
