export class QuietTracker {
  private inflight = new Map<string, { url: string; since: number }>();
  private lastActivity: number;
  total = 0;

  constructor(
    private readonly now: () => number = () => Date.now(),
    readonly quietMs = 800,
    readonly longLivedMs = 3000,
  ) {
    this.lastActivity = now();
  }

  start(id: string, url = ""): void {
    this.total++;
    this.inflight.set(id, { url, since: this.inflight.get(id)?.since ?? this.now() });
    this.lastActivity = this.now();
  }

  finish(id: string): void {
    if (this.inflight.delete(id)) this.lastActivity = this.now();
  }

  reset(): void {
    this.total = 0;
    this.inflight.clear();
    this.lastActivity = this.now();
  }

  private loading(): { url: string; since: number }[] {
    const now = this.now();
    return [...this.inflight.values()].filter((r) => now - r.since < this.longLivedMs);
  }

  isQuiet(): boolean {
    const loading = this.loading();
    const lastStart = Math.max(this.lastActivity, ...loading.map((r) => r.since));
    return loading.length === 0 && this.now() - lastStart >= this.quietMs;
  }

  busyUrls(limit = 3): string[] {
    return [...this.inflight.values()].slice(0, limit).map((r) => r.url.split("?")[0]!.slice(0, 100));
  }
}
