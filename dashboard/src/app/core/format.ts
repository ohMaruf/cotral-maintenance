export function elapsed(startedAt: string | null, now: number): string {
  if (!startedAt) return '0:00';
  const seconds = Math.max(0, Math.floor((now - Date.parse(startedAt)) / 1000));
  return duration(seconds);
}

export function duration(totalSeconds: number): string {
  const s = Math.max(0, Math.round(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, '0');
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

export function minutes(totalSeconds: number): string {
  const m = Math.round(totalSeconds / 60);
  return m < 1 ? 'under 1 min' : `${m} min`;
}

export function ago(iso: string | null, now: number): string {
  if (!iso) return '';
  const s = Math.max(0, Math.floor((now - Date.parse(iso)) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

export function haversine(aLat: number, aLon: number, bLat: number, bLon: number): number {
  const rad = Math.PI / 180;
  const dLat = (bLat - aLat) * rad;
  const dLon = (bLon - aLon) * rad;
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(aLat * rad) * Math.cos(bLat * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * 6371000 * Math.asin(Math.sqrt(h));
}

export function meters(value: number): string {
  return value >= 1000 ? `${(value / 1000).toFixed(1)} km` : `${Math.round(value)} m`;
}

export function statusLabel(status: string): string {
  return status.replace(/_/g, ' ');
}

const STOP_ID = /^[\w][\w.-]*$/;

export interface ParsedIds {
  ids: string[];
  duplicates: number;
}

export function parseIdPreview(text: string): ParsedIds {
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith('#'));
  if (lines.length === 0) return { ids: [], duplicates: 0 };
  const delimiter = /[,;\t]/;
  const first = lines[0].split(delimiter).map((c) => c.trim().toLowerCase());
  const headerColumn = delimiter.test(lines[0]) ? first.indexOf('stop_id') : -1;
  const tokens: string[] = [];
  if (headerColumn >= 0) {
    for (const line of lines.slice(1))
      tokens.push((line.split(delimiter)[headerColumn] ?? '').trim());
  } else if (
    lines.some((l) => /[;\t]/.test(l)) ||
    (lines.length > 1 && lines.every((l) => l.includes(',')))
  ) {
    lines.forEach((line, i) => {
      const cell = line.split(delimiter)[0].trim();
      if (i === 0 && !STOP_ID.test(cell)) return;
      tokens.push(cell);
    });
  } else {
    for (const line of lines) tokens.push(...line.split(/[\s,]+/));
  }
  const seen = new Set<string>();
  let duplicates = 0;
  for (const raw of tokens) {
    const t = raw.replace(/^["']|["']$/g, '');
    if (!t || !STOP_ID.test(t)) continue;
    if (seen.has(t)) duplicates += 1;
    else seen.add(t);
  }
  return { ids: [...seen], duplicates };
}
