import { describe, expect, it } from "vitest";
import type { WorkflowInput } from "@/lib/types";
import {
  fieldErrorsFromCoded, fieldHint, initialValues, prefillFromRun, rerunPayload, typedRunPayload, type FieldChoices,
} from "@/components/runs/runFormModel";
import { todayIso } from "@/components/datePickerModel";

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

describe("initialValues — ô ngày có mốc tương đối (#1847)", () => {
  const date = (rel: string): WorkflowInput => ({ name: "run_date", type: "date", required: true, default: { relative: rel } });

  it("D điền sẵn hôm nay; D-1 / D+2 tính theo hôm nay, kể cả qua tháng/năm", () => {
    expect(initialValues([date("D")], "2026-11-05")).toEqual({ run_date: "2026-11-05" });
    expect(initialValues([date("D0")], "2026-11-05")).toEqual({ run_date: "2026-11-05" });
    expect(initialValues([date("D-1")], "2027-01-01")).toEqual({ run_date: "2026-12-31" });
    expect(initialValues([date("D+2")], "2028-02-28")).toEqual({ run_date: "2028-03-01" });
  });

  it("mốc tháng/tuần/có neo hoặc ô không phải ngày: không điền sẵn (server tính lúc chạy)", () => {
    expect(initialValues([date("M-1:SOM"), date("W-1:SOW")], "2026-11-05")).toEqual({});
    const text: WorkflowInput = { name: "note", type: "string", default: { relative: "D" } };
    expect(initialValues([text], "2026-11-05")).toEqual({});
  });

  it("ô bắt buộc có mốc D điền sẵn: xoá trống thì form báo lỗi, không gửi lượt thiếu ngày", () => {
    const { errors, payload } = typedRunPayload([date("D")], { run_date: "" }, {}, noFile);
    expect(Object.keys(errors)).toEqual(["run_date"]);
    expect(payload).toEqual({});
    const month = typedRunPayload([date("M-1:SOM")], { run_date: "" }, {}, noFile);
    expect(month.errors).toEqual({}); // mốc server tự tính: để trống vẫn được
  });

  it("gợi ý «Để trống = …» chỉ cho mốc server tính, không cho mốc D đã điền sẵn", () => {
    expect(fieldHint(date("D"))).toBeUndefined();
    expect(fieldHint(date("M-1:SOM"))).toContain("tính lúc chạy");
  });

  it("mặc định cố định giữ như cũ; không truyền ngày thì dùng hôm nay của máy", () => {
    const fixed: WorkflowInput = { name: "d", type: "date", default: "2026-01-02" };
    expect(initialValues([fixed])).toEqual({ d: "2026-01-02" });
    expect(initialValues([date("D")]).run_date).toBe(todayIso());
  });
});

describe("prefillFromRun / rerunPayload / fieldErrorsFromCoded (spec run-rerun)", () => {
  const isFile = (i: WorkflowInput) => (i.type ?? "").startsWith("file");
  const isMulti = (i: WorkflowInput) => (i.type ?? "").endsWith("[]");
  const DEFS: WorkflowInput[] = [
    { name: "f", type: "file" }, { name: "fs", type: "file[]" }, { name: "on", type: "boolean" },
    { name: "n", type: "number" }, { name: "tags", type: "array" }, { name: "obj", type: "object" },
    { name: "keep", type: "text", default: "mặc định" },
  ];
  const SOURCE = {
    workflow_id: "wf", has_clock: true, dropped_inputs: [],
    inputs: { on: true, n: 3, tags: ["A", "B"], obj: { a: 1 }, stray: "x" },
    files: { f: [{ key: "k1", filename: "a.xlsx" }, { key: "k2", filename: "b.xlsx" }], fs: [{ key: "k3", filename: "c.csv" }] },
  };

  it("chỉ ô đang hiện; kiểu ô form; ô không có giá trị cũ giữ mặc định; ô tệp một/nhiều", () => {
    const out = prefillFromRun(DEFS, SOURCE, isFile, isMulti);
    expect(out.values).toEqual({ on: true, n: "3", tags: "A, B", obj: '{"a":1}', keep: "mặc định" });
    expect(out.uploads).toEqual({ f: "k1", fs: ["k3"] });
    expect(out.fileNames).toEqual({ f: ["a.xlsx"], fs: ["c.csv"] });
  });

  it("rerunPayload: giá trị đã lưu + khoá tệp theo định nghĩa (một tệp = chuỗi, nhiều = mảng)", () => {
    expect(rerunPayload(SOURCE, DEFS, isMulti)).toEqual({
      on: true, n: 3, tags: ["A", "B"], obj: { a: 1 }, stray: "x", f: "k1", fs: ["k3"],
    });
  });

  it("file_missing ⇒ câu riêng dưới ô; ô lạ bị bỏ", () => {
    const errors = fieldErrorsFromCoded([
      { loc: ["body", "inputs", "f"], msg: "raw", type: "param_invalid", key: "f", reason: "file_missing" },
      { loc: ["body", "inputs", "ghost"], msg: "raw", type: "param_invalid", reason: "required" },
    ], DEFS);
    expect(errors).toEqual({ f: "Tệp của ca trước không còn — chọn lại tệp." });
  });
});
