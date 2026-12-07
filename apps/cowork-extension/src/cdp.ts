/**
 * The Chrome DevTools Protocol seam.
 *
 * Everything that touches a page goes through this interface, for two reasons:
 *
 * * **One attach point.** `chrome.debugger` may hold one attachment per tab, so
 *   a second "attach" while a job runs has to fail loudly rather than silently
 *   stealing the session ([`attachTab`]).
 * * **Testable.** The recorder and the replayer take a [`CdpSession`], not the
 *   `chrome` global, so their behaviour is tested against a fake protocol
 *   instead of a live browser. The only code that cannot be unit-tested is the
 *   thin adapter at the bottom of this file.
 *
 * Why CDP at all, and why the user's own tab: Chrome 136+ refuses CDP on the
 * default profile from the outside, so the design is "the session the person is
 * already signed in to, driven from an extension" (ADR-0059 A7). The visible
 * "being debugged" bar is a feature — the person can see when something is
 * driving their browser.
 */

/** A protocol event: `{method, params}` as `chrome.debugger.onEvent` delivers. */
export type CdpEvent = {
  readonly method: string;
  readonly params: Record<string, unknown>;
};

export type CdpListener = (event: CdpEvent) => void;

/** One attached tab. */
export type CdpSession = {
  readonly tabId: number;
  send(method: string, params?: Record<string, unknown>): Promise<Record<string, unknown>>;
  /** Subscribes to protocol events; returns the unsubscribe function. */
  on(listener: CdpListener): () => void;
  detach(): Promise<void>;
  /**
   * Replay only ([`withPopups`]): waits for the next tab the page opened (a
   * popup / `window.open`) and attaches to it. Absent on a session that does
   * not watch for popups, which then refuses a `new_page` step by name.
   */
  nextPopup?(timeoutMs: number): Promise<CdpSession>;
  /** Hands a popup's session to its parent, so detaching the parent detaches it. */
  adopt?(child: CdpSession): void;
};

/** Something the browser refused. Carries no page content. */
export class CdpError extends Error {
  readonly code: string;

  constructor(code: string, detail?: string) {
    super(detail ? `${code}: ${detail}` : code);
    this.name = "CdpError";
    this.code = code;
  }
}

/** Protocol version pinned so a Chrome upgrade cannot change semantics quietly. */
export const CDP_VERSION = "1.3";

/**
 * Evaluates an expression in the page and returns its JSON value.
 *
 * `returnByValue` with `awaitPromise`: the helpers below are async, and a
 * remote object handle would leak. An exception in the page becomes a
 * [`CdpError`] rather than `undefined`, so a failing selector is never read as
 * "no element, carry on".
 */
export async function evaluate<T>(session: CdpSession, expression: string): Promise<T> {
  const result = (await session.send("Runtime.evaluate", {
    expression,
    returnByValue: true,
    awaitPromise: true,
    // The recorded steps come from the server, not from a page, so this is not
    // a "user gesture" lie: it is what makes `click()` on a download link work.
    userGesture: true,
  })) as {
    exceptionDetails?: { text?: string };
    result?: { value?: T };
  };
  if (result.exceptionDetails) {
    throw new CdpError("page_exception", result.exceptionDetails.text ?? "unknown");
  }
  return result.result?.value as T;
}

/** Waits for one protocol event, or rejects when the budget runs out. */
export function waitForEvent(
  session: CdpSession,
  method: string,
  timeoutMs: number,
): Promise<CdpEvent> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      unsubscribe();
      reject(new CdpError("event_timeout", method));
    }, timeoutMs);
    const unsubscribe = session.on((event) => {
      if (event.method !== method) {
        return;
      }
      clearTimeout(timer);
      unsubscribe();
      resolve(event);
    });
  });
}

export function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// ── The adapter over the real `chrome.debugger` ──────────────────────────────

/** Tabs this extension believes it has attached, so it never attaches twice. */
const attached = new Set<number>();

/**
 * Chrome can end a session on its own — the person pressed "Cancel" on the
 * debugging bar, the tab closed or crashed. The bookkeeping must follow, or the
 * tab stays "attached" here and every later job is refused as busy.
 */
export function forgetDetachedTab(tabId: number): void {
  attached.delete(tabId);
}

/**
 * Attaches to a tab.
 *
 * Fails with `tab_busy` when this extension is already driving that tab: two
 * concurrent jobs in one tab would interleave clicks.
 */
export async function attachTab(tabId: number): Promise<CdpSession> {
  if (attached.has(tabId)) {
    throw new CdpError("tab_busy", String(tabId));
  }
  await new Promise<void>((resolve, reject) => {
    chrome.debugger.attach({ tabId }, CDP_VERSION, () => {
      const error = chrome.runtime.lastError;
      if (error) {
        reject(new CdpError("attach_failed", error.message));
        return;
      }
      resolve();
    });
  });
  attached.add(tabId);

  const listeners = new Set<CdpListener>();
  const onEvent = (
    source: chrome.debugger.DebuggerSession,
    method: string,
    params?: object,
  ) => {
    if (source.tabId !== tabId) {
      return;
    }
    const event: CdpEvent = { method, params: (params ?? {}) as Record<string, unknown> };
    for (const listener of listeners) {
      listener(event);
    }
  };
  chrome.debugger.onEvent.addListener(onEvent);

  let live = true;
  const session: CdpSession = {
    tabId,
    async send(method, params) {
      if (!live) {
        throw new CdpError("session_detached", method);
      }
      return (await chrome.debugger.sendCommand({ tabId }, method, params)) as Record<
        string,
        unknown
      >;
    },
    on(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    async detach() {
      if (!live) {
        return;
      }
      live = false;
      listeners.clear();
      chrome.debugger.onEvent.removeListener(onEvent);
      attached.delete(tabId);
      try {
        await chrome.debugger.detach({ tabId });
      } catch {
        // The tab may already be gone — that is a successful detach for our
        // purposes, and the bookkeeping above has already been undone.
      }
    },
  };
  return session;
}

/**
 * Wraps a replay session so it can follow the tabs its page opens
 * (`new_page` steps). The watch starts HERE, at attach time, because the popup
 * is created by the click that precedes the `new_page` step: a listener started
 * at the step would miss it.
 *
 * Only tabs whose opener is this tab (or one of its own popups) are queued —
 * never another tab of the person's. `detach` ends the watch and detaches every
 * adopted popup before the parent, so a job that ends leaves nothing attached.
 */
export function withPopups(base: CdpSession): CdpSession {
  const queue: number[] = [];
  const children = new Set<CdpSession>();
  let waiter: ((tabId: number) => void) | undefined;
  let open = true;

  const onCreated = (tab: chrome.tabs.Tab) => {
    const opener = tab.openerTabId;
    if (typeof tab.id !== "number" || typeof opener !== "number") {
      return;
    }
    const known = opener === base.tabId || [...children].some((child) => child.tabId === opener);
    if (!known) {
      return;
    }
    if (waiter) {
      const resolve = waiter;
      waiter = undefined;
      resolve(tab.id);
      return;
    }
    queue.push(tab.id);
  };
  // Optional chaining: the vitest `chrome` fake has no tab events.
  chrome.tabs?.onCreated?.addListener(onCreated);

  return {
    tabId: base.tabId,
    send: (method, params) => base.send(method, params),
    on: (listener) => base.on(listener),
    adopt: (child) => {
      children.add(child);
    },
    async nextPopup(timeoutMs) {
      const queued = queue.shift();
      const tabId =
        queued ??
        (await new Promise<number>((resolve, reject) => {
          const timer = setTimeout(() => {
            waiter = undefined;
            reject(new CdpError("popup_timeout"));
          }, timeoutMs);
          waiter = (id) => {
            clearTimeout(timer);
            resolve(id);
          };
        }));
      return attachTab(tabId);
    },
    async detach() {
      if (open) {
        open = false;
        chrome.tabs?.onCreated?.removeListener(onCreated);
        for (const child of children) {
          await child.detach();
        }
        children.clear();
      }
      await base.detach();
    },
  };
}

/**
 * Brings a tab (and its window, restored if it was minimized) in front of the
 * person — for a step only they can do. Best effort: failing to raise the
 * window never ends the job, the notification still tells them where to go.
 */
export async function bringTabToFront(tabId: number): Promise<void> {
  try {
    const tab = await chrome.tabs.get(tabId);
    await chrome.tabs.update(tabId, { active: true });
    if (typeof tab.windowId === "number") {
      const window = await chrome.windows.get(tab.windowId);
      await chrome.windows.update(
        tab.windowId,
        window.state === "minimized" ? { state: "normal", focused: true } : { focused: true },
      );
    }
  } catch (error) {
    console.warn(`[cowork] could not bring tab ${tabId} to front`, error);
  }
}

/** The tab a job acts in: the one the person is looking at. */
export async function activeTabId(): Promise<number> {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  const id = tabs[0]?.id;
  if (typeof id !== "number") {
    throw new CdpError("no_active_tab");
  }
  return id;
}

/** What a new recording tab opens at when no start address was given. */
export const BLANK_URL = "about:blank";

/**
 * `replay.start {tab: "dedicated"}` (spec cowork-sheet-row-enrich R-6): the job
 * runs in a window of its OWN, minimized ([`createJobWindow`], R-17), so a
 * 200-row run never takes over the tab they are using. The debugger is attached
 * to that window's one tab by id; the returned session's `detach` also closes the window, so every way a job ends — success, failure,
 * cancel, a paused session expiring, Chrome cutting the session — closes it
 * through the one release path that already detaches the debugger.
 *
 * `chrome.windows` needs no manifest permission (only a tab's url/title would,
 * and neither is read here).
 */
export async function attachJobWindow(): Promise<CdpSession> {
  const created = await createJobWindow();
  const windowId = created?.id;
  const tabId = created?.tabs?.[0]?.id;
  if (typeof windowId !== "number") {
    throw new CdpError("window_create_failed");
  }
  if (typeof tabId !== "number") {
    await closeJobWindow(windowId);
    throw new CdpError("window_create_failed", "no tab");
  }
  try {
    return closingWindowOnDetach(await attachTab(tabId), windowId);
  } catch (error) {
    await closeJobWindow(windowId);
    throw error;
  }
}

/**
 * The job window, minimized (R-17, H12 §7) so a run never shows over the
 * person's work. A Chrome that refuses `state: "minimized"` at creation gets
 * the window opened behind (`focused: false`, as before R-17) and minimized
 * right after; if even that is refused the job still runs, behind, and the
 * refusal is logged.
 */
async function createJobWindow(): Promise<chrome.windows.Window | undefined> {
  try {
    return await chrome.windows.create({ url: BLANK_URL, state: "minimized", type: "normal" });
  } catch (error) {
    console.warn("[cowork] job window could not be created minimized", error);
  }
  const created = await chrome.windows.create({ url: BLANK_URL, focused: false, type: "normal" });
  if (typeof created?.id === "number") {
    try {
      await chrome.windows.update(created.id, { state: "minimized" });
    } catch (error) {
      console.warn(`[cowork] job window ${created.id} could not be minimized`, error);
    }
  }
  return created;
}

/** A session whose `detach` also closes the job's own window, once. */
function closingWindowOnDetach(session: CdpSession, windowId: number): CdpSession {
  let open = true;
  return {
    tabId: session.tabId,
    send: (method, params) => session.send(method, params),
    on: (listener) => session.on(listener),
    async detach() {
      try {
        await session.detach();
      } finally {
        if (open) {
          open = false;
          await closeJobWindow(windowId);
        }
      }
    },
  };
}

async function closeJobWindow(windowId: number): Promise<void> {
  try {
    await chrome.windows.remove(windowId);
  } catch (error) {
    // The person may have closed it already — the job is over either way.
    console.warn(`[cowork] job window ${windowId} was already closed`, error);
  }
}

/**
 * Opens the tab a recording happens in, in front of the person.
 *
 * Always a NEW tab (spec cowork-recording-reliability R-1): "the tab in focus"
 * is ambiguous when the person pressed the button in another app, and was the
 * root of recordings landing in the wrong tab or in a `chrome://` page (G-1).
 * The window is focused too, so the tab the person sees is the tab recorded.
 */
export async function openRecordingTab(url: string): Promise<number> {
  const tab = await chrome.tabs.create({ url, active: true });
  if (typeof tab.id !== "number") {
    throw new CdpError("tab_create_failed");
  }
  if (typeof tab.windowId === "number") {
    try {
      await chrome.windows.update(tab.windowId, { focused: true });
    } catch (error) {
      // Focus is a courtesy: the tab exists and is active in its window, so
      // recording proceeds; the failure is logged, not swallowed.
      console.warn(`[cowork] could not focus window ${tab.windowId}`, error);
    }
  }
  return tab.id;
}

/** Whether a tab still exists (the debugger detaching does not say). */
export async function tabExists(tabId: number): Promise<boolean> {
  try {
    await chrome.tabs.get(tabId);
    return true;
  } catch {
    return false;
  }
}
