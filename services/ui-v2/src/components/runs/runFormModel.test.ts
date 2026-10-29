import { describe, expect, it } from "vitest";
import type { WorkflowInput } from "@/lib/types";
import { typedRunPayload, type FieldChoices } from "@/components/runs/runFormModel";

const SOURCED: WorkflowInput = {
  name: "leave_type", label: "Loại phép", type: "string", required: true,
  "x-agentos-options-from": { server: "s", tool: "t", items: "/items", value: "code", label: "name" },
};
const LOADED: FieldChoices = {
  choices: [{ value: "ODY", label: "Phép năm", hint: "tối đa 12 ngày" }], error: null, loading: false,
};
const noFile = () => false;

describe("typedRunPayload — ô có danh sách (review độc lập MR !95)", () => {
  it("giá trị là một lựa chọn đã nạp ⇒ gửi đúng value", () => {
    const { payload, errors } = typedRunPayload([SOURCED], { leave_type: "ODY" }, {}, noFile, () => LOADED);
    expect(errors).toEqual({});
    expect(payload).toEqual({ leave_type: "ODY" });
  });

  it("giá trị KHÔNG nằm trong danh sách đã nạp ⇒ lỗi, không gửi", () => {
    const { payload, errors } = typedRunPayload([SOURCED], { leave_type: "XYZ" }, {}, noFile, () => LOADED);
    expect(errors.leave_type).toBeTruthy();
    expect(payload).toEqual({});
  });

  it("chưa có danh sách (ô bắt buộc) ⇒ lỗi, không nhận chữ tự do", () => {
    const empty: FieldChoices = { choices: [], error: "lỗi", loading: false };
    const { payload, errors } = typedRunPayload([SOURCED], { leave_type: "ODY" }, {}, noFile, () => empty);
    expect(errors.leave_type).toBeTruthy();
    expect(payload).toEqual({});
  });

  it("ô không có nguồn ⇒ luật cũ, không đổi", () => {
    const plain: WorkflowInput = { name: "reason", label: "Lý do", type: "text", required: true };
    const { payload, errors } = typedRunPayload([plain], { reason: "Việc gia đình" }, {}, noFile, () => undefined);
    expect(errors).toEqual({});
    expect(payload).toEqual({ reason: "Việc gia đình" });
  });
});
