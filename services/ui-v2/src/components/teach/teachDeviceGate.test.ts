/**
 * Cổng kích hoạt cho bước máy (spec `teach-recorded-workflow-e2e` R-10): mỗi bước làm trên
 * máy cần một lần "Chạy thử bước này" ĐẠT còn hiệu lực, do server gắn vào dòng chạy thử
 * (`device_evidence`). Không có bằng chứng ⇒ khoá với lý do "Bước … chưa chạy thử";
 * bằng chứng cũ (bản ghi đổi) ⇒ khoá với lý do chạy thử lại. Đỏ khi gỡ
 * `deviceEvidenceProblem` khỏi `activationReadiness`.
 */
import { describe, expect, it } from "vitest";
import { activationReadiness, deviceEvidenceProblem } from "@/components/teach/teachDraftModel";
import type { TeachDraft, TeachTrialVerdict } from "@/lib/teachApi";

const DEVICE_OP = {
  id: "op_1", kind: "fetch", params: { source: "recording", access_method: "device_recording" },
};

const DRAFT: TeachDraft = {
  session_id: "ts_1",
  team_proposal: {
    skills: [
      { id: "fetch_0", name: "Tải hoá đơn", skill_type: "fetch", skill_spec: { skill_id: "fetch_0", operations: [DEVICE_OP] } },
      { id: "merge_0", name: "Gộp", skill_type: "transform", skill_spec: { operations: [{ id: "m", kind: "merge" }] } },
    ],
  },
};

function trial(evidence?: { status: string }): TeachTrialVerdict {
  return {
    overall_status: "pass",
    results: [
      { skill_id: "fetch_0", skill_name: "Tải hoá đơn", status: "pass", ...(evidence ? { device_evidence: evidence } : {}) },
      { skill_id: "merge_0", skill_name: "Gộp", status: "pass" },
    ],
  };
}

describe("cổng bước máy", () => {
  it("bước máy chưa chạy thử ⇒ khoá kích hoạt, nêu tên bước", () => {
    const readiness = activationReadiness({ draft: DRAFT, trial: trial({ status: "missing" }), trialStale: false });
    expect(readiness.ready).toBe(false);
    expect(readiness.reason).toContain("Bước “Tải hoá đơn” chưa chạy thử");
  });

  it("dòng chạy thử không mang bằng chứng ⇒ coi là chưa chạy thử (fail-closed)", () => {
    expect(deviceEvidenceProblem(DRAFT, trial())).toContain("chưa chạy thử");
  });

  it("bản ghi đổi sau lần chạy thử ⇒ khoá với lý do chạy thử lại", () => {
    expect(deviceEvidenceProblem(DRAFT, trial({ status: "stale" }))).toContain("đã đổi sau lần chạy thử");
  });

  it("bằng chứng PASS còn hiệu lực ⇒ mở cổng", () => {
    expect(activationReadiness({ draft: DRAFT, trial: trial({ status: "pass" }), trialStale: false })).toEqual({ ready: true, reason: "" });
  });

  it("bước gửi biểu mẫu ghi lại (tool_call): dòng chạy thử mang PASS ⇒ mở cổng, thiếu ⇒ khoá", () => {
    // Shape BE gửi cho bước gửi biểu mẫu (`trial_device_evidence.device_evidence`, không file):
    // `{status: "pass", test_replay_id}` trên dòng có `skill_id` của thẻ.
    const submit: TeachDraft = {
      session_id: "ts_3",
      team_proposal: { skills: [{
        id: "form_0", name: "Gửi biểu mẫu", skill_type: "action",
        skill_spec: { skill_id: "form_0", operations: [{ id: "op_submit", kind: "tool_call",
          params: { source: "recording", access_method: "device_recording" } }] },
      }] },
    };
    const row = (evidence?: { status: string; test_replay_id?: string }): TeachTrialVerdict => ({
      overall_status: "pass",
      results: [{ skill_id: "form_0", skill_name: "Gửi biểu mẫu", status: "pass",
        ...(evidence ? { device_evidence: evidence } : {}) }],
    });
    expect(deviceEvidenceProblem(submit, row({ status: "pass", test_replay_id: "etr_form00000001" }))).toBe("");
    expect(deviceEvidenceProblem(submit, row({ status: "missing" }))).toContain("Bước “Gửi biểu mẫu” chưa chạy thử");
  });

  it("quy trình không có bước máy ⇒ cổng này không áp", () => {
    const serverOnly: TeachDraft = { session_id: "ts_2", team_proposal: { skills: [DRAFT.team_proposal!.skills![1]] } };
    expect(deviceEvidenceProblem(serverOnly, trial())).toBe("");
  });
});
