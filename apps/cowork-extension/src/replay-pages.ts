/**
 * The pages of a replay beyond "the tab the job runs in": the person (a code
 * only they can type) and popups the page opened (`new_page`). Split out of
 * `replay.ts` (size budget); `replay.ts` re-exports the two request types.
 */
import { type CdpSession, evaluate, sleep } from "./cdp";
import { type PageActivity, watchPageActivity } from "./actionable";
import { resolverSource } from "./locate";
import { siteName } from "./login";
import type { ReplayOutcome } from "./replay";
import { describe } from "./replay-act";
import { type Step, stepTimeoutMs } from "./steps";

/** What the replay asks the person for. The value they type never comes back here. */
export type PersonRequest = {
  seq: number;
  /** `otp`: the page shows a code field; `manual`: a recorded `wait_manual` step. */
  reason: "otp" | "manual";
  /** The tab the person must go to (a popup may be the one asking). */
  tabId: number;
};

/** `continue`: the person says it is done; `timeout`: nobody answered; `cancelled`: the job was ended. */
export type PersonAnswer = "continue" | "timeout" | "cancelled";

/** One page a replay acts on: the first tab, or a popup it opened. */
export type Page = { session: CdpSession; activity: PageActivity };

/** How often a popup that is still `about:blank` is looked at again. */
export const POPUP_SETTLE_POLL_MS = 100;

/**
 * Asks the person and maps the answer to "carry on" (`null`) or the outcome that
 * ends the run. With nobody to ask (a test replay) the step ends the run as
 * `login_required`, as it did before a replay could wait.
 */
export async function askPerson(
  wait: ((request: PersonRequest) => Promise<PersonAnswer>) | undefined,
  step: Step,
  page: Page,
  reason: PersonRequest["reason"],
): Promise<ReplayOutcome | null> {
  if (!wait) {
    return { status: "login_required", system: await siteName(page.session) };
  }
  const answer = await wait({ seq: step.seq, reason, tabId: page.session.tabId });
  if (answer === "continue") {
    return null;
  }
  if (answer === "timeout") {
    return { status: "manual_input_required", system: await siteName(page.session) };
  }
  return { status: "failed", reason: "cancelled" };
}

/**
 * `new_page`: attaches to the tab the page opened and adds it to `pages` â€” if it
 * opened on an origin the job may drive. Anything else is detached and refused.
 */
export async function openPopup(
  pages: Map<number, Page>,
  step: Step,
  allowedOrigins: ReadonlySet<string>,
): Promise<ReplayOutcome | null> {
  const parent = pages.get(0)?.session;
  if (!parent?.nextPopup) {
    return { status: "failed", reason: "unsupported_action:new_page" };
  }
  let popup: CdpSession;
  try {
    popup = await parent.nextPopup(stepTimeoutMs(step));
  } catch {
    return { status: "failed", reason: `step_${step.seq}_popup_not_opened` };
  }
  parent.adopt?.(popup);
  try {
    await popup.send("Page.enable");
    await popup.send("Runtime.enable");
    await popup.send("Network.enable");
    const origin = await popupOrigin(popup, stepTimeoutMs(step));
    if (origin === null || !allowedOrigins.has(origin)) {
      // Never driven: a popup that landed somewhere the recording never went.
      await popup.detach();
      return { status: "failed", reason: "new_page_origin_denied" };
    }
  } catch (error) {
    await popup.detach();
    return { status: "failed", reason: describe(error) };
  }
  pages.set(step.page_index ?? pages.size, { session: popup, activity: watchPageActivity(popup) });
  return null;
}
/** Is the recorded field on the page and visible right now? No waiting: this decides whether to wait for the person. */
export async function fieldPresent(session: CdpSession, step: Step): Promise<boolean> {
  const selectors = step.selectors ?? [];
  if (selectors.length === 0) {
    return false;
  }
  try {
    return (
      (await evaluate<boolean>(
        session,
        `${resolverSource(selectors)}((node) => !!node && !!(node.offsetWidth || node.offsetHeight || node.getClientRects().length))`,
      )) === true
    );
  } catch {
    return false;
  }
}

/**
 * The origin a freshly opened popup settles on, waiting (within `budgetMs`)
 * past `about:blank`. `null` when it never leaves the blank page or the address
 * does not parse — both are refused by the caller.
 */
async function popupOrigin(popup: CdpSession, budgetMs: number): Promise<string | null> {
  const deadline = Date.now() + budgetMs;
  for (;;) {
    let href = "";
    try {
      href = (await evaluate<string>(popup, "location.href")) ?? "";
    } catch {
      // The document is still being created; look again.
    }
    if (href && !/^about:blank/.test(href)) {
      try {
        return new URL(href).origin;
      } catch {
        return null;
      }
    }
    if (Date.now() >= deadline) {
      return null;
    }
    await sleep(POPUP_SETTLE_POLL_MS);
  }
}
