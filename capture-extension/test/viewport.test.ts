import { describe, expect, it } from "vitest";
import { correctedOuterSize, sizeMatches } from "../src/viewport";

describe("viewport math", () => {
  it("adds the chrome overhead to the outer size", () => {
    const outer = { width: 1200, height: 900 };
    const inner = { width: 1200, height: 828 };
    expect(correctedOuterSize(outer, inner, { width: 1200, height: 800 })).toEqual({ width: 1200, height: 872 });
  });

  it("shrinks when the page is too large", () => {
    expect(correctedOuterSize({ width: 1000, height: 800 }, { width: 1000, height: 770 }, { width: 640, height: 480 })).toEqual({
      width: 640,
      height: 510,
    });
  });

  it("matches exactly", () => {
    expect(sizeMatches({ width: 1200, height: 800 }, { width: 1200, height: 800 })).toBe(true);
    expect(sizeMatches({ width: 1200, height: 799 }, { width: 1200, height: 800 })).toBe(false);
  });
});
