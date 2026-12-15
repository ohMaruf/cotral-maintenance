import type { Status } from "./status";

function set(id: string, text: string): void {
  document.getElementById(id)!.textContent = text;
}

async function refresh(): Promise<void> {
  const status = (await chrome.runtime.sendMessage({ type: "status" })) as Status;
  set("connection", status.connected ? "connected" : "waiting for the harness");
  set("current", status.busy ? `${status.busy} capturing` : "idle");
  set("done", String(status.done));
  set("error", status.last_error ?? "none");
}

void refresh();
setInterval(() => void refresh(), 500);
