import { describe, expect, it } from "vitest";
import {
  fromStepsView, isDirty, move, remove, removeSeqs, setEffect, toStepListPayload, toggleSubmit,
} from "@/components/recording/stepEditorModel";
import type { RecordingStepsView } from "@/lib/recordingStepsApi";

function view(over: Partial<RecordingStepsView> = {}): RecordingStepsView {
  return {
    recording_id: "rec_1", skill_id: null, status: "draft", version: 2, effect: null, session_phase_end: null,
    submit_seq: null, suggestions: [],
    steps: [
      { seq: 0, action: "navigate", url: "https://p.example" },
      { seq: 1, action: "scroll" },
      { seq: 2, action: "__login_phase_end" },
      { seq: 5, action: "click", description_auto: "Tải" },
    ],
    ...over,
  };
}

describe("host teach — danh sách bước giữ seq GỐC", () => {
  it("xoá + sắp lại rồi lưu: payload mang seq gốc theo thứ tự mới, không đánh số lại, không lọc mốc đăng nhập", () => {
    let steps = fromStepsView(view());
    steps = remove(steps, "seq-1");
    steps = move(steps, 2, -1);
    expect(toStepListPayload(steps).map((s) => s.seq)).toEqual([0, 5, 2]);
    expect(toStepListPayload(steps).some((s) => "_id" in s)).toBe(false);
  });

  it("bản ghi đã phân loại 'read' ⇒ bước chưa có effect được điền read (lưu không âm thầm siết thành write)", () => {
    const steps = fromStepsView(view({ effect: "read" }));
    expect(steps.filter((s) => s.action !== "__login_phase_end").every((s) => s.effect === "read")).toBe(true);
    expect(steps.find((s) => s.action === "__login_phase_end")?.effect).toBeUndefined();
    expect(fromStepsView(view()).every((s) => s.effect === undefined)).toBe(true);
  });

  it("bỏ các bước nhiễu theo seq; đổi effect / bước gửi; isDirty so với bản đã lưu", () => {
    const v = view();
    let steps = fromStepsView(v);
    expect(isDirty(steps, v)).toBe(false);
    steps = removeSeqs(steps, [1]);
    expect(steps.map((s) => s.seq)).toEqual([0, 2, 5]);
    steps = setEffect(toggleSubmit(steps, "seq-5"), "seq-5", "write");
    expect(steps.find((s) => s.seq === 5)).toMatchObject({ submits: true, effect: "write" });
    expect(isDirty(steps, v)).toBe(true);
  });
});
