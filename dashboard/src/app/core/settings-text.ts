import { AgentRole, CliOption, CliStatus, ModelOption } from './api.types';

export type Readiness = 'checking' | 'ready' | 'not-installed' | 'signed-out' | 'unknown';

export function readiness(status: CliStatus | undefined): Readiness {
  if (!status) return 'checking';
  if (!status.installed) return 'not-installed';
  if (status.logged_in === false) return 'signed-out';
  if (status.logged_in === null) return 'unknown';
  return 'ready';
}

export function readinessLabel(state: Readiness): string {
  switch (state) {
    case 'checking':
      return 'Checking';
    case 'ready':
      return 'Installed and signed in';
    case 'not-installed':
      return 'Not installed';
    case 'signed-out':
      return 'Not signed in';
    case 'unknown':
      return 'Installed';
  }
}

export function nextStep(state: Readiness, cli: CliOption): string | null {
  switch (state) {
    case 'not-installed':
      return `Install ${cli.app} on this computer, open it and sign in.`;
    case 'signed-out':
      return `Open ${cli.app} and sign in.`;
    case 'unknown':
      return `We could not tell if you are signed in. Open ${cli.app} to make sure.`;
    default:
      return null;
  }
}

export function modelsFor(models: ModelOption[], cli: string): ModelOption[] {
  return models.filter((m) => m.cli === cli);
}

export function recommendedFor(models: ModelOption[], cli: string, role: AgentRole): string {
  const options = modelsFor(models, cli);
  return (options.find((m) => m.recommended_for.includes(role)) ?? options[0])?.id ?? '';
}

export function planMayLack(
  status: CliStatus | undefined,
  model: ModelOption | undefined,
): boolean {
  if (!status?.models || !model) return false;
  return !status.models.includes(model.id) && !status.models.includes(model.label);
}

export function pluralStops(count: number): string {
  return count === 1 ? '1 stop is' : `${count} stops are`;
}
