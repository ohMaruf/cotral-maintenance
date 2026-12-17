import { DOCUMENT } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { LucideWifiOff, LucideX } from '@lucide/angular';
import { DashboardStore } from './core/dashboard.store';
import { ToastService } from './core/toast.service';
import { SelectionService } from './core/selection.service';
import { SettingsStore } from './core/settings.store';
import { UiService } from './core/ui.service';
import { AddDrawer } from './features/add/add-drawer';
import { SettingsDialog } from './features/settings/settings-dialog';
import { SetupPage } from './features/settings/setup-page';
import { ShortcutHelp } from './shared/shortcut-help';

function isEditable(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName);
}

@Component({
  selector: 'app-root',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    RouterOutlet,
    AddDrawer,
    SettingsDialog,
    SetupPage,
    ShortcutHelp,
    LucideWifiOff,
    LucideX,
  ],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App {
  protected readonly store = inject(DashboardStore);
  protected readonly ui = inject(UiService);
  protected readonly settings = inject(SettingsStore);
  protected readonly toasts = inject(ToastService);
  private readonly selection = inject(SelectionService);

  constructor() {
    this.store.start();
    this.settings.load();
    const document = inject(DOCUMENT);
    const onKey = (event: KeyboardEvent) => {
      if (this.settings.needsSetup()) return;
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === 'Escape' && this.ui.helpOpen()) {
        this.ui.helpOpen.set(false);
        return;
      }
      if (isEditable(event.target) || this.ui.viewerOpen() || this.ui.settingsOpen()) return;
      if (event.key === 'Escape' && !this.ui.addOpen() && this.selection.ids().size > 0) {
        this.selection.clear();
        return;
      }
      if (event.key === 's') {
        event.preventDefault();
        this.selection.toggleTool();
        return;
      }
      if (event.key === 'a') {
        event.preventDefault();
        this.ui.openAdd();
      } else if (event.key === 'p') {
        event.preventDefault();
        void this.store.togglePause();
      } else if (event.key === '?') {
        event.preventDefault();
        this.ui.helpOpen.update((v) => !v);
      }
    };
    document.addEventListener('keydown', onKey);
    inject(DestroyRef).onDestroy(() => document.removeEventListener('keydown', onKey));
  }
}
