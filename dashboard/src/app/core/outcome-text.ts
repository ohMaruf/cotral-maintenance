import { ElementScore } from './api.types';

export type OutcomeTone = 'found' | 'not_found' | 'no_imagery' | 'error' | 'pending';

export interface OutcomeWords {
  tone: OutcomeTone;
  headline: string;
  because: string | null;
}

const EVIDENCE: Record<string, string> = {
  cotral_sign: 'A Cotral stop sign is visible.',
  cotral_sign_by_design: 'The pole and sign design match a Cotral stop.',
  other_stop_sign: 'A stop sign from another operator stands here.',
  shelter_only: 'A shelter is here, but no readable sign.',
};

const NOT_FOUND_REASONS: [RegExp, string][] = [
  [/budget spent/, 'The search used all its photos without finding a stop sign.'],
  [/turn cap/, 'The search reached its step limit without finding a stop sign.'],
];

export function outcomeWords(
  status: string | null,
  reason: string | null,
  evidence: string | null,
  live: boolean,
): OutcomeWords {
  switch (status) {
    case 'found':
      return {
        tone: 'found',
        headline: 'Stop found',
        because: (evidence && EVIDENCE[evidence]) ?? null,
      };
    case 'not_found':
      return {
        tone: 'not_found',
        headline: 'Stop not found',
        because:
          NOT_FOUND_REASONS.find(([pattern]) => pattern.test(reason ?? ''))?.[1] ??
          'The search ended without finding the stop in the photos.',
      };
    case 'no_imagery':
      return {
        tone: 'no_imagery',
        headline: 'No recent Street View here',
        because:
          'There is no Street View from 2024 on along the street, so the stop cannot be checked.',
      };
    case 'error':
      return {
        tone: 'error',
        headline: 'The search failed',
        because:
          'Something went wrong before the stop could be checked. Exploring it again may help.',
      };
    default:
      return {
        tone: 'pending',
        headline: live ? 'Searching for the stop' : 'Not explored yet',
        because: live ? 'Photos and steps appear below as the AI works.' : null,
      };
  }
}

export function elementPhrase(e: ElementScore): string {
  if (e.absent) return 'Missing';
  return e.level ?? 'Not rated';
}

export function levelTone(level: string): 'bad' | 'mid' | 'good' {
  if (level === 'Very poor' || level === 'Poor') return 'bad';
  if (level === 'Fair') return 'mid';
  return 'good';
}

const MONTHS = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

export function monthYear(date: string | null): string | null {
  const m = /^(\d{4})-(\d{2})/.exec(date ?? '');
  return m && MONTHS[Number(m[2]) - 1] ? `${MONTHS[Number(m[2]) - 1]} ${m[1]}` : date;
}

const COMPASS = [
  'north',
  'north-east',
  'east',
  'south-east',
  'south',
  'south-west',
  'west',
  'north-west',
];

export function proofCaption(sky: boolean, heading: number | null): string {
  const facing =
    heading === null
      ? ''
      : `, facing ${COMPASS[Math.round((((heading % 360) + 360) % 360) / 45) % 8]}`;
  return sky ? `The sky above the stop${facing}` : `The stop${facing}`;
}
