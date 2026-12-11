/** Hợp đồng FE ↔ T-5 của phần sửa trên phiếu (spec access-request-chat-self-service R-10). */
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/http";
import type { Approval } from "@/lib/approvalsApi";
import {
  amendmentFieldErrors, approvalAmendmentsApi, cardLabelsOf, changedAmendments, displayValue, editableInputsOf, isOffSuggested, labelOf,
  withCardLabels,
  type ApprovalEditableField,
} from "@/lib/approvalAmendments";

const FIELDS: ApprovalEditableField[] = [
  { name: "jira_group", type: "text", label: "Group Jira", required: false, value: "bo-longchau",
    suggested: ["bo-longchau", "bo-fptshop"] },
  { name: "space_key", type: "text", label: "Space", required: false, value: null },
];

describe("lib/approvalAmendments", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("đọc ô sửa được ở dòng phiếu hoặc trong payload; phần tử sai hình bị bỏ", () => {
    const top = { approval_id: "a", run_id: "r", step_id: "s", status: "pending",
      editable_inputs: [FIELDS[0], { label: "thiếu name" }, "rác"] } as unknown as Approval;
    expect(editableInputsOf(top).map((f) => f.name)).toEqual(["jira_group"]);
    const inPayload = { approval_id: "a", run_id: "r", step_id: "s", status: "pending",
      payload: { editable_inputs: [FIELDS[1]] } } as Approval;
    expect(editableInputsOf(inPayload).map((f) => f.name)).toEqual(["space_key"]);
    expect(editableInputsOf({ approval_id: "a", run_id: "r", step_id: "s", status: "pending" })).toEqual([]);
  });

  it("chỉ gửi ô đã đổi, giá trị là chuỗi đã cắt khoảng trắng", () => {
    expect(changedAmendments(FIELDS, { jira_group: "bo-longchau", space_key: " TOS " }))
      .toEqual({ space_key: "TOS" });
    expect(changedAmendments(FIELDS, {})).toEqual({});
  });

  it("cờ ngoài danh sách đề xuất chỉ khi quy trình có ứng viên", () => {
    expect(isOffSuggested(FIELDS[0], "bo-ketoan-qa")).toBe(true);
    expect(isOffSuggested(FIELDS[0], "bo-fptshop")).toBe(false);
    expect(isOffSuggested(FIELDS[1], "TOS")).toBe(false);
  });

  it("bóc 422 fields ở gốc hoặc trong detail; lỗi khác ⇒ {}", () => {
    const top = new ApiError(422, "x", JSON.stringify({ fields: { jira_group: "sai" } }));
    const nested = new ApiError(422, "x", JSON.stringify({ detail: { error: "VALIDATION_ERROR", fields: { space_key: "không có" } } }));
    expect(amendmentFieldErrors(top)).toEqual({ jira_group: "sai" });
    expect(amendmentFieldErrors(nested)).toEqual({ space_key: "không có" });
    expect(amendmentFieldErrors(new ApiError(403, "x", "{}"))).toEqual({});
    expect(amendmentFieldErrors(new Error("x"))).toEqual({});
  });

  it("lựa chọn: GET /approvals/{id}/options/{ô}?q=&limit= (mã hoá đường dẫn)", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ items: [] }), { status: 200, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    await approvalAmendmentsApi.options("ap/1", "jira_group", "ketoan");
    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toContain("/approvals/ap%2F1/options/jira_group?q=ketoan&limit=20");
  });
});

describe("lib/approvalAmendments — tên của mã (approval-picker-dropdown R-7)", () => {
  const base = { name: "monitor", type: "text", label: "Monitor", required: true, value: "a.nguyen" };
  const rowOf = (field: unknown) => ({ approval_id: "a", run_id: "r", step_id: "s", status: "pending",
    editable_inputs: [field] }) as unknown as Approval;

  it("editableInputsOf giữ labels đúng hình, bỏ cặp không phải chuỗi, bỏ labels sai hình", () => {
    const ok = editableInputsOf(rowOf({ ...base, labels: { "a.nguyen": "Nguyễn Văn A", "b": 3 } }))[0];
    expect(ok.labels).toEqual({ "a.nguyen": "Nguyễn Văn A" });
    expect(editableInputsOf(rowOf({ ...base, labels: ["x"] }))[0].labels).toBeUndefined();
    expect(editableInputsOf(rowOf({ ...base, labels: { b: 3 } }))[0].labels).toBeUndefined();
    expect(editableInputsOf(rowOf(base))[0].labels).toBeUndefined();
  });

  it("labelOf chỉ trả tên thật: không có, rỗng hoặc bằng mã ⇒ null (không đoán tên từ mã)", () => {
    const labels = { a: "Tên A", b: "  ", c: "c" };
    expect(labelOf(labels, "a")).toBe("Tên A");
    expect(labelOf(labels, "b")).toBeNull();
    expect(labelOf(labels, "c")).toBeNull();
    expect(labelOf(labels, "zz")).toBeNull();
    expect(labelOf(undefined, "a")).toBeNull();
  });

  it("displayValue: «Tên (mã)» khi có tên, «mã» khi không", () => {
    expect(displayValue({ a: "Tên A" }, "a")).toBe("Tên A (a)");
    expect(displayValue({ a: "Tên A" }, "b")).toBe("b");
    expect(displayValue(undefined, "b")).toBe("b");
  });
});

describe("lib/approvalAmendments - tên của mã theo phiếu đang mở (#3081)", () => {
  afterEach(() => vi.unstubAllGlobals());
  const field = (name: string, labels?: Record<string, string>): ApprovalEditableField => (
    { name, type: "text", label: name, required: false, value: "00570", has_options: true, labels });

  it("cardLabelsOf chỉ nhận {ô: {giá trị: tên}} toàn chuỗi", () => {
    expect(cardLabelsOf({ region_2: { "00570": "Miền Trung", x: 3 }, area: ["a"], bad: { y: 1 } }))
      .toEqual({ region_2: { "00570": "Miền Trung" } });
    expect(cardLabelsOf(null)).toEqual({});
    expect(cardLabelsOf([1])).toEqual({});
  });

  it("withCardLabels gộp tên vào đúng ô, ô khác giữ nguyên, không có tên ⇒ cùng mảng", () => {
    const fields = [field("region"), field("region_2")];
    expect(withCardLabels(fields, undefined)).toBe(fields);
    expect(withCardLabels(fields, {})).toBe(fields);
    const out = withCardLabels(fields, { region_2: { "00570": "Miền Trung" } });
    expect(out[0]).toBe(fields[0]);
    expect(out[1].labels).toEqual({ "00570": "Miền Trung" });
  });

  it("labels(): GET /approvals/{id}/labels, đọc khoá labels; thiếu ⇒ {}", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(
      JSON.stringify({ labels: { region_2: { "00570": "Miền Trung" } } }),
      { status: 200, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await approvalAmendmentsApi.labels("ap/1")).toEqual({ region_2: { "00570": "Miền Trung" } });
    expect(String(fetchMock.mock.calls[0][0])).toContain("/approvals/ap%2F1/labels");
    fetchMock.mockResolvedValue(new Response("{}", { status: 200, headers: { "content-type": "application/json" } }));
    expect(await approvalAmendmentsApi.labels("ap/1")).toEqual({});
  });
});
