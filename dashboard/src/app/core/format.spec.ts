import { duration, elapsed, haversine, parseIdPreview } from './format';

describe('parseIdPreview', () => {
  it('reads ids separated by newlines, spaces and commas', () => {
    expect(parseIdPreview('f1\nf2, f3 f4\n').ids).toEqual(['f1', 'f2', 'f3', 'f4']);
  });

  it('drops duplicates and counts them', () => {
    const parsed = parseIdPreview('f1\nf1\nf2');
    expect(parsed.ids).toEqual(['f1', 'f2']);
    expect(parsed.duplicates).toBe(1);
  });

  it('ignores blank lines and comments', () => {
    expect(parseIdPreview('# header\n\nf1\n').ids).toEqual(['f1']);
  });

  it('takes the stop_id column from a CSV with a header', () => {
    expect(parseIdPreview('name,stop_id\nA,f10\nB,f11').ids).toEqual(['f10', 'f11']);
  });

  it('takes the first column of a CSV and skips a non-id header', () => {
    expect(parseIdPreview('id here,other\nf1,x\nf2,y').ids).toEqual(['f1', 'f2']);
  });

  it('returns nothing for empty text', () => {
    expect(parseIdPreview('  \n').ids).toEqual([]);
  });
});

describe('formatting', () => {
  it('formats durations', () => {
    expect(duration(65)).toBe('1:05');
    expect(duration(3725)).toBe('1:02:05');
  });

  it('formats elapsed time from a start', () => {
    const now = Date.parse('2026-12-15T10:01:05Z');
    expect(elapsed('2026-12-15T10:00:00Z', now)).toBe('1:05');
  });

  it('measures distance in metres', () => {
    const d = haversine(41.4, 12.9, 41.4, 12.906);
    expect(d).toBeGreaterThan(480);
    expect(d).toBeLessThan(520);
  });
});
