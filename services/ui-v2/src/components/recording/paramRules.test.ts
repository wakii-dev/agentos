import { describe, expect, it } from "vitest";
import { checkParamValue, schemaIssues } from "@/components/recording/paramRules";
import type { RecordingParam } from "@/lib/recordingStepsApi";

function param(over: Partial<RecordingParam> = {}): RecordingParam {
  return {
    key: "p", label: "P", type: "text", mode: "runtime", required: true, format: null, enum_values: null,
    default: null, min: null, max: null, bind: { step_seq: 3, field: "value" }, check: null, ...over,
  };
}

describe("checkParamValue — phản chiếu _coerce của server", () => {
  it("ô trống: lỗi required khi bắt buộc, null khi không", () => {
    expect(checkParamValue({ type: "text", required: true }, "  ")).toMatchObject({ ok: false, reason: "required" });
    expect(checkParamValue({ type: "text", required: false }, "")).toEqual({ ok: true, value: null });
  });

  it("integer từ chối số thập phân; number nhận số thực; min/max có tên", () => {
    expect(checkParamValue({ type: "integer" }, "1.5")).toMatchObject({ ok: false, reason: "type" });
    expect(checkParamValue({ type: "integer" }, "42")).toEqual({ ok: true, value: 42 });
    expect(checkParamValue({ type: "number" }, "2.5")).toEqual({ ok: true, value: 2.5 });
    expect(checkParamValue({ type: "number" }, "abc")).toMatchObject({ ok: false, reason: "type" });
    expect(checkParamValue({ type: "number", min: 0, max: 10 }, "11")).toMatchObject({ ok: false, reason: "max" });
    expect(checkParamValue({ type: "integer", min: 1 }, "0")).toMatchObject({ ok: false, reason: "min" });
  });

  it("date nhận ISO hợp lệ theo lịch, từ chối 31/02 và dạng dd/MM", () => {
    expect(checkParamValue({ type: "date" }, "2026-10-01")).toEqual({ ok: true, value: "2026-10-01" });
    expect(checkParamValue({ type: "date" }, "2026-02-31")).toMatchObject({ ok: false, reason: "format" });
    expect(checkParamValue({ type: "date" }, "01/10/2026")).toMatchObject({ ok: false, reason: "format" });
  });

  it("datetime thêm giây khi picker không có giây", () => {
    expect(checkParamValue({ type: "datetime" }, "2026-10-01T08:30")).toEqual({ ok: true, value: "2026-10-01T08:30:00" });
    expect(checkParamValue({ type: "datetime" }, "2026-10-01T25:00")).toMatchObject({ ok: false });
  });

  it("enum ngoài danh sách bị từ chối; boolean ra boolean", () => {
    expect(checkParamValue({ type: "enum", enum_values: ["HN", "DN"] }, "HCM")).toMatchObject({ ok: false, reason: "enum" });
    expect(checkParamValue({ type: "enum", enum_values: ["HN", "DN"] }, "DN")).toEqual({ ok: true, value: "DN" });
    expect(checkParamValue({ type: "boolean" }, true)).toEqual({ ok: true, value: true });
    expect(checkParamValue({ type: "boolean" }, "false")).toEqual({ ok: true, value: false });
  });

  it("text: quá 512 ký tự hoặc có ký tự điều khiển bị từ chối", () => {
    expect(checkParamValue({ type: "text" }, "a".repeat(513))).toMatchObject({ ok: false, reason: "max" });
    expect(checkParamValue({ type: "text" }, "a\u0001b")).toMatchObject({ ok: false, reason: "format" });
  });
});

describe("schemaIssues — luật validate_schema mà form có thể sai", () => {
  it("khoá sai dạng / trùng khoá / enum rỗng", () => {
    const issues = schemaIssues([
      param({ key: "1bad" }),
      param({ key: "dup" }), param({ key: "dup" }),
      param({ key: "e", type: "enum", enum_values: [" "] }),
    ]);
    expect(issues.map((i) => [i.index, i.reason])).toEqual([[0, "format"], [2, "duplicate"], [3, "enum"]]);
  });

  it("tham số không gắn bước nào và không kiểm gì bị chặn (server: 'would do nothing')", () => {
    expect(schemaIssues([param({ bind: null, check: null })]).map((i) => i.reason)).toContain("bind");
  });

  it("relative chỉ cho ngày, cần mốc; iterate không có mặc định; fixed cần giá trị", () => {
    expect(schemaIssues([param({ mode: "relative", type: "text", default: { relative: "M-1:SOM" } })])[0].reason).toBe("relative");
    expect(schemaIssues([param({ mode: "relative", type: "date", default: null })])[0].reason).toBe("relative");
    expect(schemaIssues([param({ mode: "relative", type: "date", default: { relative: "M-1:SOM" } })])).toEqual([]);
    expect(schemaIssues([param({ mode: "iterate", default: "x" })])[0].reason).toBe("type");
    expect(schemaIssues([param({ mode: "fixed", default: null })])[0].reason).toBe("required");
  });

  it("mặc định sai kiểu bị báo kèm lý do", () => {
    const [issue] = schemaIssues([param({ type: "integer", default: "x" })]);
    expect(issue.reason).toBe("type");
    expect(issue.message).toMatch(/Giá trị mặc định/);
  });
});
