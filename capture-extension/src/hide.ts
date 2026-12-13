const MARK = "data-cotral-hidden";
const STYLE_ID = "cotral-capture-style";

export function largestVisibleCanvas(doc: Document): HTMLCanvasElement | null {
  let best: HTMLCanvasElement | null = null;
  let bestArea = 0;
  for (const canvas of doc.querySelectorAll("canvas")) {
    const rect = canvas.getBoundingClientRect();
    const style = doc.defaultView!.getComputedStyle(canvas);
    if (style.display === "none" || style.visibility === "hidden") continue;
    const area = rect.width * rect.height;
    if (area > bestArea) {
      best = canvas;
      bestArea = area;
    }
  }
  return best;
}

function conceal(element: Element): void {
  if (element instanceof HTMLElement && !element.hasAttribute(MARK)) {
    element.setAttribute(MARK, "");
    element.style.setProperty("visibility", "hidden", "important");
  }
}

function injectCursorStyle(doc: Document): void {
  if (doc.getElementById(STYLE_ID)) return;
  const style = doc.createElement("style");
  style.id = STYLE_ID;
  style.textContent = "* { cursor: none !important; }";
  doc.head.appendChild(style);
}

function hideOverlappingNodes(doc: Document, canvas: HTMLCanvasElement): void {
  const rect = canvas.getBoundingClientRect();
  for (let i = 0; i < 5; i++) {
    for (let j = 0; j < 5; j++) {
      const x = rect.left + (rect.width * (i + 0.5)) / 5;
      const y = rect.top + (rect.height * (j + 0.5)) / 5;
      for (const element of doc.elementsFromPoint(x, y)) {
        if (element === canvas) break;
        if (!element.contains(canvas)) conceal(element);
      }
    }
  }
}

export function hideAllButCanvas(doc: Document): boolean {
  const canvas = largestVisibleCanvas(doc);
  if (!canvas) return false;
  injectCursorStyle(doc);
  let node: Element = canvas;
  while (node.parentElement) {
    for (const sibling of node.parentElement.children) {
      if (sibling !== node && sibling.tagName !== "HEAD" && sibling.id !== STYLE_ID) conceal(sibling);
    }
    node = node.parentElement;
  }
  hideOverlappingNodes(doc, canvas);
  return true;
}

export function readCaptureDate(doc: Document): string | null {
  const text = doc.body?.innerText ?? "";
  const match = /(?:Data dell['’]immagine|Image capture|Imagery capture)\s*:?\s*([\p{L}.]{3,10}\s+\d{4})/iu.exec(text);
  return match?.[1]?.trim() ?? null;
}
