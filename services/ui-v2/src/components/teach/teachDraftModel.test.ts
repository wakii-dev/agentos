/**
 * Chiếu bản nháp + cổng kích hoạt (spec v3-teach-byot O-1).
 *
 * Trọng tâm là **cổng kích hoạt**: nó phải nói đúng một chuyện với cổng ở backend.
 * Mỗi test đỏ khi gỡ một luật trong `activationReadiness`:
 *   • chưa chạy thử ⇒ chưa sẵn sàng (gỡ ⇒ kích hoạt được khi chưa kiểm gì);
 *   • bản nháp đổi sau chạy thử ⇒ phải chạy lại (gỡ ⇒ xanh cũ mở cổng);
 *   • tenant bật cổng xuất bản ⇒ cần lần chạy THẬT đạt (gỡ ⇒ FE xanh, backend 4xx).
 */
import { describe, expect, it } from "vitest";
import {
  activationReadiness, draftSteps, draftUnderstanding, stepKindLabel, stepSystem, trialView,
} from "@/components/teach/teachDraftModel";
import type { TeachDraft } from "@/lib/teachApi";

const DRAFT_WITH_STEPS: TeachDraft = {
  session_id: "sess_1",
  name: "Đối soát sổ phụ MB",
  analysis: {
    summary: "Mỗi sáng đối soát sổ phụ MB với sổ nội bộ.",
    data_sources: [
      { name: "Sổ phụ MB", description: "Tải từ cổng ngân hàng" },
      { name: "", description: "" },
    ],
    clarification_needed: ["Ngưỡng lệch bao nhiêu?"],
    business_rules: [{ id: "BR-01", condition: "lệch > 1.000đ", action: "báo người phụ trách" }],
    human_gates: [{ role: "Trưởng phòng", required_action: "duyệt báo cáo" }],
  },
  team_proposal: {
    skills: [
      { id: "s1", name: "An Lấy Sổ Phụ", skill_type: "fetch", mission: "Tải sổ phụ MB", sources: ["Sổ phụ MB"] },
      { id: "s2", name: "An Đối Soát", skill_type: "reconcile", mission: "So khớp hai nguồn" },
    ],
  },
};

describe("draftSteps — các bước người dùng đọc được", () => {
  it("lấy từ thẻ kỹ năng, giữ thứ tự, gắn nhãn tiếng Việt", () => {
    const steps = draftSteps(DRAFT_WITH_STEPS);
    expect(steps.map((step) => step.name)).toEqual(["An Lấy Sổ Phụ", "An Đối Soát"]);
    expect(steps.map((step) => step.kindLabel)).toEqual(["Lấy dữ liệu", "Đối soát"]);
    expect(steps[0].sources).toEqual(["Sổ phụ MB"]);
  });

  it("bản nháp cũ chỉ có sơ đồ: vẫn đếm đúng số bước, KHÔNG bịa tên", () => {
    const steps = draftSteps({
      session_id: "sess_2",
      current_graph: { nodes: [{ id: "a", type: "fetch" }, { id: "b" }] },
    });
    expect(steps).toHaveLength(2);
    expect(steps.map((step) => step.name)).toEqual(["", ""]);
    expect(steps[1].kindLabel).toBe("Việc khác");
  });

  it("không có bản nháp ⇒ không có bước nào", () => {
    expect(draftSteps(null)).toEqual([]);
  });

  it("loại việc lạ vẫn có nhãn đọc được, không hiện mã kỹ thuật", () => {
    expect(stepKindLabel("something_new")).toBe("Việc khác");
    expect(stepKindLabel(undefined)).toBe("Việc khác");
  });
});

describe("draftUnderstanding — bỏ mục rỗng, ghép câu quy tắc", () => {
  it("chiếu đúng phần hệ thống đã hiểu", () => {
    const view = draftUnderstanding(DRAFT_WITH_STEPS);
    expect(view.summary).toBe("Mỗi sáng đối soát sổ phụ MB với sổ nội bộ.");
    // Nguồn rỗng bị loại — không hiện dòng trắng.
    expect(view.dataSources).toEqual([{ name: "Sổ phụ MB", description: "Tải từ cổng ngân hàng" }]);
    // R-2: câu hỏi thêm của bước phân tích là ghi chú, không phải câu hỏi chặn.
    expect(view.openQuestions).toEqual([]);
    expect(view.notes).toEqual(["Ngưỡng lệch bao nhiêu?"]);
    expect(view.rules).toEqual(["lệch > 1.000đ → báo người phụ trách"]);
    expect(view.approvals).toEqual(["Trưởng phòng: duyệt báo cáo"]);
  });

  it("bản nháp trắng ⇒ mọi mục rỗng, không ném lỗi", () => {
    const view = draftUnderstanding(null);
    expect(view).toEqual({ summary: "", dataSources: [], openQuestions: [], notes: [], rules: [], approvals: [] });
  });

  it("câu bộ dựng đội hỏi lại (rule_questions) hiện cùng câu hỏi; blocking:false là ghi chú", () => {
    const view = draftUnderstanding({
      ...DRAFT_WITH_STEPS,
      team_proposal: {
        ...DRAFT_WITH_STEPS.team_proposal,
        rule_questions: [
          { kind: "transform", reason: "rule_not_executable", question: "Bước “lọc” chưa dựng được — cột nào?" },
          { kind: "transform", reason: "model_note", blocking: false, question: "Có cần bỏ dòng tổng không?" },
          { kind: "write_target", reason: "write_target_not_source", blocking: false, question: "" },
          { kind: "transform", question: "Ngưỡng lệch bao nhiêu?" },
        ],
      },
    });
    // "Ngưỡng lệch bao nhiêu?" có ở cả hai nguồn → MỘT lần, dưới dạng câu hỏi chặn.
    expect(view.openQuestions).toEqual(["Bước “lọc” chưa dựng được — cột nào?", "Ngưỡng lệch bao nhiêu?"]);
    expect(view.notes).toEqual(["Có cần bỏ dòng tổng không?"]);
  });
});

describe("trialOutputView — so đầu ra + xem trước (teach-unpivot-honest-build R-4)", () => {
  const wide = ["STT", "Mã nhân viên", "Thứ 2 06/07/2026"];

  it("mismatch: câu nêu cột thiếu, giữ cột mong muốn/thật + bảng", () => {
    const view = trialView({
      overall_status: "fail",
      output_check: { status: "mismatch", expected_columns: ["Mã nhân viên", "Mã ca"],
        actual_columns: wide, missing: ["Mã ca"], extra: ["STT"], source: "output_sample" },
      output_preview: { columns: wide, rows: [["1", "NV01", "C1"]] },
    });
    expect(view?.status).toBe("error");
    expect(view?.output?.label).toBe("Đầu ra thiếu cột: Mã ca.");
    expect(view?.output?.expected).toEqual(["Mã nhân viên", "Mã ca"]);
    expect(view?.output?.preview).toEqual({ columns: wide, rows: [["1", "NV01", "C1"]] });
  });

  it("unknown có câu riêng; không có output_check lẫn preview → null", () => {
    expect(trialView({ overall_status: "pass", output_check: { status: "unknown" } })?.output?.label)
      .toContain("Chưa có mẫu đầu ra");
    expect(trialView({ overall_status: "pass" })?.output).toBeNull();
  });
});

describe("trialView — phán quyết chạy thử", () => {
  it("chuẩn hoá trạng thái + dòng từng bước", () => {
    const view = trialView({
      overall_status: "pass",
      real_pass: true,
      results: [
        { skill_id: "s1", skill_name: "An Lấy Sổ Phụ", status: "pass", output_summary: "12 dòng" },
        { skill_id: "s2", skill_name: "", status: "error", error: "thiếu cột Mã giao dịch" },
      ],
    });
    expect(view?.label).toBe("Chạy thử đạt");
    expect(view?.rows[1]).toEqual({
      id: "s2", name: "s2", status: "error", statusLabel: "Lỗi", note: "thiếu cột Mã giao dịch",
    });
  });

  it("not_ready thắng overall_status (nói đúng lý do chưa chạy được)", () => {
    const view = trialView({ overall_status: "pass", not_ready: true, blocking: [{ message: "Chưa có phiên đăng nhập" }] });
    expect(view?.status).toBe("not_ready");
    expect(view?.blocking).toEqual(["Chưa có phiên đăng nhập"]);
  });

  it("chưa chạy ⇒ null", () => {
    expect(trialView(null)).toBeNull();
  });

  it("từ vựng status của BE được chuẩn hoá + có nhãn riêng (không gộp vào 'mô phỏng')", () => {
    // BE phát `pass|error|fail|warning|skipped|simulated` cho TỪNG bước
    // (`trial_runner`, `trial_activity`, `trial_inputs._SKIPPED`). Nhãn mặc định cũ là
    // "Chưa dùng dữ liệu thật" nên một bước THẤT BẠI (`fail`) hay BỊ BỎ (`skipped`) hiện
    // như thể chỉ là mô phỏng — đúng lỗi G-9 ở mức dòng. Đỏ khi gỡ `trialRowView`.
    const view = trialView({
      overall_status: "partial",
      results: [
        { skill_id: "a", skill_name: "A", status: "fail", error: "thiếu cột" },
        { skill_id: "b", skill_name: "B", status: "warning", output_summary: "0 dòng" },
        { skill_id: "c", skill_name: "C", status: "skipped" },
        { skill_id: "d", skill_name: "D", status: "simulated" },
        { skill_id: "e", skill_name: "E", status: "gì_đó_mới" },
      ],
    });
    expect(view?.rows.map((row) => row.status)).toEqual([
      "error", "warning", "skipped", "simulated", "unknown",
    ]);
    expect(view?.rows.map((row) => row.statusLabel)).toEqual([
      "Lỗi", "Cảnh báo", "Chưa chạy", "Chưa dùng dữ liệu thật", "Chưa rõ",
    ]);
  });
});

describe("activationReadiness — cổng kích hoạt", () => {
  it("chưa có bản nháp ⇒ chưa sẵn sàng", () => {
    expect(activationReadiness({ draft: null, trial: null, trialStale: false }).ready).toBe(false);
  });

  it("chưa có bước ⇒ chưa sẵn sàng", () => {
    const readiness = activationReadiness({
      draft: { session_id: "s" }, trial: { overall_status: "pass" }, trialStale: false,
    });
    expect(readiness.ready).toBe(false);
    expect(readiness.reason).toContain("Chưa có bước nào");
  });

  it("có bước nhưng CHƯA chạy thử ⇒ chưa sẵn sàng", () => {
    const readiness = activationReadiness({ draft: DRAFT_WITH_STEPS, trial: null, trialStale: false });
    expect(readiness.ready).toBe(false);
    expect(readiness.reason).toContain("chạy thử");
  });

  it("chạy thử đạt ⇒ sẵn sàng", () => {
    const readiness = activationReadiness({
      draft: DRAFT_WITH_STEPS, trial: { overall_status: "pass" }, trialStale: false,
    });
    expect(readiness).toEqual({ ready: true, reason: "" });
  });

  it("BE nói `fail` (không nói `error`) ⇒ nhãn bước lỗi + chưa sẵn sàng", () => {
    expect(trialView({ overall_status: "fail" })?.label).toBe("Chạy thử có bước lỗi");
    const readiness = activationReadiness({
      draft: DRAFT_WITH_STEPS, trial: { overall_status: "fail" }, trialStale: false,
    });
    expect(readiness.ready).toBe(false);
    expect(readiness.reason).toContain("bước lỗi");
  });

  it("`partial` ⇒ có nhãn riêng + chưa sẵn sàng (không rơi về \"Đã chạy thử\")", () => {
    expect(trialView({ overall_status: "partial" })?.label).toBe("Chạy thử chưa trọn vẹn");
    expect(activationReadiness({
      draft: DRAFT_WITH_STEPS, trial: { overall_status: "partial" }, trialStale: false,
    }).ready).toBe(false);
  });

  it("chạy thử còn bước mô phỏng (cổng xuất bản tắt) ⇒ kích hoạt được NHƯNG nói rõ", () => {
    const readiness = activationReadiness({
      draft: DRAFT_WITH_STEPS, trial: { overall_status: "simulated" }, trialStale: false,
    });
    expect(readiness.ready).toBe(true);
    expect(readiness.reason).toContain("mô phỏng");
  });

  it("bản nháp đổi sau khi chạy thử ⇒ phải chạy lại", () => {
    const readiness = activationReadiness({
      draft: DRAFT_WITH_STEPS, trial: { overall_status: "pass" }, trialStale: true,
    });
    expect(readiness.ready).toBe(false);
    expect(readiness.reason).toContain("chạy thử lại");
  });

  it("chạy thử có bước lỗi ⇒ chưa sẵn sàng", () => {
    const readiness = activationReadiness({
      draft: DRAFT_WITH_STEPS, trial: { overall_status: "error" }, trialStale: false,
    });
    expect(readiness.ready).toBe(false);
    expect(readiness.reason).toContain("bước lỗi");
  });

  it("tenant bật cổng xuất bản ⇒ cần lần chạy THẬT đạt (khớp cổng backend)", () => {
    const gated: TeachDraft = { ...DRAFT_WITH_STEPS, publish_gate_enabled: true };
    const simulated = activationReadiness({
      draft: gated, trial: { overall_status: "simulated", real_pass: false }, trialStale: false,
    });
    expect(simulated.ready).toBe(false);
    expect(simulated.reason).toContain("THẬT");

    const real = activationReadiness({
      draft: gated, trial: { overall_status: "pass", real_pass: true }, trialStale: false,
    });
    expect(real.ready).toBe(true);
  });

  it("trạng thái LẠ hoặc THIẾU ⇒ chưa sẵn sàng (allow-list, không mặc định cho qua)", () => {
    // Cổng phải là allow-list: BE thêm một trạng thái mới (hoặc trả thiếu
    // `overall_status`) thì FE nói "chưa đọc được", KHÔNG được coi như đạt — mặc định
    // cho qua chính là lỗi G-9. Đỏ khi đổi lại thành deny-list.
    for (const trial of [{}, { overall_status: "" }, { overall_status: "needs_review" }]) {
      const readiness = activationReadiness({ draft: DRAFT_WITH_STEPS, trial, trialStale: false });
      expect(readiness.ready).toBe(false);
      expect(readiness.reason).not.toBe("");
    }
  });
});

describe("stepSystem — công cụ hệ thống là field nghiệp vụ (mcp-enablement R-4)", () => {
  const card = (config_draft: Record<string, string>) =>
    ({ id: "s", name: "An Đọc", skill_type: "fetch", config_draft });

  it("bước đọc qua công cụ MCP hiện tên hệ thống + 'Chỉ đọc'", () => {
    expect(stepSystem(card({ tool: "mcp:inside.new_hires", tool_effects: "read" }))).toEqual({
      tool: "mcp:inside.new_hires", label: "inside · new_hires", effects: "read",
      effectsLabel: "Chỉ đọc",
    });
  });

  it("không rõ đọc/ghi ⇒ coi là GHI (chiều an toàn, cùng luật backend)", () => {
    expect(stepSystem(card({ tool: "mcp:ssc.ticket_create" }))?.effects).toBe("write");
  });

  it("tên không đúng dạng danh mục ⇒ không hiện gì (không hiện chuỗi chưa kiểm)", () => {
    expect(stepSystem(card({ tool: "http_fetch" }))).toBeNull();
    expect(stepSystem(card({}))).toBeNull();
  });

  it("draftSteps gắn công cụ vào đúng bước, bước thường thì null", () => {
    const steps = draftSteps({
      session_id: "sess_mcp",
      team_proposal: { skills: [
        { id: "r", name: "An Đọc", skill_type: "fetch",
          config_draft: { tool: "mcp:inside.new_hires", tool_effects: "read" } },
        { id: "w", name: "An Ghi", skill_type: "action",
          config_draft: { tool: "mcp:inside.onboarding_update", tool_effects: "write" } },
        { id: "n", name: "An Báo", skill_type: "notify" },
      ] },
    });
    expect(steps.map((s) => s.system?.effects ?? null)).toEqual(["read", "write", null]);
    expect(steps[1].kindLabel).toBe("Ghi vào hệ thống");
  });
});
