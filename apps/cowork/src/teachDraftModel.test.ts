/**
 * Chiếu bản nháp phiên dạy — thuần, test bằng dữ liệu cố định. Mỗi test đỏ khi
 * gỡ bản sửa (model không còn đọc đúng field của envelope GET /teach/{id}).
 */
import { describe, expect, it } from "vitest";

import {
  type TeachDraftView,
  draftIsEmpty,
  draftSamples,
  draftSteps,
  draftUnderstanding,
  hasUnderstanding,
  pendingDeviceSteps,
  stepKindLabel,
  teachDraftView,
} from "./teachDraftModel";

const envelope = (data: unknown) => ({ ok: true, data });

describe("draftUnderstanding", () => {
  it("đọc tóm tắt + nguồn dữ liệu + quy tắc + câu hỏi còn thiếu từ analysis", () => {
    const view = draftUnderstanding(
      envelope({
        analysis: {
          summary: "  Mỗi sáng đối soát sổ phụ MB  ",
          data_sources: [
            { name: "Sổ phụ MB", description: "  tải từ ngân hàng  " },
            { name: "", description: "" },
          ],
          business_rules: [{ condition: "lệch > 0", action: "gắn cờ" }],
          clarification_needed: ["Ngân hàng nào?", ""],
        },
      }),
    );
    expect(view.summary).toBe("Mỗi sáng đối soát sổ phụ MB");
    expect(view.dataSources).toEqual([{ name: "Sổ phụ MB", description: "tải từ ngân hàng" }]);
    expect(view.rules).toEqual(["lệch > 0 → gắn cờ"]);
    // R-2: câu hỏi tự do của bước phân tích là GHI CHÚ, không phải câu hỏi chặn.
    expect(view.notes).toEqual(["Ngân hàng nào?"]);
    expect(view.openQuestions).toEqual([]);
  });

  it("thiếu analysis → rỗng, không bịa", () => {
    const view = draftUnderstanding(envelope({}));
    expect(view).toEqual({ summary: "", dataSources: [], rules: [], openQuestions: [], notes: [] });
  });

  it("ghi chú khử trùng + bỏ câu rỗng", () => {
    const view = draftUnderstanding(envelope({
      analysis: { clarification_needed: [" Định dạng ngày? ", "Định dạng ngày?", "  "] },
    }));
    expect(view.notes).toEqual(["Định dạng ngày?"]);
  });
});

describe("draftSteps", () => {
  it("đọc các bước từ team_proposal.skills theo đúng thứ tự", () => {
    const steps = draftSteps(
      envelope({
        team_proposal: {
          skills: [
            { id: "s1", name: "Lấy sổ phụ", skill_type: "fetch", mission: "tải MB", sources: ["MB", ""] },
            { id: "s2", name: "", skill_type: "reconcile" },
          ],
        },
      }),
    );
    expect(steps).toEqual([
      { id: "s1", name: "Lấy sổ phụ", mission: "tải MB", kindLabel: "Lấy dữ liệu", sources: ["MB"],
        isDevice: false, stepKey: "", proposedEffect: null, targetUrl: null },
      { id: "s2", name: "", mission: "", kindLabel: "Đối soát", sources: [],
        isDevice: false, stepKey: "", proposedEffect: null, targetUrl: null },
    ]);
  });

  it("bản nháp cũ chỉ có current_graph → vẫn hiện số bước, không bịa tên", () => {
    const steps = draftSteps(
      envelope({ current_graph: { nodes: [{ id: "n1", type: "fetch" }, { id: "n2" }] } }),
    );
    expect(steps.map((s) => s.id)).toEqual(["n1", "n2"]);
    expect(steps.every((s) => s.name === "")).toBe(true);
    expect(steps[0].kindLabel).toBe("Lấy dữ liệu");
    expect(steps[1].kindLabel).toBe("Việc khác");
  });

  it("không có bước nào → mảng rỗng", () => {
    expect(draftSteps(envelope({}))).toEqual([]);
  });
});

describe("draftSamples", () => {
  it("đọc file mẫu từ uploaded_samples (slot · tên · cột)", () => {
    const samples = draftSamples(
      envelope({
        uploaded_samples: [
          { slot: "input", filename: "sao-ke.xlsx", columns: ["Ngày", "Số tiền", ""] },
          { slot: "output" },
        ],
      }),
    );
    expect(samples).toEqual([
      { slot: "input", filename: "sao-ke.xlsx", columns: ["Ngày", "Số tiền"] },
      { slot: "output", filename: "", columns: [] },
    ]);
  });
});

describe("stepKindLabel", () => {
  it("nhãn tiếng Việt, loại lạ/thiếu → Việc khác", () => {
    expect(stepKindLabel("report")).toBe("Lập báo cáo");
    // R-4(f): bước nhận file của người dùng không còn hiện "Việc khác".
    expect(stepKindLabel("form_upload")).toBe("Nhận file");
    expect(stepKindLabel("khong-biet")).toBe("Việc khác");
    expect(stepKindLabel(undefined)).toBe("Việc khác");
    expect(stepKindLabel(123)).toBe("Việc khác");
  });
});

describe("teachDraftView / draftIsEmpty", () => {
  it("envelope rỗng/không hợp lệ → view rỗng và draftIsEmpty = true", () => {
    for (const bad of [undefined, null, {}, { ok: true }, envelope({}), "x", 42]) {
      const view: TeachDraftView = teachDraftView(bad);
      expect(draftIsEmpty(view)).toBe(true);
    }
  });

  it("có dữ liệu → draftIsEmpty = false", () => {
    const view = teachDraftView(envelope({ analysis: { summary: "có việc" } }));
    expect(draftIsEmpty(view)).toBe(false);
  });

  it("đọc được cả envelope phẳng (không có data wrapper)", () => {
    const view = teachDraftView({ analysis: { summary: "phẳng" } });
    expect(view.understanding.summary).toBe("phẳng");
  });

  it("hasUnderstanding: true khi có bất kỳ phần hiểu việc, false khi rỗng", () => {
    expect(hasUnderstanding(teachDraftView(envelope({})))).toBe(false);
    expect(hasUnderstanding(teachDraftView(envelope({ analysis: { summary: "x" } })))).toBe(true);
    expect(
      hasUnderstanding(teachDraftView(envelope({ analysis: { data_sources: [{ name: "MB" }] } }))),
    ).toBe(true);
    // R-2: chỉ có câu hỏi thêm (ghi chú) vẫn mở nút "Dựng đội".
    expect(
      hasUnderstanding(teachDraftView(envelope({ analysis: { clarification_needed: ["Q?"] } }))),
    ).toBe(true);
  });
});


describe("rule_questions (cowork-teach-ux-3 A3)", () => {
  const withRules = (rule_questions: unknown[]) =>
    teachDraftView(envelope({
      analysis: { summary: "x", clarification_needed: ["Ngân hàng nào?"] },
      team_proposal: { rule_questions },
    }));

  it("openQuestions = CHỈ câu hỏi quy tắc CHẶN; clarification_needed ở notes", () => {
    const view = withRules([{ question: "Áp lên cột nào?", blocking: true }]);
    expect(view.understanding.openQuestions).toEqual(["Áp lên cột nào?"]);
    expect(view.understanding.notes).toEqual(["Ngân hàng nào?"]);
  });

  it("một câu có ở cả hai nguồn hiện MỘT lần, dưới dạng câu hỏi chặn", () => {
    const view = withRules([{ question: "Ngân hàng nào?", blocking: true }]);
    expect(view.understanding.openQuestions).toEqual(["Ngân hàng nào?"]);
    expect(view.understanding.notes).toEqual([]);
  });

  it("câu không chặn (blocking:false) / câu danh sách (map_step_id) không vào openQuestions", () => {
    const view = withRules([
      { question: "Ghi chú", blocking: false },
      { question: "Danh sách", blocking: true, map_step_id: "s1" },
    ]);
    expect(view.understanding.openQuestions).toEqual([]);
  });

  it("chỉ có ghi chú → bản nháp KHÔNG rỗng", () => {
    const view = teachDraftView(envelope({ analysis: { clarification_needed: ["Q?"] } }));
    expect(draftIsEmpty(view)).toBe(false);
  });

  it("ruleQuestionCount chỉ đếm câu CHẶN, bỏ ghi chú (blocking:false) và câu danh sách (map_step_id)", () => {
    const view = withRules([
      { question: "Chặn 1", blocking: true },
      { question: "Chặn 2" },                       // blocking mặc định (không false) ⇒ chặn
      { question: "Ghi chú", blocking: false },      // không chặn
      { question: "Danh sách", blocking: true, map_step_id: "s1" }, // câu của bước lặp
    ]);
    expect(view.ruleQuestionCount).toBe(2);
  });

  it("không có rule_questions → ruleQuestionCount = 0", () => {
    expect(teachDraftView(envelope({})).ruleQuestionCount).toBe(0);
  });
});

describe("device step (cowork-teach-record-step R-1/R-2)", () => {
  const deviceCard = {
    id: "src_report", name: "Lấy báo cáo", skill_type: "fetch", mission: "tải report",
    config_draft: {
      step_key: "src_report", access_method: "device_recording",
      proposed_effect: "read", target_url: "https://report.frt.vn/",
    },
  };

  it("trích config_draft của bước device (step_key, effect, target_url)", () => {
    const [step] = draftSteps(envelope({ team_proposal: { skills: [deviceCard] } }));
    expect(step.isDevice).toBe(true);
    expect(step.stepKey).toBe("src_report");
    expect(step.proposedEffect).toBe("read");
    expect(step.targetUrl).toBe("https://report.frt.vn/");
  });

  it("bước không phải device → isDevice false, stepKey rỗng (không bịa)", () => {
    const [step] = draftSteps(
      envelope({ team_proposal: { skills: [{ id: "s1", skill_type: "transform" }] } }),
    );
    expect(step.isDevice).toBe(false);
    expect(step.stepKey).toBe("");
    expect(step.proposedEffect).toBeNull();
    expect(step.targetUrl).toBeNull();
  });

  it("access_method đúng nhưng thiếu step_key → KHÔNG coi là device", () => {
    const [step] = draftSteps(
      envelope({ team_proposal: { skills: [{ id: "s1", skill_type: "fetch",
        config_draft: { access_method: "device_recording" } }] } }),
    );
    expect(step.isDevice).toBe(false);
  });

  it("target_url không phải http(s) → null; effect lạ → null", () => {
    const [step] = draftSteps(
      envelope({ team_proposal: { skills: [{ id: "s1", skill_type: "fetch",
        config_draft: { step_key: "s1", access_method: "device_recording",
          proposed_effect: "maybe", target_url: "ftp://x" } }] } }),
    );
    expect(step.isDevice).toBe(true);
    expect(step.proposedEffect).toBeNull();
    expect(step.targetUrl).toBeNull();
  });

  it("pendingDeviceSteps: chỉ bước device CHƯA bound recording", () => {
    const steps = draftSteps(
      envelope({ team_proposal: { skills: [
        deviceCard,
        { id: "src_other", name: "Cổng khác", skill_type: "fetch",
          config_draft: { step_key: "src_other", access_method: "device_recording" } },
        { id: "t1", skill_type: "transform" }, // không phải device
      ] } }),
    );
    // src_report đã ghi (bound), src_other chưa → chỉ còn src_other
    const pending = pendingDeviceSteps(steps, ["src_report"]);
    expect(pending.map((s) => s.stepKey)).toEqual(["src_other"]);
  });

  it("pendingDeviceSteps: tất cả đã bound → rỗng", () => {
    const steps = draftSteps(envelope({ team_proposal: { skills: [deviceCard] } }));
    expect(pendingDeviceSteps(steps, ["src_report"])).toEqual([]);
  });
});
