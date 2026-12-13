import type { CaptureRequest, RenderedView } from "./protocol";

export function buildPanoUrl(view: Pick<CaptureRequest, "pano_id" | "heading" | "pitch" | "vfov">): string {
  const params = new URLSearchParams({
    api: "1",
    map_action: "pano",
    pano: view.pano_id,
    heading: String(view.heading),
    pitch: String(view.pitch),
    fov: String(view.vfov),
  });
  return `https://www.google.com/maps/@?${params}`;
}

export function parsePanoUrl(url: string): RenderedView | null {
  const match = /\/maps\/@([^/]*)\/data=([^?#]*)/.exec(url);
  if (!match) return null;
  const parts = (match[1] ?? "").split(",");
  const read = (suffix: string): number | null => {
    const part = parts.find((p) => new RegExp(`^-?\\d+(\\.\\d+)?${suffix}$`).test(p));
    return part === undefined ? null : Number(part.slice(0, -suffix.length));
  };
  const vfov = read("y");
  const heading = read("h");
  const tilt = read("t");
  const pano = /!1s([^!]+)/.exec(match[2] ?? "");
  if (vfov === null || heading === null || tilt === null || !pano?.[1]) return null;
  return { pano_id: decodeURIComponent(pano[1]), heading, pitch: Math.round((tilt - 90) * 1e4) / 1e4, vfov };
}

export function isConsentUrl(url: string): boolean {
  try {
    return new URL(url).hostname === "consent.google.com";
  } catch {
    return false;
  }
}
