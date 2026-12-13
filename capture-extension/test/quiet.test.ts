import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QuietTracker } from "../src/quiet";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("QuietTracker", () => {
  it("is quiet only after 800 ms without activity", () => {
    const t = new QuietTracker();
    vi.advanceTimersByTime(799);
    expect(t.isQuiet()).toBe(false);
    vi.advanceTimersByTime(1);
    expect(t.isQuiet()).toBe(true);
  });

  it("is not quiet while a request is in flight", () => {
    const t = new QuietTracker();
    t.start("a");
    vi.advanceTimersByTime(2000);
    expect(t.isQuiet()).toBe(false);
    t.finish("a");
    expect(t.isQuiet()).toBe(false);
    vi.advanceTimersByTime(800);
    expect(t.isQuiet()).toBe(true);
  });

  it("ignores a long-lived request but names it", () => {
    const t = new QuietTracker();
    t.start("poll", "https://www.google.com/maps/vt/poll?x=1");
    vi.advanceTimersByTime(2999);
    expect(t.isQuiet()).toBe(false);
    vi.advanceTimersByTime(1);
    expect(t.isQuiet()).toBe(true);
    expect(t.busyUrls()).toEqual(["https://www.google.com/maps/vt/poll"]);
  });

  it("is not quiet right after a new request even when an old one is long-lived", () => {
    const t = new QuietTracker();
    t.start("poll");
    vi.advanceTimersByTime(4000);
    t.start("tile");
    t.finish("tile");
    vi.advanceTimersByTime(500);
    expect(t.isQuiet()).toBe(false);
    vi.advanceTimersByTime(300);
    expect(t.isQuiet()).toBe(true);
  });

  it("tracks several requests and redirects with the same id", () => {
    const t = new QuietTracker();
    t.start("a");
    t.start("b");
    t.start("a");
    t.finish("a");
    vi.advanceTimersByTime(2000);
    expect(t.isQuiet()).toBe(false);
    t.finish("b");
    vi.advanceTimersByTime(800);
    expect(t.isQuiet()).toBe(true);
  });

  it("counts requests since reset", () => {
    const t = new QuietTracker();
    t.start("a");
    t.finish("a");
    expect(t.total).toBe(1);
    t.reset();
    expect(t.total).toBe(0);
    expect(t.isQuiet()).toBe(false);
  });
});
