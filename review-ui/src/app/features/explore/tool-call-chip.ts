import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { eventKindInfo } from './event-kind';
import { KindIconView } from './kind-icon';

@Component({
  selector: 'app-tool-call-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [KindIconView],
  template: `
    <span class="chip" [class.danger]="error() !== null" [title]="kind().label">
      <app-kind-icon [name]="kind().icon" [size]="13" />
      <code class="text">{{ label() }}</code>
    </span>
  `,
  styleUrl: './tool-call-chip.scss',
})
export class ToolCallChip {
  readonly tool = input.required<string>();
  readonly label = input.required<string>();
  readonly error = input<string | null>(null);

  protected readonly kind = computed(() => eventKindInfo(this.tool(), this.error()));
}
