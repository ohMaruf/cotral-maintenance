export class QuietTracker {
  private inflight = new Set<string>();
  private lastActivity: number;
  total = 0;

  constructor(
    private readonly now: () => number = () => Date.now(),
    readonly quietMs = 800,
  ) {
    this.lastActivity = now();
  }

  start(id: string): void {
    this.total++;
    this.inflight.add(id);
    this.lastActivity = this.now();
  }

  finish(id: string): void {
    this.inflight.delete(id);
    this.lastActivity = this.now();
  }

  reset(): void {
    this.total = 0;
    this.inflight.clear();
    this.lastActivity = this.now();
  }

  isQuiet(): boolean {
    return this.inflight.size === 0 && this.now() - this.lastActivity >= this.quietMs;
  }
}
