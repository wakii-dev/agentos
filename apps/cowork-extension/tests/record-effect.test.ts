/**
 * TD-0674 / TD-0675 (contract C-2, C-3): the recorder marks a field whose change
 * loaded a new document, and classifies the whole recording read or write.
 */
import { describe, expect, it } from "vitest";

import { STEP_BINDING, classifyRecording, startRecording } from "../src/record";
import { type Step, parseSteps } from "../src/steps";
import { fakeCdp } from "./fake-cdp";

const reported = (payload: Record<string, unknown>) => ({
  method: "Runtime.bindingCalled",
  params: { name: STEP_BINDING, payload: JSON.stringify(payload) },
});
const navigated = (url: string) => ({ method: "Page.frameNavigated", params: { frame: { url } } });
const URL = "https://ppx.example.test/Default.aspx";

describe("the navigates flag (C-2)", () => {
  it("marks a select whose change reloaded the SAME url (an ASP.NET postback)", async () => {
    const session = fakeCdp();
    const recorder = await startRecording(session, { startUrl: URL });
    session.emit(navigated(URL)); // the start page itself loading: not a field
    session.emit(reported({ action: "select", value: "HN", selectors: [{ strategy: "css", value: "#tinh" }] }));
    session.emit(navigated(URL)); // the postback: same address, new document
    session.emit(reported({ action: "input", value: "x", selectors: [{ strategy: "css", value: "#ten" }] }));
    const steps = await recorder.stop();
    expect(steps.map((s) => [s.action, s.navigates])).toEqual([
      ["navigate", undefined],
      ["select", true],
      ["input", undefined],
    ]);
    // Kept through the normalisation a replay goes through.
    expect(parseSteps(steps)[1].navigates).toBe(true);
  });

  it("does not mark a click before a navigation, nor a field the page claims navigated", async () => {
    const session = fakeCdp();
    const recorder = await startRecording(session, { startUrl: URL });
    session.emit(reported({ action: "click", selectors: [{ strategy: "css", value: "#go" }] }));
    session.emit(navigated("https://ppx.example.test/next"));
    session.emit(reported({ action: "input", value: "1", navigates: true, selectors: [{ strategy: "css", value: "#a" }] }));
    const steps = await recorder.stop();
    expect(steps.map((s) => s.navigates)).toEqual([undefined, undefined, undefined, undefined]);
  });
});

const step = (action: Step["action"], extra: Partial<Step> = {}): Step => ({ seq: 0, action, ...extra });

describe("classifyRecording (C-3)", () => {
  it.each<[string, Step[], "read" | "write"]>([
    ["download only", [step("navigate", { url: URL }), step("click"), step("download")], "read"],
    [
      "search box + submit-marked click + download",
      [step("navigate", { url: URL }), step("input"), step("click", { submits: true }), step("download")],
      "write",
    ],
    ["a read-back", [step("navigate", { url: URL }), step("download"), step("read_text")], "write"],
    ["no download", [step("navigate", { url: URL }), step("input"), step("click")], "write"],
    [
      "a marker before the first field + download",
      [step("click", { submits: true }), step("select"), step("click"), step("download")],
      "write",
    ],
    [
      "fields + an unmarked SPA \"Lưu\" button + a receipt download (ambiguous)",
      [step("navigate", { url: URL }), step("input"), step("click"), step("download")],
      "write",
    ],
    [
      "a filter field + an unmarked \"Xem\" + download (ambiguous ⇒ teacher flips)",
      [step("navigate", { url: URL }), step("select"), step("click"), step("download")],
      "write",
    ],
    [
      "a sign-in (field + submit) before the login marker, then a download",
      [
        step("input", { sensitive: true, value: null }),
        step("click", { submits: true }),
        step("__login_phase_end"),
        step("download"),
      ],
      "read",
    ],
    ["a submitted field after the login marker + download", [step("__login_phase_end"), step("input"), step("click", { submits: true }), step("download")], "write"],
    ["nothing at all", [], "write"],
  ])("%s", (_name, steps, expected) => {
    expect(classifyRecording(steps)).toBe(expected);
  });
});
