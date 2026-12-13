import {
  buildChat,
  collapseText,
  formatClock,
  formatToolCall,
  helperItem,
  photoOfFile,
} from './explore-chat';
import { event, exploration, photo } from './explore-testing';

const reply = (content: string) => ({ choices: [{ message: { content } }] });

describe('formatToolCall', () => {
  it('writes a zoom call with its arguments', () => {
    expect(
      formatToolCall('zoom', { photo: 9, x: 480, y: 40, fov: 10, what: 'blue panel', extra: null }),
    ).toBe('zoom(photo 9, x 480, y 40, fov 10, "blue panel")');
  });

  it('signs positions along the path', () => {
    expect(formatToolCall('sweep', { at_m: 55, facing: null })).toBe('sweep(at +55 m)');
    expect(formatToolCall('sweep', { from_m: -60 })).toBe('sweep(from -60 m)');
  });

  it('shows empty and unparsed requests', () => {
    expect(formatToolCall('begin', {})).toBe('begin()');
    expect(formatToolCall('begin', null)).toBe('begin()');
    expect(formatToolCall('sweep', { raw: '{"at_m":115}' })).toBe('sweep({"at_m":115})');
  });

  it('shortens a long description', () => {
    expect(formatToolCall('zoom', { what: 'x'.repeat(80) }).length).toBeLessThan(60);
  });
});

describe('text helpers', () => {
  it('collapses by lines and by characters', () => {
    expect(collapseText('a\nb', 5)).toEqual({ head: 'a\nb', truncated: false });
    expect(collapseText('1\n2\n3\n4', 2)).toEqual({ head: '1\n2', truncated: true });
    expect(collapseText('x'.repeat(50), 5, 10)).toEqual({ head: 'x'.repeat(10), truncated: true });
  });

  it('formats a clock in UTC and tolerates junk', () => {
    expect(formatClock('2026-11-20T14:50:02.99+00:00')).toBe('14:50:02');
    expect(formatClock(null)).toBe('');
    expect(formatClock('nope')).toBe('');
  });

  it('reads the photo index from a file name', () => {
    expect(photoOfFile('03_t_abc.jpg')).toBe(3);
    expect(photoOfFile('01_2.jpg')).toBe(1);
    expect(photoOfFile('aerial.jpg')).toBeNull();
  });
});

describe('helperItem', () => {
  it('describes a scanner finding', () => {
    const it = helperItem(
      {
        at: 't',
        scan: 1,
        piece: '01_1.jpg',
        status: 200,
        seconds: 3,
        reply: reply('```json\n{"sign": true, "x": 6, "y": 7}\n```'),
      },
      4,
      2,
    );
    expect(it).toMatchObject({
      helper: 'scanner',
      side: 'system',
      seq: 2,
      photos: [1],
      text: 'Possible sign at (6, 7).',
      detail: 'piece 01_1.jpg',
    });
  });

  it('summarises a confirmer verdict and flags failures', () => {
    const ok = helperItem(
      {
        confirm: 1,
        photo: '03_t.jpg',
        status: 200,
        reply: reply('{"note": "A sign.", "logo": "yes", "shelter": "no"}'),
      },
      1,
      null,
    );
    expect(ok.text).toBe('A sign.\nYes: logo.');
    expect(ok.photos).toEqual([3]);
    const bad = helperItem({ scan: 2, piece: '02_1.jpg', status: 500 }, 2, null);
    expect(bad.error).toBe('HTTP 500');
  });
});

describe('buildChat', () => {
  const transcript = [
    {
      at: '2026-01-01T10:00:00+00:00',
      turn: 1,
      finish: 'tool_calls',
      reasoning: null,
      content: null,
    },
    {
      at: '2026-01-01T10:00:05+00:00',
      scan: 1,
      piece: '01_1.jpg',
      status: 200,
      reply: reply('{"sign": false}'),
    },
    { at: '2026-01-01T10:00:06+00:00', turn: 1, tool: 'begin', result: 'ok', images: [] },
    {
      at: '2026-01-01T10:00:10+00:00',
      turn: 2,
      finish: 'tool_calls',
      content: 'I will look ahead.',
    },
    {
      at: '2026-01-01T10:00:12+00:00',
      confirm: 1,
      photo: '03_t.jpg',
      status: 200,
      reply: reply('{"note": "n"}'),
    },
    { at: '2026-01-01T10:00:13+00:00', turn: 2, tool: 'look', result: 'r', images: [] },
  ];

  const run = exploration('c1', {
    transcript,
    photo_list: [photo(1), photo(3)],
    event_list: [
      event(1, {
        kind: 'begin',
        summary: 'STOP',
        photos: [1],
        raw: { request: {}, response: 'STOP' },
      }),
      event(2, { kind: 'thought', raw: { request: null, response: 'I will look ahead.' } }),
      event(3, {
        kind: 'look',
        photos: [3],
        photos_used: 3,
        raw: { request: { from_m: 5 }, response: 'PHOTO 3' },
      }),
    ],
  });

  it('interleaves calls, helpers, results and thoughts with times', () => {
    const items = buildChat(run);
    expect(items.map((i) => i.id)).toEqual([
      'e1-call',
      'h1',
      'e1-result',
      'e2',
      'e3-call',
      'h4',
      'e3-result',
      'outcome',
    ]);
    expect(items[0]).toMatchObject({
      side: 'ai',
      label: 'begin()',
      at: '2026-01-01T10:00:00+00:00',
    });
    expect(items[2]).toMatchObject({ side: 'system', at: '2026-01-01T10:00:06+00:00' });
    expect(items[3]).toMatchObject({ kind: 'thought', side: 'ai', text: 'I will look ahead.' });
    expect(items[5]).toMatchObject({ helper: 'confirmer', seq: 3 });
  });

  it('marks the first message of each side run', () => {
    expect(buildChat(run).map((i) => i.first)).toEqual([
      true,
      true,
      false,
      true,
      false,
      true,
      false,
      true,
    ]);
  });

  it('keeps a pending call open with its helpers and no outcome while live', () => {
    const live = exploration('c2', {
      live: true,
      transcript: [transcript[0], transcript[1]],
      event_list: [
        event(1, {
          kind: 'begin',
          pending: true,
          summary: 'running…',
          raw: { request: {}, response: null },
        }),
      ],
    });
    const items = buildChat(live);
    expect(items.map((i) => i.id)).toEqual(['e1-call', 'h1']);
    expect(items[0].pending).toBe(true);
  });

  it('marks errors and closes with the outcome', () => {
    const bad = exploration('c3', {
      transcript: [],
      report: 'Done.',
      event_list: [
        event(1, {
          kind: 'sweep',
          error: 'too far',
          raw: { request: { raw: '{}' }, response: 'too far' },
        }),
      ],
    });
    const items = buildChat(bad);
    expect(items[1]).toMatchObject({ kind: 'result', error: 'too far', text: 'too far' });
    expect(items.at(-1)).toMatchObject({ kind: 'outcome', text: 'Done.', title: 'Found' });
  });

  it('shows photos no event refers to before the first event that had them', () => {
    const crashed = exploration('c4', {
      transcript: [],
      photo_list: [photo(1), photo(2), photo(3), photo(4)],
      event_list: [
        event(1, { kind: 'begin', error: 'begin() was already called', photos_used: 3 }),
        event(2, { kind: 'zoom', photos: [4], photos_used: 4 }),
      ],
    });
    const items = buildChat(crashed);
    expect(items.map((i) => i.id)).toEqual([
      'lost-1',
      'e1-call',
      'e1-result',
      'e2-call',
      'e2-result',
      'outcome',
    ]);
    expect(items[0]).toMatchObject({ side: 'system', photos: [1, 2, 3] });
    expect(items[0].text).toContain('Photos taken during a call that failed: 1');
    const shown = items.flatMap((i) => (i.kind === 'result' ? i.photos : []));
    expect(shown.sort()).toEqual([1, 2, 3, 4]);
  });
});
