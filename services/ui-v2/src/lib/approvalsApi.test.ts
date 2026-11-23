import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  REASON_NOTE_MIN,
  approvalErrorMessage,
  approvalStatusLabel,
  approvalsApi,
  egressBindingsOf,
  humanTasksApi,
  isQuorumPending,
  isSelfApprovalError,
  quorumRemaining,
  shortContentHash,
  taskErrorMessage,
  taskTypeLabel,
} from "@/lib/approvalsApi";
// `BASE` = `/bff/api` (T-36, ADR-0068). Lấy từ http.ts để test nói về ĐƯỜNG DẪN
// của approvalsApi, không về base của tầng dưới.
import { ApiError, BASE } from "@/lib/http";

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
  // jsdom ở bản vitest/node hiện tại không cấp `localStorage` (TD-0336) — `http.call`
  // đọc nó cho Accept-Language.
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

describe("approvalsApi — đường dẫn & method khớp backend", () => {
  it("list: không trạng thái ⇒ không querystring; có trạng thái ⇒ ?status=", async () => {
    const rows = [{ approval_id: "ap_1", run_id: "run_1", step_id: "finance_approval", status: "pending" }];
    fetchMock.mockResolvedValue(jsonResponse(rows));

    await expect(approvalsApi.list()).resolves.toEqual(rows);
    expect(lastCall()[0]).toBe(`${BASE}/approvals`);

    await approvalsApi.list("pending");
    expect(lastCall()[0]).toBe(`${BASE}/approvals?status=pending`);
  });

  it("list: sort chỉ vào querystring khi truyền (badge / ChatApprovalCard không gửi sort)", async () => {
    fetchMock.mockResolvedValue(jsonResponse([]));

    await approvalsApi.list("approved", undefined, "oldest");
    expect(lastCall()[0]).toBe(`${BASE}/approvals?status=approved&sort=oldest`);

    await approvalsApi.list("pending");
    expect(lastCall()[0]).not.toContain("sort=");
  });

  it("decide: POST /approvals/{id}/decide với ghi chú snake_case, không nhóm lý do (ADR-0104)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ approval_id: "ap_1", status: "approved", terminal: true }));
    await approvalsApi.decide("ap_1", {
      status: "approved",
      reason_note: "Khớp quy định nội bộ 2026",
    });
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/approvals/ap_1/decide`);
    expect(init.method).toBe("POST");
    // Giữ nguyên snake_case — api layer KHÔNG được camelCase hoá (backend là Pydantic).
    expect(init.body).toBe(
      JSON.stringify({
        status: "approved",
        reason_note: "Khớp quy định nội bộ 2026",
      }),
    );
  });

  it("decide: id được encode nên id lạ không phá đường dẫn", async () => {
    fetchMock.mockResolvedValue(jsonResponse({}));
    await approvalsApi.decide("ap/1 2", { status: "rejected" });
    expect(lastCall()[0]).toBe(`${BASE}/approvals/ap%2F1%202/decide`);
  });

  it("human task: GET /tasks/pending và POST /tasks/{id}/complete bọc response_data", async () => {
    fetchMock.mockResolvedValue(jsonResponse([{ id: "t_1", title: "Nhập OTP" }]));
    await expect(humanTasksApi.listPending()).resolves.toEqual([{ id: "t_1", title: "Nhập OTP" }]);
    expect(lastCall()[0]).toBe(`${BASE}/tasks/pending`);

    fetchMock.mockResolvedValue(jsonResponse({ ok: true, task_id: "t_1" }));
    await humanTasksApi.complete("t_1", { otp: "123456" });
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/tasks/t_1/complete`);
    expect(init.method).toBe("POST");
    expect(init.body).toBe(JSON.stringify({ response_data: { otp: "123456" } }));
  });
});

describe("approvalsApi.releaseScanBlock — «Cho quét lại» (spec approvals-rejected-block-failed-runs R-2)", () => {
  it("POST /approvals/{id}/scan-block/release; có ghi chú ⇒ gửi {note} đã trim", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ status: "released", released_by: "lead", released_at: "2026-11-20T10:00:00Z" }));
    await expect(approvalsApi.releaseScanBlock("ap 1", "  đã kiểm tra  ")).resolves.toMatchObject({ status: "released" });
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/approvals/ap%201/scan-block/release`);
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({ note: "đã kiểm tra" });
  });

  it("không ghi chú hoặc chỉ khoảng trắng ⇒ thân {} (không gửi note rỗng)", async () => {
    await approvalsApi.releaseScanBlock("ap_1");
    expect(JSON.parse(String(lastCall()[1].body))).toEqual({});
    await approvalsApi.releaseScanBlock("ap_1", "   ");
    expect(JSON.parse(String(lastCall()[1].body))).toEqual({});
  });
});

describe("quorum — phân biệt hai hình dạng trả về của decide", () => {
  it("chưa đủ người duyệt ⇒ pending + còn thiếu đúng số người", () => {
    const partial = { approval_id: "ap_1", status: "pending", approvals: 1, required: 3 };
    expect(isQuorumPending(partial)).toBe(true);
    expect(quorumRemaining(partial)).toBe(2);
  });

  it("đã terminal ⇒ không phải pending", () => {
    expect(isQuorumPending({ approval_id: "ap_1", status: "approved", terminal: true })).toBe(false);
  });

  it("thiếu field quorum ⇒ coi như 1 người, không âm", () => {
    expect(quorumRemaining({ status: "pending" })).toBe(1);
    expect(quorumRemaining({ status: "pending", approvals: 5, required: 2 })).toBe(0);
  });
});

describe("lỗi 403 tự duyệt việc của mình (TD-0465)", () => {
  /** Thân lỗi thật của backend: RFC 9457 + extension `reason` (error_handlers.build_problem_dict). */
  const SELF_APPROVAL_BODY = JSON.stringify({
    type: "https://agentos/problems/approval-self-decision",
    title: "Không thể tự duyệt việc của chính mình",
    status: 403,
    detail: "Bạn là người tạo yêu cầu này nên không thể tự duyệt.",
    code: "APPROVAL_SELF_DECISION",
    category: "permission",
    resolution: { detail: "Nhờ người duyệt khác trong đơn vị xử lý phiếu này." },
    retryable: false,
    reason: "self_approval_forbidden",
  });

  it("nhận ra lỗi và hiện NGUYÊN lời backend (detail + cách xử lý)", () => {
    const err = new ApiError(403, "Forbidden", SELF_APPROVAL_BODY);
    expect(isSelfApprovalError(err)).toBe(true);
    const msg = approvalErrorMessage(err);
    expect(msg).toContain("không thể tự duyệt");
    expect(msg).toContain("Nhờ người duyệt khác");
  });

  it("thân lỗi chỉ có extension `reason` (thiếu `code`) vẫn nhận ra, dùng câu của FE", () => {
    const err = new ApiError(403, "Forbidden", JSON.stringify({ reason: "self_approval_forbidden" }));
    expect(isSelfApprovalError(err)).toBe(true);
    expect(approvalErrorMessage(err)).toContain("không thể tự duyệt");
  });

  it("403 khác (cross-tenant legacy) KHÔNG bị nhận là tự duyệt và không rò chữ nội bộ", () => {
    // Legacy `HTTPException(403, {"error": "FORBIDDEN", "message": "run belongs to another user"})`.
    const err = new ApiError(403, "Forbidden", JSON.stringify({ detail: { error: "FORBIDDEN", message: "run belongs to another user" } }));
    expect(isSelfApprovalError(err)).toBe(false);
    const msg = approvalErrorMessage(err);
    expect(msg).toContain("approvals.decide");
    expect(msg).not.toContain("belongs to another user");
  });

  it("403 legacy có detail tiếng Anh dạng chuỗi cũng không bị hiện ra cho người dùng", () => {
    const err = new ApiError(403, "Forbidden", JSON.stringify({ detail: "forbidden" }));
    expect(approvalErrorMessage(err)).not.toContain("forbidden");
  });

  it("404 / 503 / lỗi mạng đều có câu tiếng Việt riêng", () => {
    expect(approvalErrorMessage(new ApiError(404, "Not Found", JSON.stringify({ detail: "approval not found" })))).toContain(
      "Không tìm thấy phiếu duyệt",
    );
    expect(
      approvalErrorMessage(
        new ApiError(503, "Service Unavailable", JSON.stringify({ detail: { error: "SIGNAL_QUEUED", message: "queued for retry" } })),
      ),
    ).toContain("xếp hàng gửi lại");
    expect(approvalErrorMessage(new Error("offline"))).toContain("vui lòng thử lại");
  });

  it("thân lỗi không phải JSON không làm hàm nổ", () => {
    expect(() => approvalErrorMessage(new ApiError(500, "Server Error", "<html>502</html>"))).not.toThrow();
    expect(isSelfApprovalError(new ApiError(403, "Forbidden", "not json"))).toBe(false);
  });
});

describe("nhãn tiếng Việt", () => {
  it("trạng thái phiếu dùng semantic token, trạng thái lạ hiện nguyên key", () => {
    expect(approvalStatusLabel("pending").text).toBe("Chờ duyệt");
    expect(approvalStatusLabel("approved").cls).toContain("status-ok");
    expect(approvalStatusLabel("rejected").cls).toContain("status-err");
    expect(approvalStatusLabel("cancelled").text).toBe("Đã huỷ");
    expect(approvalStatusLabel("weird").text).toBe("weird");
    expect(approvalStatusLabel(null).text).toBe("—");
  });

  it("loại việc lạ hiện nguyên key (không bịa nghĩa)", () => {
    expect(taskTypeLabel("otp")).toBe("Nhập mã OTP");
    expect(taskTypeLabel("brand_new_type")).toBe("brand_new_type");
    expect(taskTypeLabel(null)).toBe("—");
  });

  it("ngưỡng ghi chú khi Từ chối giữ như v2 (ADR-0104)", () => {
    expect(REASON_NOTE_MIN).toBe(10);
  });

  it("lỗi hoàn thành việc: 400 nói rõ việc đã bị người khác xử lý", () => {
    expect(taskErrorMessage(new ApiError(400, "Bad Request", JSON.stringify({ detail: "task is not pending" })))).toContain(
      "không còn ở trạng thái chờ",
    );
    expect(taskErrorMessage(new ApiError(404, "Not Found", "{}"))).toContain("Không tìm thấy việc");
  });
});

describe("egressBindingsOf (R-6/R-7)", () => {
  const base = { approval_id: "a", run_id: "r", step_id: "s", status: "pending" };

  it("bỏ phần tử sai hình dạng và giữ phần tử hợp lệ", () => {
    const out = egressBindingsOf({
      ...base,
      payload: {
        egress_bindings: [
          null,
          "x",
          { step_id: "s1", tool: "post" },
          { step_id: "s2", server: "SAMPLE-social", tool: "post", content_hash: "h", external_content: false,
            audience: "weird", arguments: ["not", "object"] },
        ],
      },
    });
    expect(out).toHaveLength(1);
    expect(out[0]).toMatchObject({ server: "SAMPLE-social", external_content: false });
    expect(out[0].audience).toBeUndefined();
    expect(out[0].arguments).toBeUndefined();
  });

  it("external_content lạ/vắng ⇒ coi là true (fail-closed: thà cảnh báo thừa)", () => {
    const out = egressBindingsOf({
      ...base,
      payload: { egress_bindings: [{ step_id: "s", server: "S", tool: "t", content_hash: "h" }] },
    });
    expect(out[0].external_content).toBe(true);
  });

  it("phiếu không có payload ⇒ mảng rỗng", () => {
    expect(egressBindingsOf({ ...base, payload: null })).toEqual([]);
    expect(egressBindingsOf(null)).toEqual([]);
  });

  it("shortContentHash lấy 12 ký tự đầu", () => {
    expect(shortContentHash("0123456789abcdef")).toBe("0123456789ab");
  });
});
