import { describe, expect, it } from "vitest";

import {
  MAX_STEPS,
  RECORDER_SOURCE,
  STEP_BINDING,
  filenamePattern,
  readReportedStep,
  startRecording,
  withLoginPhaseMarker,
} from "../src/record";
import { LOGIN_PHASE_END, type Step } from "../src/steps";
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
