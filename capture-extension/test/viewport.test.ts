import { describe, expect, it } from "vitest";
import { sizeMatches } from "../src/viewport";

describe("viewport", () => {
  it("matches exactly", () => {
    expect(sizeMatches({ width: 1200, height: 800 }, { width: 1200, height: 800 })).toBe(true);
    expect(sizeMatches({ width: 1200, height: 799 }, { width: 1200, height: 800 })).toBe(false);
  });
});
