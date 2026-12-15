import { Injectable, signal } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class UiService {
  readonly addOpen = signal(false);
  readonly helpOpen = signal(false);
  readonly viewerOpen = signal(false);

  openAdd(): void {
    this.addOpen.set(true);
  }

  closeAdd(): void {
    this.addOpen.set(false);
  }
}
