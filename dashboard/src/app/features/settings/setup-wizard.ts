import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  effect,
  inject,
  input,
  linkedSignal,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import {
  LucideArrowLeft,
  LucideArrowRight,
  LucideCheck,
  LucideCircleAlert,
  LucideLoaderCircle,
} from '@lucide/angular';
import { AgentSettings, SettingsView } from '../../core/api.types';
import { SettingsStore } from '../../core/settings.store';
import { modelNamed, readiness, reachFor, tagOf, withService } from '../../core/settings-text';
import { AiLogo, SERVICE_LOGO } from './ai-logo';
import { ExtensionStep } from './extension-step';
import { ModelPicker } from './model-picker';
import { ServicePicker } from './service-picker';
import { TurnsPicker } from './turns-picker';

interface Step {
  id: 'ai' | 'models' | 'turns' | 'extension' | 'review';
  label: string;
  title: string;
  lead: string;
}

const STEPS: Step[] = [
  {
    id: 'ai',
    label: 'Your AI',
    title: 'Choose your AI',
    lead: 'Pick the AI you already pay for. It works through an app on this computer, using your own subscription.',
  },
  {
    id: 'models',
    label: 'Models',
    title: 'Choose the models',
    lead: 'Exploring and scoring can use different models. The suggested ones work well for most people.',
  },
  {
    id: 'turns',
    label: 'Turns',
    title: 'Choose the turns per stop',
    lead: "How many steps the AI may take to find one stop. It starts at the stop's expected position and widens its search as it looks around, so more turns let it search further. More turns also take longer and use more of your subscription.",
  },
  {
    id: 'extension',
    label: 'Chrome',
    title: 'Add the Chrome extension',
    lead: 'The AI looks at stops through Google Chrome. This one-time step connects Chrome to this dashboard. It only works in Google Chrome.',
  },
  {
    id: 'review',
    label: 'Review',
    title: 'Check and start',
    lead: 'This is what will run. You can change any of it later with the Settings button.',
  },
];

@Component({
  selector: 'app-setup-wizard',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    AiLogo,
    ExtensionStep,
    LucideArrowLeft,
    LucideArrowRight,
    LucideCheck,
    LucideCircleAlert,
    LucideLoaderCircle,
    ModelPicker,
    ServicePicker,
    TurnsPicker,
  ],
  template: `
    <nav aria-label="Setup steps">
      <ol>
        @for (s of steps; track s.id; let i = $index) {
          <li [class.current]="i === step()" [class.done]="i < step()">
            @if (i < step()) {
              <button
                type="button"
                (click)="go(i)"
                [attr.aria-label]="'Step ' + (i + 1) + ', ' + s.label + ', done. Go back'"
              >
                <span class="dot"><svg lucideCheck size="13" aria-hidden="true"></svg></span>
                <span class="text">{{ s.label }}</span>
              </button>
            } @else {
              <span class="item" [attr.aria-current]="i === step() ? 'step' : null">
                <span class="dot">{{ i + 1 }}</span>
                <span class="text">{{ s.label }}</span>
              </span>
            }
          </li>
        }
      </ol>
    </nav>

    <form (submit)="submit($event)" novalidate>
      <header>
        <p class="count">Step {{ step() + 1 }} of {{ steps.length }}</p>
        <h2 #heading tabindex="-1">{{ current().title }}</h2>
        <p class="lead">{{ current().lead }}</p>
      </header>

      <div class="body" [attr.data-step]="current().id">
        @switch (current().id) {
          @case ('ai') {
            <app-service-picker [view]="view()" [(draft)]="draft" />
            @if (notReady()) {
              <p class="warn">
                <svg lucideCircleAlert size="15" aria-hidden="true"></svg>
                {{ serviceApp() }} is not ready yet. You can keep going, but nothing will run until
                it is installed and signed in.
              </p>
            }
          }
          @case ('models') {
            <app-model-picker [view]="view()" [(draft)]="draft" />
          }
          @case ('turns') {
            <app-turns-picker [view]="view()" [(draft)]="draft" />
          }
          @case ('extension') {
            <app-extension-step [folder]="view().extension_dir" />
          }
          @case ('review') {
            <dl class="review">
              <div>
                <dt>AI</dt>
                <dd>
                  <span class="with-logo">
                    <app-ai-logo [name]="logos().service" [size]="22" />
                    <span>{{ serviceName() }}, through {{ serviceApp() }}</span>
                  </span>
                </dd>
                <button type="button" class="change" (click)="go(0)">Change</button>
              </div>
              <div>
                <dt>Exploring</dt>
                <dd>
                  <span>{{ explorer().label }}</span>
                  <span class="tag" [class]="explorer().tag.kind">{{ explorer().tag.text }}</span>
                </dd>
                <button type="button" class="change" (click)="go(1)">Change</button>
              </div>
              <div>
                <dt>Scoring</dt>
                <dd>
                  <span>{{ scorer().label }}</span>
                  <span class="tag" [class]="scorer().tag.kind">{{ scorer().tag.text }}</span>
                </dd>
                <button type="button" class="change" (click)="go(1)">Change</button>
              </div>
              <div>
                <dt>Turns per stop</dt>
                <dd>
                  <span>
                    {{ draft().max_turns }} turns, searches up to ~{{ reach() }} m from the expected
                    position
                  </span>
                </dd>
                <button type="button" class="change" (click)="go(2)">Change</button>
              </div>
            </dl>
          }
        }
      </div>

      @if (error(); as message) {
        <p class="error" role="alert">
          <svg lucideCircleAlert size="16" aria-hidden="true"></svg>
          {{ message }}
        </p>
      }

      <div class="actions">
        @if (step() > 0) {
          <button type="button" class="btn big" (click)="go(step() - 1)">
            <svg lucideArrowLeft size="15" aria-hidden="true"></svg>
            Back
          </button>
        }
        <button type="submit" class="btn primary big" [disabled]="busy()">
          @if (last()) {
            @if (busy()) {
              <svg lucideLoaderCircle size="15" class="spin" aria-hidden="true"></svg>
            }
            Save and start
          } @else {
            Next
            <svg lucideArrowRight size="15" aria-hidden="true"></svg>
          }
        </button>
      </div>
    </form>
  `,
  styleUrl: './setup-wizard.scss',
})
export class SetupWizard {
  private readonly settings = inject(SettingsStore);
  private readonly heading = viewChild.required<ElementRef<HTMLElement>>('heading');

  readonly view = input.required<SettingsView>();

  protected readonly steps = STEPS;
  protected readonly step = signal(0);
  protected readonly draft = linkedSignal<AgentSettings>(() =>
    structuredClone(this.view().current),
  );
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly current = computed(() => STEPS[this.step()]);
  protected readonly last = computed(() => this.step() === STEPS.length - 1);
  protected readonly logos = computed(() => SERVICE_LOGO[this.draft().cli]);
  protected readonly cliOption = computed(() =>
    this.view().clis.find((c) => c.id === this.draft().cli),
  );
  protected readonly serviceName = computed(() => this.cliOption()?.name ?? '');
  protected readonly serviceApp = computed(() => this.cliOption()?.app ?? '');
  protected readonly reach = computed(() => reachFor(this.view().turns, this.draft().max_turns));
  protected readonly explorer = computed(() => this.describe(this.draft().explorer_model));
  protected readonly scorer = computed(() => this.describe(this.draft().scorer_model));
  protected readonly notReady = computed(() => {
    const statuses = this.settings.clis();
    if (!statuses) return false;
    return readiness(statuses.find((s) => s.cli === this.draft().cli)) !== 'ready';
  });

  private touched = false;
  private readonly injector = inject(Injector);

  constructor() {
    effect(() => {
      const statuses = this.settings.clis();
      if (!statuses || untracked(() => this.touched)) return;
      const ready = statuses.filter((s) => readiness(s) === 'ready');
      const current = untracked(() => this.draft().cli);
      if (ready.length > 0 && !ready.some((s) => s.cli === current)) {
        untracked(() => this.draft.update((d) => withService(this.view(), d, ready[0].cli)));
      }
    });
  }

  private describe(id: string) {
    const model = modelNamed(this.view(), id);
    return model
      ? { label: model.label, tag: tagOf(model) }
      : { label: id, tag: { text: '', kind: 'light' as const } };
  }

  protected go(index: number): void {
    this.touched = true;
    this.error.set(null);
    this.step.set(index);
    afterNextRender(() => this.heading().nativeElement.focus(), { injector: this.injector });
  }

  protected async submit(event: Event): Promise<void> {
    event.preventDefault();
    this.touched = true;
    if (!this.last()) {
      this.go(this.step() + 1);
      return;
    }
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    const problem = await this.settings.save(this.draft());
    this.busy.set(false);
    if (problem) this.error.set(problem);
  }
}
