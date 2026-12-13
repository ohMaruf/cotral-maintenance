import { describe, expect, it } from "vitest";
import { buildPanoUrl, isConsentUrl, parsePanoUrl } from "../src/url";
import { REAL_URL } from "./fixtures";

describe("buildPanoUrl", () => {
  it("builds the pano URL with vertical fov", () => {
    expect(buildPanoUrl({ pano_id: "Q6DEybtcDq4KdS2CYAn0vA", heading: 344.87, pitch: 1.97, vfov: 15 })).toBe(
      "https://www.google.com/maps/@?api=1&map_action=pano&pano=Q6DEybtcDq4KdS2CYAn0vA&heading=344.87&pitch=1.97&fov=15",
    );
  });

  it("keeps negative pitch", () => {
    expect(buildPanoUrl({ pano_id: "a-b_c", heading: 0, pitch: -10, vfov: 90 })).toContain("pitch=-10&fov=90");
  });
});

describe("parsePanoUrl", () => {
  it("parses the real rewritten URL", () => {
    expect(parsePanoUrl(REAL_URL)).toEqual({
      pano_id: "Q6DEybtcDq4KdS2CYAn0vA",
      heading: 344.87,
      pitch: 1.97,
      vfov: 15,
    });
  });

  it("returns null for the api=1 entry URL", () => {
    expect(parsePanoUrl("https://www.google.com/maps/@?api=1&map_action=pano&pano=x")).toBeNull();
  });

  it("returns null for a plain map URL", () => {
    expect(parsePanoUrl("https://www.google.com/maps/@41.45,12.62,15z")).toBeNull();
  });

  it("handles negative pitch (tilt below 90)", () => {
    const url = "https://www.google.com/maps/@1,2,3a,90y,10h,80t/data=!3m1!1sABC-_1!2e0";
    expect(parsePanoUrl(url)).toEqual({ pano_id: "ABC-_1", heading: 10, pitch: -10, vfov: 90 });
  });
});

describe("isConsentUrl", () => {
  it("detects consent.google.com", () => {
    expect(isConsentUrl("https://consent.google.com/m?continue=x")).toBe(true);
    expect(isConsentUrl("https://www.google.com/maps")).toBe(false);
    expect(isConsentUrl("about:blank")).toBe(false);
  });
});
