import { describe, expect, it } from "vitest";

import { CHAT_CARD_KINDS, isChatCard } from "./cards";
import { summaryCard } from "./runLive";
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

describe("isChatCard — form field sample (run-input-sample-file AD-4)", () => {
  const sample = { workflow_id: "wf_1", input_name: "contract_list", version: 1, filename: "mau.xlsx" };
  const form = (field: Record<string, unknown>) => ({
    card: "form", form_id: "f", plan_hash: "h",
    fields: [{ name: "contract_list", type: "file", label: "Danh sách", required: true, ...field }],
  });

  it("accepts a file field with or without a well-formed sample", () => {
    expect(isChatCard(form({}))).toBe(true);
    expect(isChatCard(form({ sample }))).toBe(true);
    expect(isChatCard({ ...form({}), advanced: [{ name: "x", type: "file", label: "X", required: false, sample }] })).toBe(true);
  });

  it("a malformed sample ⇒ the card is skipped (closed object, version ≥ 1)", () => {
    const { filename: _f, ...noName } = sample;
    for (const broken of [
      null, "wf_1", [], noName,
      { ...sample, version: 0 }, { ...sample, version: 1.5 }, { ...sample, version: "1" },
      { ...sample, workflow_id: "" }, { ...sample, input_name: 3 },
      { ...sample, url: "https://s3.example.com/x" },
    ]) {
      expect(isChatCard(form({ sample: broken })), JSON.stringify(broken)).toBe(false);
    }
    // Only a file field may carry one.
    expect(isChatCard(form({ type: "text", sample }))).toBe(false);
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

  it("run_result.results (chat-run-result-tables R-9): optional, well-formed accepted, malformed ⇒ skipped", () => {
    const result = SAMPLES.run_result as unknown as Record<string, unknown>;
    const table = {
      step_id: "s1", title: "Kết luận", status: "succeeded", columns: ["check_id", "reason"],
      rows: [["paid", "Đã thu đủ"]], row_count: 1, truncated: false,
      column_labels: ["Kết quả kiểm", null], value_labels: { check_id: { paid: "Đã thu đủ" } },
      headline_column: "reason", key_columns: ["check_id"],
    };
    expect(isChatCard(result)).toBe(true); // a card without results: as before
    expect(isChatCard({ ...result, results: [] })).toBe(true);
    expect(isChatCard({ ...result, results: [table] })).toBe(true);
    const { column_labels: _c, value_labels: _v, headline_column: _h, key_columns: _k, ...bare } = table;
    expect(isChatCard({ ...result, results: [bare] })).toBe(true);
    // 25 rows pass the guard — the 20-row cut is the view's, not a second rule here (F-10).
    expect(isChatCard({ ...result, results: [{ ...bare, rows: Array.from({ length: 25 }, () => ["a", "b"]) }] })).toBe(true);
    for (const broken of [
      "nope",
      [null],
      [{ ...table, rows: ["not a row"] }],
      [{ ...table, columns: [1] }],
      [{ ...table, row_count: -1 }],
      [{ ...table, truncated: "no" }],
      [{ ...table, column_labels: [3] }],
      [{ ...table, value_labels: { check_id: { paid: 1 } } }],
      [{ ...table, headline_column: 0 }],
      [{ ...table, key_columns: "check_id" }],
    ]) {
      expect(isChatCard({ ...result, results: broken }), JSON.stringify(broken)).toBe(false);
    }
  });

  it("run_result.results[].column_sources (cowork-untrusted-page-content R-5): optional, aligned strings/null", () => {
    const result = SAMPLES.run_result as unknown as Record<string, unknown>;
    // A 0.1.22-era table: no column_sources at all.
    const old = {
      step_id: "s1", title: "Đọc trang", status: "succeeded", columns: ["key", "likes"],
      rows: [["r1", 12]], row_count: 1, truncated: false,
    };
    expect(isChatCard({ ...result, results: [old] })).toBe(true);
    expect(isChatCard({ ...result, results: [{ ...old, column_sources: [null, "page"] }] })).toBe(true);
    expect(isChatCard({ ...result, results: [{ ...old, column_sources: [] }] })).toBe(true); // too_large
    for (const bad of [[1, "page"], "page", [{ page: true }], null]) {
      expect(isChatCard({ ...result, results: [{ ...old, column_sources: bad }] }), JSON.stringify(bad)).toBe(false);
    }
  });

  it("run_result mixing a 0.1.22 table and a column_sources table in one card (R-5, R-7)", () => {
    const result = SAMPLES.run_result as unknown as Record<string, unknown>;
    const base = {
      step_id: "s1", title: "Đọc trang", status: "succeeded", columns: ["key", "caption"],
      rows: [["r1", "chữ từ trang"]], row_count: 1, truncated: false,
      column_labels: ["Mã", "Nội dung"],
    };
    const old = { ...base, step_id: "s_old" };
    const labelled = { ...base, step_id: "s_new", column_sources: [null, "page"] };
    const allNull = { ...base, step_id: "s_null", column_sources: [null, null] };
    expect(isChatCard({ ...result, results: [old, labelled, allNull] })).toBe(true);
    // One bad table still drops the whole card, as before.
    expect(isChatCard({ ...result, results: [old, { ...labelled, column_sources: [7, "page"] }] })).toBe(false);
  });

  it("a kind this client does not know is still skipped", () => {
    expect(isChatCard({ card: "hologram", text: "x" })).toBe(false);
  });
});

describe("summaryCard copies results whole (chat-run-result-tables F-10)", () => {
  const base = { run_id: "run_1", created_at: "x", numbers: { counts: { rows: 3 } }, narrative: null, narrative_status: "none", artifacts: [] };
  const big = {
    step_id: "s1", title: "Bảng", status: "succeeded", columns: ["a"],
    rows: Array.from({ length: 200 }, (_, i) => [i]), row_count: 230, truncated: true,
  };

  it("200 dòng của GET …/summary đi qua nguyên vẹn — view mới cắt 20", () => {
    const card = summaryCard({ ...base, results: [big] });
    expect(card?.results).toEqual([big]);
    expect(card?.results?.[0]?.rows).toHaveLength(200);
  });

  it("không có results ⇒ thẻ không có khoá results; results hỏng ⇒ bỏ thẻ", () => {
    expect(summaryCard(base)).not.toHaveProperty("results");
    expect(summaryCard({ ...base, results: [{ step_id: "s1" }] })).toBeNull();
  });
});
