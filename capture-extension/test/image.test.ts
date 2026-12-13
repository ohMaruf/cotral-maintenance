import { describe, expect, it } from "vitest";
import { isBlank } from "../src/image";

describe("isBlank", () => {
  it("flags a uniform frame", () => {
    expect(isBlank(new Uint8ClampedArray(4 * 1000).fill(200))).toBe(true);
  });

  it("passes a frame with variation", () => {
    const pixels = new Uint8ClampedArray(4 * 1000).fill(200);
    pixels[4 * 97] = 20;
    expect(isBlank(pixels)).toBe(false);
  });
});
