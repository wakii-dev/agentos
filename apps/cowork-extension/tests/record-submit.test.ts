/**
 * R-13 / AD-R13-1: the recorder marks the step that submits a form, so the machine
 * pauses before THAT step instead of guessing from step order. Runs the injected
 * listener (`RECORDER_SOURCE`) against a small fake DOM — just enough elements,
 * `closest` and `querySelector` for the submit rules; anything richer is a real
 * browser's job (device2 lane).
 */
import { afterEach, describe, expect, it } from "vitest";
import { RECORDER_SOURCE, STEP_BINDING } from "../src/record";
import { readReportedStep } from "../src/record-report";

type Listener = (event: Record<string, unknown>) => void;

class El {
  nodeType = 1;
  parentElement: El | null = null;
  children: El[] = [];
  attrs: Record<string, string>;
  value = "";
  textContent: string;
  constructor(public tagName: string, attrs: Record<string, string> = {}, text = "") {
    this.attrs = attrs;
    this.textContent = text;
  }
  get id(): string { return this.attrs.id ?? ""; }
  get name(): string { return this.attrs.name ?? ""; }
  get type(): string { return this.attrs.type ?? ""; }
  get labels(): El[] { return []; }
  get maxLength(): number { return -1; }
  add(child: El): El { child.parentElement = this; this.children.push(child); return child; }
  getAttribute(name: string): string | null { return this.attrs[name] ?? null; }
  matches(selector: string): boolean {
    return selector.split(",").map((s) => s.trim()).some((one) => {
      const m = /^([a-z]+)?(:not\(\[type\]\))?(?:\[type=([a-z]+)\])?$/.exec(one);
      if (!m) return false;
      if (m[1] && m[1].toUpperCase() !== this.tagName) return false;
      if (m[2] && this.attrs.type !== undefined) return false;
      if (m[3] && this.attrs.type !== m[3]) return false;
      return true;
    });
  }
  closest(selector: string): El | null {
    if (this.matches(selector)) return this;
    return this.parentElement ? this.parentElement.closest(selector) : null;
  }
  get form(): El | null {
    let at = this.parentElement;
    while (at) { if (at.tagName === "FORM") return at; at = at.parentElement; }
    return null;
  }
  descendants(): El[] { return this.children.flatMap((c) => [c, ...c.descendants()]); }
  querySelectorAll(selector: string): El[] { return this.descendants().filter((d) => d.matches(selector)); }
  querySelector(selector: string): El | null { return this.querySelectorAll(selector)[0] ?? null; }
  getBoundingClientRect() { return { width: 0, height: 0 }; }
}

const g = globalThis as unknown as Record<string, unknown>;
let reported: Record<string, unknown>[] = [];
let listeners: Record<string, Listener[]> = {};

function install(): void {
  reported = [];
  listeners = {};
  const win: Record<string, unknown> = {
    [STEP_BINDING]: (payload: string) => reported.push(JSON.parse(payload)),
  };
  g.window = win;
  g.document = {
    addEventListener: (type: string, fn: Listener) => { (listeners[type] ??= []).push(fn); },
    querySelectorAll: () => [],
  };
  g.location = { href: "https://ppx.example.test/accounts/new" };
  g.CSS = { escape: (s: string) => s };
  // The source is an IIFE written for a page; evaluate it with these globals.
  expect(new Function(`return ${RECORDER_SOURCE}`)()).toBe("installed");
}

function fire(type: string, target: El, extra: Record<string, unknown> = {}): void {
  for (const fn of listeners[type] ?? []) fn({ target, preventDefault() {}, stopImmediatePropagation() {}, ...extra });
}

afterEach(() => {
  for (const key of ["window", "document", "location", "CSS"]) delete g[key];
});

function form(): { form: El; name: El; submit: El; plain: El } {
  const f = new El("FORM");
  const name = f.add(new El("INPUT", { type: "text", "aria-label": "Họ và tên" }));
  const submit = f.add(new El("BUTTON", {}, "Tạo tài khoản"));
  const plain = f.add(new El("BUTTON", { type: "button" }, "Thêm dòng"));
  return { form: f, name, submit, plain };
}

describe("the submit marker (AD-R13-1)", () => {
  it("marks a click on a submit-type control, also when the click lands inside it", () => {
    install();
    const { submit } = form();
    const icon = submit.add(new El("SPAN", {}, "Tạo tài khoản"));
    fire("click", icon);
    expect(reported).toHaveLength(1);
    expect(reported[0]).toMatchObject({ action: "click", submits: true });
    // The selectors name the button, not the icon, so the replay clicks the control.
    expect(JSON.stringify(reported[0].selectors)).toContain("button|");
  });

  it("does not mark a button that does not submit, nor a click outside a form", () => {
    install();
    const { plain } = form();
    fire("click", plain);
    const loose = new El("BUTTON", {}, "Tìm");
    fire("click", loose);
    expect(reported.map((r) => r.submits)).toEqual([undefined, undefined]);
  });

  it("records an Enter in a form field as the field, then the default button's marked click", () => {
    install();
    const { name } = form();
    name.value = "Nguyễn Văn Thử";
    fire("keydown", name, { key: "Enter" });
    fire("change", name); // the change Chrome fires for the same value is the same step
    expect(reported.map((r) => [r.action, r.submits])).toEqual([["input", undefined], ["click", true]]);
    expect(reported[0].value).toBe("Nguyễn Văn Thử");
  });

  it("keeps the marker only on a click when the host reads the report", () => {
    expect(readReportedStep(JSON.stringify({ action: "click", submits: true }))?.submits).toBe(true);
    expect(readReportedStep(JSON.stringify({ action: "input", value: "x", submits: true }))?.submits)
      .toBeUndefined();
  });
});

describe("only the person's own events are steps (TD-1156)", () => {
  it("ignores a page-dispatched a.click() and still records the trusted click that caused it", () => {
    // RED when the isTrusted filter goes: the synthetic anchor click becomes a
    // `click a` step that replay waits for and fails on (L5 run 3, step 2).
    install();
    const exportButton = new El("BUTTON", { type: "button" }, "Kết xuất");
    const tempAnchor = new El("A", {}, "");
    fire("click", exportButton, { isTrusted: true });
    fire("click", tempAnchor, { isTrusted: false });
    expect(reported.map((r) => r.action)).toEqual(["click"]);
    expect(JSON.stringify(reported[0].selectors)).toContain("Kết xuất");
  });

  it("ignores a page-dispatched Enter, which submits nothing in a real browser", () => {
    install();
    const { name } = form();
    name.value = "x";
    fire("keydown", name, { key: "Enter", isTrusted: false });
    expect(reported).toEqual([]);
  });
});
