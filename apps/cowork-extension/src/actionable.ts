/**
 * "Found" is not "can be acted on" — waiting until an element and its page are
 * ready before a replayed interaction touches them.
 *
 * Why this exists: on a page an application renders on the server and then
 * makes live in the browser (SPA/SSR), the recorded button is in the HTML long
 * before the application has attached its handler. A click in that window lands
 * on dead markup, nothing happens, and the step was counted as done — a
 * silent-wrong that only surfaces at a later step (L5 run 3 on
 * hoadondientu.gdt.gov.vn: the click ran 0.2 s before the page's own first XHR).
 * The person never hits that window, so the recording is right and the replay
 * has to wait the way a person does.
 *
 * Before every element interaction [`waitActionable`] waits, inside the step's
 * own budget, for all of:
 *
 * * **page quiet** — no request of the page in flight for [`NETWORK_QUIET_MS`]
 *   ([`watchPageActivity`] counts them from CDP `Network.*` events). A page
 *   that is still fetching what it needs to become live is not ready yet;
 * * **attached** — the selector resolves to an element in the document;
 * * **visible** — a non-empty box and not `visibility: hidden|collapse`;
 * * **enabled** — not `:disabled` (incl. a disabled fieldset) and no
 *   `aria-disabled="true"` on it or an ancestor (not checked for `hover`);
 * * **stable** — the same box twice, [`STABLE_INTERVAL_MS`] apart (an element
 *   still moving or growing would be hit off-centre or not at all).
 *
 * The interval is a timer, not two animation frames: replay may run in a tab
 * that is hidden (TD-1158), where animation frames never fire.
 *
 * DOM-mutation quiet is deliberately NOT a condition: a page with a clock, a
 * spinner or a carousel mutates forever and would never be "settled".
 *
 * When the budget runs out the step fails by name — `element_not_found` when
 * nothing ever matched, `element_not_actionable:<check>` with the last check
 * that held it back otherwise — never a click into the void.
 */
import { type CdpSession, evaluate, sleep } from "./cdp";
import { resolverSource } from "./locate";
import type { Selector } from "./steps";

/** How long the page must have had no request in flight. Playwright's "network idle" window. */
export const NETWORK_QUIET_MS = 500;

/**
 * Longest the page's network may keep a step waiting. Past it the traffic is
 * taken as background chatter (a page polling every few hundred ms is never
 * idle) and the element checks alone decide — they still guarantee the element
 * is there, visible, enabled and still.
 */
export const NETWORK_SETTLE_MAX_MS = 10_000;

/**
 * A request in flight longer than this is a long-lived connection (long-poll,
 * stream), not the page loading, and no longer counts as "busy".
 */
export const LONG_LIVED_REQUEST_MS = 5_000;

/** Gap between the two box measurements of the stability check. */
export const STABLE_INTERVAL_MS = 100;

/** Pause between two actionability probes. */
export const ACTIONABLE_POLL_MS = 100;

/** Resource types that are streams by nature and never mean "still loading". */
const STREAMING_TYPES = new Set(["EventSource", "WebSocket", "Media", "Ping"]);

/** Which check held an element back. */
export type ActionabilityCheck = "network_busy" | "hidden" | "disabled" | "unstable";

/** Page activity seen on a replay session, for the "page quiet" check. */
export type PageActivity = {
  /** Milliseconds the page has been quiet; 0 while a request counts as in flight. */
  quietForMs(): number;
  /** Stops listening. */
  stop(): void;
};

/**
 * Starts counting the page's requests and navigations (needs `Network.enable`
 * and `Page.enable` on the session). Only request ids and times are kept —
 * never a URL, a header or a body.
 *
 * Before anything is observed the page counts as quiet: requests already in
 * flight when the replay attached are invisible to CDP, and a person's tab that
 * has sat idle is exactly that.
 */
export function watchPageActivity(session: CdpSession): PageActivity {
  const inFlight = new Map<string, number>();
  let lastActivity = Number.NEGATIVE_INFINITY;
  const unsubscribe = session.on((event) => {
    const now = Date.now();
    const id = typeof event.params.requestId === "string" ? event.params.requestId : null;
    switch (event.method) {
      case "Network.requestWillBeSent":
        if (id !== null && !STREAMING_TYPES.has(String(event.params.type ?? ""))) {
          inFlight.set(id, now);
        }
        lastActivity = now;
        break;
      case "Network.loadingFinished":
      case "Network.loadingFailed":
        if (id !== null) {
          inFlight.delete(id);
        }
        lastActivity = now;
        break;
      case "Page.frameNavigated":
      case "Page.domContentEventFired":
      case "Page.loadEventFired":
        lastActivity = now;
        break;
      default:
    }
  });
  return {
    quietForMs() {
      const now = Date.now();
      for (const started of inFlight.values()) {
        if (now - started < LONG_LIVED_REQUEST_MS) {
          return 0;
        }
      }
      return now - lastActivity;
    },
    stop: unsubscribe,
  };
}

/** Where to act, or why not. */
export type Actionability =
  | { x: number; y: number }
  | { failed: "element_not_found" | `element_not_actionable:${ActionabilityCheck}` };

/**
 * Waits until the element can be acted on and returns its click point (see the
 * module doc), or — once `timeoutMs` (the step's budget) is spent — the reason.
 */
export async function waitActionable(
  session: CdpSession,
  selectors: readonly Selector[],
  timeoutMs: number,
  activity: PageActivity,
  options: { requireEnabled: boolean },
): Promise<Actionability> {
  const start = Date.now();
  const deadline = start + timeoutMs;
  let last: ActionabilityCheck | "missing";
  for (;;) {
    const settling = Date.now() - start < NETWORK_SETTLE_MAX_MS;
    if (settling && activity.quietForMs() < NETWORK_QUIET_MS) {
      last = "network_busy";
    } else {
      const probe = await evaluate<{ x: number; y: number } | { blocked: ActionabilityCheck } | null>(
        session,
        probeSource(selectors, options.requireEnabled),
      );
      if (probe && "x" in probe) {
        return probe;
      }
      last = probe ? probe.blocked : "missing";
    }
    if (Date.now() >= deadline) {
      return {
        failed: last === "missing" ? "element_not_found" : `element_not_actionable:${last}`,
      };
    }
    await sleep(ACTIONABLE_POLL_MS);
  }
}

/** The in-page probe: `{x, y}` when actionable, `{blocked}` with the failing check, `null` when absent. */
function probeSource(selectors: readonly Selector[], requireEnabled: boolean): string {
  return `${resolverSource(selectors)}(async (node) => {
    if (!node || !node.isConnected) { return null; }
    node.scrollIntoView({ block: "center", inline: "center" });
    const first = node.getBoundingClientRect();
    const visibility = getComputedStyle(node).visibility;
    if ((first.width === 0 && first.height === 0) || visibility === "hidden" || visibility === "collapse") {
      return { blocked: "hidden" };
    }
    if (${requireEnabled} && (node.matches(":disabled") || node.closest('[aria-disabled="true"]'))) {
      return { blocked: "disabled" };
    }
    await new Promise((done) => setTimeout(done, ${STABLE_INTERVAL_MS}));
    if (!node.isConnected) { return null; }
    const second = node.getBoundingClientRect();
    if (first.left !== second.left || first.top !== second.top
      || first.width !== second.width || first.height !== second.height) {
      return { blocked: "unstable" };
    }
    return { x: second.left + second.width / 2, y: second.top + second.height / 2 };
  })`;
}
