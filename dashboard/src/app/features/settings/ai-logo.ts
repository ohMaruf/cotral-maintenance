import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { CliId } from '../../core/api.types';

export type LogoId = 'claude' | 'chatgpt' | 'gemini' | 'claude-code' | 'codex' | 'antigravity';

const LOGOS: Record<LogoId, { file: string; alt: string; mono: boolean }> = {
  claude: { file: 'claude.svg', alt: 'Claude logo', mono: false },
  chatgpt: { file: 'chatgpt.svg', alt: 'ChatGPT logo', mono: true },
  gemini: { file: 'gemini.svg', alt: 'Gemini logo', mono: false },
  'claude-code': { file: 'claude-code.svg', alt: 'Claude Code logo', mono: false },
  codex: { file: 'codex.svg', alt: 'Codex logo', mono: false },
  antigravity: { file: 'antigravity.svg', alt: 'Antigravity logo', mono: false },
};

export const SERVICE_LOGO: Record<CliId, { service: LogoId; app: LogoId }> = {
  'claude-code': { service: 'claude', app: 'claude-code' },
  codex: { service: 'chatgpt', app: 'codex' },
  agy: { service: 'gemini', app: 'antigravity' },
};

@Component({
  selector: 'app-ai-logo',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<img
    [src]="logo().src"
    [alt]="logo().alt"
    [class.mono]="logo().mono"
    [attr.width]="size()"
    [attr.height]="size()"
  />`,
  styles: `
    :host {
      display: inline-flex;
      flex: none;
    }
    img {
      display: block;
      user-select: none;
    }
    @media (prefers-color-scheme: dark) {
      .mono {
        filter: invert(1);
      }
    }
  `,
})
export class AiLogo {
  readonly name = input.required<LogoId>();
  readonly size = input(20);
  protected readonly logo = computed(() => {
    const entry = LOGOS[this.name()];
    return { ...entry, src: `logos/${entry.file}` };
  });
}
