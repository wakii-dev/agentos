/**
 * Cổng kích hoạt theo câu hỏi quy tắc (spec `teach-recorded-workflow-e2e` R-10, review
 * REV3-7): quy tắc bị giữ lại để hỏi là một bước CHƯA dựng ⇒ khoá "Kích hoạt" kèm lý do
 * "Còn N câu hỏi về quy tắc chưa trả lời". Ghi chú (`blocking: false`) và câu hỏi danh sách
 * của bước lặp (`map_step_id`, nhập ở form kích hoạt) không bao giờ khoá. Đỏ khi gỡ
 * `openRuleQuestions` khỏi `activationReadiness`.
 */
import { describe, expect, it } from "vitest";
import { activationReadiness, openRuleQuestions } from "@/components/teach/teachDraftModel";
import type { TeachDraft, TeachRuleQuestion, TeachTrialVerdict } from "@/lib/teachApi";

const PASS: TeachTrialVerdict = {
  overall_status: "pass",
  results: [{ skill_id: "merge_0", skill_name: "Gộp", status: "pass" }],
};

function draft(questions: TeachRuleQuestion[]): TeachDraft {
  return {
    session_id: "ts_1",
    team_proposal: {
      skills: [{ id: "merge_0", name: "Gộp", skill_type: "transform", skill_spec: { operations: [{ id: "m", kind: "merge" }] } }],
      rule_questions: questions,
    },
  };
}

const HELD: TeachRuleQuestion = { op_index: 2, kind: "transform", reason: "rule_not_executable", question: "Lọc theo cột nào?" };
const NOTE: TeachRuleQuestion = { kind: "sample_source", reason: "sample_not_source", blocking: false, question: "File mẫu" };
const LIST: TeachRuleQuestion = { kind: "map_items", reason: "items_missing", map_step_id: "fetch_0_map", question: "Chạy cho những kho nào?" };

describe("cổng câu hỏi quy tắc", () => {
  it("còn câu hỏi chặn ⇒ khoá kích hoạt, nêu số câu", () => {
    const readiness = activationReadiness({ draft: draft([HELD, { ...HELD, op_index: 3 }]), trial: PASS, trialStale: false });
    expect(readiness).toEqual({ ready: false, reason: "Còn 2 câu hỏi về quy tắc chưa trả lời." });
  });

  it("chỉ có ghi chú + câu hỏi danh sách bước lặp ⇒ vẫn kích hoạt được", () => {
    expect(openRuleQuestions(draft([NOTE, LIST]))).toEqual([]);
    expect(activationReadiness({ draft: draft([NOTE, LIST]), trial: PASS, trialStale: false })).toEqual({ ready: true, reason: "" });
  });

  it("chỉ đếm câu hỏi chặn khi có lẫn ghi chú", () => {
    expect(openRuleQuestions(draft([NOTE, HELD, LIST]))).toEqual([HELD]);
  });
});
