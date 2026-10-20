import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CONVERSATION_PAGE_SIZE, MESSAGE_PAGE_SIZE, kbApi } from "@/lib/kbApi";
// `BASE` giờ là `/bff/api` (T-36, ADR-0068): FE gọi core qua proxy của BFF.
// Lấy từ http.ts thay vì hardcode để test nói về ĐƯỜNG DẪN của kbApi,
// không về base của tầng dưới.
import { BASE } from "@/lib/http";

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
  // `http.call` đọc `localStorage` (chỉ còn Accept-Language; bearer đã bỏ ở
  // T-36). jsdom ở bản vitest/node hiện tại KHÔNG cấp `localStorage` (xem
  // TD-0336), nên vẫn stub để cả file không chết ở dòng fetch đầu tiên.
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

describe("kbApi — đường dẫn & method khớp backend", () => {
  it("hội thoại: list (phân trang cursor) / detail / feedback / phạm vi của tôi", async () => {
    const page1 = { conversations: [{ id: "kbc_1" }], next_cursor: "cur2", has_more: true };
    fetchMock.mockResolvedValue(jsonResponse(page1));
    await expect(kbApi.listConversations()).resolves.toEqual(page1);
    // Trang đầu: chỉ `limit` (cột lịch sử xin 30/trang), KHÔNG có cursor.
    expect(lastCall()[0]).toBe(`${BASE}/kb/conversations?limit=${CONVERSATION_PAGE_SIZE}`);
    expect(CONVERSATION_PAGE_SIZE).toBe(30);

    fetchMock.mockResolvedValue(jsonResponse({ conversations: [], next_cursor: null, has_more: false }));
    await kbApi.listConversations({ cursor: "cur2" });
    // Trang sau: con trỏ của trang trước đi kèm (keyset — api-contract §3).
    expect(lastCall()[0]).toBe(`${BASE}/kb/conversations?limit=${CONVERSATION_PAGE_SIZE}&cursor=cur2`);
    expect(lastCall()[0]).toContain("&cursor=");
    // Cấm tuyệt đối tham số offset (api-contract §3 ❌ `?page=`/`?offset=`).
    expect(lastCall()[0]).not.toMatch(/[?&](page|offset|per_page)=/);

    fetchMock.mockResolvedValue(jsonResponse({ id: "kbc_1", messages: [] }));
    await kbApi.getConversation("kbc_1");
    // Trang MỚI NHẤT: chỉ `limit`, không có `before` (TD-0343).
    expect(lastCall()[0]).toBe(`${BASE}/kb/conversations/kbc_1?limit=${MESSAGE_PAGE_SIZE}`);
    expect(MESSAGE_PAGE_SIZE).toBe(50);

    await kbApi.getConversation("kbc_1", { before: "cur_older", limit: 20 });
    // Trang cũ hơn: con trỏ của trang cũ nhất đang có (keyset — api-contract §3).
    expect(lastCall()[0]).toBe(`${BASE}/kb/conversations/kbc_1?limit=20&before=cur_older`);
    expect(lastCall()[0]).not.toMatch(/[?&](page|offset|per_page)=/);

    fetchMock.mockResolvedValue(jsonResponse({ ok: true }));
    await kbApi.sendFeedback("kbm_9", -1, "trích sai điều");
    expect(lastCall()[0]).toBe(`${BASE}/kb/messages/kbm_9/feedback`);
    expect(lastCall()[1].method).toBe("POST");
    expect(lastCall()[1].body).toBe(JSON.stringify({ value: -1, note: "trích sai điều" }));

    fetchMock.mockResolvedValue(jsonResponse({ scopes: [], departments: [] }));
    await kbApi.myScopes();
    expect(lastCall()[0]).toBe(`${BASE}/kb/scopes/mine`);
  });

  it("văn bản: list / upload multipart / archive / presigned / job", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ documents: [{ id: 1 }] }));
    await expect(kbApi.listDocuments()).resolves.toEqual([{ id: 1 }]);
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents`);

    fetchMock.mockResolvedValue(jsonResponse({ document_id: null, job_id: "job_1", status: "processing" }));
    await kbApi.uploadDocument({
      file: new File(["x"], "qd.pdf", { type: "application/pdf" }),
      title: "Quy định nghỉ phép", doc_code: "QĐ-2026-015",
      effective_from: "2026-01-01", effective_to: "",
      scope_ids: [12, 13], audience: [{ kind: "all" }],
      owner_contact: "nhansu@example.com", supersedes_id: "",
    });
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/kb/documents`);
    expect(init.method).toBe("POST");
    const form = init.body as FormData;
    expect(form).toBeInstanceOf(FormData);
    expect(form.get("file")).toBeInstanceOf(File);
    // scope_ids / audience đi dưới dạng JSON string (backend parse_json_field).
    expect(form.get("scope_ids")).toBe("[12,13]");
    expect(form.get("audience")).toBe('[{"kind":"all"}]');
    expect(form.get("doc_code")).toBe("QĐ-2026-015");
    expect(form.get("supersedes_id")).toBe("");

    fetchMock.mockResolvedValue(jsonResponse({ id: 41, status: "archived" }));
    await kbApi.archiveDocument(41);
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/41`);
    expect(lastCall()[1].method).toBe("PATCH");
    expect(lastCall()[1].body).toBe(JSON.stringify({ status: "archived" }));

    fetchMock.mockResolvedValue(jsonResponse({ document_id: 41, url: "https://minio/x", expires_in: 300 }));
    await kbApi.documentSource(41);
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/41/source`);

    fetchMock.mockResolvedValue(jsonResponse({ job_id: "job_1", status: "ready" }));
    await kbApi.getJob("job_1");
    expect(lastCall()[0]).toBe(`${BASE}/kb/jobs/job_1`);
  });

  it("phạm vi + backlog: list / create / patch / unanswered", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ scopes: [{ id: 12 }] }));
    await expect(kbApi.listScopes(true)).resolves.toEqual([{ id: 12 }]);
    expect(lastCall()[0]).toBe(`${BASE}/kb/scopes?include_archived=true`);

    fetchMock.mockResolvedValue(jsonResponse({ id: 14 }));
    await kbApi.createScope({ label: "Long Châu · Vaccine", aliases: ["vaccine"] });
    expect(lastCall()[0]).toBe(`${BASE}/kb/scopes`);
    expect(lastCall()[1].method).toBe("POST");

    fetchMock.mockResolvedValue(jsonResponse({ id: 14, status: "archived" }));
    await kbApi.patchScope(14, { status: "archived" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/scopes/14`);
    expect(lastCall()[1].method).toBe("PATCH");

    fetchMock.mockResolvedValue(jsonResponse({ unanswered: [{ id: 3 }] }));
    await expect(kbApi.listUnanswered()).resolves.toEqual([{ id: 3 }]);
    expect(lastCall()[0]).toBe(`${BASE}/kb/unanswered`);
  });

  it("xác nhận chạy (R-1): POST /kb/chat/confirm + Idempotency-Key, trả `data`", async () => {
    const data = { cancelled: false, run_id: "run_1", workflow_id: "wf_1",
      run_path: "/runs/run_1", card: null };
    fetchMock.mockResolvedValue(jsonResponse({ ok: true, data }));
    await expect(kbApi.confirmPlan(
      { turn_id: "turn_a", plan_hash: "sha256:abcd1234", decision: "approve" }, "kb-turn_a-abcd",
    )).resolves.toEqual(data);
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat/confirm`);
    expect(lastCall()[1].method).toBe("POST");
    expect((lastCall()[1].headers as Record<string, string>)["Idempotency-Key"]).toBe("kb-turn_a-abcd");
    expect(JSON.parse(lastCall()[1].body as string)).toEqual(
      { turn_id: "turn_a", plan_hash: "sha256:abcd1234", decision: "approve" });
  });
});
