import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  AUDIT_PAGE_SIZE_MAX,
  KNOWN_EVENT_TYPES,
  SEVERITY_DOT,
  auditApi,
  auditErrorMessage,
  auditEventLabel,
  auditEventSeverity,
  payloadSentence,
  sortedEventLabels,
  summarizePayload,
} from "@/lib/auditApi";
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

function lastUrl(): string {
  return fetchMock.mock.calls[fetchMock.mock.calls.length - 1]![0] as string;
}

beforeEach(() => {
  fetchMock = vi.fn(async () => jsonResponse({ items: [], page: 1, page_size: 20, total: 0 }));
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

describe("auditApi — đường dẫn & envelope khớp backend", () => {
  it("list: trả envelope {items,page,page_size,total}", async () => {
    const page = {
      items: [{ id: 7, event_type: "run.created", created_at: "2026-10-16T08:00:00Z", actor: "finance.lead" }],
      page: 1,
      page_size: 50,
      total: 123,
    };
    fetchMock.mockResolvedValue(jsonResponse(page));
    await expect(auditApi.list({ page: 1, page_size: 50 })).resolves.toEqual(page);
    expect(lastUrl()).toBe(`${BASE}/audit?page=1&page_size=50`);
  });

  it("list: không tham số ⇒ không querystring (backend tự default page=1,size=20)", async () => {
    await auditApi.list();
    expect(lastUrl()).toBe(`${BASE}/audit`);
  });

  it("list: run_id là bộ lọc SERVER-side nên đi trên querystring", async () => {
    await auditApi.list({ run_id: "run_42", page: 2, page_size: 50 });
    expect(lastUrl()).toBe(`${BASE}/audit?run_id=run_42&page=2&page_size=50`);
  });

  it("dùng phân trang offset của chính endpoint này (page/page_size), không cursor", async () => {
    await auditApi.list({ page: 3 });
    expect(lastUrl()).toContain("page=3");
    expect(lastUrl()).not.toContain("cursor");
    // Trần của backend: Query(20, ge=1, le=200).
    expect(AUDIT_PAGE_SIZE_MAX).toBe(200);
  });
});

describe("nhãn + mức độ sự kiện", () => {
  it("loại đã biết có nhãn tiếng Việt và mức độ đúng chiều", () => {
    expect(auditEventLabel("approval.requested")).toBe("Xin duyệt");
    expect(auditEventSeverity("run.failed")).toBe("err");
    expect(auditEventSeverity("run.cancelled")).toBe("warn");
    expect(auditEventSeverity("login")).toBe("ok");
    expect(auditEventSeverity("rbac.deny")).toBe("err");
  });

  it("loại CHƯA biết hiện câu trung tính (không in khoá máy), mức độ mặc định ok", () => {
    expect(auditEventLabel("something.new")).toBe("Sự kiện khác");
    expect(auditEventSeverity("something.new")).toBe("ok");
  });

  it("sự kiện đối soát của ca làm có nhãn dịch được", () => {
    expect(auditEventLabel("reconciliation_projection.ready")).toBe("Đã lưu kết quả đối soát");
    expect(auditEventSeverity("reconciliation_projection.degraded")).toBe("warn");
  });

  it("nhãn của bộ lọc là duy nhất dù nhiều loại sự kiện dùng chung một nhãn", () => {
    const labels = sortedEventLabels();
    expect(new Set(labels).size).toBe(labels.length);
    expect(labels.length).toBeLessThan(KNOWN_EVENT_TYPES.length); // run.completed ⇄ run.succeeded …
    expect(labels).toContain("Ca làm hoàn thành");
  });

  it("danh sách lọc không rỗng và mọi loại trong đó đều có nhãn khác chính nó", () => {
    expect(KNOWN_EVENT_TYPES.length).toBeGreaterThan(10);
    for (const t of KNOWN_EVENT_TYPES) expect(auditEventLabel(t)).not.toBe(t);
  });

  it("mức độ chỉ map sang semantic token (rules §3.7: cấm raw palette)", () => {
    for (const cls of Object.values(SEVERITY_DOT)) {
      expect(cls).toMatch(/^bg-status-(ok|warn|err)$/);
    }
  });
});

describe("summarizePayload", () => {
  it("bỏ khoá truy vết, giữ tối đa 4 cặp, JSON hoá giá trị lồng", () => {
    const line = summarizePayload({
      request_id: "r-1",
      client_ip: "10.0.0.1",
      user_agent: "curl",
      trace_id: "t-1",
      approval_id: "ap_1",
      approvals: 1,
      required: 2,
      nested: { a: 1 },
      fifth: "bị cắt",
    });
    expect(line).not.toContain("request_id");
    expect(line).not.toContain("client_ip");
    expect(line).not.toContain("trace_id");
    expect(line).toContain("approval_id=ap_1");
    expect(line).toContain('nested={"a":1}');
    expect(line).not.toContain("fifth");
    expect(line.split(" · ")).toHaveLength(4);
  });

  it("payload rỗng/null ⇒ chuỗi rỗng; null bên trong không thành '[object Object]'", () => {
    expect(summarizePayload(null)).toBe("");
    expect(summarizePayload(undefined)).toBe("");
    expect(summarizePayload({})).toBe("");
    expect(summarizePayload({ comment: null })).toBe("comment=null");
  });
});

describe("vòng đời ca làm v3 + câu của sự kiện (R-13)", () => {
  it("các loại sự kiện của một ca làm v3 có nhãn tiếng Việt, không hiện chuỗi máy", () => {
    for (const t of ["run.succeeded", "run.awaiting_login", "run.login_resolved", "run.degraded",
      "run_result", "step.started", "step.succeeded", "step.failed", "tool.call.succeeded",
      "tool.call.failed", "approval.created", "run.awaiting_approval", "run.running"]) {
      expect(auditEventLabel(t), t).not.toBe(t);
    }
    expect(auditEventSeverity("step.failed")).toBe("err");
    expect(auditEventSeverity("run.awaiting_login")).toBe("warn");
  });

  it("`error` là chữ ⇒ câu nguyên văn, bỏ tiền tố máy `[?:fetch]`", () => {
    const sentence = "Anh/chị finance.lead chưa đăng ký PAT Jira.";
    expect(payloadSentence({ error: `[?:fetch] ${sentence}`, step_id: "s01" })).toBe(sentence);
    expect(payloadSentence({ error: null, step_id: "s01" })).toBe("");
    expect(payloadSentence(null)).toBe("");
  });

  it("`narrative_status` là trạng thái nội bộ — không hiện trong dòng payload", () => {
    expect(summarizePayload({ narrative_status: "none" })).toBe("");
  });
});

describe("auditErrorMessage", () => {
  it("403 nói rõ thiếu quyền audit.read", () => {
    expect(auditErrorMessage(new ApiError(403, "Forbidden", "{}"))).toContain("audit.read");
  });

  it("lỗi khác có câu chung", () => {
    expect(auditErrorMessage(new Error("offline"))).toContain("Không tải được nhật ký");
  });
});
