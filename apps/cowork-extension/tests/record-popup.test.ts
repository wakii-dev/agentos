/**
 * Recording across a popup, and a code asked for in the middle of the flow.
 */
import { describe, expect, it } from "vitest";

import { STEP_BINDING, startRecording, withLoginPhaseMarker } from "../src/record";
import { LOGIN_PHASE_END, type Step } from "../src/steps";
import { type FakeCdp, fakeCdp } from "./fake-cdp";

const reported = (step: Record<string, unknown>) => ({
  method: "Runtime.bindingCalled",
  params: { name: STEP_BINDING, payload: JSON.stringify(step) },
});
const navigated = (url: string) => ({ method: "Page.frameNavigated", params: { frame: { url } } });
const summary = (steps: readonly Step[]) =>
  steps.map((step) => `${step.page_index ?? 0}:${step.action}${step.url ? ` ${step.url}` : ""}`);

describe("a popup the recorded page opens", () => {
  async function recording(): Promise<{ main: FakeCdp; popup: FakeCdp; recorder: Awaited<ReturnType<typeof startRecording>> }> {
    const main = fakeCdp();
    const recorder = await startRecording(main, { startUrl: "https://bank.test/home", openedAtStartUrl: true });
    return { main, popup: fakeCdp(), recorder };
  }

  it("is recorded as new_page with its address, its steps carry page_index, and close_page ends it", async () => {
    const { main, popup, recorder } = await recording();
    main.emit(reported({ action: "click", description_auto: "click Sao kê" }));
    const page = await recorder.addPage(popup);
    expect(page).toBe(1);
    // Still on its blank page: nothing of it is a step yet.
    popup.emit(reported({ action: "click", description_auto: "too early" }));
    popup.emit(navigated("https://sao-ke.bank.test/s"));
    popup.emit(reported({ action: "click", description_auto: "click Tải" }));
    popup.emit(navigated("https://sao-ke.bank.test/s2"));
    main.emit(reported({ action: "click", description_auto: "back on the first tab" }));
    recorder.closePage(page);
    // A closed popup records nothing more.
    popup.emit(reported({ action: "click", description_auto: "after close" }));

    const steps = recorder.steps();
    expect(summary(steps)).toEqual([
      "0:navigate https://bank.test/home",
      "0:click",
      "1:new_page https://sao-ke.bank.test/s",
      "1:click",
      "1:navigate https://sao-ke.bank.test/s2",
      "0:click",
      "1:close_page",
    ]);
    expect(steps.map((step) => step.seq)).toEqual(steps.map((_step, index) => index));
    // The first tab's steps stay free of `page_index`, as before.
    expect(steps.filter((step) => "page_index" in step).map((step) => step.page_index)).toEqual([1, 1, 1, 1]);
  });

  it("takes the popup's address from the frame tree when it settled before the debugger got there", async () => {
    const { popup, recorder } = await recording();
    popup.onEvaluate(() => null);
    const sendBase = popup.send.bind(popup);
    popup.send = async (method, params) =>
      method === "Page.getFrameTree" ? { frameTree: { frame: { url: "https://sao-ke.bank.test/s" } } } : sendBase(method, params);
    await recorder.addPage(popup);
    expect(summary(recorder.steps())).toContain("1:new_page https://sao-ke.bank.test/s");
  });

  it("never records a popup that stays blank, and writes no close_page for it", async () => {
    const { popup, recorder } = await recording();
    const page = await recorder.addPage(popup);
    recorder.closePage(page);
    expect(summary(recorder.steps())).toEqual(["0:navigate https://bank.test/home"]);
  });
});

describe("a code asked for in the middle of the flow", () => {
  const flow = (): Step[] => [
    { seq: 0, action: "navigate", url: "https://bank.test/login" },
    { seq: 1, action: "input", value: "0101234567" },
    { seq: 2, action: "input", value: null, sensitive: true },
    { seq: 3, action: "click", description_auto: "click Đăng nhập" },
    { seq: 4, action: "navigate", url: "https://bank.test/home" },
    { seq: 5, action: "click", description_auto: "click Sao kê" },
    { seq: 6, action: "input", value: null, sensitive: true, description_auto: "input mã OTP" },
    { seq: 7, action: "click", description_auto: "click Xác nhận" },
    { seq: 8, action: "download", filename_pattern: "sao-ke-*.xlsx" },
  ];

  it("is not part of the sign-in: the marker goes after the sign-in, the code stays in the replayed steps", () => {
    // RED when the last secret step decides again: the marker moved to after the
    // code and the replay skipped everything from the login to the statement.
    const out = withLoginPhaseMarker(flow());
    const marker = out.findIndex((step) => step.action === LOGIN_PHASE_END);
    expect(out[marker - 1].description_auto).toBe("click Đăng nhập");
    expect(out.slice(marker + 1).map((step) => step.description_auto ?? step.action)).toEqual([
      "navigate", "click Sao kê", "input mã OTP", "click Xác nhận", "download",
    ]);
    expect(out[marker + 3]).toMatchObject({ action: "input", sensitive: true, value: null });
  });
});
