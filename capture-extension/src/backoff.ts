export const BACKOFF_MIN_MS = 1000;
export const BACKOFF_MAX_MS = 10000;

export function reconnectDelay(attempt: number): number {
  return Math.min(BACKOFF_MIN_MS * 2 ** Math.max(0, attempt), BACKOFF_MAX_MS);
}
