import { useIntl } from "react-intl";
import { RefreshCw, X } from "lucide-react";
import { useServiceWorker } from "@/lib/sw-registration";
import { cn } from "@/lib/utils";

/**
 * T4 — S15 PWA UpdateBanner.
 *
 * Floating top-of-screen banner that surfaces when a new service-worker
 * version has installed and is waiting to take control.  Clicking
 * "Cập nhật" calls `updateServiceWorker(true)` which:
 *   1. Posts `SKIP_WAITING` to the waiting SW.
 *   2. Waits for `controllerchange`.
 *   3. Reloads the page so the new precache + assets are served.
 *
 * "Để sau" dismisses the banner without activating — the SW stays waiting
 * and the prompt will re-appear on the next page load (or after the
 * hourly update check fires again).
 *
 * Accessibility:
 *   - role="status" + aria-live="polite" so screen readers announce the
 *     new-version availability without stealing focus.
 *   - Primary action ("Cập nhật") is a real <button>, keyboard reachable.
 */
export function UpdateBanner() {
  const intl = useIntl();
  const { needRefresh, updateServiceWorker, dismissUpdate } = useServiceWorker();

  if (!needRefresh) return null;

  const handleUpdate = () => {
    // Fire-and-forget: updateServiceWorker triggers a reload, so any code
    // after this point may not execute.
    void updateServiceWorker(true);
  };

  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="pwa-update-banner"
      className={cn(
        "fixed top-3 left-1/2 -translate-x-1/2 z-[100]",
        "flex items-center gap-3 px-4 py-2.5 rounded-full",
        "bg-paper border border-line shadow-overlay",
        "max-w-[92vw]",
      )}
      style={{ boxShadow: "var(--depth-3)" }}
    >
      <RefreshCw className="h-4 w-4 shrink-0 text-accent" aria-hidden />
      <span className="text-sm font-medium text-ink truncate">
        {intl.formatMessage({ id: "pwa.updateAvailable" })}
      </span>
      <button
        type="button"
        onClick={handleUpdate}
        className={cn(
          "ml-1 px-3 py-1 rounded-full text-xs font-semibold",
          "bg-accent text-white hover:opacity-90 transition-opacity",
          "focus:outline-none focus:ring-2 focus:ring-accent focus:ring-offset-1",
        )}
        style={{ background: "var(--accent)" }}
      >
        {intl.formatMessage({ id: "pwa.updateButton" })}
      </button>
      <button
        type="button"
        onClick={dismissUpdate}
        aria-label={intl.formatMessage({ id: "pwa.dismissButton" })}
        className={cn(
          "p-1 rounded-full text-muted-foreground hover:text-ink hover:bg-bg",
          "focus:outline-none focus:ring-2 focus:ring-accent",
        )}
      >
        <X className="h-3.5 w-3.5" aria-hidden />
      </button>
    </div>
  );
}

export default UpdateBanner;
