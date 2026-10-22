import { describe, expect, it } from "vitest";
import {
  dateFormatOf, errorsByIndex, normalizeExpectations, paramFromStep, toSchemaPayload,
} from "@/components/recording/paramSchemaModel";
import type { RecordingParam, StoredStep } from "@/lib/recordingStepsApi";

const fill = (seq: number, value: string): StoredStep => ({ seq, action: "input", value, description_auto: `Nhập ô ${seq}` });

describe("paramFromStep", () => {
  it("bước ngày ⇒ date + định dạng theo dấu phân cách; hai ngày ⇒ date_from/date_to mặc định tháng trước (Q2)", () => {
    const first = paramFromStep(fill(7, "01/10/2026"), []);
    expect(first).toMatchObject({
      key: "date_from", type: "date", format: "dd/MM/yyyy", mode: "relative",
      default: { relative: "M-1:SOM" }, bind: { step_seq: 7, field: "value" },
    });
    const second = paramFromStep(fill(9, "31-10-2026"), [first]);
    expect(second).toMatchObject({ key: "date_to", format: "dd-MM-yyyy", default: { relative: "M-1:EOM" }, bind: { step_seq: 9 } });
  });

  it("bind giữ seq GỐC của bước (không theo vị trí) và url cho bước mở trang", () => {
    const nav = paramFromStep({ seq: 42, action: "navigate", url: "https://x.example/r?id=1" }, []);
    expect(nav.bind).toEqual({ step_seq: 42, field: "url" });
    expect(nav.type).toBe("text");
    expect(nav.default).toBe("https://x.example/r?id=1");
  });

  it("khoá không trùng khoá đã có", () => {
    const a = paramFromStep(fill(3, "HN"), []);
    const b = paramFromStep(fill(3, "HN"), [a]);
    expect([a.key, b.key]).toEqual(["param_3", "param_3_2"]);
  });

  it("định dạng ngày suy từ hình dạng giá trị, không phải từ tên", () => {
    expect(dateFormatOf("2026-10-01")).toBe("yyyy-MM-dd");
    expect(dateFormatOf("Hà Nội")).toBeNull();
  });
});

describe("toSchemaPayload — hợp đồng đóng RecordingParam", () => {
  const base: RecordingParam = {
    key: " n ", label: " Số ", type: "integer", mode: "runtime", required: true, format: "dd/MM/yyyy",
    enum_values: ["x"], default: "5", min: 1, max: 9, bind: { step_seq: 1, field: "value" }, check: null,
  };

  it("mặc định đổi về đúng kiểu; field không áp dụng ⇒ null; không thừa field", () => {
    const out = toSchemaPayload([base], null).params[0];
    expect(out).toEqual({
      key: "n", label: "Số", type: "integer", mode: "runtime", required: true, format: null, enum_values: null,
      default: 5, min: 1, max: 9, bind: { step_seq: 1, field: "value" }, check: null,
    });
  });

  it("iterate không mang mặc định; enum lọc giá trị rỗng; boolean ra boolean", () => {
    const [it1, en, bo] = toSchemaPayload([
      { ...base, type: "text", mode: "iterate", default: "x" },
      { ...base, type: "enum", enum_values: [" HN ", "", "DN"], default: "HN" },
      { ...base, type: "boolean", default: "true" },
    ], null).params;
    expect(it1.default).toBeNull();
    expect(en.enum_values).toEqual(["HN", "DN"]);
    expect(bo.default).toBe(true);
  });

  it("kỳ vọng rỗng ⇒ null; cột trống bị bỏ", () => {
    expect(normalizeExpectations({ required_columns: ["  "], row_range: { min: null, max: null } })).toBeNull();
    expect(normalizeExpectations({ file_kind: "xlsx", required_columns: ["MST", " "] })).toEqual({
      file_kind: "xlsx", required_columns: ["MST"], row_range: null, account_check: false,
    });
  });
});

describe("errorsByIndex", () => {
  it("lỗi server theo loc params[i] hoặc theo key; lỗi form theo vị trí", () => {
    const params = [{ key: "a" }, { key: "b" }] as RecordingParam[];
    const map = errorsByIndex(params, [{ index: 0, message: "form" }], [
      { loc: ["body", "params", 1, "default"], msg: "m1", reason: "enum" },
      { loc: ["body"], msg: "m2", key: "a", reason: "type" },
    ], (r) => `L:${r}`);
    expect(map.get(0)).toEqual(["form", "L:type (m2)"]);
    expect(map.get(1)).toEqual(["L:enum (m1)"]);
  });
});
