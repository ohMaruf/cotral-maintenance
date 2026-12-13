import { describe, expect, it } from "vitest";
import { decide, type Observation } from "../src/decide";

const expected = { pano_id: "P", heading: 10, pitch: 0, vfov: 15 };
const ready: Observation = { elapsedMs: 4000, consent: false, loaded: true, parsed: expected, hasCanvas: true, quiet: true };

describe("decide", () => {
  it("captures when view matches, canvas present and network quiet", () => {
    expect(decide(expected, ready)).toEqual({ kind: "capture" });
  });

  it("waits while the network is busy", () => {
    expect(decide(expected, { ...ready, quiet: false })).toEqual({ kind: "wait" });
  });

  it("waits while the URL still shows another view early on", () => {
    expect(decide(expected, { ...ready, parsed: { ...expected, pano_id: "X" }, elapsedMs: 3000 })).toEqual({ kind: "wait" });
  });

  it("fails wrong_view once settled and quiet", () => {
    const step = decide(expected, { ...ready, parsed: { ...expected, heading: 30 }, elapsedMs: 9000 });
    expect(step).toMatchObject({ kind: "fail", code: "wrong_view" });
  });

  it("fails no_panorama when settled without view or canvas", () => {
    expect(decide(expected, { ...ready, parsed: null, hasCanvas: false, elapsedMs: 9000 })).toMatchObject({ code: "no_panorama" });
    expect(decide(expected, { ...ready, hasCanvas: false, elapsedMs: 9000 })).toMatchObject({ code: "no_panorama" });
  });

  it("times out after 20 s", () => {
    expect(decide(expected, { ...ready, quiet: false, elapsedMs: 20000 })).toMatchObject({ kind: "fail", code: "timeout" });
  });

  it("refuses the consent page", () => {
    const step = decide(expected, { ...ready, consent: true });
    expect(step).toMatchObject({ kind: "fail", code: "capture_failed" });
    expect((step as { message: string }).message).toMatch(/accept it once by hand/);
  });
});
