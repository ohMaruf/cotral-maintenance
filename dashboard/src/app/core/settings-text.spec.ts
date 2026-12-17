import { cliStatus, settingsView } from './testing';
import {
  modelsFor,
  nextStep,
  planMayLack,
  pluralStops,
  readiness,
  readinessLabel,
  modelNamed,
  reachFor,
  recommendedFor,
  tagOf,
  withService,
} from './settings-text';

describe('settings text', () => {
  const view = settingsView();

  it('tells apart the states of an app', () => {
    expect(readiness(undefined)).toBe('checking');
    expect(readiness(cliStatus('codex', { installed: false }))).toBe('not-installed');
    expect(readiness(cliStatus('codex', { logged_in: false }))).toBe('signed-out');
    expect(readiness(cliStatus('codex', { logged_in: null }))).toBe('unknown');
    expect(readiness(cliStatus('codex'))).toBe('ready');
  });

  it('gives a next step only when the app is not ready', () => {
    const claude = view.clis[0];
    expect(nextStep('signed-out', claude)).toBe('Open Claude Code and sign in.');
    expect(nextStep('not-installed', claude)).toContain('Install Claude Code');
    expect(nextStep('ready', claude)).toBeNull();
    expect(readinessLabel('ready')).toBe('Installed and signed in');
  });

  it('picks the recommended model of a service for a role', () => {
    expect(recommendedFor(view.models, 'claude-code', 'explorer')).toBe('haiku');
    expect(recommendedFor(view.models, 'codex', 'scorer')).toBe('gpt-6.1-terra');
    expect(modelsFor(view.models, 'agy')).toHaveLength(3);
  });

  it('warns when the account model list lacks the model', () => {
    const [flash, pro] = modelsFor(view.models, 'agy');
    const status = cliStatus('agy', { models: [flash.id] });
    expect(planMayLack(status, flash)).toBe(false);
    expect(planMayLack(status, pro)).toBe(true);
    expect(planMayLack(cliStatus('agy'), pro)).toBe(false);
  });

  it('counts stops in words', () => {
    expect(pluralStops(1)).toBe('1 stop is');
    expect(pluralStops(3)).toBe('3 stops are');
  });

  it('tags models by tier and warns about the top ones', () => {
    expect(tagOf(modelNamed(view, 'haiku')!)).toEqual({ text: 'Light', kind: 'light' });
    expect(tagOf(modelNamed(view, 'sonnet')!).text).toBe('Stronger');
    expect(tagOf(modelNamed(view, 'gpt-6.1-sol')!).text).toBe('Not recommended');
  });

  it('moves to the recommended models when the service changes', () => {
    const next = withService(view, view.current, 'codex');
    expect(next).toEqual({
      cli: 'codex',
      explorer_model: 'gpt-6-luna',
      scorer_model: 'gpt-6.1-terra',
      max_turns: 10,
    });
    expect(withService(view, view.current, 'claude-code')).toBe(view.current);
  });

  it('reads the reach of a turn count, capped at the search limit', () => {
    expect(reachFor(view.turns, 10)).toBe(220);
    expect(reachFor(view.turns, 30)).toBe(600);
    expect(reachFor(view.turns, 99)).toBe(600);
  });
});
