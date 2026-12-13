import { MAX_VFOV, MIN_VFOV } from "./protocol";

const MAX_VIEWPORT_SIDE = 8000;

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function side(value: unknown): boolean {
  return Number.isInteger(value) && (value as number) >= 100 && (value as number) <= MAX_VIEWPORT_SIDE;
}

export function validateRequest(request: unknown): string | null {
  if (typeof request !== "object" || request === null) return "request is not an object";
  const r = request as Record<string, unknown>;
  if (typeof r.id !== "string" || r.id === "") return "id must be a non-empty string";
  if (typeof r.pano_id !== "string" || !/^[A-Za-z0-9_-]+$/.test(r.pano_id)) return "pano_id is missing or malformed";
  if (!finite(r.heading)) return "heading must be a finite number";
  if (!finite(r.pitch) || r.pitch < -90 || r.pitch > 90) return "pitch must be within [-90, 90]";
  if (!finite(r.vfov) || r.vfov < MIN_VFOV || r.vfov > MAX_VFOV) {
    return `vfov must be within [${MIN_VFOV}, ${MAX_VFOV}]`;
  }
  const viewport = r.viewport as Record<string, unknown> | null | undefined;
  if (!viewport || !side(viewport.width) || !side(viewport.height)) {
    return `viewport sides must be integers within [100, ${MAX_VIEWPORT_SIDE}]`;
  }
  return null;
}
