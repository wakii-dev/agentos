/**
 * MV3 service worker — the extension's only long-lived piece.
 *
 * Skeleton scope (T-35): open the native-messaging port to the host, validate
 * envelopes, and reject anything it does not understand. The parts that actually
 * drive a page — `cdp.ts`, `replay.ts`, `record.ts`, `download.ts`, `upload.ts`,
 * `banner.ts` (SDD ch.4 §4.4) — arrive with T-9.
 *
 * Two rules from the SDD that shape even this skeleton:
 *
 * * **The host dials the work, the extension never dials out.** No `fetch`, no
 *   long-lived token, no presigned URL in here (§4.4 "Giới hạn & luật").
 * * **Nothing is persisted.** A service worker is restarted at will, so state is
 *   re-derived from the host on reconnect instead of parked in
 *   `chrome.storage`.
 */
import {
  EnvelopeError,
  NATIVE_HOST_NAME,
  extensionMessage,
  parseHostMessage,
  type HostMessage,
} from "./native";

let port: chrome.runtime.Port | undefined;

/** Handles one validated host frame. T-9 replaces the body with real work. */
export function handleHostMessage(message: HostMessage): void {
  switch (message.type) {
    case "replay.start":
    case "replay.cancel":
      // Fail loud rather than acking work we cannot do yet: an ack here would
      // let a job look "accepted" while nothing runs.
      port?.postMessage(
        extensionMessage("replay.done", String(message.id), {
          status: "failed",
          reason: "not_implemented:T-9",
        }),
      );
      return;
    default: {
      // Unreachable: parseHostMessage already rejected unknown types. Kept so a
      // new type added to the union fails the type check here too.
      const unexpected: never = message.type;
      throw new EnvelopeError("unknown_type", String(unexpected));
    }
  }
}

/** Connects to the host. Idempotent: an existing port is reused. */
export function connectHost(): chrome.runtime.Port {
  if (port) {
    return port;
  }
  const opened = chrome.runtime.connectNative(NATIVE_HOST_NAME);
  opened.onMessage.addListener((raw: unknown) => {
    try {
      handleHostMessage(parseHostMessage(raw));
    } catch (error) {
      if (error instanceof EnvelopeError) {
        console.warn(`[cowork] rejected host frame — ${error.message}`);
        return;
      }
      throw error;
    }
  });
  opened.onDisconnect.addListener(() => {
    // The host owns reconnect timing (it holds the lease); the extension just
    // forgets the port so the next job opens a fresh one.
    port = undefined;
  });
  port = opened;
  return opened;
}

// `chrome` is absent in the vitest environment, where this module is imported
// for its pure functions only.
if (typeof chrome !== "undefined" && chrome.runtime?.onStartup) {
  chrome.runtime.onStartup.addListener(() => {
    connectHost();
  });
  chrome.runtime.onInstalled.addListener(() => {
    connectHost();
  });
}
