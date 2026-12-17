import { ElementScore } from './api.types';
import { elementPhrase, levelTone, monthYear, outcomeWords } from './outcome-text';

describe('outcomeWords', () => {
  it('says a found stop is found and explains the evidence in words', () => {
    const w = outcomeWords('found', null, 'cotral_sign', false);
    expect(w.headline).toBe('Stop found');
    expect(w.because).toContain('Cotral stop sign');
  });

  it('explains why a stop was not found without technical terms', () => {
    const w = outcomeWords(
      'not_found',
      'the explorer ended: budget spent: all confirmations used',
      null,
      false,
    );
    expect(w.tone).toBe('not_found');
    expect(w.because).toContain('used all its photos');
    expect(w.because).not.toMatch(/explorer|confirm|budget/i);
  });

  it('says when there is no recent Street View', () => {
    expect(outcomeWords('no_imagery', null, null, false).headline).toContain(
      'No recent Street View',
    );
  });

  it('tells live from not yet explored', () => {
    expect(outcomeWords(null, null, null, true).headline).toBe('Searching for the stop');
    expect(outcomeWords(null, null, null, false).headline).toBe('Not explored yet');
  });
});

describe('score words', () => {
  const element = (over: Partial<ElementScore>): ElementScore => ({
    key: 'seating',
    label: 'Seating',
    points: 30,
    level: 'Poor',
    absent: false,
    ...over,
  });

  it('names a missing element', () => {
    expect(elementPhrase(element({ absent: true, points: null, level: null }))).toBe('Missing');
  });

  it('uses the level word', () => {
    expect(elementPhrase(element({}))).toBe('Poor');
  });

  it('groups levels into tones', () => {
    expect([levelTone('Very poor'), levelTone('Fair'), levelTone('Very good')]).toEqual([
      'bad',
      'mid',
      'good',
    ]);
  });

  it('writes the Street View date as month and year', () => {
    expect(monthYear('2025-07')).toBe('July 2025');
    expect(monthYear(null)).toBeNull();
  });
});
