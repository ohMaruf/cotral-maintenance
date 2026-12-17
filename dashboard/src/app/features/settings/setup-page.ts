import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { SettingsStore } from '../../core/settings.store';
import { SettingsForm } from './settings-form';

@Component({
  selector: 'app-setup-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [SettingsForm],
  template: `
    <main>
      <header>
        <h1>Welcome. Let's get set up.</h1>
        <p>
          Pick the AI helpers that will look for the bus stops. The suggested choices work well for
          most people. You can change any of this later with the Settings button.
        </p>
      </header>
      @if (settings.view(); as view) {
        <app-settings-form [view]="view" submitLabel="Save and start" />
      }
    </main>
  `,
  styles: `
    :host {
      display: block;
      min-height: 100vh;
      background: var(--bg);
    }
    main {
      width: min(720px, 100%);
      margin: 0 auto;
      padding: 56px 24px 72px;
      display: grid;
      gap: 36px;
    }
    h1 {
      font-size: 28px;
      letter-spacing: -0.01em;
    }
    header p {
      margin-top: 10px;
      font-size: 16px;
      line-height: 1.55;
      color: var(--ink-2);
      max-width: 56ch;
    }
  `,
})
export class SetupPage {
  protected readonly settings = inject(SettingsStore);
}
