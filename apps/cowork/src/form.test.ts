import { describe, expect, it } from "vitest";

import {
  type FormSpec,
  allFields,
  isFormField,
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

describe("isFormField", () => {
  it("accepts the four documented types and rejects anything else", () => {
    for (const field of allFields(SPEC)) {
      expect(isFormField(field), field.name).toBe(true);
    }
    expect(isFormField({ name: "x", type: "money", label: "x", required: true })).toBe(false);
    expect(isFormField({ type: "text", label: "x", required: true })).toBe(false);
    expect(isFormField(null)).toBe(false);
  });

  it("accepts a file upload field (spec cowork-run-form-file-upload)", () => {
    expect(
      isFormField({ name: "ct_upload", type: "file", label: "Tệp", required: true }),
    ).toBe(true);
  });
});

describe("validateValues — file upload", () => {
  const fileField = [
    { name: "ct_upload", type: "file" as const, label: "Tệp chứng từ", required: true },
  ];

  it("asks for the file when none is chosen", () => {
    expect(validateValues(fileField, { ct_upload: "" })).toEqual([
      "Thiếu tệp chứng từ.",
    ]);
  });

  it("passes once the uploaded object key is present", () => {
    expect(
      validateValues(fileField, { ct_upload: "tenants/fptshop/uploads/up_1/ct.xlsx" }),
    ).toEqual([]);
  });

  it("treats a file as optional when the server did not require it", () => {
    const optional = [
      { name: "extra", type: "file" as const, label: "Tệp thêm", required: false },
    ];
    expect(validateValues(optional, { extra: "" })).toEqual([]);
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

describe("value_hints (spec run-form-options-datepicker R-2)", () => {
  const withHints = {
    name: "leave_type", type: "enum" as const, label: "Loại phép", required: true,
    values: ["Phép năm", "Phép ốm", "Không lương"],
    value_hints: ["tối đa 12 ngày", null, null],
  };

  it("is optional: a field with or without hints is still a form field", () => {
    expect(isFormField(withHints)).toBe(true);
    const { value_hints: _omitted, ...bare } = withHints;
    expect(isFormField(bare)).toBe(true);
  });

  it("never changes what is submitted: the value stays the bare label", () => {
    expect(validateValues([withHints], { leave_type: "Phép năm" })).toEqual([]);
    expect(validateValues([withHints], { leave_type: "Phép năm · tối đa 12 ngày" })).toEqual([
      "Loại phép không nằm trong danh sách cho phép.",
    ]);
  });
});
