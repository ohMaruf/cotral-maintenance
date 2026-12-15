import type { CaptureError, CaptureRequest, Captured, RenderedView } from "./protocol";
import type { ProbeReply } from "./content";
import { CAPTURE_TIMEOUT_MS, decide } from "./decide";
import { framesMatch, isBlank } from "./image";
import { QuietTracker } from "./quiet";
import { buildPanoUrl, isConsentUrl, parsePanoUrl } from "./url";
import { viewMismatch } from "./view";
import { sizeMatches, type Size } from "./viewport";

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
  pixels: Uint8ClampedArray;
}

const POLL_MS = 200;
const STABLE_GAP_MS = 500;
const DEBUGGER_VERSION = "1.3";
const WINDOW = { width: 480, height: 360, gap: 30, columns: 2 };

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

const requestFilter: chrome.webRequest.RequestFilter = {
  urls: ["https://*.googleapis.com/*", "https://*.ggpht.com/*", "https://*.google.com/*"],
  types: ["image", "xmlhttprequest"],
};

const byTab = new Map<number, Slot>();

chrome.webRequest.onBeforeRequest.addListener((d) => {
  byTab.get(d.tabId)?.tracker.start(d.requestId, d.url);
}, requestFilter);
chrome.webRequest.onCompleted.addListener((d) => {
  byTab.get(d.tabId)?.tracker.finish(d.requestId);
}, requestFilter);
chrome.webRequest.onErrorOccurred.addListener((d) => {
  byTab.get(d.tabId)?.tracker.finish(d.requestId);
}, requestFilter);
chrome.debugger.onDetach.addListener((source) => {
  const slot = source.tabId === undefined ? undefined : byTab.get(source.tabId);
  if (slot) slot.attached = false;
});
chrome.windows.onRemoved.addListener((windowId) => {
  for (const slot of byTab.values()) if (slot.windowId === windowId) slot.forget();
});

export class Slot {
  readonly tracker = new QuietTracker();
  windowId: number | undefined;
  tabId: number | undefined;
  attached = false;
  private emulated: Size | null = null;

  constructor(readonly index: number) {}

  forget(): void {
    if (this.tabId !== undefined) byTab.delete(this.tabId);
    this.windowId = undefined;
    this.tabId = undefined;
    this.attached = false;
    this.emulated = null;
  }

  private target(): chrome.debugger.Debuggee {
    return { tabId: this.tabId! };
  }

  private send<T>(method: string, params: object = {}): Promise<T> {
    return chrome.debugger.sendCommand(this.target(), method, params) as Promise<T>;
  }

  async ensureWindow(): Promise<void> {
    if (this.windowId !== undefined) {
      try {
        const existing = await chrome.windows.get(this.windowId, { populate: true });
        if (existing.tabs?.[0]?.id === this.tabId) return;
      } catch {
        this.forget();
      }
    }
    const created = await chrome.windows.create({
      type: "popup",
      url: "about:blank",
      width: WINDOW.width,
      height: WINDOW.height,
      left: (this.index % WINDOW.columns) * (WINDOW.width + WINDOW.gap),
      top: Math.floor(this.index / WINDOW.columns) * (WINDOW.height + WINDOW.gap),
      focused: false,
    });
    this.windowId = created?.id;
    this.tabId = created?.tabs?.[0]?.id;
    if (this.windowId === undefined || this.tabId === undefined) {
      throw new CaptureFailure("capture_failed", "could not create the capture window");
    }
    byTab.set(this.tabId, this);
  }

  async ensureDebugger(viewport: Size): Promise<void> {
    if (!this.attached) {
      await chrome.debugger.attach(this.target(), DEBUGGER_VERSION);
      this.attached = true;
      this.emulated = null;
      await this.send("Emulation.setFocusEmulationEnabled", { enabled: true });
    }
    if (!this.emulated || !sizeMatches(this.emulated, viewport)) {
      await this.send("Emulation.setDeviceMetricsOverride", {
        width: viewport.width,
        height: viewport.height,
        deviceScaleFactor: 0,
        mobile: false,
      });
      this.emulated = viewport;
    }
  }

  async probe(hide: boolean): Promise<ProbeReply | null> {
    try {
      return (await chrome.tabs.sendMessage(this.tabId!, { type: "probe", hide })) as ProbeReply;
    } catch {
      return null;
    }
  }

  navigate(url: string): Promise<void> {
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
        if (id !== this.tabId) return;
        if (info.status === "loading") sawLoading = true;
        if (info.status === "complete" && sawLoading) finish(resolve);
      };
      chrome.tabs.onUpdated.addListener(listener);
      chrome.tabs.update(this.tabId!, { url }).catch((error) => finish(() => reject(error)));
    });
  }

  async checkViewport(target: Size): Promise<void> {
    for (let attempt = 0; attempt < 5; attempt++) {
      const reply = await this.probe(false);
      if (reply && sizeMatches(reply.inner, target)) return;
      await sleep(300);
    }
    throw new CaptureFailure("capture_failed", `page viewport could not be set to ${target.width}x${target.height}`);
  }

  async shoot(): Promise<Frame> {
    let data: string;
    try {
      ({ data } = await this.send<{ data: string }>("Page.captureScreenshot", { format: "png" }));
    } catch (error) {
      throw new CaptureFailure("capture_failed", `screenshot failed: ${error instanceof Error ? error.message : error}`);
    }
    const bitmap = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob());
    const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
    const context = canvas.getContext("2d")!;
    context.drawImage(bitmap, 0, 0);
    const pixels = context.getImageData(0, 0, bitmap.width, bitmap.height).data;
    if (isBlank(pixels)) throw new CaptureFailure("capture_failed", "captured frame was blank");
    return { base64: data, width: bitmap.width, height: bitmap.height, pixels };
  }
}

export async function capture(slot: Slot, request: CaptureRequest): Promise<Captured> {
  const started = Date.now();
  const expected: RenderedView = {
    pano_id: request.pano_id,
    heading: request.heading,
    pitch: request.pitch,
    vfov: request.vfov,
  };
  await slot.ensureWindow();
  await slot.ensureDebugger(request.viewport);
  slot.tracker.reset();
  await slot.navigate(buildPanoUrl(request));
  await slot.checkViewport(request.viewport);

  for (;;) {
    const tab = await chrome.tabs.get(slot.tabId!);
    const url = tab.url ?? "";
    const consent = isConsentUrl(url);
    const reply = consent ? null : await slot.probe(true);
    const parsed = parsePanoUrl(url);
    const step = decide(expected, {
      elapsedMs: Date.now() - started,
      consent,
      loaded: tab.status === "complete",
      parsed,
      hasCanvas: reply?.has_canvas ?? false,
      quiet: slot.tracker.isQuiet() && slot.tracker.total > 0,
    });
    if (step.kind === "wait") {
      await sleep(POLL_MS);
      continue;
    }
    if (step.kind === "fail") {
      const busy = step.code === "timeout" ? `; open requests: ${slot.tracker.busyUrls().join(", ") || "none"}` : "";
      throw new CaptureFailure(step.code, step.message + busy);
    }

    await slot.probe(true);
    await sleep(150);
    const before = await slot.shoot();
    await sleep(STABLE_GAP_MS);
    const frame = await slot.shoot();
    if (!framesMatch(before.pixels, frame.pixels)) {
      await sleep(POLL_MS);
      continue;
    }
    const after = await chrome.tabs.get(slot.tabId!);
    const finalView = parsePanoUrl(after.url ?? "");
    const mismatch = finalView ? viewMismatch(expected, finalView) : "page URL has no panorama view";
    if (mismatch) throw new CaptureFailure("wrong_view", mismatch);
    const final = await slot.probe(false);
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
