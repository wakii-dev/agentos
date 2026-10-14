/**
 * Stale-chunk recovery helpers (dependency-free).
 *
 * Why this exists
 * ----------------
 * Every page in `App.tsx` is loaded via `React.lazy`, i.e. a dynamic `import()`.
 * After a new deploy the hosting service deletes the previous build's hashed
 * chunks, so a still-open tab (with a cached `index.html` referencing the old
 * chunk names) throws `Failed to fetch dynamically imported module` when the
 * user navigates to a not-yet-loaded page. The same failure can also be caused
 * by a transient network blip. Without recovery the error propagates unhandled
 * and React unmounts the whole tree → blank white page.
 *
 * The fix is to reload the page exactly once: a full reload re-fetches a fresh
 * `index.html` that references the new chunk names. We guard the reload with a
 * `sessionStorage` timestamp so that a genuinely broken build (chunk 404s even
 * after a fresh load) does NOT loop the page forever — after one attempt within
 * the window we fall through to the ErrorBoundary fallback instead.
 *
 * This is the strategy Vite recommends for deploy version-skew; see
 * https://vite.dev/guide/build#load-error-handling (`vite:preloadError`).
 */

/** sessionStorage key holding the millisecond timestamp of the last reload attempt. */
const RELOAD_KEY = 'ag_chunk_reload';

/**
 * How long (ms) a recorded reload attempt "counts" as recent. Within this window
 * we refuse to reload again (loop guard); after it elapses a fresh stale-chunk
 * error is allowed to trigger one more reload (e.g. a second, later deploy).
 */
const RELOAD_WINDOW_MS = 10_000;

/**
 * Attempt a one-time, sessionStorage-guarded full page reload.
 *
 * @returns `true` if a reload was triggered (caller should expect the page to
 *   navigate away imminently); `false` if a reload was already attempted within
 *   the guard window and was therefore suppressed (caller should fall back to
 *   showing an error UI instead of looping).
 */
export function attemptChunkReload(): boolean {
  // Defensive: in non-browser / SSR / test environments without sessionStorage
  // or location, there is nothing to reload.
  if (typeof window === 'undefined') return false;

  let store: Storage | null = null;
  try {
    store = window.sessionStorage;
  } catch {
    // Accessing sessionStorage can throw in sandboxed iframes / privacy modes.
    store = null;
  }

  const now = Date.now();

  if (store) {
    const raw = store.getItem(RELOAD_KEY);
    const last = raw ? Number(raw) : NaN;
    // If we already reloaded recently (valid timestamp within the window),
    // suppress further reloads so we don't loop on a genuinely broken build.
    if (!Number.isNaN(last) && now - last < RELOAD_WINDOW_MS) {
      return false;
    }
    try {
      store.setItem(RELOAD_KEY, String(now));
    } catch {
      // If we can't persist the guard we still reload once, but err on the side
      // of NOT looping: a failed write is rare and a single extra reload is
      // preferable to suppressing recovery entirely.
    }
  }

  try {
    window.location.reload();
  } catch {
    return false;
  }
  return true;
}

/**
 * Heuristic: does this error look like a failed dynamic import / chunk load?
 *
 * Covers the canonical browser/Vite messages plus a hashed-asset filename
 * pattern (e.g. `assets/TeamCreation-a1b2c3d4.js`) that shows up in some
 * `Failed to fetch` variants. Kept message-based (not instanceof) because the
 * concrete error type differs across browsers and bundlers.
 */
export function isChunkLoadError(err: unknown): boolean {
  if (!err) return false;

  // Some bundlers name the error class directly.
  const name = (err as { name?: unknown })?.name;
  if (typeof name === 'string' && /ChunkLoadError/i.test(name)) return true;

  const message =
    typeof err === 'string'
      ? err
      : typeof (err as { message?: unknown })?.message === 'string'
        ? ((err as { message: string }).message)
        : '';

  if (!message) return false;

  // Canonical dynamic-import failure messages (Vite / native ESM / Webpack).
  const patterns: RegExp[] = [
    /failed to fetch dynamically imported module/i,
    /failed to import/i,
    /error loading dynamically imported module/i,
    /ChunkLoadError/i,
    /Loading chunk [\w-]+ failed/i,
    /Importing a module script failed/i,
    // A hashed JS asset under /assets/ referenced in the message, e.g.
    // `/assets/Foo-9f3a1c2b.js`. Anchored to `/assets/` and requiring a real
    // >=8-char content-hash suffix so ordinary kebab-case filenames like
    // `react-router.js` or `use-callback.js` are NOT misread as chunk errors.
    /\/assets\/[\w.-]+-[A-Za-z0-9_-]{8,}\.[cm]?js/,
  ];

  return patterns.some((re) => re.test(message));
}
