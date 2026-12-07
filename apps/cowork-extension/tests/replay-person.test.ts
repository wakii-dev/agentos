/**
 * A step only the person can do — a one-time code the page asks for in the
 * middle of the flow, a `wait_manual` step — stops the run and asks; it is not
 * "login required" (the person is signed in), and the code never passes
 * through the extension.
 *
 * Two layers: `replay()` with a stub `waitForPerson` (what the loop does with
 * each answer), and `handleHostMessage` against the fake `chrome` (the host's
 * `replay.event` out, `replay.continue` in, the 14-minute bound).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { forgetDetachedTab } from "../src/cdp";
import { ENVELOPE_VERSION, parseHostMessage } from "../src/native";
import { type PersonAnswer, type PersonRequest, replay } from "../src/replay";
import { PERSON_WAIT_MAX_MS } from "../src/replay-job";
import { connectHost, handleHostMessage, resetForTest } from "../src/sw";
import type { Step } from "../src/steps";
import { NO_LOGIN, fakeCdp, page } from "./fake-cdp";
import { type FakeChrome, installFakeChrome, removeFakeChrome } from "./fake-chrome";

const css = (value: string) => [{ strategy: "css" as const, value }];
const OTP_PAGE = { password: false, otp: true, url: "https://portal.test/statement", title: "Sao kê" };

/** Answers the probes of a page that shows a code field while `state.otp` is set. */
function pageWithOtp(state: { otp: boolean }) {
  const answer = page({});
  return (expression: string, field: { value: string }): unknown =>
    expression.includes('input[type="password"]') ? (state.otp ? OTP_PAGE : NO_LOGIN) : answer(expression, field);
}

describe("the replay loop asks the person", () => {
  it("waits once for a code field in the middle of the flow, then carries on", async () => {
    const state = { otp: true };
    const session = fakeCdp({ evaluate: pageWithOtp(state) });
    const asked: PersonRequest[] = [];
    const steps: Step[] = [
      { seq: 0, action: "click", selectors: css("#a") },
      { seq: 1, action: "click", selectors: css("#b") },
    ];
    const outcome = await replay(session, {
      steps,
      waitForPerson: async (request) => {
        asked.push(request);
        state.otp = false; // the person typed it and the page moved on
        return "continue";
      },
    });
    expect(outcome).toMatchObject({ status: "success", steps_run: 2 });
    // RED when the OTP check goes back to `login_required`: this would be 0 asks and a stop.
    expect(asked).toEqual([{ seq: 0, reason: "otp", tabId: 7 }]);
  });

  it.each([
    ["timeout", { status: "manual_input_required", system: "Hoá đơn điện tử", at_seq: 0 }],
    ["cancelled", { status: "failed", reason: "cancelled", failed_step_seq: 0 }],
  ] as const)("ends the run on %s, never pressing on", async (answer: PersonAnswer, expected) => {
    const session = fakeCdp({ evaluate: pageWithOtp({ otp: true }) });
    const outcome = await replay(session, {
      steps: [{ seq: 0, action: "click", selectors: css("#a") }],
      waitForPerson: async () => answer,
    });
    expect(outcome).toEqual(expected);
    expect(session.sent.filter((call) => call.method === "Input.dispatchMouseEvent")).toEqual([]);
  });

  it("with nobody to ask (a test replay) is the old login_required", async () => {
    const session = fakeCdp({ evaluate: pageWithOtp({ otp: true }) });
    const outcome = await replay(session, { steps: [{ seq: 0, action: "click", selectors: css("#a") }] });
    expect(outcome).toMatchObject({ status: "login_required", at_seq: 0 });
  });

  it("asks for a recorded secret field with nothing to type — once, and types nothing", async () => {
    // The code field is on the page; the probe for the sign-in does not see it
    // (its name is not an `otp` one), but the recorded selector finds it.
    const session = fakeCdp({ evaluate: page({}) });
    const asked: PersonRequest[] = [];
    const outcome = await replay(session, {
      steps: [
        { seq: 0, action: "input", value: null, sensitive: true, selectors: css("#ma") },
        { seq: 1, action: "click", selectors: css("#xac-nhan") },
      ],
      waitForPerson: async (request) => {
        asked.push(request);
        return "continue";
      },
    });
    expect(outcome).toMatchObject({ status: "success", steps_run: 2 });
    expect(asked).toEqual([{ seq: 0, reason: "otp", tabId: 7 }]);
    expect(session.sent.some((call) => call.method === "Input.insertText")).toBe(false);
  });

  it("does not ask twice for the same code field (probe AND recorded step)", async () => {
    const state = { otp: true };
    const session = fakeCdp({ evaluate: pageWithOtp(state) });
    const asked: PersonRequest[] = [];
    await replay(session, {
      steps: [{ seq: 0, action: "input", value: null, sensitive: true, selectors: css("#ma") }],
      waitForPerson: async (request) => {
        asked.push(request);
        state.otp = false;
        return "continue";
      },
    });
    expect(asked).toHaveLength(1);
  });

  it("skips a recorded secret field that is not on the page (a sign-in step already passed)", async () => {
    const session = fakeCdp({
      evaluate: (expression, field) =>
        expression.includes("offsetWidth") ? false : page({})(expression, field),
    });
    const asked: PersonRequest[] = [];
    const outcome = await replay(session, {
      steps: [{ seq: 0, action: "input", value: null, sensitive: true, selectors: css("#ma") }],
      waitForPerson: async (request) => {
        asked.push(request);
        return "continue";
      },
    });
    expect(outcome).toMatchObject({ status: "success" });
    expect(asked).toEqual([]);
  });

  it("waits for a wait_manual step", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const asked: PersonRequest[] = [];
    const outcome = await replay(session, {
      steps: [{ seq: 0, action: "wait_manual" }],
      waitForPerson: async (request) => {
        asked.push(request);
        return "continue";
      },
    });
    expect(outcome).toMatchObject({ status: "success", steps_run: 1 });
    expect(asked).toEqual([{ seq: 0, reason: "manual", tabId: 7 }]);
  });
});

describe("through the host's frames", () => {
  let chrome: FakeChrome;
  let frame = 0;
  const state = { otp: true };
  const JOB = "ej_00000000000000b2";

  beforeEach(() => {
    resetForTest();
    chrome = installFakeChrome();
    state.otp = true;
    chrome.evaluate = pageWithOtp(state);
    connectHost();
  });

  afterEach(() => {
    resetForTest();
    forgetDetachedTab(chrome.activeTab);
    vi.useRealTimers();
    removeFakeChrome();
  });

  /** Sends a frame; resolves with its id once the handler is done (a start answers at the END of the job). */
  function send(type: string, body: Record<string, unknown> = {}): { id: string; done: Promise<void> } {
    const id = `nm_${++frame}`;
    return { id, done: handleHostMessage(parseHostMessage({ ...body, v: ENVELOPE_VERSION, id, type })) };
  }

  const answered = (id: string) => chrome.posted.filter((f) => f.id === id && f.type === "replay.done");
  const events = (id: string) => chrome.posted.filter((f) => f.id === id && f.type === "replay.event");
  const waiting = (id: string) => events(id).find((f) => f.state === "manual_input");

  const START = { job_id: JOB, steps: [{ seq: 0, action: "click", selectors: css("#a") }] };

  it("tells the host it is waiting, and finishes when the host says the code is typed", async () => {
    const start = send("replay.start", START);
    await vi.waitFor(() => expect(waiting(start.id)).toBeDefined());
    expect(waiting(start.id)).toMatchObject({ reason: "otp", job_id: JOB, seq: 0 });
    expect(answered(start.id)).toHaveLength(0); // the job is still running

    state.otp = false;
    const cont = send("replay.continue", { job_id: JOB });
    await cont.done;
    await start.done;
    expect(answered(cont.id)[0]).toMatchObject({ status: "continued" });
    expect(answered(start.id)[0]).toMatchObject({ status: "success", steps_run: 1 });
  });

  it("releases only the job that is waiting", async () => {
    const start = send("replay.start", START);
    await vi.waitFor(() => expect(waiting(start.id)).toBeDefined());

    const other = send("replay.continue", { job_id: "ej_0000000000000fff" });
    await other.done;
    expect(answered(other.id)[0]).toMatchObject({ status: "failed", reason: "paused_job_mismatch" });
    expect(answered(start.id)).toHaveLength(0);

    state.otp = false;
    await send("replay.continue", { job_id: JOB }).done;
    await start.done;
    expect(answered(start.id)[0]).toMatchObject({ status: "success" });
  });

  it("answers not_waiting when nothing is waiting", async () => {
    const cont = send("replay.continue", { job_id: JOB });
    await cont.done;
    expect(answered(cont.id)[0]).toEqual(expect.objectContaining({ status: "failed", reason: "not_waiting" }));
  });

  it("a cancel ends the wait and the job reports cancelled", async () => {
    const start = send("replay.start", START);
    await vi.waitFor(() => expect(waiting(start.id)).toBeDefined());
    await send("replay.cancel", {}).done;
    await start.done;
    expect(answered(start.id)[0]).toMatchObject({ status: "failed", reason: "cancelled" });
  });

  it("gives up after the bound with manual_input_required, not a hang", async () => {
    vi.useFakeTimers();
    const start = send("replay.start", START);
    await vi.waitFor(() => expect(waiting(start.id)).toBeDefined());
    await vi.advanceTimersByTimeAsync(PERSON_WAIT_MAX_MS);
    await start.done;
    expect(answered(start.id)[0]).toMatchObject({ status: "manual_input_required", at_seq: 0 });
  });
});
