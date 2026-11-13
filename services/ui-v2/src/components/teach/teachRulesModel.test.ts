/**
 * Quy tắc xử lý đọc bằng lời (spec tax-reconciliation-onboarding R-10) — chỉ đọc.
 * Đỏ khi gỡ `ruleSentences` / `draftRuleSteps`.
 */
import { describe, expect, it } from "vitest";
import { draftRuleSteps, ruleSentences } from "@/components/teach/teachRulesModel";

describe("ruleSentences", () => {
  it("transform: lọc, chuẩn hoá, bỏ trùng", () => {
    expect(ruleSentences({ id: "t", kind: "transform", params: { rules: [
      { type: "drop_rows", conditions: [{ column: "Số tiền", op: "==", value: 0 }] },
      { type: "normalize", field: "Mã", ops: ["trim", "strip_leading_zeros"] },
      { type: "dedupe" },
    ] } })).toEqual([
      "Bỏ các dòng khi “Số tiền” bằng 0.",
      "Chuẩn hoá cột “Mã”: bỏ khoảng trắng thừa, bỏ số 0 ở đầu.",
      "Bỏ các dòng trùng lặp.",
    ]);
  });

  it("reconcile: khoá, cột so sánh có dung sai, một bên", () => {
    expect(ruleSentences({ id: "r", kind: "reconcile", params: {
      left_ref: "a", right_ref: "b", key: ["Số HĐ"], compare_fields: ["Tiền"], tolerance: 1000,
    } })).toEqual([
      "Đối soát hai bảng theo khoá “Số HĐ”.",
      "So sánh “Tiền” (lệch tối đa 1000); dòng khác nhau là “lệch”.",
      "Dòng chỉ có ở một bên được liệt kê riêng.",
    ]);
  });

  it("merge + aggregate; thao tác lạ không bịa nghĩa", () => {
    expect(ruleSentences({ id: "m", kind: "merge", params: { mode: "concat", expected_parts: 3 } }))
      .toEqual(["Gộp 3 bảng đầu vào thành một bảng."]);
    expect(ruleSentences({ id: "a", kind: "aggregate", params: {
      group_by: ["Mã"], aggregations: [{ field: "Tiền", func: "sum", as: "t" }] } }))
      .toEqual(["Cộng gộp theo “Mã”: tổng “Tiền”."]);
    expect(ruleSentences({ id: "x", kind: "transform", params: { rules: [{ type: "zzz" }] } }))
      .toEqual(["Quy tắc “zzz” — chưa diễn đạt được bằng lời."]);
    expect(ruleSentences({ id: "f", kind: "fetch", params: { source: "upload" } })).toEqual([]);
  });
});

describe("draftRuleSteps", () => {
  it("chỉ bước có quy tắc, theo thứ tự thẻ", () => {
    const steps = draftRuleSteps({ session_id: "s", team_proposal: { skills: [
      { id: "f", name: "Lấy", skill_type: "fetch",
        skill_spec: { operations: [{ id: "f", kind: "fetch", params: { source: "upload" } }] } },
      { id: "m", name: "Gộp", skill_type: "transform",
        skill_spec: { operations: [{ id: "m", kind: "merge", params: { mode: "concat" } }] } },
    ] } });
    expect(steps).toEqual([{ stepId: "m", name: "Gộp", sentences: ["Gộp bảng đầu vào thành một bảng."] }]);
  });
});
