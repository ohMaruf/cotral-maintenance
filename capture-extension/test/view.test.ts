import { describe, expect, it } from "vitest";
import { headingDelta, viewMismatch } from "../src/view";

const base = { pano_id: "P", heading: 344.87, pitch: 1.97, vfov: 15 };

describe("headingDelta", () => {
  it("wraps around 360", () => {
    expect(headingDelta(359.98, 0.02)).toBeCloseTo(0.04);
    expect(headingDelta(0.02, 359.98)).toBeCloseTo(0.04);
    expect(headingDelta(10, 190)).toBe(180);
    expect(headingDelta(-1, 359)).toBe(0);
  });
});

describe("viewMismatch", () => {
  it("accepts identical views", () => {
    expect(viewMismatch(base, base)).toBeNull();
  });

  it("accepts differences within 0.05", () => {
    expect(viewMismatch(base, { ...base, heading: 344.9, pitch: 2.0, vfov: 15.05 })).toBeNull();
  });

  it("accepts heading wraparound within tolerance", () => {
    expect(viewMismatch({ ...base, heading: 359.99 }, { ...base, heading: 0.03 })).toBeNull();
  });

  it("rejects heading beyond tolerance", () => {
    expect(viewMismatch(base, { ...base, heading: 345 })).toMatch(/heading/);
  });

  it("rejects heading beyond tolerance across wraparound", () => {
    expect(viewMismatch({ ...base, heading: 359.9 }, { ...base, heading: 0.1 })).toMatch(/heading/);
  });

  it("rejects pitch and vfov differences", () => {
    expect(viewMismatch(base, { ...base, pitch: 2.1 })).toMatch(/pitch/);
    expect(viewMismatch(base, { ...base, vfov: 16 })).toMatch(/vfov/);
  });

  it("rejects another pano", () => {
    expect(viewMismatch(base, { ...base, pano_id: "Q" })).toMatch(/pano/);
  });
});
