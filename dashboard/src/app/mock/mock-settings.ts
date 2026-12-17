import { CliStatus, SettingsView } from '../core/api.types';

export function mockSettingsView(): SettingsView {
  return {
    configured: false,
    current: {
      explorer: { cli: 'claude-code', model: 'claude-haiku' },
      scorer: { cli: 'claude-code', model: 'claude-sonnet' },
      max_turns: 10,
    },
    defaults: {
      explorer: { cli: 'claude-code', model: 'claude-haiku' },
      scorer: { cli: 'claude-code', model: 'claude-sonnet' },
      max_turns: 10,
    },
    clis: [
      { id: 'claude-code', name: 'Claude', app: 'Claude Code', label: 'Claude, via Claude Code' },
      { id: 'codex', name: 'ChatGPT', app: 'Codex', label: 'ChatGPT, via Codex' },
      { id: 'agy', name: 'Gemini', app: 'Antigravity', label: 'Gemini, via Antigravity' },
    ],
    models: [
      {
        id: 'claude-haiku',
        cli: 'claude-code',
        label: 'Claude Haiku',
        description: 'Fast and light on your subscription.',
        tier: 'light',
        recommended_for: ['explorer'],
      },
      {
        id: 'claude-sonnet',
        cli: 'claude-code',
        label: 'Claude Sonnet',
        description: 'Careful and balanced.',
        tier: 'strong',
        recommended_for: ['scorer'],
      },
      {
        id: 'claude-opus',
        cli: 'claude-code',
        label: 'Claude Opus',
        description: 'The most capable, and the heaviest on your subscription.',
        tier: 'strong',
        recommended_for: [],
      },
      {
        id: 'gpt-terra-mini',
        cli: 'codex',
        label: 'GPT Terra Mini',
        description: 'Fast and light on your subscription.',
        tier: 'light',
        recommended_for: ['explorer'],
      },
      {
        id: 'gpt-terra',
        cli: 'codex',
        label: 'GPT Terra',
        description: 'Careful and balanced.',
        tier: 'strong',
        recommended_for: ['scorer'],
      },
      {
        id: 'gemini-flash',
        cli: 'agy',
        label: 'Gemini Flash',
        description: 'Fast and light on your subscription.',
        tier: 'light',
        recommended_for: ['explorer'],
      },
      {
        id: 'gemini-pro',
        cli: 'agy',
        label: 'Gemini Pro',
        description: 'Careful and balanced.',
        tier: 'strong',
        recommended_for: ['scorer'],
      },
    ],
    turns: { min: 5, max: 30, default: 10, search_limit_m: 600 },
    live: false,
    running_with_other_settings: 0,
  };
}

export function mockCliStatus(): CliStatus[] {
  const checked_at = new Date().toISOString();
  return [
    { cli: 'claude-code', installed: true, logged_in: true, detail: '', models: null, checked_at },
    { cli: 'codex', installed: true, logged_in: false, detail: '', models: null, checked_at },
    {
      cli: 'agy',
      installed: true,
      logged_in: true,
      detail: '',
      models: ['gemini-flash'],
      checked_at,
    },
  ];
}

export function validateSettings(body: Record<string, unknown>, view: SettingsView): string | null {
  const turns = Number(body['max_turns']);
  if (!(turns >= view.turns.min && turns <= view.turns.max)) {
    return `Turns per stop must be between ${view.turns.min} and ${view.turns.max}.`;
  }
  return null;
}
