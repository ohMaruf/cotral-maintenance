import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { SettingsStore } from '../../core/settings.store';
import { SetupWizard } from './setup-wizard';

@Component({
  selector: 'app-setup-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [SetupWizard],
  template: `
    <main>
      <h1>Welcome. Let's get set up.</h1>
      @if (settings.view(); as view) {
        <app-setup-wizard [view]="view" />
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
      width: min(760px, 100%);
      margin: 0 auto;
      padding: 48px 24px 72px;
      display: grid;
      gap: 28px;
    }
    h1 {
      font-size: 28px;
      letter-spacing: -0.01em;
    }
  `,
})
export class SetupPage {
  protected readonly settings = inject(SettingsStore);
}
