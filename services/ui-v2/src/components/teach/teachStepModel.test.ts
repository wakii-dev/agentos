/**
 * Mô hình 4 bước của cột phải trang Dạy việc (spec ui-ux-polish-wave-2 R-A1): trạng thái từng bước + bước
 * mở mặc định. Mỗi test đỏ khi gỡ phần tương ứng của `teachSteps` / `defaultTeachStep`.
 */
import { describe, expect, it } from "vitest";
import {
  defaultTeachStep, deviceCardIds, teachSteps, type TeachStepsInput,
} from "@/components/teach/teachStepModel";
import type { TeachDraft, TeachTrialVerdict } from "@/lib/teachApi";

const FORM = { name: "Đối soát", workerId: "wk_1" };
const PASS: TeachTrialVerdict = { overall_status: "pass", results: [] };
const FAIL: TeachTrialVerdict = { overall_status: "fail", results: [] };
const SUMMARY: TeachDraft = { session_id: "s", analysis: { summary: "Đối soát sổ phụ ngân hàng" } };
const WITH_STEPS: TeachDraft = {
  ...SUMMARY, team_proposal: { skills: [{ id: "report_0", name: "Báo cáo", skill_type: "report" }] },
};

function input(over: Partial<TeachStepsInput> = {}): TeachStepsInput {
  return { draft: null, trial: null, trialStale: false, form: FORM, held: null, ...over };
}
const by = (over: Partial<TeachStepsInput>) => Object.fromEntries(teachSteps(input(over)).map((s) => [s.id, s]));

describe("defaultTeachStep — bước đầu tiên chưa xong", () => {
  it("bản nháp null ⇒ ① Hiểu việc", () => {
    expect(defaultTeachStep(input())).toBe("understand");
  });
  it("có tóm tắt, chưa có bước ⇒ ② Các bước", () => {
    expect(defaultTeachStep(input({ draft: SUMMARY }))).toBe("steps");
  });
  it("có bước, chưa chạy thử ⇒ ③ Chạy thử", () => {
    expect(defaultTeachStep(input({ draft: WITH_STEPS }))).toBe("trial");
  });
  it("chạy thử đạt ⇒ ④ Kích hoạt", () => {
    expect(defaultTeachStep(input({ draft: WITH_STEPS, trial: PASS }))).toBe("activate");
  });
  it("chạy thử cũ (bản nháp đổi sau đó) ⇒ vẫn ③", () => {
    expect(defaultTeachStep(input({ draft: WITH_STEPS, trial: PASS, trialStale: true }))).toBe("trial");
  });
  it("chạy thử KHÔNG đạt ⇒ ③", () => {
    expect(defaultTeachStep(input({ draft: WITH_STEPS, trial: FAIL }))).toBe("trial");
  });
  it("đang giữ kích hoạt (#1585) ⇒ ④ dù các bước trước chưa đủ", () => {
    const held = { workflowId: "wf", reason: "r", message: "m", missing: [], scheduleMode: "manual" as const };
    expect(defaultTeachStep(input({ draft: SUMMARY, held }))).toBe("activate");
  });
});

describe("teachSteps — trạng thái + số việc còn thiếu", () => {
  it("bản nháp null: cả bốn bước chưa tới, không có số", () => {
    const s = by({});
    expect([s.understand.state, s.steps.state, s.trial.state]).toEqual(["todo", "todo", "todo"]);
    expect(s.understand.count + s.steps.count + s.trial.count).toBe(0);
  });

  it("① xong khi có tóm tắt; câu còn thiếu ⇒ warn + đếm đúng", () => {
    expect(by({ draft: SUMMARY }).understand).toMatchObject({ state: "done", count: 0 });
    const open: TeachDraft = {
      ...SUMMARY, team_proposal: { skills: [], rule_questions: [{ question: "Bỏ dòng nào?" }, { question: "Làm tròn thế nào?" }] },
    };
    expect(by({ draft: open }).understand).toMatchObject({ state: "warn", count: 2 });
  });

  it("② xong khi có bước và không còn câu hỏi chặn / quy tắc chưa biểu diễn được", () => {
    expect(by({ draft: WITH_STEPS }).steps).toMatchObject({ state: "done", count: 0 });
  });

  it("② đếm câu hỏi quy tắc chặn + quy tắc chưa biểu diễn được", () => {
    const draft: TeachDraft = {
      ...WITH_STEPS,
      team_proposal: {
        skills: [{ id: "report_0", name: "Báo cáo", skill_type: "report" }],
        rule_questions: [{ question: "Bỏ dòng nào?", blocking: true }, { question: "Ghi chú thôi", blocking: false }],
      },
      rule_gaps: [{ key: "g1", skill_id: "report_0", sentence: "bỏ dòng khách VIP" }],
    };
    expect(by({ draft }).steps).toMatchObject({ state: "warn", count: 2 });
  });

  it("② đếm bước đang chờ MỘT lần (node chờ đã là câu hỏi mở)", () => {
    const draft: TeachDraft = {
      ...WITH_STEPS,
      current_graph: { nodes: [{ id: "report_0" }, { id: "stp_1", kind: "pending", status: "pending", reason: "rule_not_expressible" }] },
    };
    expect(by({ draft }).steps.count).toBe(1);
  });

  it("③ chưa chạy thử ⇒ todo; đạt ⇒ done; chặn kích hoạt ⇒ warn 1; cũ ⇒ todo", () => {
    expect(by({ draft: WITH_STEPS }).trial).toMatchObject({ state: "todo", count: 0 });
    expect(by({ draft: WITH_STEPS, trial: PASS }).trial).toMatchObject({ state: "done", count: 0 });
    expect(by({ draft: WITH_STEPS, trial: FAIL }).trial).toMatchObject({ state: "warn", count: 1 });
    expect(by({ draft: WITH_STEPS, trial: PASS, trialStale: true }).trial).toMatchObject({ state: "todo", count: 0 });
  });

  it("④ không bao giờ done; đếm thiếu tên + thiếu người phụ trách", () => {
    expect(by({ form: { name: "", workerId: "" } }).activate).toMatchObject({ state: "warn", count: 2 });
    expect(by({ form: { name: " ", workerId: "wk_1" } }).activate).toMatchObject({ state: "warn", count: 1 });
    expect(by({ form: FORM }).activate).toMatchObject({ state: "todo", count: 0 });
  });
});

describe("deviceCardIds — bước làm trên máy", () => {
  it("chỉ thẻ có thao tác fetch/tool_call ghi từ bản ghi", () => {
    const draft: TeachDraft = {
      session_id: "s",
      team_proposal: { skills: [
        { id: "a", name: "Tải", skill_type: "fetch", skill_spec: { operations: [{ id: "o", kind: "fetch", params: { source: "recording", access_method: "device_recording" } }] } },
        { id: "b", name: "Lọc", skill_type: "transform", skill_spec: { operations: [{ id: "p", kind: "transform", params: {} }] } },
      ] },
    };
    expect([...deviceCardIds(draft)]).toEqual(["a"]);
    expect(deviceCardIds(null).size).toBe(0);
  });
});