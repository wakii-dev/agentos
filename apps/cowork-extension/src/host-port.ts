/**
 * The native-messaging port to the Cowork host, re-dialled on its own (R-4, G-2).
 *
 * The app restarting or being reinstalled ends the native host; before this the
 * bridge stayed down until Chrome restarted or the extension was reloaded by
 * hand. Backoff 1 s → 2 s → … → 30 s, at most one pending timer, reset once the
 * host has spoken on a new port.
 *
 * Kept apart from `sw.ts` so the job logic does not carry the transport; the
 * handlers are injected, so there is no import cycle.
 */
import { NATIVE_HOST_NAME } from "./native";

/** First reconnect delay after the port drops, and the ceiling it doubles to. */
export const RECONNECT_MIN_MS = 1_000;
export const RECONNECT_MAX_MS = 30_000;

export interface HostPortHandlers {
  /** A raw frame from the host (validation is the caller's job). */
  onMessage(raw: unknown): void;
  /** The port dropped: whatever job was in flight has nobody to report to. */
  onDisconnect(): void;
}

export interface HostPort {
  /** Connects to the host. Idempotent: an existing port is reused. */
  connect(): chrome.runtime.Port | undefined;
  /** Sends a frame if a port is open; dropped otherwise. */
  post(message: unknown): void;
  /** For tests: forget the port and any pending reconnect. */
  reset(): void;
}

export function createHostPort(handlers: HostPortHandlers): HostPort {
  let port: chrome.runtime.Port | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let delayMs = RECONNECT_MIN_MS;

  const schedule = (): void => {
    if (timer !== undefined) {
      return;
    }
    const delay = delayMs;
    delayMs = Math.min(delayMs * 2, RECONNECT_MAX_MS);
    timer = setTimeout(() => {
      timer = undefined;
      connect();
    }, delay);
  };

  const connect = (): chrome.runtime.Port | undefined => {
    if (port) {
      return port;
    }
    let opened: chrome.runtime.Port;
    try {
      opened = chrome.runtime.connectNative(NATIVE_HOST_NAME);
    } catch (error) {
      console.warn("[cowork] connectNative failed", error);
      schedule();
      return undefined;
    }
    opened.onMessage.addListener((raw: unknown) => {
      // The host answered on this port: the bridge is healthy again.
      delayMs = RECONNECT_MIN_MS;
      handlers.onMessage(raw);
    });
    opened.onDisconnect.addListener(() => {
      if (port === opened) {
        port = undefined;
      }
      handlers.onDisconnect();
      schedule();
    });
    port = opened;
    return opened;
  };

  return {
    connect,
    post(message: unknown): void {
      port?.postMessage(message);
    },
    reset(): void {
      port = undefined;
      if (timer !== undefined) {
        clearTimeout(timer);
      }
      timer = undefined;
      delayMs = RECONNECT_MIN_MS;
    },
  };
}
