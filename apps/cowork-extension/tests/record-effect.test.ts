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

describe("classifyRecording (C-3, H2)", () => {
  it.each<[string, Step[], "read" | "write"]>([
    // H2 (corrected): read ⇔ a download / read_text / capture_page, no
    // input/select, no submit marker. Clicks, navigate, wait, hover allowed.
    ["download only (a click on \"Tải về\")", [step("navigate", { url: URL }), step("click"), step("download")], "read"],
    ["a read-back only ⇒ read (R-5)", [step("navigate", { url: URL }), step("read_text")], "read"],
    ["a click + a read-back", [step("navigate", { url: URL }), step("click"), step("read_text")], "read"],
    ["capture-only ⇒ read", [step("navigate", { url: URL }), step("wait"), step("capture_page")], "read"],
    ["a click before capture_page", [step("navigate", { url: URL }), step("click"), step("capture_page")], "read"],
    ["a read-back + a download", [step("navigate", { url: URL }), step("download"), step("read_text")], "read"],
    ["hover + download", [step("navigate", { url: URL }), step("hover"), step("download")], "read"],
    ["navigation only (nothing produced)", [step("navigate", { url: URL })], "write"],
    ["clicks only (nothing produced)", [step("navigate", { url: URL }), step("click")], "write"],
    ["an input + a read-back", [step("navigate", { url: URL }), step("input"), step("read_text")], "write"],
    ["an input + capture_page", [step("navigate", { url: URL }), step("input"), step("capture_page")], "write"],
    ["a select + a download", [step("navigate", { url: URL }), step("select"), step("download")], "write"],
    ["a submit marker on a read step", [step("navigate", { url: URL }), step("read_text", { submits: true })], "write"],
    [
      "search box + submit-marked click + download",
      [step("navigate", { url: URL }), step("input"), step("click", { submits: true }), step("download")],
      "write",
    ],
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
    ["a login marker and nothing after it", [step("input"), step("__login_phase_end")], "write"],
    ["nothing at all", [], "write"],
  ])("%s", (_name, steps, expected) => {
    expect(classifyRecording(steps)).toBe(expected);
  });
});
