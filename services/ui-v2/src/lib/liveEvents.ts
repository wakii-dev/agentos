export type LiveEventType =
  | "connected"
  | "tickets:updated"
  | "gates:updated"
  | "watchdog:updated"
  | "chat:updated"
  | "tasks:updated"
  | "peer-review:updated"
  | "bots:updated";

export type LiveConnectionState = "idle" | "connecting" | "live" | "offline";

type EventListener = (event: { type: LiveEventType; data: Record<string, unknown> }) => void;
type StateListener = (state: LiveConnectionState) => void;

const ALL_EVENT_TYPES: LiveEventType[] = [
  "connected",
  "tickets:updated",
  "gates:updated",
  "watchdog:updated",
  "chat:updated",
  "tasks:updated",
  "peer-review:updated",
  "bots:updated",
];

let source: EventSource | null = null;
let reconnectTimer: number | null = null;
let reconnectAttempt = 0;
let connState: LiveConnectionState = "idle";
const listeners = new Map<LiveEventType, Set<EventListener>>();
const stateListeners = new Set<StateListener>();

function setConnState(next: LiveConnectionState) {
  if (connState === next) return;
  connState = next;
  for (const fn of stateListeners) {
    try {
      fn(next);
    } catch {
      /* ignore listener errors */
    }
  }
}

function totalListenerCount(): number {
  let count = 0;
  for (const set of listeners.values()) count += set.size;
  return count;
}

function closeSource() {
  if (reconnectTimer !== null) {
    window.clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
  if (source) {
    source.close();
    source = null;
  }
}

function scheduleReconnect() {
  if (typeof window === "undefined" || totalListenerCount() === 0) return;
  if (reconnectTimer !== null) return;
  const delay = Math.min(30_000, 1_500 * Math.pow(2, reconnectAttempt));
  reconnectAttempt += 1;
  reconnectTimer = window.setTimeout(() => {
    reconnectTimer = null;
    ensureConnected();
  }, delay);
}

function dispatch(type: LiveEventType, rawData: string) {
  let parsed: Record<string, unknown> = {};
  try {
    parsed = rawData ? (JSON.parse(rawData) as Record<string, unknown>) : {};
  } catch {
    parsed = {};
  }
  const set = listeners.get(type);
  if (!set || set.size === 0) return;
  for (const fn of set) {
    try {
      fn({ type, data: parsed });
    } catch {
      /* keep stream alive on handler error */
    }
  }
}

function ensureConnected() {
  if (typeof window === "undefined" || typeof EventSource === "undefined") {
    setConnState("offline");
    return;
  }
  if (source) return;
  setConnState("connecting");
  try {
    const es = new EventSource("/api/events/stream", { withCredentials: true });
    source = es;

    es.onopen = () => {
      reconnectAttempt = 0;
      setConnState("live");
    };

    es.onerror = () => {
      es.close();
      if (source === es) source = null;
      setConnState("offline");
      scheduleReconnect();
    };

    for (const type of ALL_EVENT_TYPES) {
      es.addEventListener(type, (ev) => {
        const msg = ev as MessageEvent<string>;
        if (type === "connected") {
          reconnectAttempt = 0;
          setConnState("live");
        }
        dispatch(type, msg.data || "");
      });
    }
  } catch {
    source = null;
    setConnState("offline");
    scheduleReconnect();
  }
}

export function subscribeLiveEvents(
  types: LiveEventType[],
  handler: EventListener,
): () => void {
  if (typeof window === "undefined") return () => undefined;
  for (const t of types) {
    let set = listeners.get(t);
    if (!set) {
      set = new Set();
      listeners.set(t, set);
    }
    set.add(handler);
  }
  ensureConnected();

  return () => {
    for (const t of types) {
      listeners.get(t)?.delete(handler);
    }
    if (totalListenerCount() === 0) {
      closeSource();
      setConnState("idle");
    }
  };
}

export function subscribeLiveConnectionState(handler: StateListener): () => void {
  stateListeners.add(handler);
  handler(connState);
  return () => {
    stateListeners.delete(handler);
  };
}

export function getLiveConnectionState(): LiveConnectionState {
  return connState;
}
