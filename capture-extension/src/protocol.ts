export const PROTOCOL_VERSION = 2;
export const SLOTS = 4;
export const SERVER_URL = "ws://127.0.0.1:8766";
export const MIN_VFOV = 15;
export const MAX_VFOV = 90;

export interface Hello {
  type: "hello";
  version: number;
  extension: string;
  slots: number;
}

export interface CaptureRequest {
  type: "capture";
  id: string;
  pano_id: string;
  heading: number;
  pitch: number;
  vfov: number;
  viewport: { width: number; height: number };
}

export interface RenderedView {
  pano_id: string;
  heading: number;
  pitch: number;
  vfov: number;
}

export interface Captured {
  type: "captured";
  id: string;
  png_base64: string;
  image: { width: number; height: number };
  viewport: { width: number; height: number; device_pixel_ratio: number };
  view: RenderedView;
  url: string;
  capture_date: string | null;
  elapsed_ms: number;
}

export interface CaptureError {
  type: "error";
  id: string;
  code: "timeout" | "wrong_view" | "no_panorama" | "capture_failed" | "bad_request";
  message: string;
}

export interface Ping {
  type: "ping";
}

export type ServerMessage = CaptureRequest | Ping;
export type ExtensionMessage = Hello | Captured | CaptureError | Ping;
