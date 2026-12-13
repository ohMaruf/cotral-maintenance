import type { RenderedView } from "./protocol";

export const VIEW_TOLERANCE_DEG = 0.05;

export function headingDelta(a: number, b: number): number {
  const d = (((a - b) % 360) + 360) % 360;
  return Math.min(d, 360 - d);
}

export function viewMismatch(expected: RenderedView, actual: RenderedView): string | null {
  if (expected.pano_id !== actual.pano_id) {
    return `pano ${actual.pano_id} rendered instead of ${expected.pano_id}`;
  }
  const checks: [string, number, number][] = [
    ["heading", headingDelta(expected.heading, actual.heading), actual.heading],
    ["pitch", Math.abs(expected.pitch - actual.pitch), actual.pitch],
    ["vfov", Math.abs(expected.vfov - actual.vfov), actual.vfov],
  ];
  for (const [name, delta, value] of checks) {
    if (delta > VIEW_TOLERANCE_DEG + 1e-9) {
      const wanted = { heading: expected.heading, pitch: expected.pitch, vfov: expected.vfov }[name];
      return `${name} is ${value} instead of ${wanted}`;
    }
  }
  return null;
}
