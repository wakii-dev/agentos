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
 * It imports the **production** modules unchanged — `replay`, `record`,
 * `attachTab`, `activeTabId` — and only exposes them on `globalThis` so the
 * Playwright driver can call them in the worker's own context. There is no
 * second implementation of replay here, and nothing in `src/` was modified to
 * make the test possible: the only difference from the shipped bundle is which
 * entry point is built, which is why this lives under `tests/`.
 *
 * It is never part of `dist/` (`npm run build` only bundles `src/sw.ts`); it is
 * built into `tests/e2e/dist-harness/` by `build-harness.mjs`.
 */
import { activeTabId, attachTab } from "../../src/cdp";
import { chromeDownloadWatcher } from "../../src/downloads";
import { replay } from "../../src/replay";
import type { Step } from "../../src/steps";

type Harness = {
  replayOn: (tabId: number, steps: Step[]) => Promise<unknown>;
  activeTab: () => Promise<number>;
  /** Every CDP method the session was asked to send, in order. */
  sent: string[];
};

const sent: string[] = [];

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
};

(globalThis as unknown as { __coworkHarness: Harness }).__coworkHarness = harness;
