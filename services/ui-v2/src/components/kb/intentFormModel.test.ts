/**
 * Mô hình thẻ form chat — `values` + `value_hints` → lựa chọn tĩnh có hint
 * (spec run-form-options-datepicker R-2).
 */
import { describe, expect, it } from "vitest";
import { fieldChoices, fieldInput, formSubmission } from "@/components/kb/intentFormModel";
import type { KbFormCard, KbFormField } from "@/lib/kbTypes";

const FIELD: KbFormField = {
  name: "leave_type", type: "enum", label: "Loại phép", required: true, value: "", source: "default",
  values: ["Phép năm", "Nghỉ ốm"], value_hints: ["tối đa 12 ngày", null],
};

describe("intentFormModel.fieldInput — value_hints", () => {
  it("values + value_hints ⇒ choices tĩnh (value = nhãn vì chat gửi nhãn), hint theo vị trí", () => {
    expect(fieldChoices(FIELD)).toEqual([
      { value: "Phép năm", label: "Phép năm", hint: "tối đa 12 ngày" },
      { value: "Nghỉ ốm", label: "Nghỉ ốm", hint: null },
    ]);
    const input = fieldInput(FIELD);
    expect(input.values).toEqual(["Phép năm", "Nghỉ ốm"]);
    expect(input.choices).toEqual(fieldChoices(FIELD));
  });

  it("không có value_hints ⇒ không có choices (ô enum thuần như cũ)", () => {
    const { value_hints: _drop, ...plain } = FIELD;
    void _drop;
    expect(fieldChoices(plain)).toBeNull();
    expect(fieldInput(plain).choices).toBeUndefined();
  });

  it("value_hints lệch độ dài ⇒ vẫn có choices nhưng bỏ hint", () => {
    expect(fieldChoices({ ...FIELD, value_hints: ["x"] })).toEqual([
      { value: "Phép năm", label: "Phép năm", hint: null },
      { value: "Nghỉ ốm", label: "Nghỉ ốm", hint: null },
    ]);
  });

  it("giá trị gửi lên vẫn là nhãn (shape `values` của thẻ không đổi)", () => {
    const card: KbFormCard = {
      card: "form", form_id: "workflow:wf_leave", turn_id: "kbt_1", plan_hash: "sha256:0", title: "Xin nghỉ",
      submit_label: "Gửi", fields: [FIELD], advanced: [],
    };
    expect(formSubmission(card, { leave_type: "Phép năm" }, {}).form?.values).toEqual({ leave_type: "Phép năm" });
    expect(formSubmission(card, { leave_type: "Khác" }, {}).errors.leave_type).toBeTruthy();
  });
});
