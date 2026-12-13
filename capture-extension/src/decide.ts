import type { CaptureError, RenderedView } from "./protocol";
import { viewMismatch } from "./view";

export const CAPTURE_TIMEOUT_MS = 20000;
export const SETTLE_MS = 8000;

export interface Observation {
  elapsedMs: number;
  consent: boolean;
  loaded: boolean;
  parsed: RenderedView | null;
  hasCanvas: boolean;
  quiet: boolean;
}

export type Step =
  | { kind: "wait" }
  | { kind: "capture" }
  | { kind: "fail"; code: CaptureError["code"]; message: string };

export function decide(expected: RenderedView, obs: Observation): Step {
  if (obs.consent) {
    return {
      kind: "fail",
      code: "capture_failed",
      message: "Google consent page is showing: accept it once by hand in the capture window, then retry",
    };
  }
  const mismatch = obs.parsed ? viewMismatch(expected, obs.parsed) : "page URL has no panorama view";
  if (!mismatch && obs.hasCanvas && obs.quiet) return { kind: "capture" };
  if (obs.elapsedMs >= CAPTURE_TIMEOUT_MS) {
    return { kind: "fail", code: "timeout", message: `view not ready after ${CAPTURE_TIMEOUT_MS} ms (${mismatch ?? "network busy"})` };
  }
  if (obs.elapsedMs >= SETTLE_MS && obs.loaded && obs.quiet) {
    if (!obs.parsed || !obs.hasCanvas) {
      return { kind: "fail", code: "no_panorama", message: "page loaded but shows no panorama" };
    }
    if (mismatch) return { kind: "fail", code: "wrong_view", message: mismatch };
  }
  return { kind: "wait" };
}
