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
    expect(view.openQuestions).toEqual(["Ngân hàng nào?"]);
  });

  it("thiếu analysis → rỗng, không bịa", () => {
    const view = draftUnderstanding(envelope({}));
    expect(view).toEqual({ summary: "", dataSources: [], rules: [], openQuestions: [] });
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
      { id: "s1", name: "Lấy sổ phụ", mission: "tải MB", kindLabel: "Lấy dữ liệu", sources: ["MB"] },
      { id: "s2", name: "", mission: "", kindLabel: "Đối soát", sources: [] },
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
});


describe("rule_questions (cowork-teach-ux-3 A3)", () => {
  const withRules = (rule_questions: unknown[]) =>
    teachDraftView(envelope({
      analysis: { summary: "x", clarification_needed: ["Ngân hàng nào?"] },
      team_proposal: { rule_questions },
    }));

  it("gộp câu hỏi quy tắc CHẶN vào openQuestions (cùng clarification_needed, khử trùng)", () => {
    const view = withRules([{ question: "Áp lên cột nào?", blocking: true }]);
    expect(view.understanding.openQuestions).toEqual(["Ngân hàng nào?", "Áp lên cột nào?"]);
  });

  it("khử trùng khi một câu đến từ cả hai nguồn", () => {
    const view = withRules([{ question: "Ngân hàng nào?", blocking: true }]);
    expect(view.understanding.openQuestions).toEqual(["Ngân hàng nào?"]);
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
