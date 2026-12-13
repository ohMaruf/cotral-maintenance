import type { CaptureError, CaptureRequest, Captured, RenderedView } from "./protocol";
import type { ProbeReply } from "./content";
import { CAPTURE_TIMEOUT_MS, decide } from "./decide";
import { framesMatch, isBlank } from "./image";
import { QuietTracker } from "./quiet";
import { buildPanoUrl, isConsentUrl, parsePanoUrl } from "./url";
import { viewMismatch } from "./view";
import { correctedOuterSize, sizeMatches, type Size } from "./viewport";

class CaptureFailure extends Error {
  constructor(
    readonly code: CaptureError["code"],
    message: string,
  ) {
    super(message);
  }
}

interface Frame {
  base64: string;
  width: number;
  height: number;
  blank: boolean;
  pixels: Uint8ClampedArray;
}

const POLL_MS = 200;
const STABLE_GAP_MS = 500;
const tracker = new QuietTracker();
let windowId: number | undefined;
let tabId: number | undefined;

const requestFilter: chrome.webRequest.RequestFilter = {
  urls: ["https://*.googleapis.com/*", "https://*.ggpht.com/*", "https://*.google.com/*"],
  types: ["image", "xmlhttprequest"],
};

chrome.webRequest.onBeforeRequest.addListener((d) => {
  if (d.tabId === tabId) tracker.start(d.requestId, d.url);
}, requestFilter);
chrome.webRequest.onCompleted.addListener((d) => {
  if (d.tabId === tabId) tracker.finish(d.requestId);
}, requestFilter);
chrome.webRequest.onErrorOccurred.addListener((d) => {
  if (d.tabId === tabId) tracker.finish(d.requestId);
}, requestFilter);

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

async function ensureWindow(viewport: Size): Promise<void> {
  if (windowId !== undefined) {
    try {
      const existing = await chrome.windows.get(windowId, { populate: true });
      const id = existing.tabs?.[0]?.id;
      if (id !== undefined) {
        tabId = id;
        return;
      }
    } catch {
      windowId = undefined;
    }
  }
  const created = await chrome.windows.create({
    type: "popup",
    url: "about:blank",
    width: viewport.width,
    height: viewport.height + 100,
    focused: false,
  });
  windowId = created?.id;
  tabId = created?.tabs?.[0]?.id;
  if (windowId === undefined || tabId === undefined) {
    throw new CaptureFailure("capture_failed", "could not create the capture window");
  }
}

async function probe(hide: boolean): Promise<ProbeReply | null> {
  try {
    return (await chrome.tabs.sendMessage(tabId!, { type: "probe", hide })) as ProbeReply;
  } catch {
    return null;
  }
}

function navigate(url: string): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    let sawLoading = false;
    const finish = (action: () => void) => {
      clearTimeout(timer);
      chrome.tabs.onUpdated.removeListener(listener);
      action();
    };
    const timer = setTimeout(
      () => finish(() => reject(new CaptureFailure("timeout", "page did not finish loading"))),
      CAPTURE_TIMEOUT_MS,
    );
    const listener = (id: number, info: chrome.tabs.OnUpdatedInfo) => {
      if (id !== tabId) return;
      if (info.status === "loading") sawLoading = true;
      if (info.status === "complete" && sawLoading) finish(resolve);
    };
    chrome.tabs.onUpdated.addListener(listener);
    chrome.tabs.update(tabId!, { url }).catch((error) => finish(() => reject(error)));
  });
}

async function fitViewport(target: Size): Promise<void> {
  for (let attempt = 0; attempt < 5; attempt++) {
    const reply = await probe(false);
    if (reply && sizeMatches(reply.inner, target)) return;
    if (reply && attempt < 4) {
      const outer = await chrome.windows.get(windowId!);
      const next = correctedOuterSize({ width: outer.width!, height: outer.height! }, reply.inner, target);
      await chrome.windows.update(windowId!, next);
    }
    await sleep(300);
  }
  throw new CaptureFailure("capture_failed", `page viewport could not be set to ${target.width}x${target.height}`);
}

async function grab(): Promise<Frame | null> {
  let dataUrl: string;
  try {
    dataUrl = await chrome.tabs.captureVisibleTab(windowId!, { format: "png" });
  } catch {
    return null;
  }
  const bitmap = await createImageBitmap(await (await fetch(dataUrl)).blob());
  const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
  const context = canvas.getContext("2d")!;
  context.drawImage(bitmap, 0, 0);
  const pixels = context.getImageData(0, 0, bitmap.width, bitmap.height).data;
  return {
    base64: dataUrl.slice(dataUrl.indexOf(",") + 1),
    width: bitmap.width,
    height: bitmap.height,
    blank: isBlank(pixels),
    pixels,
  };
}

async function shoot(): Promise<Frame> {
  const first = await grab();
  if (first && !first.blank) return first;
  const previous = await chrome.windows.getLastFocused();
  await chrome.windows.update(windowId!, { focused: true });
  await sleep(400);
  const second = await grab();
  if (previous.id !== undefined && previous.id !== windowId) {
    await chrome.windows.update(previous.id, { focused: true }).catch(() => undefined);
  }
  if (!second || second.blank) throw new CaptureFailure("capture_failed", "captured frame was blank");
  return second;
}

export async function capture(request: CaptureRequest): Promise<Captured> {
  const started = Date.now();
  const expected: RenderedView = {
    pano_id: request.pano_id,
    heading: request.heading,
    pitch: request.pitch,
    vfov: request.vfov,
  };
  await ensureWindow(request.viewport);
  tracker.reset();
  await navigate(buildPanoUrl(request));
  await fitViewport(request.viewport);

  for (;;) {
    const tab = await chrome.tabs.get(tabId!);
    const url = tab.url ?? "";
    const consent = isConsentUrl(url);
    const reply = consent ? null : await probe(true);
    const parsed = parsePanoUrl(url);
    const step = decide(expected, {
      elapsedMs: Date.now() - started,
      consent,
      loaded: tab.status === "complete",
      parsed,
      hasCanvas: reply?.has_canvas ?? false,
      quiet: tracker.isQuiet() && tracker.total > 0,
    });
    if (step.kind === "wait") {
      await sleep(POLL_MS);
      continue;
    }
    if (step.kind === "fail") {
      const busy = step.code === "timeout" ? `; open requests: ${tracker.busyUrls().join(", ") || "none"}` : "";
      throw new CaptureFailure(step.code, step.message + busy);
    }

    await probe(true);
    await sleep(150);
    const before = await shoot();
    await sleep(STABLE_GAP_MS);
    const frame = await shoot();
    if (!framesMatch(before.pixels, frame.pixels)) {
      await sleep(POLL_MS);
      continue;
    }
    const after = await chrome.tabs.get(tabId!);
    const finalView = parsePanoUrl(after.url ?? "");
    const mismatch = finalView ? viewMismatch(expected, finalView) : "page URL has no panorama view";
    if (mismatch) throw new CaptureFailure("wrong_view", mismatch);
    const final = await probe(false);
    return {
      type: "captured",
      id: request.id,
      png_base64: frame.base64,
      image: { width: frame.width, height: frame.height },
      viewport: {
        width: final?.inner.width ?? request.viewport.width,
        height: final?.inner.height ?? request.viewport.height,
        device_pixel_ratio: final?.device_pixel_ratio ?? 1,
      },
      view: finalView!,
      url: after.url ?? url,
      capture_date: final?.capture_date ?? reply?.capture_date ?? null,
      elapsed_ms: Date.now() - started,
    };
  }
}

export function toError(id: string, error: unknown): CaptureError {
  if (error instanceof CaptureFailure) return { type: "error", id, code: error.code, message: error.message };
  return { type: "error", id, code: "capture_failed", message: error instanceof Error ? error.message : String(error) };
}
