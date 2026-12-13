import { Exploration, ExplorationEvent } from '../../core/api/api.types';
import {
  OutcomeTone,
  formatMeters,
  outcomeInfo,
  towardLabel,
} from '../../shared/lib/explore-format';
import { orderedEvents } from './explore-view';
import { resultText } from './event-kind';

export type ChatSide = 'ai' | 'system';
export type ChatKind = 'thought' | 'call' | 'result' | 'helper' | 'outcome';
export type HelperName = 'scanner' | 'confirmer';

export interface ChatItem {
  id: string;
  kind: ChatKind;
  side: ChatSide;
  seq: number | null;
  at: string | null;
  text: string;
  tool: string | null;
  label: string | null;
  error: string | null;
  pending: boolean;
  photos: number[];
  images: string[];
  photosUsed: number | null;
  budgetUsed: number | null;
  seconds: number | null;
  helper: HelperName | null;
  title: string | null;
  detail: string | null;
  tone: OutcomeTone | null;
  raw: { request: unknown; response: unknown } | null;
  first: boolean;
}

type Line = Record<string, unknown>;

const BASE: ChatItem = {
  id: '',
  kind: 'thought',
  side: 'ai',
  seq: null,
  at: null,
  text: '',
  tool: null,
  label: null,
  error: null,
  pending: false,
  photos: [],
  images: [],
  photosUsed: null,
  budgetUsed: null,
  seconds: null,
  helper: null,
  title: null,
  detail: null,
  tone: null,
  raw: null,
  first: false,
};

function item(fields: Partial<ChatItem>): ChatItem {
  return { ...BASE, ...fields };
}

function isLine(value: unknown): value is Line {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function str(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

function num(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function signed(n: number): string {
  return n > 0 ? `+${n}` : String(n);
}

function plain(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return String(value);
  return JSON.stringify(value);
}

const WHAT_CHARS = 36;

function argPart(key: string, value: unknown): string {
  switch (key) {
    case 'at_m':
    case 'from_m':
      return typeof value === 'number'
        ? `${key === 'at_m' ? 'at' : 'from'} ${signed(value)} m`
        : `${key} ${plain(value)}`;
    case 'what': {
      const text = plain(value).replace(/\s+/g, ' ').trim();
      return `"${text.length > WHAT_CHARS ? `${text.slice(0, WHAT_CHARS - 1)}…` : text}"`;
    }
    case 'raw':
      return plain(value);
    default:
      return `${key.replaceAll('_', ' ')} ${plain(value)}`;
  }
}

export function formatToolCall(name: string, request: unknown): string {
  if (!isLine(request)) return `${name}()`;
  const parts = Object.entries(request)
    .filter(([, v]) => v !== null && v !== undefined)
    .map(([k, v]) => argPart(k, v));
  return `${name}(${parts.join(', ')})`;
}

export function formatClock(at: string | null): string {
  if (!at) return '';
  const t = Date.parse(at);
  return Number.isNaN(t) ? '' : new Date(t).toISOString().slice(11, 19);
}

export function collapseText(
  text: string,
  maxLines = 5,
  maxChars = 600,
): { head: string; truncated: boolean } {
  const lines = text.split('\n');
  let head = lines.slice(0, maxLines).join('\n');
  let truncated = lines.length > maxLines;
  if (head.length > maxChars) {
    head = head.slice(0, maxChars).trimEnd();
    truncated = true;
  }
  return { head, truncated };
}

export function photoOfFile(file: unknown): number | null {
  const m = /^(\d+)_/.exec(typeof file === 'string' ? file : '');
  return m ? Number(m[1]) : null;
}

function replyText(line: Line): string {
  const reply = line['reply'];
  if (!isLine(reply)) return '';
  const choices = reply['choices'];
  const first = Array.isArray(choices) ? choices[0] : null;
  const message = isLine(first) ? first['message'] : null;
  if (!isLine(message)) return '';
  return (str(message['content']) ?? str(message['reasoning']) ?? '').trim();
}

function parseJson(text: string): Line | null {
  const body = text
    .replace(/^```(?:json)?\s*/i, '')
    .replace(/```\s*$/, '')
    .trim();
  try {
    const parsed: unknown = JSON.parse(body);
    return isLine(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

function scannerText(reply: string): string {
  const json = parseJson(reply);
  if (!json || typeof json['sign'] !== 'boolean') return reply;
  if (!json['sign']) return 'No sign in this piece.';
  const x = num(json['x']);
  const y = num(json['y']);
  return x !== null && y !== null ? `Possible sign at (${x}, ${y}).` : 'Possible sign.';
}

function confirmerText(reply: string): string {
  const json = parseJson(reply);
  if (!json) return reply;
  const note = str(json['note']);
  const yes = Object.entries(json)
    .filter(([, v]) => v === 'yes')
    .map(([k]) => k.replaceAll('_', ' '));
  const plate = str(json['plate_text']);
  return [
    note,
    yes.length > 0 ? `Yes: ${yes.join(', ')}.` : null,
    plate ? `Plate reads "${plate}".` : null,
  ]
    .filter((p): p is string => p !== null)
    .join('\n');
}

export function helperItem(line: Line, index: number, seq: number | null): ChatItem {
  const scanner = 'scan' in line;
  const reply = replyText(line);
  const status = num(line['status']);
  const failed = status !== null && status !== 200;
  const file = scanner ? line['piece'] : line['photo'];
  const photo = photoOfFile(file);
  const attempt = num(line['attempt']);
  const detail = [
    scanner ? `piece ${plain(file)}` : photo !== null ? `photo ${photo}` : null,
    attempt !== null && attempt > 1 ? `attempt ${attempt}` : null,
  ]
    .filter((p): p is string => p !== null)
    .join(' · ');
  return item({
    id: `h${index}`,
    kind: 'helper',
    side: 'system',
    seq,
    at: str(line['at']),
    text: failed
      ? `Request failed (HTTP ${status}).`
      : scanner
        ? scannerText(reply)
        : confirmerText(reply),
    error: failed ? `HTTP ${status}` : null,
    helper: scanner ? 'scanner' : 'confirmer',
    title: scanner ? 'Scanner' : 'Confirmer',
    detail,
    photos: photo !== null ? [photo] : [],
    seconds: num(line['seconds']),
    raw: { request: null, response: line['reply'] ?? null },
  });
}

interface Timed {
  index: number;
  type: 'thought' | 'tool';
  tool: string | null;
  at: string | null;
  doneAt: string | null;
}

function timeline(lines: Line[]): Timed[] {
  const turnAt = new Map<number, string>();
  const timed: Timed[] = [];
  lines.forEach((line, index) => {
    if ('tool' in line) {
      const turn = num(line['turn']);
      timed.push({
        index,
        type: 'tool',
        tool: str(line['tool']),
        at: (turn !== null ? turnAt.get(turn) : undefined) ?? str(line['at']),
        doneAt: str(line['at']),
      });
      return;
    }
    const turn = num(line['turn']);
    if (turn !== null && 'finish' in line) {
      const at = str(line['at']);
      if (at) turnAt.set(turn, at);
    }
    for (const key of ['reasoning', 'content']) {
      const text = line[key];
      if (typeof text === 'string' && text.trim()) {
        timed.push({
          index,
          type: 'thought',
          tool: null,
          at: str(line['at']),
          doneAt: str(line['at']),
        });
      }
    }
  });
  return timed;
}

function isHelper(line: Line): boolean {
  return 'scan' in line || 'confirm' in line;
}

function helpersBetween(lines: Line[], after: number, before: number, seq: number | null) {
  const out: ChatItem[] = [];
  for (let i = after + 1; i < Math.min(before, lines.length); i++) {
    if (isHelper(lines[i])) out.push(helperItem(lines[i], i, seq));
  }
  return out;
}

function eventItems(e: ExplorationEvent, entry: Timed | null, helpers: ChatItem[]): ChatItem[] {
  const at = entry?.at ?? null;
  const common = {
    seq: e.seq,
    photosUsed: e.photos_used,
    budgetUsed: e.budget_used,
    raw: e.raw,
  };
  if (e.kind === 'thought') {
    const text = typeof e.raw.response === 'string' ? e.raw.response : e.summary;
    return [item({ ...common, id: `e${e.seq}`, kind: 'thought', side: 'ai', at, text })];
  }
  const call = item({
    ...common,
    id: `e${e.seq}-call`,
    kind: 'call',
    side: 'ai',
    at,
    tool: e.kind,
    label: formatToolCall(e.kind, e.raw.request),
    error: e.error,
    pending: e.pending,
    photos: e.photos,
  });
  if (e.pending) return [call, ...helpers];
  const result = item({
    ...common,
    id: `e${e.seq}-result`,
    kind: 'result',
    side: 'system',
    at: entry?.doneAt ?? null,
    tool: e.kind,
    text: e.error ?? (resultText(e) || e.summary),
    error: e.error,
    photos: e.photos,
    images: e.images,
  });
  return [call, ...helpers, result];
}

export function outcomeItem(run: Exploration): ChatItem {
  const info = outcomeInfo(run.outcome);
  const detail = [
    run.err_gtfs_m !== null ? `GTFS ${formatMeters(run.err_gtfs_m)} off` : null,
    run.err_found_m !== null ? `submitted ${formatMeters(run.err_found_m)} off` : null,
  ]
    .filter((p): p is string => p !== null)
    .join(' · ');
  return item({
    id: 'outcome',
    kind: 'outcome',
    side: 'system',
    at: run.finished_at,
    title: info.label,
    tone: info.tone,
    text: run.report ?? run.outcome_reason?.replaceAll('_', ' ') ?? '',
    detail: detail || null,
    photos: run.stop_photos,
    budgetUsed: run.budget_used,
  });
}

export function unreferencedPhotoItems(
  run: Exploration,
  events: ExplorationEvent[],
): Map<number | null, ChatItem> {
  const referenced = new Set(events.flatMap((e) => e.photos));
  const groups = new Map<number | null, number[]>();
  for (const p of run.photo_list) {
    if (referenced.has(p.index)) continue;
    const anchor = events.find((e) => e.photos_used >= p.index)?.seq ?? null;
    groups.set(anchor, [...(groups.get(anchor) ?? []), p.index]);
  }
  const items = new Map<number | null, ChatItem>();
  for (const [anchor, indexes] of groups) {
    const names = indexes.map((i) => {
      const photo = run.photo_list.find((p) => p.index === i);
      return photo ? `${i} (${towardLabel(photo, run.photo_list)})` : String(i);
    });
    items.set(
      anchor,
      item({
        id: `lost-${anchor ?? 'end'}`,
        kind: 'result',
        side: 'system',
        text: `Photos taken during a call that failed: ${names.join(', ')}.`,
        photos: indexes,
      }),
    );
  }
  return items;
}

export function markAuthors(items: ChatItem[]): ChatItem[] {
  return items.map((it, i) => {
    const prev = items[i - 1];
    return {
      ...it,
      first: i === 0 || prev.side !== it.side || prev.kind === 'outcome' || it.kind === 'outcome',
    };
  });
}

export function buildChat(run: Exploration): ChatItem[] {
  const lines = run.transcript.filter(isLine);
  const timed = timeline(lines);
  const items: ChatItem[] = [];
  let cursor = 0;
  let previousLine = -1;
  const ordered = orderedEvents(run);
  const lost = unreferencedPhotoItems(run, ordered);
  for (const e of ordered) {
    const before = lost.get(e.seq);
    if (before) items.push(before);
    const wanted = e.kind === 'thought' ? 'thought' : 'tool';
    const at = timed.findIndex(
      (t, i) => i >= cursor && t.type === wanted && (wanted === 'thought' || t.tool === e.kind),
    );
    const entry = at >= 0 && !e.pending ? timed[at] : null;
    if (entry) cursor = at + 1;
    const helpers = e.pending
      ? helpersBetween(lines, previousLine, lines.length, e.seq)
      : entry
        ? helpersBetween(lines, previousLine, entry.index, e.seq)
        : [];
    if (entry) previousLine = entry.index;
    if (e.pending) previousLine = lines.length;
    items.push(...eventItems(e, entry, helpers));
  }
  const lastSeq = items.filter((i) => i.seq !== null).at(-1)?.seq ?? null;
  items.push(...helpersBetween(lines, previousLine, lines.length, lastSeq));
  const after = lost.get(null);
  if (after && !run.live) items.push(after);
  if (!run.live) items.push(outcomeItem(run));
  return markAuthors(items);
}
