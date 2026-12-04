/**
 * A popup / new tab in a replay (`new_page`, `close_page`, `page_index`): the
 * popup is driven only when it opens on an origin the recording itself went
 * to, steps act on the page they were recorded on, and nothing stays attached.
 */
import { describe, expect, it } from "vitest";

import type { CdpSession } from "../src/cdp";
import { replay } from "../src/replay";
import { type Step, allowedPageOrigins } from "../src/steps";
import { type FakeCdp, fakeCdp, page } from "./fake-cdp";

const css = (value: string) => [{ strategy: "css" as const, value }];
const BANK = "https://online.bank.test";
const STATEMENT = "https://sao-ke.bank.test";

/** A popup whose address is `href`; every other probe is answered like any page. */
function popupAt(href: string): FakeCdp {
  const answer = page({});
  const popup = fakeCdp({
    evaluate: (expression, field) => (expression === "location.href" ? href : answer(expression, field)),
  });
  return Object.assign(popup, { tabId: 8 });
}

/** A first tab that hands `popup` to the first `new_page` step. */
function tabWithPopup(popup: CdpSession | undefined): FakeCdp & { adopted: CdpSession[] } {
  const adopted: CdpSession[] = [];
  const tab = fakeCdp({ evaluate: page({}) });
  return Object.assign(tab, {
    adopted,
    ...(popup
      ? {
          nextPopup: async () => popup,
          adopt: (child: CdpSession) => {
            adopted.push(child);
          },
        }
      : {}),
  });
}

const FLOW: Step[] = [
  { seq: 0, action: "click", selectors: css("#sao-ke") },
  { seq: 1, action: "new_page", url: `${STATEMENT}/s`, page_index: 1 },
  { seq: 2, action: "click", selectors: css("#tai"), page_index: 1 },
  { seq: 3, action: "close_page", page_index: 1 },
  { seq: 4, action: "click", selectors: css("#xong") },
];

const clicks = (session: FakeCdp) =>
  session.sent.filter((call) => call.method === "Input.dispatchMouseEvent" && call.params?.type === "mousePressed");

describe("a popup the page opened", () => {
  it("is driven on its own session, and closed by close_page", async () => {
    const popup = popupAt(`${STATEMENT}/s?x=1`);
    const tab = tabWithPopup(popup);
    const outcome = await replay(tab, { steps: FLOW });
    expect(outcome).toMatchObject({ status: "success", steps_run: 5 });
    // The popup's click went to the popup, the other two to the first tab.
    expect(clicks(popup)).toHaveLength(1);
    expect(clicks(tab)).toHaveLength(2);
    expect(tab.adopted).toEqual([popup]); // detaching the tab detaches the popup too
    expect(popup.detached).toBe(true); // close_page let it go
    expect(tab.detached).toBe(false); // the tab is the job's: its owner releases it
  });

  it("is refused when it lands on an origin the recording never went to", async () => {
    // RED when the origin check is dropped: the replay would click inside an advert.
    const popup = popupAt("https://ads.example.test/landing");
    const tab = tabWithPopup(popup);
    const outcome = await replay(tab, { steps: FLOW });
    expect(outcome).toEqual({ status: "failed", reason: "new_page_origin_denied", failed_step_seq: 1 });
    expect(popup.detached).toBe(true);
    expect(clicks(popup)).toHaveLength(0);
    expect(clicks(tab)).toHaveLength(1); // only the click before it
  });

  it("is refused while it is still blank after the step's wait", async () => {
    const popup = popupAt("about:blank");
    const tab = tabWithPopup(popup);
    const outcome = await replay(tab, {
      steps: [{ seq: 0, action: "new_page", url: `${STATEMENT}/s`, page_index: 1, timeout_seconds: 1 }],
    });
    expect(outcome).toMatchObject({ status: "failed", reason: "new_page_origin_denied" });
    expect(popup.detached).toBe(true);
  });

  it("fails by name when the page opened nothing", async () => {
    const tab = tabWithPopup(undefined);
    const outcome = await replay(tab, { steps: FLOW });
    expect(outcome).toEqual({ status: "failed", reason: "unsupported_action:new_page", failed_step_seq: 1 });
  });

  it("does not act on a page that was never opened", async () => {
    const tab = tabWithPopup(undefined);
    const outcome = await replay(tab, {
      steps: [{ seq: 0, action: "click", selectors: css("#tai"), page_index: 2 }],
    });
    expect(outcome).toEqual({ status: "failed", reason: "step_0_page_missing", failed_step_seq: 0 });
    expect(clicks(tab)).toHaveLength(0);
  });
});

describe("allowedPageOrigins", () => {
  it("is the origins of the replayed navigate / new_page steps, placeholders resolved", () => {
    const origins = allowedPageOrigins(
      [
        { seq: 0, action: "navigate", url: "https://login.test/x" }, // before the marker: the person's own sign-in
        { seq: 1, action: "__login_phase_end" },
        { seq: 2, action: "navigate", url: `${BANK}/home` },
        { seq: 3, action: "new_page", url: "https://${host}/s" },
        { seq: 4, action: "new_page", url: "javascript:alert(1)" },
        { seq: 5, action: "new_page", url: "https://${missing}/s" },
      ],
      { host: "sao-ke.bank.test" },
    );
    expect([...origins].sort()).toEqual([BANK, STATEMENT]);
  });
});
