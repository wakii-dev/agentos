import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BASE } from "@/lib/http";
import {
  faqActionLabel, faqErrorCode, faqErrorMessage, faqOriginKindLabel, faqRemovalCodeLabel,
  faqStatusLabel, gateBlockedOf, kbFaqApi, staleVersionOf,
} from "@/lib/kbFaqApi";

/** Response giả cho `http.call` (chỉ đọc ok/status/headers/json/text). */
function jsonResponse(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    statusText: "OK",
    headers: { get: () => "application/json" },
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

let fetchMock: ReturnType<typeof vi.fn>;

function lastCall(): [string, RequestInit] {
  return fetchMock.mock.calls[fetchMock.mock.calls.length - 1] as unknown as [string, RequestInit];
}

beforeEach(() => {
  fetchMock = vi.fn(async () => jsonResponse({}));
  vi.stubGlobal("fetch", fetchMock);
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
    clear: () => store.clear(),
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("kbFaqApi — R-2 / D-13: không còn đường xoá FAQ", () => {
  it("client không có hàm xoá (route /kb/faq/{id}/delete đã gỡ)", () => {
    expect("deleteFaq" in kbFaqApi).toBe(false);
  });

  it("listFaq truyền đúng `q` (một ô tìm, backend khớp cả mã lẫn chữ — R-25)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ faq: [], actions: [], statuses: [] }));
    await kbFaqApi.listFaq({ q: "4123" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/faq?q=4123`);
    // Không có tham số `?id=` và không có route /kb/faq/search.
    expect(lastCall()[0]).not.toContain("id=");
    expect(lastCall()[0]).not.toContain("/search");
  });
});

describe("kbFaqApi — nhãn từ vựng của server", () => {
  it("nhãn trạng thái `deleted` = Đã xoá", () => {
    expect(faqStatusLabel("deleted")).toBe("Đã xoá");
  });

  it("nhãn thao tác ánh xạ mã → tiếng Việt; mã lạ hiện nguyên trạng", () => {
    expect(faqActionLabel("delete")).toBe("Xoá");
    expect(faqActionLabel("approve")).toBe("Duyệt");
    expect(faqActionLabel("retract")).toBe("Gỡ");
    expect(faqActionLabel("some_new_action")).toBe("some_new_action");
  });
});

describe("kbFaqApi — vòng đời FAQ (spec kb-doc-faq-lifecycle R-7/R-8/R-10b, D-12)", () => {
  const body = (): unknown => JSON.parse(String(lastCall()[1].body));

  it("cancelFaq POST /kb/faq/{id}/cancel {reason_code, note, row_version}", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ id: 12, status: "rejected", cancel_reason_code: "KHAC", row_version: 4 }));
    const row = await kbFaqApi.cancelFaq(12, { reason_code: "KHAC", note: "sai số", row_version: 3 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/faq/12/cancel`);
    expect(lastCall()[1].method).toBe("POST");
    expect(body()).toEqual({ reason_code: "KHAC", note: "sai số", row_version: 3 });
    expect(row.cancel_reason_code).toBe("KHAC");
    await kbFaqApi.cancelFaq(12, { reason_code: "TRUNG_LAP", row_version: 3 });
    expect(body()).toEqual({ reason_code: "TRUNG_LAP", note: "", row_version: 3 });
  });

  it("removeFaq POST /kb/faq/{id}/remove {reason, row_version} ⇒ removal_code", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ id: 12, status: "retracted", removal_code: "GO_LE" }));
    const row = await kbFaqApi.removeFaq(12, { reason: "lỗi thời", row_version: 7 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/faq/12/remove`);
    expect(body()).toEqual({ reason: "lỗi thời", row_version: 7 });
    expect(row.removal_code).toBe("GO_LE");
  });

  it("v2 R-52: listGateLog gửi origin (Huỷ = human, Cổng chặn = system) cùng decision", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ entries: [
      { id: 1, decision: "rejected", origin: "system", department_slug: "hr" },
    ] }));
    const rows = await kbFaqApi.listGateLog({ decision: "rejected", origin: "system" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/gate-log?decision=rejected&origin=system`);
    expect(rows[0]?.origin).toBe("system");
    expect(rows[0]?.department_slug).toBe("hr");
  });

  it("mọi thao tác ghi gửi row_version từ hàng đang xem", async () => {
    await kbFaqApi.patchFaq(1, { answer: "a", row_version: 2 });
    expect(body()).toEqual({ answer: "a", row_version: 2 });
    await kbFaqApi.retractFaq(1, "r", 2);
    expect(body()).toEqual({ reason: "r", row_version: 2 });
    await kbFaqApi.restoreFaq(1, 2);
    expect(body()).toEqual({ row_version: 2 });
    await kbFaqApi.acknowledgeFaq(1, 2);
    expect(body()).toEqual({ row_version: 2 });
    await kbFaqApi.requestChanges(1, "n", 2);
    expect(body()).toEqual({ note: "n", row_version: 2 });
    await kbFaqApi.submitFaq(1, 2);
    expect(lastCall()[0]).toBe(`${BASE}/kb/approval/faq/1/submit`);
    expect(body()).toEqual({ row_version: 2 });
    await kbFaqApi.rejectFaq(1, "", { reason_code: "THIEU_Y", row_version: 2 });
    expect(body()).toEqual({ reason: "", reason_code: "THIEU_Y", row_version: 2 });
    await kbFaqApi.approveDocument(9, { stage: "lead-review", row_versions: { 1: 2, 5: 3 } });
    expect(body()).toEqual({ stage: "lead-review", note: "", row_versions: { 1: 2, 5: 3 } });
  });

  it("approveFaq gửi row_version + vượt cổng (R-10b) khi được phép", async () => {
    await kbFaqApi.approveFaq(4, "", 6, { override_gate: true, override_reason: "đã đối chiếu" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/approval/faq/4/approve`);
    expect(body()).toEqual({ note: "", override_gate: true, override_reason: "đã đối chiếu", row_version: 6 });
    await kbFaqApi.approveFaq(4, undefined, 7);
    expect(body()).toEqual({ note: "", row_version: 7 });
  });

  it("createFaq trả warnings[] (gợi ý trùng, không chặn)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      id: 30, status: "candidate", origin_kind: "MANUAL_AUTHOR",
      warnings: [{ code: "NEAR_DUPLICATE", faq_id: 8, message_vi: "Nghi trùng ý với FAQ #8" }],
    }));
    const row = await kbFaqApi.createFaq({ question: "q", answer: "a", source_document_id: 1 });
    expect(row.origin_kind).toBe("MANUAL_AUTHOR");
    expect(row.warnings?.[0].code).toBe("NEAR_DUPLICATE");
  });

  it("422 GATE_BLOCKED ⇒ gateBlockedOf; mã lạ khác ⇒ null", async () => {
    const detail = {
      error: "GATE_BLOCKED", code: "GATE_BLOCKED", reason: "claim_not_in_source",
      mismatch: "số 12 không có trong mục", message_vi: "số 12 không có trong mục",
    };
    fetchMock.mockResolvedValue({
      ok: false, status: 422, statusText: "Unprocessable", headers: { get: () => "application/json" },
      text: async () => JSON.stringify({ detail }),
    } as unknown as Response);
    const err = await kbFaqApi.approveFaq(4, "", 6).catch((e) => e);
    expect(gateBlockedOf(err)).toEqual(detail);
    expect(staleVersionOf(err)).toBeNull();
    expect(faqErrorCode(err)).toBe("GATE_BLOCKED");
  });

  it("mã lỗi vòng đời có câu tiếng Việt dự phòng khi thiếu message_vi", async () => {
    fetchMock.mockResolvedValue({
      ok: false, status: 409, statusText: "Conflict", headers: { get: () => "application/json" },
      text: async () => JSON.stringify({ detail: { error: "FAQ_TERMINAL" } }),
    } as unknown as Response);
    const err = await kbFaqApi.removeFaq(1, { reason: "x", row_version: 1 }).catch((e) => e);
    expect(faqErrorMessage(err)).toBe("FAQ đã huỷ hoặc đã gỡ — không thao tác thêm được.");
  });

  it("nhãn thao tác + nguồn sinh + mã gỡ", () => {
    expect(faqActionLabel("cancel")).toBe("Huỷ");
    expect(faqActionLabel("remove")).toBe("Gỡ");
    expect(faqOriginKindLabel("MANUAL_LEAD")).toBe("Trưởng bộ phận thêm");
    expect(faqRemovalCodeLabel("CASCADE_HET_HL")).toBe("Văn bản hết hiệu lực");
    expect(faqRemovalCodeLabel("NEW_CODE")).toBe("NEW_CODE");
  });
});
