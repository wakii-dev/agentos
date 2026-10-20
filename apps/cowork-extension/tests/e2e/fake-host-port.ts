/**
 * Test-only stand-in for the native-messaging port (E2E 2, record lane).
 *
 * Imported by `harness-sw.ts` BEFORE `src/sw.ts`, so that when the production
 * service worker runs its top-level `connectHost()` it receives this port
 * instead of `chrome.runtime.connectNative(...)`. Everything after the port is
 * production code: `parseHostMessage`, `handleHostMessage`, `onRecordStart`,
 * `onRecordStop`, the `chrome.debugger.onDetach` handler, `extensionMessage`.
 *
 * The Playwright driver plays the host: `send()` delivers a host frame exactly
 * as Chrome delivers one from the native host, and `frames` holds every frame
 * the extension posted back — which is what the host would have received, so
 * "the secret never reaches the host" is asserted on this list.
 *
 * Why not the real native host: it is a process Chrome launches, bridged to the
 * running Tauri app (GUI, keychain, PKCE sign-in). That leg is covered by
 * `cargo test` (`the_relay_exits_when_the_app_socket_closes`, native_bridge.rs).
 */
type Listener = (message: unknown) => void;

export type FakeHost = {
  /** Delivers one host → extension frame to the service worker. */
  send(frame: unknown): void;
  /** Every extension → host frame, in order. */
  frames: unknown[];
  /** Whether `connectHost()` actually dialled this port. */
  connected(): boolean;
};

const frames: unknown[] = [];
const onMessage: Listener[] = [];
let dialled = false;

const port = {
  name: "e2e-fake-native-host",
  postMessage(message: unknown) {
    // Deep copy: the host receives serialised JSON, never a live object.
    frames.push(JSON.parse(JSON.stringify(message)));
  },
  disconnect() {},
  onMessage: { addListener: (fn: Listener) => onMessage.push(fn) },
  onDisconnect: { addListener: () => undefined },
};

const connectNative = (() => {
  dialled = true;
  return port;
}) as unknown as typeof chrome.runtime.connectNative;

// `chrome.runtime.connectNative` is undefined without the `nativeMessaging`
// permission (deliberately not granted to the harness, so no real host can be
// launched); define it rather than assign, which works either way.
Object.defineProperty(chrome.runtime, "connectNative", {
  value: connectNative,
  configurable: true,
  writable: true,
});

export const fakeHost: FakeHost = {
  send(frame) {
    for (const fn of onMessage) fn(JSON.parse(JSON.stringify(frame)));
  },
  frames,
  connected: () => dialled,
};
