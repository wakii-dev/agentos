/**
 * teach-compose-v2 T-23 — mô hình hiển thị bài dạy (thuần).
 *
 * Đỏ khi gỡ: nới `lockKind` (khoá khi chưa pass / còn câu hỏi) ⇒ test khoá đỏ; bố cục không theo
 * cạnh ⇒ test tầng đỏ; `wiringUnlocks` bỏ so đầu vào ⇒ test mở khoá đỏ; nhãn thiếu một giá trị
 * của hợp đồng ⇒ test vốn từ đỏ.
 */
import { describe, expect, it } from "vitest";
import {
  allLocked, canAdvance, irEdges, layoutGraph, lockKind, parseKeyColumns, PHASE_COPY,
  ROW_OUTCOME_COPY, routeReplyText, shownSkill, SKILL_KIND_COPY, SKILL_STATE_COPY,
  STALE_REASON_COPY, TEST_RESULT_COPY, wiringConfirmable, wiringUnlocks, EXAM_VERDICT_COPY,
} from "@/components/teach/teachLessonModel";
import {
  EXAM_VERDICTS, LESSON_PHASES, ROW_OUTCOMES, SKILL_KINDS, SKILL_STATES, STALE_REASONS, TEST_RESULTS,
  type TeachLoopView, type TeachSkillView, type TeachWiringProposal,
} from "@/lib/teachLessonApi";

function skill(letter: string, extra: Partial<TeachSkillView> = {}, inputs: string[] = []): TeachSkillView {
  return {
    element_id: `el_${letter}`, letter, name: `Bước ${letter}`, kind: "clean", state: "proposed", corrections: 0,
    explanation: { inputs: inputs.map((l) => ({ letter: l, name: `Bước ${l}`, columns: [] })), rule_text: "", output: [] },
    element_digest: `d_${letter}`, open_questions: [], ...extra,
  };
}

function view(skills: TeachSkillView[], extra: Partial<TeachLoopView> = {}): TeachLoopView {
  return {
    phase: "skills", cursor: skills[0]?.element_id ?? null, ir_digest: "ir", draft_version: 1, skills,
    resume: { updated_at: "2026-10-23T08:00:00Z", updated_by: null, draft_version: 1 },
    pending_route: null, pending_unlock: null, ...extra,
  };
}

const PASS = { result: "pass" as const, test_digest: "t1", rows_before: 5, rows_after: 3, truncated: false, table: { columns: [], rows: [] } };

describe("nhãn phủ đủ vốn từ của hợp đồng", () => {
  it.each([
    [PHASE_COPY, LESSON_PHASES], [SKILL_STATE_COPY, SKILL_STATES], [STALE_REASON_COPY, STALE_REASONS],
    [TEST_RESULT_COPY, TEST_RESULTS], [ROW_OUTCOME_COPY, ROW_OUTCOMES], [SKILL_KIND_COPY, SKILL_KINDS],
    [EXAM_VERDICT_COPY, EXAM_VERDICTS],
  ])("%#", (copy, values) => {
    expect(Object.keys(copy).sort()).toEqual([...values].sort());
  });
});

describe("khoá (R-20)", () => {
  it("chỉ khi bài kiểm tra mới nhất pass và không còn câu hỏi", () => {
    expect(lockKind(skill("A", { state: "testing", test: PASS }))).toBe("lock");
    expect(lockKind(skill("A", { state: "testing" }))).toBeNull();
    expect(lockKind(skill("A", { state: "testing", test: { ...PASS, result: "fail" } }))).toBeNull();
    expect(lockKind(skill("A", { state: "testing", test: { ...PASS, result: "explain_mismatch" } }))).toBeNull();
    expect(lockKind(skill("A", { state: "testing", test: { ...PASS, result: "pending" } }))).toBeNull();
    expect(lockKind(skill("A", {
      state: "testing", test: PASS, open_questions: [{ id: "q", element_id: "el_A", reason: "ir_field_ungrounded", text: "?" }],
    }))).toBeNull();
    expect(lockKind(skill("A", { state: "locked", test: PASS }))).toBeNull();
  });

  it("no_effect ⇒ khoá bằng xác nhận tường minh của người dạy", () => {
    expect(lockKind(skill("A", { state: "testing", test: { ...PASS, result: "no_effect" } }))).toBe("confirm_no_effect");
  });

  it("sang bước kế chỉ khi kỹ năng ở con trỏ đã khoá (hoặc đang ở pha plan)", () => {
    expect(canAdvance(view([skill("A")]))).toBe(false);
    expect(canAdvance(view([skill("A", { state: "locked" })]))).toBe(true);
    expect(canAdvance(view([skill("A")], { phase: "plan", cursor: null }))).toBe(true);
    expect(allLocked(view([skill("A", { state: "locked" }), skill("B")]))).toBe(false);
  });

  it("thẻ đang hiện: chọn > con trỏ > đầu tiên", () => {
    const v = view([skill("A"), skill("B")], { cursor: "el_B" });
    expect(shownSkill(v, null)?.letter).toBe("B");
    expect(shownSkill(v, "el_A")?.letter).toBe("A");
    expect(shownSkill({ ...v, cursor: null }, null)?.letter).toBe("A");
  });
});

describe("đồ thị từ cạnh IR", () => {
  const v = view([skill("A"), skill("B"), skill("C", {}, ["A"]), skill("D", {}, ["B", "C"])]);

  it("cạnh = đầu vào trong lời giải thích", () => {
    expect(irEdges(v)).toEqual([["A", "C"], ["B", "D"], ["C", "D"]]);
  });

  it("tầng = đường dài nhất từ nguồn, thứ tự trong tầng theo LoopView", () => {
    expect(layoutGraph(["A", "B", "C", "D"], irEdges(v))).toEqual([
      { letter: "A", layer: 0, index: 0 }, { letter: "B", layer: 0, index: 1 },
      { letter: "C", layer: 1, index: 0 }, { letter: "D", layer: 2, index: 0 },
    ]);
  });

  it("chu trình không làm treo bố cục (kiểm chu trình là việc của server)", () => {
    expect(layoutGraph(["A", "B"], [["A", "B"], ["B", "A"]])).toHaveLength(2);
  });
});

describe("nối dây (D-35)", () => {
  const v = view([skill("A", { state: "locked" }), skill("B", { state: "locked" }), skill("C", { state: "locked" }, ["A"])]);
  const proposal = (edges: [string, string][], ok = true): TeachWiringProposal => ({
    proposal_digest: "p", edges, source: "grammar", confirmed: false, readback: "",
    checks: [{ code: "no_cycle", ok, letters: [], text: "" }],
  });

  it("đề xuất đổi đầu vào của bước đã khoá ⇒ liệt kê bước sẽ mở khoá", () => {
    expect(wiringUnlocks(v, proposal([["A", "C"]]))).toEqual([]);
    expect(wiringUnlocks(v, proposal([["B", "C"]]))).toEqual(["C"]);
    expect(wiringUnlocks(v, proposal([["A", "C"], ["B", "C"]]))).toEqual(["C"]);
  });

  it("chỉ xác nhận được khi mọi kiểm đạt và chưa xác nhận", () => {
    expect(wiringConfirmable(proposal([["A", "C"]]))).toBe(true);
    expect(wiringConfirmable(proposal([["A", "C"]], false))).toBe(false);
    expect(wiringConfirmable({ ...proposal([["A", "C"]]), confirmed: true })).toBe(false);
  });
});

describe("tiện ích", () => {
  it("câu chọn bước dùng tham chiếu chữ cái tất định", () => {
    expect(routeReplyText(skill("C"))).toBe("Bước C");
  });

  it("cột khoá: tách theo , ; xuống dòng, bỏ rỗng/trùng", () => {
    expect(parseKeyColumns(" Mã đơn, Ngày;\nMã đơn ,, ")).toEqual(["Mã đơn", "Ngày"]);
  });
});
