import { describe, expect, it } from "vitest";
import { framesMatch, isBlank } from "../src/image";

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

describe("framesMatch", () => {
  const frame = (value: (i: number) => number) => Uint8ClampedArray.from({ length: 4 * 1000 }, (_, i) => value(i));

  it("accepts identical and nearly identical frames", () => {
    const a = frame((i) => i % 251);
    expect(framesMatch(a, a)).toBe(true);
    expect(framesMatch(a, frame((i) => (i % 251) + 1))).toBe(true);
  });

  it("rejects a frame that is still changing", () => {
    expect(framesMatch(frame((i) => i % 251), frame((i) => (i * 7) % 251))).toBe(false);
  });

  it("rejects frames of different sizes", () => {
    expect(framesMatch(frame(() => 0), Uint8ClampedArray.from({ length: 8 }))).toBe(false);
  });
});
