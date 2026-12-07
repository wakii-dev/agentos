/**
 * What the service worker holds while a job is in flight, and the numbers and
 * helpers its recording-recovery path shares. Split out of `sw.ts` to keep
 * that file small; `sw.ts` re-exports the public names, so importers (and
 * tests) are unchanged. Nothing here holds state except `replacedBy`.
 */
import { CdpError, type CdpSession } from "./cdp";
import type { Recorder } from "./record";
import { describe } from "./replay";
import type { ReplayLive } from "./replay-job";
import type { Step } from "./steps";

/** The job in flight. One at a time: two replays in one tab would interleave. */
export type Live =
  | ReplayLive
  | {
      kind: "record";
      session: CdpSession;
      recorder: Recorder;
      /** Reports each step to the host, under the `record.start` id. */
      onStep?: (step: Step) => void;
      /** Times this recording came back after Chrome cut it (≤ MAX_RECOVERIES). */
      recoveries?: number;
      /** Popups the recorded page opened, by tab id, with the `page_index` their steps carry. */
      popups?: Map<number, { session: CdpSession; page: number }>;
    };


/**
 * Delays before each re-attach after Chrome cut a recording (R-5, G-3): six
 * attempts over ~8 s. Chrome detaches (`target_closed`, tab still open) when
 * ANOTHER extension's frame enters the page (a password manager's autofill
 * menu) and refuses to re-attach while it is there; it goes on blur, so
 * waiting and retrying recovers (record lane R7; one attempt did not).
 */
export const REATTACH_DELAYS_MS: readonly number[] = [0, 250, 500, 1_000, 2_000, 4_000];

/** How long one attempt waits for the tab to finish loading before attaching. */
export const TAB_SETTLE_MS = 3_000;

/** Poll period while waiting for the tab to load / to be replaced. */
export const TAB_POLL_MS = 100;

/**
 * At most this many recoveries per recording: a page that keeps cutting the
 * session (every focus of a password field) is followed, one that flaps for
 * ever ends with `reattach_failed` and the steps kept.
 */
export const MAX_RECOVERIES = 20;

/**
 * Chrome swapped the recorded tab's contents for a new tab id
 * (`chrome.tabs.onReplaced`: prerender / instant activation): old → new. Only
 * ids reached from the recorded tab are ever followed — never another tab.
 */
export const replacedBy = new Map<number, number>();

/** The id the recorded tab has now, following Chrome's replacements. */
export function currentTabId(tabId: number): number {
  let id = tabId;
  for (let hops = 0; replacedBy.has(id) && hops < 8; hops += 1) {
    id = replacedBy.get(id) as number;
  }
  return id;
}

/** Detaches the popups of a recording that is ending. Never throws: they may be gone already. */
export function detachPopups(current: Live | undefined): void {
  if (current?.kind !== "record") {
    return;
  }
  for (const popup of current.popups?.values() ?? []) {
    void popup.session.detach();
  }
  current.popups?.clear();
}

/** A failure reason in the contract's spelling (`attach_failed:<msg>`). */
export function recordFailure(error: unknown): string {
  if (error instanceof CdpError && error.code === "attach_failed") {
    const detail = error.message.slice(error.code.length).replace(/^:\s*/, "");
    return `attach_failed:${detail}`;
  }
  return describe(error);
}
