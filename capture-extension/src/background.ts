import { reconnectDelay } from "./backoff";
import { Slot, capture, toError } from "./capture";
import { Pool } from "./pool";
import { PROTOCOL_VERSION, SERVER_URL, SLOTS, type CaptureError, type CaptureRequest, type ExtensionMessage, type ServerMessage } from "./protocol";
import type { Status } from "./status";
import { validateRequest } from "./validate";

const PING_MS = 20000;
const RECONNECT_ALARM = "reconnect";

const status: Status = { connected: false, busy: 0, done: 0, last_error: null };
let socket: WebSocket | null = null;
let attempt = 0;
let pingTimer: ReturnType<typeof setInterval> | undefined;
let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
const pool = new Pool(Array.from({ length: SLOTS }, (_, index) => new Slot(index)));

function send(ws: WebSocket, message: ExtensionMessage): void {
  if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(message));
}

function scheduleReconnect(): void {
  clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(connect, reconnectDelay(attempt++));
}

function connect(): void {
  if (socket && socket.readyState <= WebSocket.OPEN) return;
  const ws = new WebSocket(SERVER_URL);
  socket = ws;
  ws.onopen = () => {
    attempt = 0;
    status.connected = true;
    send(ws, { type: "hello", version: PROTOCOL_VERSION, extension: chrome.runtime.getManifest().name, slots: SLOTS });
    pingTimer = setInterval(() => send(ws, { type: "ping" }), PING_MS);
  };
  ws.onmessage = (event) => onMessage(ws, String(event.data));
  ws.onclose = () => {
    if (socket !== ws) return;
    socket = null;
    status.connected = false;
    clearInterval(pingTimer);
    scheduleReconnect();
  };
}

function fail(id: string, code: CaptureError["code"], message: string): CaptureError {
  return { type: "error", id, code, message };
}

async function process(slot: Slot, ws: WebSocket, request: CaptureRequest): Promise<void> {
  if (socket !== ws) return;
  status.busy++;
  const invalid = validateRequest(request);
  let reply: ExtensionMessage;
  if (invalid) {
    reply = fail(request.id, "bad_request", invalid);
  } else {
    try {
      reply = await capture(slot, request);
    } catch (error) {
      reply = toError(request.id, error);
    }
  }
  status.busy--;
  if (reply.type === "captured") status.done++;
  if (reply.type === "error") status.last_error = `${reply.code}: ${reply.message}`;
  send(ws, reply);
}

function onMessage(ws: WebSocket, raw: string): void {
  let message: ServerMessage;
  try {
    message = JSON.parse(raw) as ServerMessage;
  } catch {
    return;
  }
  if (message.type === "capture") {
    pool.run((slot) => process(slot, ws, message)).catch(() => undefined);
  }
}

chrome.runtime.onMessage.addListener((message, _sender, respond) => {
  if (message?.type !== "status") return false;
  respond(status);
  return false;
});

chrome.alarms.create(RECONNECT_ALARM, { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === RECONNECT_ALARM) connect();
});
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
connect();
