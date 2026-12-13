import { hideAllButCanvas, largestVisibleCanvas, readCaptureDate } from "./hide";

export interface ProbeReply {
  inner: { width: number; height: number };
  device_pixel_ratio: number;
  has_canvas: boolean;
  capture_date: string | null;
}

let captureDate: string | null = null;

chrome.runtime.onMessage.addListener((message, _sender, respond) => {
  if (message?.type !== "probe") return false;
  captureDate = readCaptureDate(document) ?? captureDate;
  const hidden = message.hide ? hideAllButCanvas(document) : false;
  const reply: ProbeReply = {
    inner: { width: window.innerWidth, height: window.innerHeight },
    device_pixel_ratio: window.devicePixelRatio,
    has_canvas: hidden || largestVisibleCanvas(document) !== null,
    capture_date: captureDate,
  };
  respond(reply);
  return false;
});
