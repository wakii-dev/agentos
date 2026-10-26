import { describe, expect, it } from "vitest";

import { CHAT_CARD_KINDS, isChatCard } from "./cards";
import { SAMPLES } from "./test/samples";

describe("isChatCard", () => {
  it("accepts every one of the nine documented kinds", () => {
    for (const kind of CHAT_CARD_KINDS) {
      expect(isChatCard(SAMPLES[kind]), kind).toBe(true);
    }
  });

  it("rejects anything that is not a card", () => {
    for (const value of [null, undefined, 42, "thinking", [], {}, { card: 7 }]) {
      expect(isChatCard(value)).toBe(false);
    }
  });

  it("rejects a known kind whose required member is missing", () => {
    expect(isChatCard({ card: "citation", title: "no doc id" })).toBe(false);
    expect(isChatCard({ card: "run_status", run_id: "r", phase: "not_a_phase" })).toBe(false);
    expect(isChatCard({ card: "form", form_id: "f", plan_hash: "h", fields: [{}] })).toBe(false);
  });
});

describe("isChatCard — cowork-sheet-row-enrich kinds", () => {
  it("accepts work_plan, sheet_preview, permission_request, error_recovery", () => {
    for (const kind of ["work_plan", "sheet_preview", "permission_request", "error_recovery"] as const) {
      expect(CHAT_CARD_KINDS).toContain(kind);
      expect(isChatCard(SAMPLES[kind]), kind).toBe(true);
    }
  });

  it("skips a malformed one instead of drawing half a card", () => {
    const plan = SAMPLES.work_plan as unknown as Record<string, unknown>;
    expect(isChatCard({ ...plan, steps: [] })).toBe(false);
    expect(isChatCard({ ...plan, steps: [{ step_key: "a", text: "x", badge: "magic" }] })).toBe(false);
    expect(isChatCard({ ...plan, readiness: { ok: false } })).toBe(false);
    const sheet = SAMPLES.sheet_preview as unknown as Record<string, unknown>;
    expect(isChatCard({ ...sheet, columns: [{ name: "A", kind: "blob", filled: 1 }] })).toBe(false);
    expect(isChatCard({ ...sheet, sample_rows: [[1, 2]] })).toBe(false);
    const perm = SAMPLES.permission_request as unknown as Record<string, unknown>;
    expect(isChatCard({ ...perm, origin: "https://www.facebook.com/path" })).toBe(false);
    expect(isChatCard({ ...perm, origin: "javascript:alert(1)" })).toBe(false);
    expect(isChatCard({ ...perm, scope: "delete" })).toBe(false);
    expect(isChatCard({ ...perm, level: "Q3" })).toBe(false);
    const { sheets: _sheets, ...noSheets } = sheet;
    expect(isChatCard(noSheets)).toBe(false);
    expect(isChatCard({ ...sheet, columns: [{ name: "A", kind: "text" }] })).toBe(false);
    const rec = SAMPLES.error_recovery as unknown as Record<string, unknown>;
    expect(isChatCard({ ...rec, actions: [] })).toBe(false);
    expect(isChatCard({ ...rec, actions: [{ id: "x", label: "y", kind: "delete_all" }] })).toBe(false);
  });

  it("run_result: diff/summary optional, but malformed ⇒ skipped", () => {
    const result = SAMPLES.run_result as unknown as Record<string, unknown>;
    const row = { row_key: "r2", label: "Bài 1", field: "Số", old: "1,3K", new: 1300, approx: true, note: "" };
    expect(isChatCard({ ...result, diff: [row], summary: { ok: 1, partial: 0, failed: 0, total: 1 } })).toBe(true);
    // H11 §7: `new` may be text (a `kind: "text"` field, e.g. a video title).
    expect(isChatCard({ ...result, diff: [{ ...row, new: "Tiêu đề video", approx: false }] })).toBe(true);
    expect(isChatCard({ ...result, diff: [{ ...row, new: null }] })).toBe(true);
    expect(isChatCard({ ...result, diff: [{ ...row, new: true }] })).toBe(false);
    expect(isChatCard({ ...result, diff: [{ ...row, new: { t: "x" } }] })).toBe(false);
    expect(isChatCard({ ...result, diff: [{ ...row, old: { n: 1 } }] })).toBe(false);
    expect(isChatCard({ ...result, summary: { ok: 1, partial: 0, failed: -1, total: 1 } })).toBe(false);
  });

  it("a kind this client does not know is still skipped", () => {
    expect(isChatCard({ card: "hologram", text: "x" })).toBe(false);
  });
});
