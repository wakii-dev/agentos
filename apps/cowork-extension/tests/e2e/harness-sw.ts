/**
 * Test-only service worker entry for the real-browser E2E (E2E 2).
 *
 * Why this file exists, and what it deliberately does NOT do
 * ----------------------------------------------------------
 * In production the service worker is driven by the Cowork host over Chrome
 * native messaging (`src/sw.ts` → `connectHost()` → `handleHostMessage`). A
 * native host is a process Chrome itself launches, and the process that holds
 * the device channel is the running Tauri app — which needs a window, the OS
 * keychain and an interactive PKCE sign-in. None of that can be driven from a
 * non-interactive session, so the native leg is covered manually (see the
 * handoff) and this harness covers the half that **can** be automated: the real
 * CDP work inside a real browser.
 *
 * It imports the **production** modules unchanged — `replay`, `attachTab`,
 * `activeTabId`, and the whole production service worker `src/sw.ts` (record
 * lane: `record.start`/`record.stop` go through its real `handleHostMessage`,
 * over a fake native port, see `fake-host-port.ts`) — and only exposes them on `globalThis` so the
 * Playwright driver can call them in the worker's own context. There is no
 * second implementation of replay here, and nothing in `src/` was modified to
 * make the test possible: the only difference from the shipped bundle is which
 * entry point is built, which is why this lives under `tests/`.
 *
 * It is never part of `dist/` (`npm run build` only bundles `src/sw.ts`); it is
 * built into `tests/e2e/dist-harness/` by `build-harness.mjs`.
 */
// Order matters: the fake port must be in place before `src/sw.ts` evaluates
// its top-level `connectHost()`. ESM evaluates imports in source order.
import { type FakeHost, fakeHost } from "./fake-host-port";
import "../../src/sw";
import { activeTabId, attachTab } from "../../src/cdp";
import { chromeDownloadWatcher } from "../../src/downloads";
import { replay } from "../../src/replay";
import type { Step } from "../../src/steps";

type Harness = {
  replayOn: (tabId: number, steps: Step[]) => Promise<unknown>;
  activeTab: () => Promise<number>;
  /** Every CDP method the session was asked to send, in order. */
  sent: string[];
  /**
   * The host side of the production service worker (`src/sw.ts`), for the
   * record lane: frames in through the real `handleHostMessage`, frames out as
   * the host would receive them.
   */
  host: FakeHost;
  /**
   * Tab ids THIS extension's debugger is attached to. `getTargets().attached`
   * cannot say — it is true for any client, and Playwright is one on every
   * page — so each tab is probed: attaching again fails with "already
   * attached" only when this extension holds it; a probe that succeeds is
   * undone at once (an explicit detach does not fire `onDetach`).
   */
  attachedTabs: () => Promise<number[]>;
  /** Number of tabs open in the browser. */
  tabCount: () => Promise<number>;
  /** Whether a tab id still exists. */
  tabAlive: (tabId: number) => Promise<boolean>;
  /**
   * Every `chrome.debugger.onDetach` Chrome fired, as `"<tabId> <reason>"` —
   * observed next to the production listener, so the record lane can prove
   * Chrome really cut the session (R7) rather than infer it.
   */
  detaches: string[];
  /**
   * Every `chrome.downloads.onCreated` item id (Scenario D, R-18): the native
   * capture path must create none.
   */
  downloadsCreated: number[];
  /**
   * Every `chrome.windows.onCreated` window as Chrome reported it, and every
   * `onRemoved` id (Scenario D, R-17): the job window is born minimized and is
   * gone after `replay.done`.
   */
  windowsCreated: { id?: number; state?: string; focused?: boolean; type?: string }[];
  windowsRemoved: number[];
  /**
   * The arguments every `chrome.windows.create` call was made with — what the
   * production code ASKED for. Needed next to `windowsCreated`: on macOS Chrome
   * resolves a `state:"minimized"` create (and fires `onCreated`) with
   * `state:"normal"` and minimizes ~200 ms later (measured), so the event alone
   * cannot say what was asked.
   */
  windowCreateArgs: unknown[];
};

const sent: string[] = [];
const detaches: string[] = [];
chrome.debugger.onDetach.addListener((source, reason) => {
  detaches.push(`${source.tabId} ${reason}`);
});

const downloadsCreated: number[] = [];
chrome.downloads.onCreated.addListener((item) => {
  downloadsCreated.push(item.id);
});
const windowsCreated: Harness["windowsCreated"] = [];
const windowsRemoved: number[] = [];
chrome.windows.onCreated.addListener((window) => {
  windowsCreated.push({ id: window.id, state: window.state, focused: window.focused, type: window.type });
});
chrome.windows.onRemoved.addListener((windowId) => {
  windowsRemoved.push(windowId);
});

const windowCreateArgs: unknown[] = [];
const realCreate = chrome.windows.create.bind(chrome.windows);
Object.defineProperty(chrome.windows, "create", {
  value: (data?: chrome.windows.CreateData) => {
    windowCreateArgs.push(JSON.parse(JSON.stringify(data ?? {})));
    return realCreate(data as chrome.windows.CreateData);
  },
  configurable: true,
  writable: true,
});

const harness: Harness = {
  async replayOn(tabId, steps) {
    // The real session from the real `chrome.debugger`, wrapped only so the
    // driver can assert which CDP calls actually happened.
    const real = await attachTab(tabId);
    const observed = {
      ...real,
      send: async (method: string, params?: Record<string, unknown>) => {
        sent.push(method);
        return await real.send(method, params);
      },
    };
    try {
      // `downloads` is injected exactly as `src/sw.ts` does it — the real
      // `chrome.downloads` watcher. Without it `replay` refuses a `download`
      // step with `download_watcher_missing`, which is the correct behaviour
      // and not something to work around here.
      //
      // No download folder is passed: AD-1 removed that option because no
      // extension can honour it. The file lands in the browser's own download
      // directory and the replay reports the `DownloadItem` the host verifies.
      return await replay(observed, {
        steps,
        downloads: chromeDownloadWatcher(),
      });
    } finally {
      // `replay()` does not detach — in production the host's session outlives
      // one job. The harness must, or a second replay hits `tab_busy`.
      await real.detach().catch(() => undefined);
    }
  },
  activeTab: activeTabId,
  sent,
  host: fakeHost,
  async attachedTabs() {
    const held: number[] = [];
    for (const tab of await chrome.tabs.query({})) {
      if (typeof tab.id !== "number") continue;
      try {
        await chrome.debugger.attach({ tabId: tab.id }, "1.3");
        await chrome.debugger.detach({ tabId: tab.id });
      } catch (error) {
        if (/already attached/i.test(String((error as Error)?.message ?? error))) {
          held.push(tab.id);
        }
      }
    }
    return held;
  },
  async tabCount() {
    return (await chrome.tabs.query({})).length;
  },
  detaches,
  downloadsCreated,
  windowsCreated,
  windowsRemoved,
  windowCreateArgs,
  async tabAlive(tabId) {
    try {
      await chrome.tabs.get(tabId);
      return true;
    } catch {
      return false;
    }
  },
};

(globalThis as unknown as { __coworkHarness: Harness }).__coworkHarness = harness;
