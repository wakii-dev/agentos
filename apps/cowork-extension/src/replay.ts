/**
 * Replaying taught steps in the person's own session (DE O-3, O-4).
 *
 * The session is theirs, so the sign-in is not replayed: everything up to
 * `__login_phase_end` is skipped ([`replayStartIndex`]) and the steps that
 * matter run against a page that is already authenticated. That is the whole
 * point of bringing your own tab — no password on the server, no OTP to
 * automate.
 *
 * Three rules this module exists to hold:
 *
 * * **A session that has lapsed stops the job, it does not fail it.**
 *   [`detectLogin`] looks for a password field, an OTP field or a sign-in URL
 *   after every navigation and before every interaction; when it finds one the
 *   outcome is `login_required` with the system's name, which the host turns
 *   into "Cần đăng nhập …" and a job the person can resume.
 * * **An action this build cannot replay faithfully is refused, not improvised.**
 *   `new_page` / `close_page` / `wait_manual` end the attempt with a named
 *   reason instead of a click somewhere unintended.
 * * **Nothing about the page leaves the machine — except what was recorded to.**
 *   The outcome carries a status, a local description of the file that was
 *   downloaded, or a reason — never a URL with a session token in it. The ONE
 *   kind of page content that does leave is the visible text of an element the
 *   person explicitly recorded as a `read_text` step (spec mcp-enablement R-8),
 *   returned as `result[result_field]`, capped at [`MAX_READ_TEXT_CHARS`]. The
 *   host uploads it through the job's presigned PUT; it is never logged here or
 *   there. The downloaded file's path goes to the **host on this machine**
 *   (which verifies and moves it); it is not part of what the host reports.
 */
import { type CdpSession, CdpError, evaluate, sleep, waitForEvent } from "./cdp";
import type { CompletedDownload, DownloadWatcher } from "./downloads";
import {
  type Selector,
  type Step,
  StepError,
  replayStartIndex,
  resolveValue,
  stepTimeoutMs,
} from "./steps";

/** What a replay produced. Mirrors what the host's `read_extension_outcome` reads. */
export type ReplayOutcome =
  | {
      status: "success";
      /** The file Chrome wrote, for the host to verify and move (AD-1). */
      download?: CompletedDownload;
      steps_run: number;
      steps_skipped: number;
      /** `{result_field: text}` — present only when a `read_text` step ran (R-8). */
      result?: Record<string, string>;
    }
  | { status: "login_required"; system?: string }
  | { status: "failed"; reason: string };

export type ReplayOptions = {
  steps: readonly Step[];
  /** Values the server resolved for `${placeholder}` inputs. */
  dynamicParams?: Readonly<Record<string, string>>;
  /** Where downloads are observed. Injected so this module is testable. */
  downloads?: DownloadWatcher;
  /** Called per step, so a long replay reports progress. */
  onProgress?: (progress: { seq: number; action: string }) => void;
};

/** Actions this build replays. Anything else is refused by name. */
export const REPLAYABLE_ACTIONS = [
  "navigate",
  "click",
  "input",
  "select",
  "hover",
  "wait",
  "download",
  "read_text",
] as const;

/** Most characters (code points) one `read_text` value may carry. */
export const MAX_READ_TEXT_CHARS = 2000;

/** How long to wait for a page load after a navigation. */
export const LOAD_TIMEOUT_MS = 60_000;

/** How long to wait for a download to finish. */
export const DOWNLOAD_TIMEOUT_MS = 180_000;

/**
 * Runs the steps. Never throws: every ending is one of the three outcomes the
 * host understands, because a thrown error would leave a job with no report.
 */
export async function replay(
  session: CdpSession,
  options: ReplayOptions,
): Promise<ReplayOutcome> {
  const params = options.dynamicParams ?? {};
  const start = replayStartIndex(options.steps);
  let download: CompletedDownload | undefined;
  let result: Record<string, string> | undefined;
  let run = 0;

  try {
    await session.send("Page.enable");
    await session.send("Runtime.enable");
    // No download-folder command is sent: neither `Browser.setDownloadBehavior`
    // nor `Page.setDownloadBehavior` is reachable from a tab-scoped
    // `chrome.debugger` session (measured on Chrome 148). The file lands in the
    // person's own download folder and the host verifies + moves it — AD-1, and
    // the reason `downloads.ts` reports a path instead of a name.

    for (let index = start; index < options.steps.length; index += 1) {
      const step = options.steps[index];
      options.onProgress?.({ seq: step.seq, action: step.action });

      if (!(REPLAYABLE_ACTIONS as readonly string[]).includes(step.action)) {
        return { status: "failed", reason: `unsupported_action:${step.action}` };
      }

      // Before touching anything: is this still a signed-in session? Checked
      // per step rather than once, because a portal can expire mid-run.
      const login = await detectLogin(session);
      if (login.required) {
        return { status: "login_required", system: login.system };
      }

      switch (step.action) {
        case "navigate": {
          if (!step.url) {
            return { status: "failed", reason: `step_${step.seq}_url_missing` };
          }
          const loaded = waitForEvent(session, "Page.loadEventFired", LOAD_TIMEOUT_MS);
          await session.send("Page.navigate", { url: step.url });
          try {
            await loaded;
          } catch {
            // A page that never fires `load` (long-polling app shells) is not a
            // failure on its own; the next step's selector wait decides.
          }
          break;
        }
        case "wait": {
          await sleep(stepTimeoutMs(step));
          break;
        }
        case "download": {
          const watcher = options.downloads;
          if (!watcher) {
            return { status: "failed", reason: "download_watcher_missing" };
          }
          const completed = await watcher.waitForCompleted(DOWNLOAD_TIMEOUT_MS);
          if (!completed) {
            // Either nothing finished in the budget, or Chrome could not say
            // where the file is / how big it is. Both are a failed step: a
            // success with no verifiable artifact is the silent-wrong this
            // whole path is built to avoid.
            return { status: "failed", reason: `step_${step.seq}_download_timeout` };
          }
          download = completed;
          break;
        }
        case "read_text": {
          const read = await readText(session, step);
          if (typeof read !== "string") {
            return read;
          }
          // `parseSteps` guarantees `result_field` on a read_text step.
          result = { ...result, [step.result_field as string]: read };
          break;
        }
        default: {
          const acted = await act(session, step, params);
          if (acted !== null) {
            return acted;
          }
        }
      }
      run += 1;
    }
  } catch (error) {
    return { status: "failed", reason: describe(error) };
  }

  const done: ReplayOutcome = { status: "success", download, steps_run: run, steps_skipped: start };
  return result ? { ...done, result } : done;
}

/**
 * Reads the visible text of a recorded element (R-8): `value` for a form
 * control, `innerText` otherwise. Returns the normalised text, or the outcome
 * that ends the replay — an element that is not there, or one with no text, is
 * a failed step rather than an empty answer the server would have to guess at.
 */
async function readText(session: CdpSession, step: Step): Promise<string | ReplayOutcome> {
  const selectors = step.selectors ?? [];
  if (selectors.length === 0 || !step.result_field) {
    return { status: "failed", reason: `step_${step.seq}_no_selector` };
  }
  const box = await locate(session, selectors, stepTimeoutMs(step));
  if (!box) {
    return { status: "failed", reason: `step_${step.seq}_element_not_found` };
  }
  const raw = await evaluate<string | null>(
    session,
    `${resolverSource(selectors)}((node) => {
      if (!node) { return null; }
      const tag = (node.tagName || "").toLowerCase();
      const text = (tag === "input" || tag === "textarea" || tag === "select")
        ? String(node.value || "") : String(node.innerText || node.textContent || "");
      return text.slice(0, 65536);
    })`,
  );
  if (typeof raw !== "string") {
    return { status: "failed", reason: `step_${step.seq}_element_not_found` };
  }
  const text = normalizeReadText(raw);
  return text ? text : { status: "failed", reason: `step_${step.seq}_result_empty` };
}

/**
 * Collapses whitespace, trims, and caps at [`MAX_READ_TEXT_CHARS`] code points —
 * by code point, so a cut never leaves half a surrogate pair (which the host's
 * JSON parser would refuse).
 */
export function normalizeReadText(raw: string): string {
  const collapsed = raw.replace(/\s+/g, " ").trim();
  return Array.from(collapsed).slice(0, MAX_READ_TEXT_CHARS).join("").trim();
}

/** Performs one element interaction. `null` means "it worked, carry on". */
async function act(
  session: CdpSession,
  step: Step,
  params: Readonly<Record<string, string>>,
): Promise<ReplayOutcome | null> {
  const selectors = step.selectors ?? [];
  if (selectors.length === 0) {
    return { status: "failed", reason: `step_${step.seq}_no_selector` };
  }
  const box = await locate(session, selectors, stepTimeoutMs(step));
  if (!box) {
    return { status: "failed", reason: `step_${step.seq}_element_not_found` };
  }

  switch (step.action) {
    case "hover":
      await session.send("Input.dispatchMouseEvent", {
        type: "mouseMoved",
        x: box.x,
        y: box.y,
        buttons: 0,
      });
      return null;
    case "click":
      await click(session, box);
      return null;
    case "input": {
      let value: string;
      try {
        value = resolveValue(step.value, params);
      } catch (error) {
        return { status: "failed", reason: describe(error) };
      }
      if (step.sensitive === true && value.length === 0) {
        // A sensitive field with nothing to type is the lapsed-session case:
        // the recording deliberately kept no password, so a person must act.
        return { status: "login_required", system: await siteName(session) };
      }
      await click(session, box);
      await session.send("Input.insertText", { text: value });
      await fireChange(session, selectors);
      return null;
    }
    case "select": {
      const value = resolveValue(step.value, params);
      const applied = await evaluate<boolean>(
        session,
        `${resolverSource(selectors)}((node) => {
          if (!node) { return false; }
          node.value = ${JSON.stringify(value)};
          node.dispatchEvent(new Event("input", { bubbles: true }));
          node.dispatchEvent(new Event("change", { bubbles: true }));
          return true;
        })`,
      );
      return applied ? null : { status: "failed", reason: `step_${step.seq}_select_failed` };
    }
    default:
      return { status: "failed", reason: `unsupported_action:${step.action}` };
  }
}

/** A real mouse press/release at the element's centre — a trusted gesture. */
async function click(session: CdpSession, box: { x: number; y: number }): Promise<void> {
  const common = { x: box.x, y: box.y, button: "left", clickCount: 1 };
  await session.send("Input.dispatchMouseEvent", { type: "mousePressed", buttons: 1, ...common });
  await session.send("Input.dispatchMouseEvent", { type: "mouseReleased", buttons: 0, ...common });
}

async function fireChange(session: CdpSession, selectors: readonly Selector[]): Promise<void> {
  await evaluate<boolean>(
    session,
    `${resolverSource(selectors)}((node) => {
      if (!node) { return false; }
      node.dispatchEvent(new Event("input", { bubbles: true }));
      node.dispatchEvent(new Event("change", { bubbles: true }));
      return true;
    })`,
  );
}

/**
 * Finds the element and returns a click point, polling until the budget runs
 * out — portals render late, and "not found" on the first look is normal.
 */
async function locate(
  session: CdpSession,
  selectors: readonly Selector[],
  timeoutMs: number,
): Promise<{ x: number; y: number } | null> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const box = await evaluate<{ x: number; y: number } | null>(
      session,
      `${resolverSource(selectors)}((node) => {
        if (!node) { return null; }
        node.scrollIntoView({ block: "center", inline: "center" });
        const rect = node.getBoundingClientRect();
        if (rect.width === 0 && rect.height === 0) { return null; }
        return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
      })`,
    );
    if (box) {
      return box;
    }
    if (Date.now() >= deadline) {
      return null;
    }
    await sleep(250);
  }
}

/**
 * Builds a page expression that resolves the first selector that matches and
 * hands the node to a callback.
 *
 * The strategies are tried in the order the recording lists them, which is
 * most-stable-first (`data-testid` before a positional `css` path), so a
 * cosmetic DOM change does not break a replay that could still have worked.
 */
export function resolverSource(selectors: readonly Selector[]): string {
  const encoded = JSON.stringify(
    selectors.map((selector) => ({ strategy: selector.strategy, value: selector.value })),
  );
  return `((candidates) => (use) => {
    const byText = (value) => {
      const all = document.querySelectorAll("a, button, [role], input, select, textarea, label, span, div");
      for (const node of all) {
        const text = (node.textContent || "").trim().replace(/\\s+/g, " ");
        if (text === value) { return node; }
      }
      return null;
    };
    const resolve = (candidate) => {
      try {
        switch (candidate.strategy) {
          case "data-testid":
            return document.querySelector('[data-testid="' + CSS.escape(candidate.value) + '"]')
              || document.querySelector('[data-test-id="' + CSS.escape(candidate.value) + '"]');
          case "aria-label":
            return document.querySelector('[aria-label="' + CSS.escape(candidate.value) + '"]');
          case "role-name": {
            const parts = candidate.value.split("|");
            const role = parts[0];
            const name = parts.slice(1).join("|");
            const nodes = document.querySelectorAll('[role="' + CSS.escape(role) + '"], ' + role);
            for (const node of nodes) {
              const label = node.getAttribute("aria-label") || node.name
                || (node.textContent || "").trim().replace(/\\s+/g, " ");
              if (label === name) { return node; }
            }
            return null;
          }
          case "text":
            return byText(candidate.value);
          case "css":
            return document.querySelector(candidate.value);
          case "xpath": {
            const found = document.evaluate(
              candidate.value, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null);
            return found.singleNodeValue;
          }
          default:
            return null;
        }
      } catch (error) {
        return null;
      }
    };
    for (const candidate of candidates) {
      const node = resolve(candidate);
      if (node) { return use(node); }
    }
    return use(null);
  })(${encoded})`;
}

/** What a lapsed session looks like from the page. */
export type LoginCheck = { required: boolean; system?: string };

/** URL fragments that mean "sign in here" on the portals in scope. */
export const LOGIN_URL_HINTS = ["/login", "/signin", "/sign-in", "/dang-nhap", "/auth/realms"];

/**
 * Decides whether a person has to sign in.
 *
 * Deliberately checks the DOM, not an HTTP status: a tax portal answers 200
 * with a login form when the session lapses, so a status check would read that
 * as success and the replay would click into an empty page.
 */
export async function detectLogin(session: CdpSession): Promise<LoginCheck> {
  const probe = await evaluate<{ password: boolean; otp: boolean; url: string; title: string }>(
    session,
    `(() => {
      const visible = (node) => !!node && !!(node.offsetWidth || node.offsetHeight
        || node.getClientRects().length);
      const password = Array.from(document.querySelectorAll('input[type="password"]')).some(visible);
      const otp = Array.from(document.querySelectorAll(
        'input[autocomplete="one-time-code"], input[name*="otp" i], input[id*="otp" i], input[name*="captcha" i]'
      )).some(visible);
      return { password, otp, url: location.href, title: document.title || "" };
    })()`,
  );
  if (!probe) {
    return { required: false };
  }
  const path = safePath(probe.url);
  const looksLikeLogin = LOGIN_URL_HINTS.some((hint) => path.includes(hint));
  if (probe.password || probe.otp || looksLikeLogin) {
    return { required: true, system: systemName(probe.title, probe.url) };
  }
  return { required: false };
}

/** The site's name for the notification, never the full URL (it can carry ids). */
export function systemName(title: string, url: string): string {
  const trimmed = (title || "").trim().replace(/\s+/g, " ").slice(0, 60);
  if (trimmed) {
    return trimmed;
  }
  try {
    return new URL(url).hostname;
  } catch {
    return "hệ thống";
  }
}

async function siteName(session: CdpSession): Promise<string | undefined> {
  try {
    const probe = await evaluate<{ title: string; url: string }>(
      session,
      `({ title: document.title || "", url: location.href })`,
    );
    return probe ? systemName(probe.title, probe.url) : undefined;
  } catch {
    return undefined;
  }
}

/** Path + query only, so a hostname with an id in it is not logged. */
function safePath(url: string): string {
  try {
    const parsed = new URL(url);
    return `${parsed.pathname}${parsed.search}`.toLowerCase();
  } catch {
    return (url || "").toLowerCase();
  }
}

/** A short, content-free description of a failure. */
export function describe(error: unknown): string {
  if (error instanceof StepError || error instanceof CdpError) {
    return error.message;
  }
  if (error instanceof Error) {
    return error.name;
  }
  return "unknown";
}
