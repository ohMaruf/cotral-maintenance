import { CliStatus, SettingsView } from '../core/api.types';

const REACH = [
  100, 130, 130, 169, 169, 220, 220, 286, 286, 371, 371, 483, 483, 600, 600, 600, 600, 600, 600,
  600, 600, 600, 600, 600, 600, 600,
];

export function mockSettingsView(): SettingsView {
  return {
    configured: false,
    current: { cli: 'claude-code', explorer_model: 'haiku', scorer_model: 'sonnet', max_turns: 10 },
    defaults: {
      cli: 'claude-code',
      explorer_model: 'haiku',
      scorer_model: 'sonnet',
      max_turns: 10,
    },
    clis: [
      { id: 'claude-code', name: 'Claude', app: 'Claude Code', label: 'Claude, via Claude Code' },
      { id: 'codex', name: 'ChatGPT', app: 'Codex', label: 'ChatGPT, via Codex' },
      { id: 'agy', name: 'Gemini', app: 'Antigravity', label: 'Gemini, via Antigravity' },
    ],
    models: [
      {
        id: 'haiku',
        cli: 'claude-code',
        label: 'Claude Haiku',
        description: 'Fast, and light on your Claude usage limits',
        tier: 'light',
        recommended_for: ['explorer'],
      },
      {
        id: 'sonnet',
        cli: 'claude-code',
        label: 'Claude Sonnet',
        description: 'More careful, slower, uses more of your limits',
        tier: 'strong',
        recommended_for: ['scorer'],
      },
      {
        id: 'opus',
        cli: 'claude-code',
        label: 'Claude Opus',
        description:
          'The most capable, but much heavier on your Claude usage limits: a few stops can use up a session',
        tier: 'top',
        recommended_for: [],
      },
      {
        id: 'gpt-6-luna',
        cli: 'codex',
        label: 'GPT-6 Luna',
        description: 'Fast, and light on your ChatGPT usage limits',
        tier: 'light',
        recommended_for: ['explorer'],
      },
      {
        id: 'gpt-6.1-terra',
        cli: 'codex',
        label: 'GPT-6.1 Terra',
        description: 'More careful, slower, uses more of your limits',
        tier: 'strong',
        recommended_for: ['scorer'],
      },
      {
        id: 'gpt-6.1-sol',
        cli: 'codex',
        label: 'GPT-6.1 Sol',
        description:
          'The most capable, but much heavier on your ChatGPT usage limits: a few stops can use up a session',
        tier: 'top',
        recommended_for: [],
      },
      {
        id: 'gemini-4-hydrogen-low',
        cli: 'agy',
        label: 'Gemini 4 Hydrogen',
        description: 'Fast, and light on your Gemini usage limits',
        tier: 'light',
        recommended_for: ['explorer'],
      },
      {
        id: 'gemini-4-neon-low',
        cli: 'agy',
        label: 'Gemini 4 Neon',
        description: 'More careful, slower, uses more of your limits',
        tier: 'strong',
        recommended_for: ['scorer'],
      },
      {
        id: 'gemini-4-argon-low',
        cli: 'agy',
        label: 'Gemini 4 Argon',
        description:
          'The most capable, but much heavier on your Gemini usage limits: a few stops can use up a session',
        tier: 'top',
        recommended_for: [],
      },
    ],
    turns: {
      min: 5,
      max: 30,
      default: 10,
      search_limit_m: 600,
      reach_m: Object.fromEntries(REACH.map((m, i) => [String(5 + i), m])),
    },
    live: false,
    running_with_other_settings: 0,
    extension_dir: '/Users/you/cotral-maintenance/capture-extension/dist',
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
      models: ['gemini-4-hydrogen-low'],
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
