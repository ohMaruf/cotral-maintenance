import { describe, expect, it } from "vitest";
import { reconnectDelay } from "../src/backoff";

describe("reconnectDelay", () => {
  it("doubles from 1 s and caps at 10 s", () => {
    expect([0, 1, 2, 3, 4, 5, 50].map(reconnectDelay)).toEqual([1000, 2000, 4000, 8000, 10000, 10000, 10000]);
  });
});
