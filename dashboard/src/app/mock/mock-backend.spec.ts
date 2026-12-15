import { MockBackend } from './mock-backend';

describe('MockBackend /api/stops', () => {
  let backend: MockBackend;

  beforeEach(() => {
    vi.useFakeTimers();
    backend = new MockBackend();
  });

  afterEach(() => vi.useRealTimers());

  it('serves compact rows for thousands of stops', () => {
    const res = backend.handle('GET', '/api/stops', new URLSearchParams(), {});
    const rows = res.body as [string, string, number, number][];
    expect(res.status).toBe(200);
    expect(rows.length).toBeGreaterThan(3000);
    expect(rows[0]).toEqual([
      expect.any(String),
      expect.any(String),
      expect.any(Number),
      expect.any(Number),
    ]);
  });

  it('includes twins: same name, within 50 m', () => {
    const rows = (
      backend.handle('GET', '/api/stops', new URLSearchParams(), {}).body as [
        string,
        string,
        number,
        number,
      ][]
    ).slice(0, 80);
    const byName = new Map<string, number>();
    for (const [, name] of rows) byName.set(name, (byName.get(name) ?? 0) + 1);
    expect([...byName.values()].some((n) => n === 2)).toBe(true);
  });

  it('keeps the search route working next to the list route', () => {
    const res = backend.handle('GET', '/api/stops/search', new URLSearchParams('q=Podgora'), {});
    expect((res.body as unknown[]).length).toBeGreaterThan(0);
  });
});
