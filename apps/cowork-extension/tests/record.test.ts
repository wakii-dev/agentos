import { describe, expect, it } from "vitest";

import {
  MAX_STEPS,
  RECORDER_SOURCE,
  STEP_BINDING,
  LOGIN_ENDED_AFTER,
  filenamePattern,
  readReportedSignal,
  readReportedStep,
  startRecording,
  withLoginPhaseMarker,
} from "../src/record";
import { SECRETS_GONE } from "../src/sensitive";
import { LOGIN_PHASE_END, type Step, parseSteps } from "../src/steps";
import { fakeCdp } from "./fake-cdp";

const reported = (payload: Record<string, unknown>) => ({
  method: "Runtime.bindingCalled",
  params: { name: STEP_BINDING, payload: JSON.stringify(payload) },
});

describe("the injected listener", () => {
  it("is installed for future documents and for the one already open", async () => {
    const session = fakeCdp({ evaluate: () => "installed" });
    await startRecording(session);
    const methods = session.sent.map((call) => call.method);
    expect(methods).toEqual([
      "Page.enable",
      "Runtime.enable",
      "Runtime.addBinding",
      "Page.addScriptToEvaluateOnNewDocument",
      // The page the person is already on, which is the common case for
      // "ghi thao tác" — RED when this is dropped: recording would only work
      // after a navigation.
      "Runtime.evaluate",
    ]);
    expect(session.sent[2].params).toEqual({ name: STEP_BINDING });
  });

  it("navigates first when a start url was given, and records that as step 0", async () => {
    const session = fakeCdp();
    const recorder = await startRecording(session, { startUrl: "https://portal.test/bang-ke" });
    expect(session.sent.map((c) => c.method)).toContain("Page.navigate");
    expect(recorder.steps()[0]).toMatchObject({
      seq: 0,
      action: "navigate",
      url: "https://portal.test/bang-ke",
    });
  });

  it("is idempotent in the page, so a re-navigation does not double every step", () => {
    // The guard is the reason: `addScriptToEvaluateOnNewDocument` runs on every
    // document, including an in-page navigation that re-runs it.
    expect(RECORDER_SOURCE).toContain("if (window.__raiCoworkRecording) { return \"already\"; }");
    // And it never reads page content beyond a short label.
    expect(RECORDER_SOURCE).not.toContain("document.documentElement.outerHTML");
    expect(RECORDER_SOURCE).not.toContain("document.cookie");
  });
});

describe("what a reported interaction becomes", () => {
  it("keeps the action, the selectors and the typed value", () => {
    const step = readReportedStep(
      JSON.stringify({
        action: "input",
        value: "10/2026",
        selectors: [
          { strategy: "data-testid", value: "period" },
          { strategy: "css", value: "#period" },
        ],
        url: "https://portal.test/report",
        description_auto: "input Kỳ báo cáo",
      }),
    );
    expect(step).toEqual({
      action: "input",
      value: "10/2026",
      selectors: [
        { strategy: "data-testid", value: "period" },
        { strategy: "css", value: "#period" },
      ],
      url: "https://portal.test/report",
      description_auto: "input Kỳ báo cáo",
    });
  });

  it("never keeps the value of a sensitive field", () => {
    // RED when the host-side drop is removed: a password or an OTP would be
    // stored in skill_recordings, which is the one thing BYOT exists to avoid.
    const step = readReportedStep(
      JSON.stringify({ action: "input", sensitive: true, value: "hunter2" }),
    );
    expect(step).toEqual({ action: "input", sensitive: true, value: null });
    expect(JSON.stringify(step)).not.toContain("hunter2");
  });

  it("drops a report that is not a step instead of inventing one", () => {
    expect(readReportedStep("not json")).toBeNull();
    expect(readReportedStep(JSON.stringify({ action: "eval_js" }))).toBeNull();
    expect(readReportedStep(JSON.stringify(["click"]))).toBeNull();
    // Selector entries that do not match the schema are dropped, not kept.
    const step = readReportedStep(
      JSON.stringify({
        action: "click",
        selectors: [{ strategy: "jquery", value: "x" }, { strategy: "css", value: "" }],
      }),
    );
    expect(step).toEqual({ action: "click" });
  });

  it("never takes a capture_page from the page (H1: only the platform writes one)", () => {
    // RED when the guard goes: a page could make the replay save and upload its HTML.
    expect(readReportedStep(JSON.stringify({ action: "capture_page", filename: "x.html" }))).toBeNull();
  });

  it("never takes a screenshot step from the page (only the Studio editor inserts one)", () => {
    // RED when the guard goes: a page could make the server's replay picture it and attach the image.
    expect(readReportedStep(JSON.stringify({ action: "screenshot", name: "x", scope: "full_page" }))).toBeNull();
  });
});

describe("a recording in progress", () => {
  it("collects interactions, navigations and downloads in order", async () => {
    const session = fakeCdp();
    const progress: Step[] = [];
    const recorder = await startRecording(session, { onStep: (step) => progress.push(step) });

    session.emit({
      method: "Page.frameNavigated",
      params: { frame: { url: "https://hoadondientu.gdt.gov.vn/" } },
    });
    session.emit(reported({ action: "click", selectors: [{ strategy: "css", value: "#go" }] }));
    session.emit({
      method: "Page.downloadWillBegin",
      params: { suggestedFilename: "bang-ke-2026-10-17.xlsx" },
    });

    const steps = await recorder.stop();
    expect(steps.map((step) => step.action)).toEqual(["navigate", "click", "download"]);
    expect(steps.map((step) => step.seq)).toEqual([0, 1, 2]);
    expect(steps[2].filename_pattern).toBe("bang-ke-*.xlsx");
    expect(progress).toHaveLength(3);
    // The binding is removed, so a page cannot keep reporting after stop().
    expect(session.sent.map((c) => c.method)).toContain("Runtime.removeBinding");
  });

  it("ignores a sub-frame navigation and a repeat of the same url", async () => {
    const session = fakeCdp();
    const recorder = await startRecording(session);
    session.emit({
      method: "Page.frameNavigated",
      params: { frame: { url: "https://ads.test/banner", parentId: "frame-1" } },
    });
    session.emit({ method: "Page.frameNavigated", params: { frame: { url: "https://p.test/a" } } });
    session.emit({ method: "Page.frameNavigated", params: { frame: { url: "https://p.test/a" } } });
    session.emit({ method: "Page.frameNavigated", params: { frame: { url: "about:blank" } } });
    const steps = await recorder.stop();
    expect(steps).toHaveLength(1);
    expect(steps[0].url).toBe("https://p.test/a");
  });

  it("records nothing while the new tab is still blank (TD-0606)", async () => {
    const session = fakeCdp();
    const recorder = await startRecording(session, { openedAtStartUrl: true });
    // Before any navigation the tab is on about:blank: a click there is not a step.
    session.emit(reported({ action: "click", selectors: [{ strategy: "css", value: "body" }] }));
    session.emit({ method: "Page.frameNavigated", params: { frame: { url: "https://p.test/a" } } });
    session.emit(reported({ action: "click", selectors: [{ strategy: "css", value: "#go" }] }));
    // Back on a blank page (the person cleared the address): dropped again.
    session.emit({ method: "Page.frameNavigated", params: { frame: { url: "about:blank" } } });
    session.emit(reported({ action: "click", selectors: [{ strategy: "css", value: "body" }] }));
    const steps = await recorder.stop();
    expect(steps.map((step) => step.action)).toEqual(["navigate", "click"]);
    expect(steps[1].selectors?.[0].value).toBe("#go");
  });

  it("ignores a binding call that is not ours", async () => {
    const session = fakeCdp();
    const recorder = await startRecording(session);
    session.emit({
      method: "Runtime.bindingCalled",
      params: { name: "someOtherBinding", payload: JSON.stringify({ action: "click" }) },
    });
    expect(await recorder.stop()).toHaveLength(0);
  });

  it("stops collecting at the cap so a runaway page cannot grow forever", async () => {
    const session = fakeCdp();
    const recorder = await startRecording(session);
    for (let index = 0; index < MAX_STEPS + 5; index += 1) {
      session.emit(reported({ action: "hover" }));
    }
    expect(recorder.steps()).toHaveLength(MAX_STEPS);
  });
});

describe("marking where the sign-in ended", () => {
  it("puts the marker after the secret and the submit that follows it", () => {
    const steps = withLoginPhaseMarker([
      { seq: 0, action: "navigate", url: "https://portal.test/login" },
      { seq: 1, action: "input", value: "an.nguyen" },
      { seq: 2, action: "input", value: null, sensitive: true },
      { seq: 3, action: "click", description_auto: "click Đăng nhập" },
      { seq: 4, action: "click", description_auto: "click Bảng kê" },
    ]);
    expect(steps.map((step) => step.action)).toEqual([
      "navigate",
      "input",
      "input",
      "click",
      LOGIN_PHASE_END,
      "click",
    ]);
    // Sequence numbers are re-issued so they stay contiguous after the insert.
    expect(steps.map((step) => step.seq)).toEqual([0, 1, 2, 3, 4, 5]);
  });

  it("inserts nothing when there was no sign-in — replaying everything is the safe way to be wrong", () => {
    const steps = withLoginPhaseMarker([
      { seq: 0, action: "navigate", url: "https://portal.test/" },
      { seq: 1, action: "click" },
    ]);
    expect(steps.some((step) => step.action === LOGIN_PHASE_END)).toBe(false);
  });
});

describe("marking where a sign-in WITHOUT a page change ended (KB-2 F-2)", () => {
  // The real portal: a modal over XHR, a failed captcha, an eye toggle, a
  // misclick on "Quên mật khẩu", then the submit that closes the dialog.
  const modalSignIn = (): Step[] => [
    { seq: 0, action: "navigate", url: "https://portal.test/" },
    { seq: 1, action: "click", description_auto: "click Đăng nhập" },
    { seq: 2, action: "input", value: "0101234567" },
    { seq: 3, action: "input", value: null, sensitive: true },
    { seq: 4, action: "click", description_auto: "click svg" },
    { seq: 5, action: "input", value: null, sensitive: true },
    { seq: 6, action: "click", description_auto: "click Đăng nhập" },
    { seq: 7, action: "input", value: null, sensitive: true },
    { seq: 8, action: "click", description_auto: "click Quên mật khẩu" },
    { seq: 9, action: "click", description_auto: "click Đăng nhập" },
    { seq: 10, action: "click", description_auto: "click Tra cứu" },
    { seq: 11, action: "navigate", url: "https://portal.test/tra-cuu" },
  ];

  it("goes after the step the page reported the secret fields gone behind", () => {
    const steps = modalSignIn();
    (steps[9] as Step & { [LOGIN_ENDED_AFTER]?: true })[LOGIN_ENDED_AFTER] = true;
    const out = withLoginPhaseMarker(steps);
    const marker = out.findIndex((step) => step.action === LOGIN_PHASE_END);
    // RED when reverted: the old rule put it after seq 8 (captcha + misclick).
    expect(marker).toBe(10);
    expect(out[marker - 1].description_auto).toBe("click Đăng nhập");
    expect(out[marker + 1].description_auto).toBe("click Tra cứu");
    expect(out.map((step) => step.seq)).toEqual(out.map((_step, index) => index));
    // The evidence is internal: never on the wire, never on the output.
    expect(out.some((step) => LOGIN_ENDED_AFTER in step)).toBe(false);
  });

  it("goes before the first navigation after the last secret step", () => {
    const out = withLoginPhaseMarker([
      { seq: 0, action: "navigate", url: "https://portal.test/login" },
      { seq: 1, action: "input", value: null, sensitive: true },
      { seq: 2, action: "click", description_auto: "click Quên mật khẩu" },
      { seq: 3, action: "click", description_auto: "click Đăng nhập" },
      { seq: 4, action: "navigate", url: "https://portal.test/home" },
    ]);
    expect(out.map((step) => step.action)).toEqual([
      "navigate", "input", "click", "click", LOGIN_PHASE_END, "navigate",
    ]);
  });

  it("ignores evidence from before the last secret step (a failed attempt)", () => {
    const steps = modalSignIn();
    // A first step of a two-step sign-in hid the password, then the code came.
    (steps[4] as Step & { [LOGIN_ENDED_AFTER]?: true })[LOGIN_ENDED_AFTER] = true;
    const out = withLoginPhaseMarker(steps);
    // No later evidence but the navigate at seq 11 ⇒ just before it.
    expect(out.findIndex((step) => step.action === LOGIN_PHASE_END)).toBe(11);
  });

  it("is carried by the recorder from the page's signal onto the step before it", async () => {
    const session = fakeCdp();
    const recorder = await startRecording(session);
    session.emit(reported({ action: "input", sensitive: true, value: null }));
    session.emit(reported({ action: "click", description_auto: "click Quên mật khẩu" }));
    session.emit(reported({ action: "click", description_auto: "click Đăng nhập" }));
    session.emit({
      method: "Runtime.bindingCalled",
      params: { name: STEP_BINDING, payload: JSON.stringify({ signal: SECRETS_GONE }) },
    });
    session.emit(reported({ action: "click", description_auto: "click Tra cứu" }));
    const steps = await recorder.stop();
    expect(steps.map((step) => step.description_auto ?? step.action)).toEqual([
      "input", "click Quên mật khẩu", "click Đăng nhập", "hết phần đăng nhập", "click Tra cứu",
    ]);
    expect(JSON.stringify(steps)).not.toContain(SECRETS_GONE);
  });

  it("reads a signal only from a signal payload", () => {
    expect(readReportedSignal(JSON.stringify({ signal: SECRETS_GONE }))).toBe(SECRETS_GONE);
    expect(readReportedSignal(JSON.stringify({ action: "click" }))).toBeNull();
    expect(readReportedSignal("not json")).toBeNull();
    expect(readReportedSignal("null")).toBeNull();
  });
});

describe("filenamePattern", () => {
  it.each([
    ["bang-ke-2026-10-17.xlsx", "bang-ke-*.xlsx"],
    ["report_20261017123000.csv", "report_*.csv"],
    ["so-phu.pdf", "so-phu.pdf"],
    ["", "*"],
  ])("generalises %s to %s", (input, expected) => {
    expect(filenamePattern(input)).toBe(expected);
  });
});

describe("marking a read-back (R-8 read_text)", () => {
  /** Runs the injected listener against a minimal page and returns its click handler. */
  function installInFakePage() {
    const calls: string[] = [];
    const handlers: Record<string, (event: unknown) => void> = {};
    const win: Record<string, unknown> = { __raiCoworkStep: (json: string) => calls.push(json) };
    const doc = {
      addEventListener: (type: string, handler: (event: unknown) => void) => {
        handlers[type] = handler;
      },
      querySelectorAll: () => [],
    };
    const install = new Function(
      "window",
      "document",
      "location",
      "CSS",
      `return ${RECORDER_SOURCE};`,
    ) as (...args: unknown[]) => string;
    expect(install(win, doc, { href: "https://portal.test/ket-qua" }, { escape: (v: string) => v })).toBe(
      "installed",
    );
    return { calls, click: handlers.click };
  }

  const resultCell = {
    nodeType: 1,
    tagName: "SPAN",
    id: "so-hd",
    textContent: "  Số hoá đơn 0001234 ",
    parentElement: null,
    getAttribute: () => null,
  };

  it("records Alt+click as read_text with selectors only, and swallows the gesture", () => {
    // RED when the altKey branch goes: a click step is recorded (with the
    // element's text in it), and Chrome downloads the link the person marked.
    const { calls, click } = installInFakePage();
    let prevented = 0;
    let stopped = 0;
    click({
      target: resultCell,
      altKey: true,
      preventDefault: () => (prevented += 1),
      stopImmediatePropagation: () => (stopped += 1),
    });
    expect(prevented).toBe(1);
    expect(stopped).toBe(1);
    expect(calls).toHaveLength(1);
    const payload = JSON.parse(calls[0]) as { action: string; selectors: Array<{ strategy: string }> };
    expect(payload.action).toBe("read_text");
    // No `text` strategy and no text-derived role-name: the text IS the result.
    expect(payload.selectors.map((s) => s.strategy)).toEqual(["css", "xpath"]);
    // Nothing of the element's text leaves at record time.
    expect(calls[0]).not.toContain("0001234");
    expect(calls[0]).not.toContain("Số hoá đơn");
  });

  it("leaves a plain click a click", () => {
    const { calls, click } = installInFakePage();
    click({ target: resultCell, altKey: false });
    expect(JSON.parse(calls[0]).action).toBe("click");
  });

  it("reads a reported read_text as selectors only, and drops one with no selector", () => {
    expect(
      readReportedStep(
        JSON.stringify({
          action: "read_text",
          value: "0001234",
          description_auto: "read_text Số hoá đơn 0001234",
          selectors: [{ strategy: "css", value: "span#so-hd" }],
          url: "https://portal.test/ket-qua",
        }),
      ),
    ).toEqual({
      action: "read_text",
      selectors: [{ strategy: "css", value: "span#so-hd" }],
      url: "https://portal.test/ket-qua",
    });
    expect(readReportedStep(JSON.stringify({ action: "read_text", selectors: [] }))).toBeNull();
  });

  it("names each read-back result_<n>, counting read_text steps from 1 across a resume", async () => {
    const session = fakeCdp({ evaluate: () => "installed" });
    const resumeFrom: Step[] = [
      { seq: 0, action: "navigate", url: "https://portal.test/" },
      { seq: 1, action: "read_text", result_field: "result_1", selectors: [{ strategy: "css", value: "#a" }] },
    ];
    const recorder = await startRecording(session, { resumeFrom });
    const read = { action: "read_text", selectors: [{ strategy: "css", value: "#b" }] };
    session.emit(reported(read));
    session.emit(reported({ action: "click", selectors: [{ strategy: "css", value: "#gui" }] }));
    session.emit(reported(read));
    const steps = recorder.steps().filter((step) => step.action === "read_text");
    expect(steps.map((step) => step.result_field)).toEqual(["result_1", "result_2", "result_3"]);
    expect(steps[1]).toMatchObject({ seq: 2, description_auto: "read_text result_2" });
    expect(steps[1]).not.toHaveProperty("value");
    // The recording is one the replayer (and the schema) accepts.
    expect(() => parseSteps(recorder.steps())).not.toThrow();
  });
});
