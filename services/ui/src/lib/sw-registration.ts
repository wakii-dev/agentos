/// <reference types="vite-plugin-pwa/react" />
/// <reference types="vite-plugin-pwa/client" />

/**
 * T4 — S15 PWA service-worker lifecycle (prompt-for-update mode).
 *
 * Wraps `useRegisterSW` (via `@/lib/pwa-virtual`) so the rest of the app
 * depends on a stable, test-friendly hook surface.
 *
 * Contract:
 *   - `needRefresh`     : true once a new SW version has installed and is
 *                         waiting for activation.
 *   - `offlineReady`    : true once the SW has primed the precache and the
 *                         app can serve offline.
 *   - `updateServiceWorker(reload?)` : send SKIP_WAITING to the waiting SW
 *                         and reload the page (default true) on
 *                         controllerchange.  When the plugin is in
 *                         `selfDestroying` mode (VITE_PWA_ENABLED=false) the
 *                         virtual hook becomes inert and this is a no-op.
 *
 * Design notes:
 *   - `registerType` in vite.config.ts is `'prompt'`, so the plugin does NOT
 *     auto-activate.  Activation happens here when the user clicks the
 *     UpdateBanner "Cập nhật" button.
 *   - We schedule an hourly background `registration.update()` so long-lived
 *     sessions notice new versions without waiting for the next navigation.
 */

import { useRegisterSWSafe } from "./pwa-virtual";

export interface ServiceWorkerState {
  /** True if a new SW version is installed and waiting. */
  needRefresh: boolean;
  /** True if SW precache is primed and app is ready to work offline. */
  offlineReady: boolean;
  /**
   * Activate the waiting SW and (by default) reload the page once the new
   * SW takes control.  Returns a Promise so callers can await for tests.
   */
  updateServiceWorker: (reloadPage?: boolean) => Promise<void>;
  /** Dismiss the "new version" prompt without activating. */
  dismissUpdate: () => void;
  /** Dismiss the offline-ready toast. */
  dismissOfflineReady: () => void;
}

/** Hourly periodic SW update check (ms). */
const UPDATE_CHECK_INTERVAL_MS = 60 * 60 * 1000;

/**
 * React hook exposing the SW lifecycle.  Always safe to call: when the
 * virtual hook is inert (PWA disabled) it stays in the false / no-op state.
 */
export function useServiceWorker(): ServiceWorkerState {
  const {
    needRefresh: [needRefresh, setNeedRefresh],
    offlineReady: [offlineReady, setOfflineReady],
    updateServiceWorker,
  } = useRegisterSWSafe({
    onRegisteredSW(_swUrl, registration) {
      if (registration && typeof setInterval === "function") {
        setInterval(() => {
          registration.update().catch(() => {
            /* network errors expected when offline */
          });
        }, UPDATE_CHECK_INTERVAL_MS);
      }
    },
    onRegisterError(_err) {
      /* SW registration failure is non-fatal; app works without offline support */
    },
  });

  return {
    needRefresh,
    offlineReady,
    updateServiceWorker: async (reloadPage = true) => {
      await updateServiceWorker(reloadPage);
    },
    dismissUpdate: () => setNeedRefresh(false),
    dismissOfflineReady: () => setOfflineReady(false),
  };
}
