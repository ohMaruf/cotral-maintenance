import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  afterNextRender,
  inject,
  output,
} from '@angular/core';

@Component({
  selector: 'app-shortcut-help',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <button
      type="button"
      class="scrim"
      tabindex="-1"
      aria-label="Close"
      (click)="closed.emit()"
    ></button>
    <div
      class="panel"
      role="dialog"
      aria-modal="true"
      aria-label="Keyboard shortcuts"
      tabindex="-1"
    >
      <h2>Keyboard shortcuts</h2>
      <dl>
        <dt><kbd>a</kbd></dt>
        <dd>Add stops</dd>
        <dt><kbd>p</kbd></dt>
        <dd>Pause or resume the router</dd>
        <dt><kbd>s</kbd></dt>
        <dd>Turn the map's select-area tool on or off</dd>
        <dt>Shift, Alt</dt>
        <dd>Shift+drag on the map adds stops to the selection, Alt+drag removes them</dd>
        <dt><kbd>?</kbd></dt>
        <dd>Show or hide this list</dd>
        <dt><kbd>Esc</kbd></dt>
        <dd>Close the panel, viewer or menu, or clear the map selection</dd>
        <dt><kbd>←</kbd> <kbd>→</kbd></dt>
        <dd>Previous or next photo in the viewer</dd>
      </dl>
      <button type="button" class="btn" (click)="closed.emit()">Close</button>
    </div>
  `,
  styles: `
    .scrim {
      border: 0;
      padding: 0;
      position: fixed;
      inset: 0;
      z-index: 70;
      background: var(--scrim);
    }
    .panel {
      position: fixed;
      z-index: 71;
      top: 18vh;
      left: 50%;
      width: min(420px, calc(100vw - 32px));
      translate: -50% 0;
      padding: 18px;
      border-radius: var(--radius-lg);
      background: var(--surface);
      box-shadow: var(--shadow);
      display: grid;
      gap: 12px;
      justify-items: start;
      animation: pop 140ms var(--ease);
    }
    dl {
      display: grid;
      grid-template-columns: 90px 1fr;
      gap: 8px 12px;
      margin: 0;
      width: 100%;
    }
    dd {
      margin: 0;
    }
    kbd {
      display: inline-block;
      min-width: 24px;
      padding: 1px 6px;
      border: 1px solid var(--line-strong);
      border-bottom-width: 2px;
      border-radius: 4px;
      background: var(--surface-2);
      font-family: var(--font-mono);
      font-size: 12px;
      text-align: center;
    }
    @keyframes pop {
      from {
        opacity: 0;
        transform: translateY(4px);
      }
    }
  `,
})
export class ShortcutHelp {
  readonly closed = output<void>();

  constructor() {
    const el = inject<ElementRef<HTMLElement>>(ElementRef);
    afterNextRender(() => el.nativeElement.querySelector<HTMLElement>('.panel')?.focus());
  }
}
