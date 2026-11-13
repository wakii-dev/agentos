/**
 * Spec teach-recorded-workflow-e2e, the extension's half of T-7:
 *
 * * R-8 — the account check: a replay in the wrong account stops with
 *   `account_mismatch` BEFORE anything is downloaded;
 * * R-6 — a test replay never runs the submit, even when the server named a
 *   commit point (it ends there instead of pausing), and a failure says which
 *   step failed, with a screenshot when the host asked for one;
 * * R-13 / D-11 — `probe.start`: signed in ⇒ `ok` and the tab is closed;
 *   lapsed ⇒ `login_required` and the sign-in tab stays.
 *
 * Driven through `handleHostMessage` against the fake `chrome`, so the real
 * debugger adapter runs and clicks are observed at `Input.dispatchMouseEvent`.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { accountEquals, accountMatches, normalizeAccount, unboundCheck } from "../src/account-check";
import { forgetDetachedTab } from "../src/cdp";
import { readChecks, readTestMode } from "../src/host-input";
import { ENVELOPE_VERSION, parseHostMessage } from "../src/native";
import { replay } from "../src/replay";
import { MAX_SCREENSHOT_BASE64, captureFailure } from "../src/screenshot";
import { parseSteps } from "../src/steps";
import { connectHost, handleHostMessage, liveKind, resetForTest } from "../src/sw";
import { type FakeField, LOGIN_WANTED, fakeCdp, page } from "./fake-cdp";
import { type FakeChrome, installFakeChrome, removeFakeChrome } from "./fake-chrome";

const css = (value: string) => [{ strategy: "css", value }];

/** Where the submit button sits — no other element is at this point. */
const SUBMIT = { x: 500, y: 600 };

/** navigate-less: account badge (seq 1) → date (seq 2) → SUBMIT (seq 3) → read (seq 4). */
const STEPS = [
  { seq: 1, action: "read_text", result_field: "tai_khoan", selectors: css("#account") },
  { seq: 2, action: "input", value: "${ky}", dynamic: true, selectors: css("#ky") },
  { seq: 3, action: "click", submits: true, selectors: css("#gui") },
  { seq: 4, action: "read_text", result_field: "ma", selectors: css("#ma") },
];

let chrome: FakeChrome;
let frame = 0;

/** The page: the account badge reads `badge`, everything else as `page()`. */
function pageWithAccount(badge: string | null) {
  const answer = page({ text: "OK" });
  return (expression: string, field?: FakeField): unknown => {
    if (expression.includes("getBoundingClientRect") && expression.includes('"#gui"')) {
      return SUBMIT;
    }
    if (expression.includes("innerText") && expression.includes('"#account"')) {
      return badge;
    }
    return answer(expression, field);
  };
}

beforeEach(() => {
  resetForTest();
  chrome = installFakeChrome();
  chrome.evaluate = pageWithAccount("0101234567");
  connectHost();
});

afterEach(() => {
  resetForTest();
  forgetDetachedTab(chrome.activeTab);
  removeFakeChrome();
});

async function host(type: string, body: Record<string, unknown> = {}): Promise<string> {
  const id = `nm_${++frame}`;
  await handleHostMessage(parseHostMessage({ ...body, v: ENVELOPE_VERSION, id, type }));
  return id;
}

function answer(id: string, type = "replay.done"): Record<string, unknown> {
  const done = chrome.posted.filter((f) => f.id === id && f.type === type);
  expect(done).toHaveLength(1);
  const { v: _v, id: _id, type: _type, ...body } = done[0];
  return body;
}

function submitClicks(): unknown[] {
  return chrome.commands.filter(
    (c) => c.method === "Input.dispatchMouseEvent" && (c.params as { x?: number }).x === SUBMIT.x,
  );
}

const CHECK = [{ step_seq: 1, key: "mst", op: "equals" }];

describe("the account check (R-8)", () => {
  it("lets the replay go on in the right account", async () => {
    const id = await host("replay.start", {
      steps: STEPS.filter((s) => s.seq !== 3),
      dynamic_params: { ky: "10/2026", mst: " 0101234567 " },
      checks: CHECK,
    });
    expect(answer(id)).toMatchObject({ status: "success", result: { tai_khoan: "0101234567", ma: "OK" } });
  });

  it("stops in the wrong account before any later step runs — no file", async () => {
    // RED when the check is removed from the loop: the run goes on and reads
    // (or downloads) the other account's data.
    chrome.evaluate = pageWithAccount("0109999999");
    const id = await host("replay.start", {
      steps: STEPS,
      dynamic_params: { ky: "10/2026", mst: "0101234567" },
      checks: CHECK,
    });
    expect(answer(id)).toEqual({ status: "account_mismatch", step_seq: 1, key: "mst" });
    const inserted = chrome.commands.filter((c) => c.method === "Input.insertText");
    expect(inserted).toEqual([]);
    expect(submitClicks()).toEqual([]);
  });

  it("uses the value the server put in the check over dynamic_params", async () => {
    const id = await host("replay.start", {
      steps: STEPS,
      dynamic_params: { ky: "10/2026", mst: "0101234567" },
      checks: [{ step_seq: 1, key: "mst", op: "equals", expected: "0109999999" }],
    });
    expect(answer(id)).toEqual({ status: "account_mismatch", step_seq: 1, key: "mst" });
  });

  it("never reports either value — only the key and the step", async () => {
    chrome.evaluate = pageWithAccount("Chi nhánh Hà Nội");
    const id = await host("replay.start", {
      steps: STEPS,
      dynamic_params: { ky: "10/2026", mst: "Chi nhánh Đà Nẵng" },
      checks: CHECK,
    });
    const text = JSON.stringify(answer(id));
    expect(text).not.toContain("Hà Nội");
    expect(text).not.toContain("Đà Nẵng");
  });

  it("fails rather than passes when the row has no value for the key", async () => {
    const id = await host("replay.start", { steps: STEPS, dynamic_params: { ky: "x" }, checks: CHECK });
    expect(answer(id)).toEqual({
      status: "failed",
      reason: "account_check_param_missing:mst",
      failed_step_seq: 1,
    });
  });

  it("refuses up front a check bound to a step the recording does not have", async () => {
    const id = await host("replay.start", {
      steps: STEPS,
      dynamic_params: { ky: "x", mst: "1" },
      checks: [{ step_seq: 42, key: "mst", op: "equals" }],
    });
    expect(answer(id)).toEqual({ status: "failed", reason: "account_check_unbound:42" });
    expect(chrome.attachedTabs).toEqual([]);
  });

  it("refuses an unreadable check list instead of running without it", async () => {
    const id = await host("replay.start", { steps: STEPS, checks: [{ step_seq: 1, key: "mst", op: "fuzzy" }] });
    expect(answer(id)).toEqual({ status: "failed", reason: "invalid_checks" });
  });

  it("compares after trimming and collapsing whitespace, nothing looser", () => {
    expect(normalizeAccount("  Đà   Nẵng\n")).toBe("Đà Nẵng");
    expect(accountEquals("Đà Nẵng", " Đà  Nẵng ")).toBe(true);
    expect(accountEquals("Đà Nẵng", "đà nẵng")).toBe(false);
    expect(accountEquals("Đà Nẵng 2", "Đà Nẵng")).toBe(false);
    expect(accountEquals("", "")).toBe(false);
    expect(unboundCheck([{ seq: 1, action: "click" }], [{ step_seq: 1, key: "k", op: "equals" }])).toBeNull();
  });

  it("honours the contract's `contains` op — a part of the badge, same normalisation", () => {
    expect(accountMatches("MST:  0101234567 — Công ty A", "0101234567", "contains")).toBe(true);
    expect(accountMatches("MST: 0101234567", "0101234567", "equals")).toBe(false);
    expect(accountMatches("Công ty A", "công ty", "contains")).toBe(false);
    expect(accountMatches("x", "  ", "contains")).toBe(false);
    expect(readChecks([{ step_seq: 1, key: "mst", op: "contains" }])).toEqual([
      { step_seq: 1, key: "mst", op: "contains" },
    ]);
  });

  it("reads checks and test_mode fail-closed", () => {
    expect(readChecks(undefined)).toEqual([]);
    expect(readChecks("x")).toBeNull();
    expect(readChecks([{ step_seq: -1, key: "k", op: "equals" }])).toBeNull();
    expect(readChecks([{ step_seq: 1, key: "a b", op: "equals" }])).toBeNull();
    expect(readTestMode(undefined)).toBe(false);
    expect(readTestMode(true)).toBe(true);
    expect(readTestMode("true")).toBeNull();
  });
});

describe("a test replay (R-6)", () => {
  it("ends before the commit point, never clicks submit and holds nothing", async () => {
    // RED when test mode falls through to the R-13 pause: the session would be
    // held, and a resume would click the submit.
    const id = await host("replay.start", {
      job_id: "ej_00000000000000b1",
      steps: STEPS,
      dynamic_params: { ky: "10/2026" },
      stop_before_seq: 3,
      test_mode: true,
    });
    expect(answer(id)).toMatchObject({ status: "success", stopped_before_seq: 3, steps_run: 2 });
    expect(submitClicks()).toEqual([]);
    expect(liveKind()).toBeUndefined();
    const resumed = await host("replay.resume", { job_id: "ej_00000000000000b1" });
    expect(answer(resumed)).toEqual({ status: "failed", reason: "not_paused" });
    expect(submitClicks()).toEqual([]);
  });

  it("runs a read-only recording to the end (no commit point named)", async () => {
    const id = await host("replay.start", {
      steps: STEPS.filter((s) => s.seq !== 3),
      dynamic_params: { ky: "10/2026" },
      test_mode: true,
    });
    const body = answer(id);
    expect(body).toMatchObject({ status: "success", steps_run: 3 });
    expect(body).not.toHaveProperty("stopped_before_seq");
  });

  it("names the failed step and attaches a screenshot when asked", async () => {
    chrome.screenshot = "/9j/AAAA";
    const steps = [STEPS[0], { seq: 7, action: "click", timeout_seconds: 1, selectors: css("#gone") }];
    const answerGone = pageWithAccount("x");
    chrome.evaluate = (e, field) =>
      e.includes('"#gone"') && e.includes("getBoundingClientRect") ? null : answerGone(e, field);
    const id = await host("replay.start", { steps, test_mode: true, screenshot_on_failure: true });
    expect(answer(id)).toEqual({
      status: "failed",
      reason: "step_7_element_not_found",
      failed_step_seq: 7,
      screenshot: { format: "jpeg", data: "/9j/AAAA" },
    });
  }, 10_000);

  it("takes no picture unless the host asked for one", async () => {
    chrome.screenshot = "/9j/AAAA";
    const id = await host("replay.start", {
      steps: [{ seq: 0, action: "click" }],
      test_mode: true,
    });
    expect(answer(id)).toEqual({ status: "failed", reason: "step_0_no_selector", failed_step_seq: 0 });
    expect(chrome.commands.filter((c) => c.method === "Page.captureScreenshot")).toEqual([]);
  });

  it("refuses a test flag it cannot read rather than running for real", async () => {
    const id = await host("replay.start", { steps: STEPS, test_mode: "yes" });
    expect(answer(id)).toEqual({ status: "failed", reason: "invalid_test_mode" });
    expect(chrome.attachedTabs).toEqual([]);
  });

  it("drops a picture too large for the frame, and says so", async () => {
    const big = fakeCdp();
    big.send = async () => ({ data: "x".repeat(MAX_SCREENSHOT_BASE64 + 1) });
    expect(await captureFailure(big, { status: "failed", failed_step_seq: 1 })).toEqual({
      screenshot_dropped: "too_large",
    });
    expect(await captureFailure(big, { status: "success" })).toEqual({});
  });

  it("the replay loop itself stops in test mode even without the instruction layer", async () => {
    const session = fakeCdp({ evaluate: pageWithAccount("x") });
    const outcome = await replay(session, {
      steps: parseSteps(STEPS),
      dynamicParams: { ky: "1" },
      testMode: true,
      testStopBeforeSeq: 3,
    });
    expect(outcome).toMatchObject({ status: "success", stopped_before_seq: 3 });
  });
});

describe("probe.start (R-13 session probe)", () => {
  it("answers ok and closes the tab when the session is alive", async () => {
    chrome.evaluate = page({});
    const id = await host("probe.start", { url: "https://portal.test/report" });
    expect(answer(id, "probe.done")).toEqual({ status: "ok" });
    expect(chrome.created).toEqual([{ url: "https://portal.test/report", active: false }]);
    expect(chrome.removed).toHaveLength(1);
    expect(chrome.detachedTabs).toEqual(chrome.removed);
  });

  it("answers login_required and leaves the sign-in tab open", async () => {
    // RED when the tab is closed either way: the person told "cần đăng nhập"
    // would find no sign-in page waiting.
    chrome.evaluate = page({ login: LOGIN_WANTED });
    const id = await host("probe.start", { url: "https://hoadondientu.gdt.gov.vn/" });
    expect(answer(id, "probe.done")).toEqual({ status: "login_required", system: "Hoá đơn điện tử" });
    expect(chrome.removed).toEqual([]);
  });

  it("closes the tab it opened when the probe itself fails (review CW-6)", async () => {
    // RED when the failure path keeps the tab: a background tab nobody looks at leaks.
    chrome.attachError = "Cannot access a chrome:// URL";
    const id = await host("probe.start", { url: "https://portal.test/report" });
    expect(answer(id, "probe.done")).toMatchObject({ status: "failed" });
    expect(chrome.created).toHaveLength(1);
    expect(chrome.removed).toHaveLength(1);
  });

  it("refuses a URL that is not http(s), opening nothing", async () => {
    const id = await host("probe.start", { url: "javascript:alert(1)" });
    expect(answer(id, "probe.done")).toEqual({ status: "failed", reason: "invalid_probe_url" });
    expect(chrome.created).toEqual([]);
  });
});
