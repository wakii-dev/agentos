import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  type FormField,
  type FormSpec,
  allFields,
  collectValues,
  isFormField,
  renderForm,
  validateValues,
} from "./form";

/** The `leave_request` form of plan §2.4, as the server sends it. */
const SPEC: FormSpec = {
  form_id: "leave_request",
  title: "Xin nghỉ phép",
  submit_label: "Tiếp tục",
  fields: [
    {
      name: "start_date",
      type: "date",
      label: "Ngày bắt đầu",
      required: true,
      value: "2026-10-20",
      source: "derived",
      note: '"thứ 3 tuần sau" tính bằng CODE theo tenant_timezone Asia/Ho_Chi_Minh',
    },
    { name: "days", type: "integer", label: "Số ngày", required: true, value: 1, min: 1, max: 30 },
    { name: "reason", type: "text", label: "Lý do", required: false, value: "", max_length: 500 },
  ],
  advanced: [
    {
      name: "leave_type",
      type: "enum",
      label: "Loại phép",
      required: true,
      values: ["annual", "sick", "unpaid"],
      value: "annual",
    },
  ],
};

beforeEach(() => {
  document.body.replaceChildren();
});

function mount(spec: FormSpec = SPEC): {
  form: HTMLFormElement;
  onSubmit: ReturnType<typeof vi.fn>;
} {
  const onSubmit = vi.fn();
  const form = renderForm(spec, onSubmit);
  document.body.append(form);
  return { form, onSubmit };
}

describe("isFormField", () => {
  it("accepts the four documented types and rejects anything else", () => {
    for (const field of allFields(SPEC)) {
      expect(isFormField(field), field.name).toBe(true);
    }
    expect(isFormField({ name: "x", type: "money", label: "x", required: true })).toBe(false);
    expect(isFormField({ type: "text", label: "x", required: true })).toBe(false);
    expect(isFormField(null)).toBe(false);
  });
});

describe("validateValues", () => {
  const fields = allFields(SPEC);

  it("passes the values the server pre-filled", () => {
    expect(
      validateValues(fields, {
        start_date: "2026-10-20",
        days: 1,
        reason: "",
        leave_type: "annual",
      }),
    ).toEqual([]);
  });

  it("names a missing required field in Vietnamese and ignores an optional one", () => {
    const problems = validateValues(fields, {
      start_date: "",
      days: 1,
      reason: "",
      leave_type: "annual",
    });
    expect(problems).toEqual(["Thiếu ngày bắt đầu."]);
  });

  it("enforces the integer bounds the server declared", () => {
    expect(
      validateValues(fields, { start_date: "2026-10-20", days: 0, leave_type: "annual" }),
    ).toEqual(["Số ngày phải từ 1 trở lên."]);
    expect(
      validateValues(fields, { start_date: "2026-10-20", days: 31, leave_type: "annual" }),
    ).toEqual(["Số ngày không được vượt 30."]);
    expect(
      validateValues(fields, { start_date: "2026-10-20", days: "hai", leave_type: "annual" }),
    ).toEqual(["Số ngày phải là số nguyên."]);
    // A non-integer number is not an integer field value either.
    expect(
      validateValues(fields, { start_date: "2026-10-20", days: 1.5, leave_type: "annual" }),
    ).toEqual(["Số ngày phải là số nguyên."]);
  });

  it("checks the date shape and the enum domain", () => {
    expect(
      validateValues(fields, { start_date: "20/10/2026", days: 1, leave_type: "annual" }),
    ).toEqual(["Ngày bắt đầu phải theo dạng ngày (YYYY-MM-DD)."]);
    expect(
      validateValues(fields, { start_date: "2026-10-20", days: 1, leave_type: "sabbatical" }),
    ).toEqual(["Loại phép không nằm trong danh sách cho phép."]);
  });

  it("enforces max_length", () => {
    expect(
      validateValues(fields, {
        start_date: "2026-10-20",
        days: 1,
        reason: "x".repeat(501),
        leave_type: "annual",
      }),
    ).toEqual(["Lý do dài quá 500 ký tự."]);
  });

  it("reports every problem at once rather than one per round trip", () => {
    const problems = validateValues(fields, { start_date: "", days: 0, leave_type: "nope" });
    expect(problems).toHaveLength(3);
  });
});

describe("renderForm", () => {
  it("pre-fills the derived value the server computed", () => {
    const { form } = mount();
    expect(form.querySelector<HTMLInputElement>('[data-testid="field-start_date"]')?.value)
      .toBe("2026-10-20");
    expect(form.querySelector<HTMLInputElement>('[data-testid="field-days"]')?.value).toBe("1");
    expect(form.querySelector<HTMLSelectElement>('[data-testid="field-leave_type"]')?.value)
      .toBe("annual");
  });

  it("keeps the technical field behind a disclosure, not on the main surface", () => {
    const { form } = mount();
    const advanced = form.querySelector('[data-testid="form-advanced"]');
    expect(advanced?.tagName).toBe("DETAILS");
    expect(advanced?.querySelector('[data-testid="field-leave_type"]')).not.toBeNull();
    // And the friendly fields are NOT inside it.
    expect(advanced?.querySelector('[data-testid="field-start_date"]')).toBeNull();
  });

  it("pairs every label with its control so the field is reachable by name", () => {
    const { form } = mount();
    for (const field of allFields(SPEC)) {
      const control = form.querySelector<HTMLElement>(`[data-testid="field-${field.name}"]`);
      expect(control, field.name).not.toBeNull();
      const label = form.querySelector<HTMLLabelElement>(`label[for="${control?.id}"]`);
      expect(label, field.name).not.toBeNull();
      expect(label?.textContent).toContain(field.label);
    }
  });

  it("shows the note the server attached to a derived field", () => {
    const { form } = mount();
    expect(form.querySelector('[data-field="start_date"] .note')?.textContent)
      .toContain("tính bằng CODE");
  });

  it("submits coerced values once they are valid", () => {
    const { form, onSubmit } = mount();
    form.querySelector<HTMLTextAreaElement>('[data-testid="field-reason"]')!.value =
      "việc gia đình";
    form.requestSubmit();

    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith({
      start_date: "2026-10-20",
      // Coerced to a number, not the string "1" — `days` is an integer input.
      days: 1,
      reason: "việc gia đình",
      leave_type: "annual",
    });
  });

  it("blocks submission and lists the problems instead of sending a bad value", () => {
    const { form, onSubmit } = mount();
    form.querySelector<HTMLInputElement>('[data-testid="field-start_date"]')!.value = "";
    form.requestSubmit();

    expect(onSubmit).not.toHaveBeenCalled();
    const errors = form.querySelector<HTMLElement>('[data-testid="form-errors"]');
    expect(errors?.hidden).toBe(false);
    expect(errors?.textContent).toContain("Thiếu ngày bắt đầu.");
  });

  it("clears the problem list after the values are fixed", () => {
    const { form, onSubmit } = mount();
    const date = form.querySelector<HTMLInputElement>('[data-testid="field-start_date"]')!;
    date.value = "";
    form.requestSubmit();
    date.value = "2026-10-21";
    form.requestSubmit();

    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(form.querySelector<HTMLElement>('[data-testid="form-errors"]')?.hidden).toBe(true);
  });

  it("keeps a non-numeric integer entry as text so validation can explain it", () => {
    const { form } = mount();
    const days = form.querySelector<HTMLInputElement>('[data-testid="field-days"]')!;
    // A `number` input refuses letters, so set the value through the DOM the way
    // a paste or an autofill would.
    days.type = "text";
    days.value = "hai";

    const values = collectValues(form, allFields(SPEC));
    expect(values.days).toBe("hai");
    expect(validateValues(allFields(SPEC), values)).toContain("Số ngày phải là số nguyên.");
  });

  it("renders a long text field as a textarea so a reason is writable", () => {
    const { form } = mount();
    expect(form.querySelector('[data-testid="field-reason"]')?.tagName).toBe("TEXTAREA");
  });

  it("marks required fields visibly", () => {
    const { form } = mount();
    const label = form.querySelector<HTMLLabelElement>('label[for="field-start_date"]');
    expect(label?.textContent).toBe("Ngày bắt đầu *");
    const optional = form.querySelector<HTMLLabelElement>('label[for="field-reason"]');
    expect(optional?.textContent).toBe("Lý do");
  });

  it("handles a form with no advanced fields at all", () => {
    const simple: FormSpec = {
      form_id: "simple",
      title: "Đơn giản",
      submit_label: "Gửi",
      fields: [{ name: "note", type: "text", label: "Ghi chú", required: false } as FormField],
      advanced: [],
    };
    const { form } = mount(simple);
    expect(form.querySelector('[data-testid="form-advanced"]')).toBeNull();
    form.requestSubmit();
  });
});
