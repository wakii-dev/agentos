/**
 * "Found" is not "can be acted on" (actionable.ts): a replayed interaction
 * waits, inside the step budget, until the page is quiet and the element is
 * visible, enabled and still — and fails by name when it never is.
 *
 * The fake page below is the L5 run-3 shape (hoadondientu.gdt.gov.vn): the
 * button is in the HTML at `load`, but its handler is attached later, after the
 * page's own first requests. A click before that does nothing.
 */
import { describe, expect, it } from "vitest";

import { NETWORK_QUIET_MS } from "../src/actionable";
import { replay } from "../src/replay";
import type { Step } from "../src/steps";
import { type FakeCdp, fakeCdp, page } from "./fake-cdp";

const STEPS: Step[] = [
  { seq: 0, action: "navigate", url: "https://portal.test/danh-sach" },
  { seq: 1, action: "click", selectors: [{ strategy: "css", value: "#ket-xuat" }] },
];

/**
 * A page that fires `load` 10 ms after the navigation and attaches the click
 * handler `handlerAfterLoadMs` later. `requests` are the page's own requests,
 * as [start, end] ms after `load`. Counts the clicks that reached a handler.
 */
function latePage(handlerAfterLoadMs: number, requests: Array<[number, number]> = []) {
  const session: FakeCdp = fakeCdp({ evaluate: page({}) });
  const counts = { handled: 0, lost: 0 };
  let handlerAt = Number.POSITIVE_INFINITY;
  const send = session.send.bind(session);
  session.send = async (method, params) => {
    const answer = await send(method, params);
    if (method === "Page.navigate") {
      setTimeout(() => {
        handlerAt = Date.now() + handlerAfterLoadMs;
        session.emit({ method: "Page.loadEventFired", params: {} });
        requests.forEach(([start, end], i) => {
          const requestId = `r${i}`;
          setTimeout(() => session.emit({ method: "Network.requestWillBeSent", params: { requestId, type: "XHR" } }), start);
          setTimeout(() => session.emit({ method: "Network.loadingFinished", params: { requestId } }), end);
        });
      }, 10);
    }
    if (method === "Input.dispatchMouseEvent" && params?.type === "mousePressed") {
      if (Date.now() >= handlerAt) {
        counts.handled += 1;
      } else {
        counts.lost += 1;
      }
    }
    return answer;
  };
  return { session, counts };
}

describe("a click on a page that is not live yet", () => {
  it("waits for the page to go quiet, so a handler attached 300 ms after load gets the click", async () => {
    // RED when act() goes back to "selector matched => click": the click lands
    // ~0 ms after load, before the handler, and the step still counts as done.
    const { session, counts } = latePage(300);
    const outcome = await replay(session, { steps: STEPS });
    expect(outcome).toMatchObject({ status: "success", steps_run: 2 });
    expect(counts).toEqual({ handled: 1, lost: 0 });
  });

  it("waits for the page's own requests to finish, not only for a fixed window after load", async () => {
    // The handler comes after a request that ends 900 ms after load — later
    // than the quiet window measured from `load` alone. RED when in-flight
    // requests are not counted.
    expect(900).toBeGreaterThan(NETWORK_QUIET_MS);
    const { session, counts } = latePage(1000, [[50, 900]]);
    const outcome = await replay(session, { steps: STEPS });
    expect(outcome).toMatchObject({ status: "success", steps_run: 2 });
    expect(counts).toEqual({ handled: 1, lost: 0 });
  });
});

describe("an element that never becomes actionable", () => {
  it.each(["disabled", "hidden"] as const)(
    "fails as element_not_actionable:%s within the step budget",
    async (blocked) => {
      // RED when the probe is gone: the old locate treats any match as a click
      // point and the replay "succeeds" with a click that did nothing.
      const session = fakeCdp({ evaluate: page({ blocked }) });
      const started = Date.now();
      const outcome = await replay(session, {
        steps: [{ seq: 3, action: "click", timeout_seconds: 1, selectors: [{ strategy: "css", value: "#gui" }] }],
      });
      expect(outcome).toEqual({
        status: "failed",
        reason: `step_3_element_not_actionable:${blocked}`,
        failed_step_seq: 3,
      });
      expect(Date.now() - started).toBeLessThan(1600);
      expect(session.sent.some((call) => call.method === "Input.dispatchMouseEvent")).toBe(false);
    },
  );

  it("still says element_not_found when nothing ever matched", async () => {
    const session = fakeCdp({ evaluate: page({ box: null }) });
    const outcome = await replay(session, {
      steps: [{ seq: 0, action: "input", value: "x", timeout_seconds: 1, selectors: [{ strategy: "css", value: "#gone" }] }],
    });
    expect(outcome).toEqual({ status: "failed", reason: "step_0_element_not_found", failed_step_seq: 0 });
  });
});
