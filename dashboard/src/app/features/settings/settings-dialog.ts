import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  effect,
  inject,
  viewChild,
} from '@angular/core';
import { LucideLoaderCircle, LucideX } from '@lucide/angular';
import { SettingsStore } from '../../core/settings.store';
import { UiService } from '../../core/ui.service';
import { SettingsForm } from './settings-form';

@Component({
  selector: 'app-settings-dialog',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [SettingsForm, LucideLoaderCircle, LucideX],
  template: `
    <dialog
      #dialog
      aria-labelledby="settings-title"
      closedby="any"
      (close)="ui.settingsOpen.set(false)"
    >
      <div class="bar">
        <h1 id="settings-title">Settings</h1>
        <button
          type="button"
          class="btn quiet icon"
          aria-label="Close"
          (click)="ui.settingsOpen.set(false)"
        >
          <svg lucideX size="16" aria-hidden="true"></svg>
        </button>
      </div>
      @if (ui.settingsOpen()) {
        @if (settings.view(); as view) {
          <app-settings-form
            [view]="view"
            (saved)="ui.settingsOpen.set(false)"
            (cancelled)="ui.settingsOpen.set(false)"
          />
        } @else if (settings.failed()) {
          <div class="wait" role="alert">
            <p>Your settings could not be loaded.</p>
            <button type="button" class="btn" (click)="settings.load()">Try again</button>
          </div>
        } @else {
          <p class="wait" role="status">
            <svg lucideLoaderCircle size="16" class="spin" aria-hidden="true"></svg>
            Loading your settings
          </p>
        }
      }
    </dialog>
  `,
  styles: `
    dialog {
      width: min(680px, calc(100vw - 24px));
      max-height: calc(100vh - 48px);
      margin: auto;
      padding: 0 28px 28px;
      border: 0;
      border-radius: var(--radius-lg);
      background: var(--bg);
      color: var(--ink);
      box-shadow: var(--shadow);
      overscroll-behavior: contain;
    }
    dialog::backdrop {
      background: var(--scrim);
      overflow: hidden;
      overscroll-behavior: contain;
    }
    .bar {
      position: sticky;
      top: 0;
      z-index: 1;
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 22px 0 14px;
      margin-bottom: 14px;
      background: var(--bg);
    }
    h1 {
      font-size: 22px;
    }
    .wait {
      display: flex;
      align-items: center;
      gap: 12px;
      min-height: 160px;
      margin: 0;
      color: var(--ink-2);
    }
  `,
})
export class SettingsDialog {
  protected readonly ui = inject(UiService);
  protected readonly settings = inject(SettingsStore);
  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');

  constructor() {
    effect(() => {
      const el = this.dialog().nativeElement;
      if (this.ui.settingsOpen()) {
        this.settings.load();
        if (!el.open) el.showModal();
      } else if (el.open) {
        el.close();
      }
    });
  }
}
