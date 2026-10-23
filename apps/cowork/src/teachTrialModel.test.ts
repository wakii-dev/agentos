import { describe, expect, it } from "vitest";

import { teachTrialView, trialOverallLabel } from "./teachTrialModel";

const env = (data: unknown) => ({ ok: true, data });

describe("teachTrialView", () => {
  it("chiếu verdict + từng bước (tên/trạng thái/tóm tắt/lỗi) phòng thủ", () => {
    const view = teachTrialView(env({
      overall_status: "pass",
      any_simulated: true,
      results: [
        { skill_id: "s1", skill_name: "Lấy dữ liệu", status: "pass", output_summary: "12 dòng" },
        { skill_id: "s2", status: "error", error: "thiếu cột" },
      ],
    }));
    expect(view.overall).toBe("pass");
    expect(view.anySimulated).toBe(true);
    expect(view.rows).toEqual([
      { name: "Lấy dữ liệu", status: "pass", summary: "12 dòng", error: "" },
      { name: "s2", status: "error", summary: "", error: "thiếu cột" },
    ]);
  });

  it("not_ready kèm câu chặn người đọc được", () => {
    const view = teachTrialView(env({
      not_ready: true,
      blocking: [{ code: "WORKFLOW_CONTRACT_INVALID", message: "Chưa thấy cột Mã nhân viên." }],
    }));
    expect(view.notReady).toBe(true);
    expect(view.blocking).toEqual(["Chưa thấy cột Mã nhân viên."]);
    expect(trialOverallLabel(view)).toContain("thiếu thông tin");
  });

  it("envelope rỗng → view rỗng, không bịa", () => {
    const view = teachTrialView(env({}));
    expect(view).toEqual({ overall: "", anySimulated: false, notReady: false, rows: [], blocking: [] });
    expect(trialOverallLabel(view)).toContain("Chưa đọc được");
  });

  it("đọc được envelope phẳng (không data wrapper)", () => {
    expect(teachTrialView({ overall_status: "error" }).overall).toBe("error");
  });

  it("overall 'fail' (từ vựng BE: pass|fail|simulated|partial) → nhãn 'chưa đạt'", () => {
    const view = teachTrialView(env({ overall_status: "fail", results: [{ skill_id: "s1", status: "fail" }] }));
    expect(view.overall).toBe("fail");
    expect(trialOverallLabel(view)).toContain("chưa đạt");
  });

  it("overall 'partial' → nhãn 'dở dang'", () => {
    expect(trialOverallLabel(teachTrialView(env({ overall_status: "partial" })))).toContain("dở dang");
  });
});
