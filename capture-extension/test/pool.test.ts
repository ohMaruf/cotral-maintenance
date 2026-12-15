import { describe, expect, it } from "vitest";
import { Pool } from "../src/pool";

const tick = () => new Promise<void>((resolve) => setTimeout(resolve, 0));

describe("Pool", () => {
  it("runs as many jobs at once as it has slots", async () => {
    const pool = new Pool(["a", "b"]);
    const release: (() => void)[] = [];
    const running: string[] = [];
    const jobs = [1, 2, 3].map(() =>
      pool.run(async (slot) => {
        running.push(slot);
        await new Promise<void>((resolve) => release.push(resolve));
        return slot;
      }),
    );
    await tick();
    expect(running).toHaveLength(2);
    expect(new Set(running).size).toBe(2);
    release.shift()!();
    await tick();
    await tick();
    expect(running).toHaveLength(3);
    release.forEach((r) => r());
    expect((await Promise.all(jobs)).sort()).toHaveLength(3);
    expect(pool.free).toBe(2);
  });

  it("frees the slot when a job fails", async () => {
    const pool = new Pool(["a"]);
    await expect(pool.run(async () => Promise.reject(new Error("no")))).rejects.toThrow("no");
    expect(await pool.run(async (slot) => slot)).toBe("a");
  });
});
