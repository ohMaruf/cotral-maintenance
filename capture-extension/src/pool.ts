export class Pool<S> {
  private idle: S[];
  private waiting: ((slot: S) => void)[] = [];

  constructor(slots: S[]) {
    this.idle = [...slots];
  }

  get free(): number {
    return this.idle.length;
  }

  async run<T>(job: (slot: S) => Promise<T>): Promise<T> {
    const slot = this.idle.pop() ?? (await new Promise<S>((resolve) => this.waiting.push(resolve)));
    try {
      return await job(slot);
    } finally {
      const next = this.waiting.shift();
      if (next) next(slot);
      else this.idle.push(slot);
    }
  }
}
