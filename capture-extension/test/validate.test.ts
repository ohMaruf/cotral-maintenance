import { describe, expect, it } from "vitest";
import { validateRequest } from "../src/validate";

const ok = {
  type: "capture",
  id: "1",
  pano_id: "Q6DEybtcDq4KdS2CYAn0vA",
  heading: 344.87,
  pitch: 1.97,
  vfov: 15,
  viewport: { width: 1200, height: 800 },
};

describe("validateRequest", () => {
  it("accepts a good request", () => {
    expect(validateRequest(ok)).toBeNull();
  });

  it("accepts the vfov bounds", () => {
    expect(validateRequest({ ...ok, vfov: 15 })).toBeNull();
    expect(validateRequest({ ...ok, vfov: 90 })).toBeNull();
  });

  it("rejects vfov outside [15, 90]", () => {
    expect(validateRequest({ ...ok, vfov: 14.9 })).toMatch(/vfov/);
    expect(validateRequest({ ...ok, vfov: 90.1 })).toMatch(/vfov/);
  });

  it("rejects bad pitch, heading and pano id", () => {
    expect(validateRequest({ ...ok, pitch: 91 })).toMatch(/pitch/);
    expect(validateRequest({ ...ok, heading: Number.NaN })).toMatch(/heading/);
    expect(validateRequest({ ...ok, heading: "1" })).toMatch(/heading/);
    expect(validateRequest({ ...ok, pano_id: "a&b=c" })).toMatch(/pano_id/);
    expect(validateRequest({ ...ok, pano_id: "" })).toMatch(/pano_id/);
  });

  it("rejects bad viewports", () => {
    expect(validateRequest({ ...ok, viewport: { width: 0, height: 800 } })).toMatch(/viewport/);
    expect(validateRequest({ ...ok, viewport: { width: 1200.5, height: 800 } })).toMatch(/viewport/);
    expect(validateRequest({ ...ok, viewport: undefined })).toMatch(/viewport/);
  });

  it("rejects non objects and missing id", () => {
    expect(validateRequest(null)).toMatch(/object/);
    expect(validateRequest({ ...ok, id: "" })).toMatch(/id/);
  });
});
