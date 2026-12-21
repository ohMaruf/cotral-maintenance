import { ChangeDetectionStrategy, Component, computed, inject, input, signal } from '@angular/core';
import {
  LucideCircleAlert,
  LucideCircleCheck,
  LucideCopy,
  LucideLoaderCircle,
} from '@lucide/angular';
import { DashboardStore } from '../../core/dashboard.store';

type Link = 'waiting' | 'connected' | 'unknown';

@Component({
  selector: 'app-extension-step',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideCircleAlert, LucideCircleCheck, LucideCopy, LucideLoaderCircle],
  template: `
    <ol class="steps">
      <li>
        Open <strong>Google Chrome</strong>. In the address bar, type <code>chrome://extensions</code> and
        press Enter.
      </li>
      <li>Turn on <strong>Developer mode</strong>. It is the switch at the top right.</li>
      <li>
        Click <strong>Load unpacked</strong>, then choose this folder:
        <span class="folder">
          <code>{{ folder() }}</code>
          <button type="button" class="btn small" (click)="copy()">
            <svg lucideCopy size="13" aria-hidden="true"></svg>
            {{ copied() ? 'Copied' : 'Copy' }}
          </button>
        </span>
      </li>
      <li>Keep that Chrome window open and visible while stops are explored.</li>
    </ol>

    <div class="link" aria-live="polite">
      <span class="state" [class]="link()">
        @switch (link()) {
          @case ('connected') {
            <svg lucideCircleCheck size="15" aria-hidden="true"></svg>
            Connected
          }
          @case ('waiting') {
            <svg lucideLoaderCircle size="15" class="spin" aria-hidden="true"></svg>
            Waiting for the extension…
          }
          @default {
            <svg lucideCircleAlert size="15" aria-hidden="true"></svg>
            The extension can only be checked while the dashboard can explore stops.
          }
        }
      </span>
    </div>

    @if (link() === 'waiting') {
      <p class="note">
        Stops cannot be explored until the extension is connected. You can continue and finish this
        later.
      </p>
    }
  `,
  styleUrl: './extension-step.scss',
})
export class ExtensionStep {
  private readonly store = inject(DashboardStore);

  readonly folder = input.required<string>();
  protected readonly copied = signal(false);

  protected readonly link = computed<Link>(() => {
    const capture = this.store.state()?.capture;
    if (!capture) return 'unknown';
    return capture.connected ? 'connected' : 'waiting';
  });

  protected async copy(): Promise<void> {
    try {
      await navigator.clipboard.writeText(this.folder());
      this.copied.set(true);
      setTimeout(() => this.copied.set(false), 2000);
    } catch {
      this.copied.set(false);
    }
  }
}
