import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CONVERSATION_PAGE_SIZE, MESSAGE_PAGE_SIZE, kbApi } from "@/lib/kbApi";
// `BASE` giờ là `/bff/api` (T-36, ADR-0068): FE gọi core qua proxy của BFF.
// Lấy từ http.ts thay vì hardcode để test nói về ĐƯỜNG DẪN của kbApi,
// không về base của tầng dưới.
import { ApiError, BASE } from "@/lib/http";
import type { SseEvent } from "@/lib/sse";
import { FEEDBACK_PAGE_SIZE, kbFeedbackApi } from "@/lib/kbFeedbackApi";
import { kbShorthandApi } from "@/lib/kbShorthandApi";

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

/** Response SSE giả cho `streamSse` (ok/status/body). */
function sseResponse(chunks: string[]): Response {
  const enc = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      for (const chunk of chunks) c.enqueue(enc.encode(chunk));
      c.close();
    },
  });
  return { ok: true, status: 200, statusText: "OK", body, text: async () => "" } as unknown as Response;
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
    // R-9: 👎 PHẢI kèm lý do (backend trả 422 nếu thiếu) ⇒ `reason` đi trong body.
    await kbApi.sendFeedback("kbm_9", -1, { reason: "wrong_info", note: "trích sai điều" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/messages/kbm_9/feedback`);
    expect(lastCall()[1].method).toBe("POST");
    expect(lastCall()[1].body).toBe(
      JSON.stringify({ value: -1, reason: "wrong_info", note: "trích sai điều" }));

    // 👍 không cần lý do — gửi null tường minh (không bỏ khoá) để backend đọc một shape.
    await kbApi.sendFeedback("kbm_9", 1);
    expect(lastCall()[1].body).toBe(JSON.stringify({ value: 1, reason: null, note: null }));

    fetchMock.mockResolvedValue(jsonResponse({ scopes: [], departments: [] }));
    await kbApi.myScopes();
    expect(lastCall()[0]).toBe(`${BASE}/kb/scopes/mine`);
  });

  it("văn bản: list (envelope + lọc) / upload multipart / archive / presigned / job", async () => {
    const page = { documents: [{ id: 1 }], count: 1, total: 37, limit: 100, offset: 0 };
    fetchMock.mockResolvedValue(jsonResponse(page));
    // Trả NGUYÊN envelope: `total` là số dòng theo đúng bộ lọc, thiếu nó thì thanh
    // phân trang phải đoán (handoff stage-1-E §2.1).
    await expect(kbApi.listDocuments()).resolves.toEqual(page);
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents`);

    // R-10: tìm + lọc trạng thái/phạm vi/danh mục/hiệu lực + phân trang offset.
    await kbApi.listDocuments({
      q: "quyet dinh", status: "ready", scope_id: 3, category_id: 7,
      effective: "current", limit: 20, offset: 20,
    });
    expect(lastCall()[0]).toBe(
      `${BASE}/kb/documents?q=quyet+dinh&status=ready&scope_id=3&category_id=7&effective=current&limit=20&offset=20`);

    // spec kb-doc-faq-lifecycle R-20: lọc vòng đời phía server (boolean đi dạng chuỗi).
    await kbApi.listDocuments({
      lifecycle_status: "effective,pending_effective", serving: false, department: "hr",
      needs_my_review: true, empty_faq_warning: true,
    });
    expect(lastCall()[0]).toBe(
      `${BASE}/kb/documents?lifecycle_status=effective%2Cpending_effective&serving=false&department=hr&needs_my_review=true&empty_faq_warning=true`);

    fetchMock.mockResolvedValue(jsonResponse({ document_id: null, job_id: "job_1", status: "processing" }));
    await kbApi.uploadDocument({
      file: new File(["x"], "qd.pdf", { type: "application/pdf" }),
      title: "Quy định nghỉ phép", doc_code: "QĐ-2026-015",
      effective_from: "2026-01-01", effective_to: "",
      scope_ids: [12, 13], audience: [{ kind: "all" }],
      owner_contact: "nhansu@example.com", supersedes_id: "", category_id: "7",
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
    // R-12: danh mục được KIỂM ngay ở bước upload (ghi thật vẫn phải PATCH sau job).
    expect(form.get("category_id")).toBe("7");

    fetchMock.mockResolvedValue(jsonResponse({ id: 41, status: "archived" }));
    await kbApi.archiveDocument(41);
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/41`);
    expect(lastCall()[1].method).toBe("PATCH");
    expect(lastCall()[1].body).toBe(JSON.stringify({ status: "archived" }));

    // Cổng duyệt OCR (spec kb-ocr-scanned-pdf R-8 · T-7) — POST riêng, KHÔNG phải
    // PATCH status: backend còn ghi kb_gate_log cho quyết định này. `decision` là
    // STATUS ĐÍCH, đúng từ vựng doc_ingest.OCR_REVIEW_DECISIONS = ("ready","archived").
    fetchMock.mockResolvedValue(jsonResponse({
      document: { id: 66, status: "ready" }, decision: "ready", gate_log_id: 9,
      superseded_ids: [65], self_superseded: false,
    }));
    await expect(kbApi.reviewOcrDocument(66, "ready")).resolves.toEqual({
      document: { id: 66, status: "ready" }, decision: "ready", gate_log_id: 9,
      superseded_ids: [65], self_superseded: false,
    });
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/66/ocr-review`);
    expect(lastCall()[1].method).toBe("POST");
    expect(lastCall()[1].body).toBe(JSON.stringify({ decision: "ready" }));

    fetchMock.mockResolvedValue(jsonResponse({
      document: { id: 66, status: "archived" }, decision: "archived", gate_log_id: 10,
    }));
    await kbApi.reviewOcrDocument(66, "archived");
    expect(lastCall()[1].body).toBe(JSON.stringify({ decision: "archived" }));

    fetchMock.mockResolvedValue(jsonResponse({ document_id: 41, url: "https://minio/x", expires_in: 300 }));
    await kbApi.documentSource(41);
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/41/source`);

    fetchMock.mockResolvedValue(jsonResponse({ job_id: "job_1", status: "ready" }));
    await kbApi.getJob("job_1");
    expect(lastCall()[0]).toBe(`${BASE}/kb/jobs/job_1`);
  });

  it("phạm vi: list / create / patch", async () => {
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
  });

  it("chi tiết văn bản: detail / nội dung đã trích / phụ thuộc (R-2 · R-10)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ id: 41, processing: { chunk_count: 7 } }));
    await kbApi.getDocument(41);
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/41`);

    fetchMock.mockResolvedValue(jsonResponse({ document_id: 41, sections: [], total: 2 }));
    await kbApi.documentContent(41, { limit: 50, offset: 50 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/41/content?limit=50&offset=50`);

    // R-2: đọc TRƯỚC khi hiện hộp xác nhận gỡ — read-only, không đổi gì.
    fetchMock.mockResolvedValue(jsonResponse({ document_id: 41, faq_published: 2, faq_total: 5, facts: 1 }));
    await expect(kbApi.documentDependents(41)).resolves.toEqual({
      document_id: 41, faq_published: 2, faq_total: 5, facts: 1,
    });
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/41/dependents`);
    expect(lastCall()[1]?.method).toBeUndefined();
  });

  it("danh mục nghiệp vụ: list / create / patch — không có DELETE (R-12)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ categories: [], count: 0, statuses: ["active", "archived"] }));
    await kbApi.listCategories();
    // `include_archived` gửi tường minh (kể cả `false`) — cùng cách `listScopes` làm.
    expect(lastCall()[0]).toBe(`${BASE}/kb/categories?include_archived=false`);
    await kbApi.listCategories(true);
    expect(lastCall()[0]).toBe(`${BASE}/kb/categories?include_archived=true`);

    fetchMock.mockResolvedValue(jsonResponse({ id: 11, slug: "payroll-ops", label: "Vận hành lương" }));
    await kbApi.createCategory({ slug: "payroll-ops", label: "Vận hành lương", ord: 20 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/categories`);
    expect(lastCall()[1].method).toBe("POST");

    fetchMock.mockResolvedValue(jsonResponse({ id: 11, status: "archived" }));
    // Xoá = lưu trữ (soft-delete): KHÔNG có DELETE trong API này.
    await kbApi.patchCategory(11, { status: "archived" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/categories/11`);
    expect(lastCall()[1].method).toBe("PATCH");
  });

  it("danh mục: tạo/patch kèm đầu mối owner_* (R-30, TD-0560)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ id: 12, slug: "tax-ops" }));
    await kbApi.createCategory({
      slug: "tax-ops", label: "Thuế", owner_contact: "tax@fpt.com", owner_department_slug: "tax-ops",
    });
    expect(JSON.parse(String(lastCall()[1].body))).toMatchObject({
      slug: "tax-ops", owner_contact: "tax@fpt.com", owner_department_slug: "tax-ops",
    });

    fetchMock.mockResolvedValue(jsonResponse({ id: 12 }));
    // "" XOÁ đầu mối (backend gấp về NULL) — phải GỬI, không bỏ qua.
    await kbApi.patchCategory(12, { owner_contact: "" });
    expect(JSON.parse(String(lastCall()[1].body))).toEqual({ owner_contact: "" });
  });

  it("đề xuất danh mục: POST /kb/categories/suggest, body là chữ văn bản (R-30)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      suggestion: { slug: "human-resources", reason: "lý do", model: "m" },
    }));
    await kbApi.suggestCategory({ title: "Chế độ phép năm" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/categories/suggest`);
    expect(lastCall()[1].method).toBe("POST");
    expect(JSON.parse(String(lastCall()[1].body))).toEqual({ title: "Chế độ phép năm" });
  });
});

describe("kbShorthandApi + kbFeedbackApi — đường dẫn khớp backend", () => {
  it("từ điển: list theo kind / thêm / duyệt / tìm từ mới (R-8)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      shorthand: [], count: 0, statuses: ["active", "proposed", "rejected"],
      kinds: ["abbreviation", "synonym"],
    }));
    await kbShorthandApi.listShorthand({ kind: "synonym", status: "proposed" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand?kind=synonym&status=proposed`);

    fetchMock.mockResolvedValue(jsonResponse({ id: 5, term: "ksk", kind: "abbreviation" }));
    await kbShorthandApi.createShorthand({ term: "ksk", expansion: "khám sức khoẻ", kind: "abbreviation" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand`);
    expect(lastCall()[1].method).toBe("POST");

    fetchMock.mockResolvedValue(jsonResponse({ id: 5, status: "active" }));
    await kbShorthandApi.patchShorthand(5, { status: "active", expansion: "khám sức khoẻ" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand/5`);
    expect(lastCall()[1].method).toBe("PATCH");

    fetchMock.mockResolvedValue(jsonResponse({ scanned: 12, candidates: 3, proposed: [] }));
    await kbShorthandApi.mineShorthand();
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand/mine`);
    expect(lastCall()[1].method).toBe("POST");
  });

  it("đánh giá: list phân trang CURSOR + summary cùng bộ lọc (R-9)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ feedback: [], next_cursor: null, has_more: false, reasons: [] }));
    await kbFeedbackApi.listFeedback();
    expect(lastCall()[0]).toBe(`${BASE}/kb/feedback?limit=${FEEDBACK_PAGE_SIZE}`);

    await kbFeedbackApi.listFeedback({
      value: -1, reason: "missing_info", from: "2026-10-01", to: "2026-10-15", cursor: "eyJ",
    });
    expect(lastCall()[0]).toBe(
      `${BASE}/kb/feedback?value=-1&reason=missing_info&from=2026-10-01&to=2026-10-15&limit=${FEEDBACK_PAGE_SIZE}&cursor=eyJ`);
    // api-contract §3: phân trang cursor-only — backend trả 400 cho offset/page.
    expect(lastCall()[0]).not.toMatch(/[?&](page|offset|per_page)=/);

    fetchMock.mockResolvedValue(jsonResponse({ total: 3, up: 1, down: 2, no_reason: 1, by_reason: {}, reasons: [] }));
    await kbFeedbackApi.feedbackSummary({ value: -1 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/feedback/summary?value=-1`);
  });
});

/**
 * R-28 (`kb-quality-wave-2`, triage #18) — ô tìm hội thoại.
 *
 * Hợp đồng từ handoff 2-I §3.3: `q` là điều kiện WHERE trên CHÍNH
 * `GET /kb/conversations` đã có (không endpoint mới, envelope không đổi), và nó
 * **không được mã hoá trong cursor** ⇒ client phải gửi lại `q` cùng MỌI trang.
 * Khối này chốt đúng chuỗi URL — phía backend chốt predicate
 * (`kb_conversation_page._SEARCH_SQL`, 9 test trong `test_kb_conversation_paging.py`).
 */
describe("kbApi.listConversations — tìm hội thoại (R-28)", () => {
  it("gửi `q` lên CHÍNH endpoint đang dùng, không mint endpoint mới", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ conversations: [], next_cursor: null, has_more: false }));

    await kbApi.listConversations({ q: "cong tac phi" });

    expect(lastCall()[0]).toBe(
      `${BASE}/kb/conversations?limit=${CONVERSATION_PAGE_SIZE}&q=cong+tac+phi`);
    expect(lastCall()[1]?.method ?? "GET").toBe("GET");
  });

  it("trang SAU vẫn mang `q` cùng `cursor` (q không nằm trong con trỏ)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ conversations: [], next_cursor: null, has_more: false }));

    await kbApi.listConversations({ cursor: "cur2", q: "cong tac phi" });

    const url = lastCall()[0];
    expect(url).toContain("&cursor=cur2");
    expect(url).toContain("&q=cong+tac+phi");
    expect(url).not.toMatch(/[?&](page|offset|per_page)=/);
  });

  it("từ khoá rỗng / null ⇒ KHÔNG có `q` trên URL (không lọc)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ conversations: [], next_cursor: null, has_more: false }));

    await kbApi.listConversations({ q: "" });
    expect(lastCall()[0]).not.toContain("q=");

    await kbApi.listConversations({ q: null });
    expect(lastCall()[0]).not.toContain("q=");

    await kbApi.listConversations();
    expect(lastCall()[0]).toBe(`${BASE}/kb/conversations?limit=${CONVERSATION_PAGE_SIZE}`);
  });

  it("dấu tiếng Việt và `%` được encode, KHÔNG bị FE bỏ dấu hay cắt", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ conversations: [], next_cursor: null, has_more: false }));

    await kbApi.listConversations({ q: "tăng lương 100%" });

    const url = lastCall()[0];
    // `URLSearchParams` encode đúng; backend dùng `strpos` nên `%` là chữ.
    expect(url).toContain(`q=${encodeURIComponent("tăng lương 100%").replace(/%20/g, "+")}`);
    expect(new URL(url, "https://x.invalid").searchParams.get("q")).toBe("tăng lương 100%");
  });

  it("xác nhận chạy có theo dõi (R-8/R-12): POST /kb/chat/confirm follow=true + Idempotency-Key, đọc stream", async () => {
    fetchMock.mockResolvedValue(sseResponse([
      'event: card\ndata: {"card":"run_status","run_id":"run_1"}\n\n',
      'event: done\ndata: {"reply":"ok","message_id":"m1"}\n\n',
    ]));
    const events: SseEvent[] = [];
    await kbApi.confirmFollow(
      { turn_id: "turn_a", plan_hash: "sha256:abcd1234", decision: "approve", follow: true,
        conversation_id: "kbc_1" },
      "kb-turn_a-abcd", (e) => events.push(e),
    );
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat/confirm`);
    expect(lastCall()[1].method).toBe("POST");
    const headers = lastCall()[1].headers as Record<string, string>;
    expect(headers["Idempotency-Key"]).toBe("kb-turn_a-abcd");
    expect(headers.Accept).toBe("text/event-stream");
    expect(JSON.parse(lastCall()[1].body as string)).toEqual({ turn_id: "turn_a",
      plan_hash: "sha256:abcd1234", decision: "approve", follow: true, conversation_id: "kbc_1" });
    expect(events.map((e) => e.event)).toEqual(["card", "done"]);
  });

  it("kiểm lại (R-8): POST /kb/chat/recheck {chip_id, conversation_id} + Idempotency-Key", async () => {
    fetchMock.mockResolvedValue(sseResponse(['event: done\ndata: {"reply":"ok"}\n\n']));
    const events: SseEvent[] = [];
    await kbApi.recheck({ chip_id: "recheck:run_1", conversation_id: null }, "kb-recheck:run_1",
      (e) => events.push(e));
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat/recheck`);
    expect((lastCall()[1].headers as Record<string, string>)["Idempotency-Key"])
      .toBe("kb-recheck:run_1");
    expect(JSON.parse(lastCall()[1].body as string))
      .toEqual({ chip_id: "recheck:run_1", conversation_id: null });
    expect(events).toEqual([{ event: "done", data: { reply: "ok" } }]);
  });

  it("kiểm lại bị từ chối TRƯỚC stream (409 problem+json) ⇒ ApiError mang thân lỗi", async () => {
    const body = JSON.stringify({ detail: "Yêu cầu trước vẫn đang chạy hoặc chờ duyệt." });
    fetchMock.mockResolvedValue({ ok: false, status: 409, statusText: "Conflict",
      text: async () => body } as unknown as Response);
    const err = await kbApi.recheck({ chip_id: "recheck:run_1" }, "k", () => undefined)
      .catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(409);
    expect((err as ApiError).body).toBe(body);
  });
});

describe("kbApi — cột vòng đời văn bản (spec kb-doc-faq-lifecycle R-1, R-12, R-22, D-12)", () => {
  it("getDocument đọc lifecycle_status/serving/row_version/display_code + duplicate_warnings", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      id: 41, title: "QĐ", lifecycle_status: "pending_effective", serving: false,
      serving_since: null, uploader_username: "hr.operator", file_revision: 2,
      replace_confirmed: false, row_version: 5, display_code: "VB-41", supersedes_id: 9,
      duplicate_warnings: [{
        document_id: 9, display_code: "VB-9", title: "QĐ cũ", doc_code: "12/QĐ",
        lifecycle_status: "effective", match: ["same_code"], suggest_replacement: true,
        message_vi: "Trùng số hiệu với VB-9",
      }],
    }));
    const doc = await kbApi.getDocument(41);
    expect(doc.lifecycle_status).toBe("pending_effective");
    expect(doc.row_version).toBe(5);
    expect(doc.replace_confirmed).toBe(false);
    expect(doc.duplicate_warnings?.[0].match).toEqual(["same_code"]);
  });

  it("reviewOcrDocument gửi row_version (+ note) cho văn bản theo vòng đời", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      document: { id: 66 }, decision: "archived", gate_log_id: 3, superseded_ids: [],
      self_superseded: false, lifecycle: { document_id: 66, from: "ocr_review", to: "ocr_rejected",
        retracted_faq: [], serving: false, journal_id: 3 },
    }));
    const out = await kbApi.reviewOcrDocument(66, "archived", { row_version: 4, note: "mờ" });
    expect(JSON.parse(lastCall()[1].body as string)).toEqual({ decision: "archived", row_version: 4, note: "mờ" });
    expect(out.lifecycle?.to).toBe("ocr_rejected");
  });
});

describe("kbShorthandApi — từ điển v2 (R-43…R-47, ADR-0098)", () => {
  const body = (): unknown => JSON.parse(String(lastCall()[1].body));

  it("bộ đồng nghĩa: list / get / create / put / approve-reject-reuse", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ sets: [], count: 0, my_level: "lead" }));
    await kbShorthandApi.listSynonymSets({ status: "proposed", q: "phép" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand/synonym-sets?status=proposed&q=ph%C3%A9p`);

    await kbShorthandApi.getSynonymSet(9);
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand/synonym-sets/9`);

    await kbShorthandApi.createSynonymSet({ terms: ["phép năm", "nghỉ phép"] });
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand/synonym-sets`);
    expect(lastCall()[1].method).toBe("POST");
    expect(body()).toEqual({ terms: ["phép năm", "nghỉ phép"] });

    await kbShorthandApi.putSynonymSet(9, { terms: ["a", "b"], row_version: 5 });
    expect(lastCall()[1].method).toBe("PUT");
    expect(body()).toEqual({ terms: ["a", "b"], row_version: 5 });

    await kbShorthandApi.transitionSynonymSet(9, "approve", 5);
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand/synonym-sets/9/approve`);
    expect(body()).toEqual({ row_version: 5 });
    await kbShorthandApi.transitionSynonymSet(9, "reuse");
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand/synonym-sets/9/reuse`);
    expect(body()).toEqual({});
  });

  it("importDictionary gửi form `mode` (keep | overwrite), không còn `conflict`", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ filename: "t.csv", mode: "overwrite", rows: [],
      summary: { new: 0, overwrite: 0, skip: 0, error: 0, total: 0, mode: "overwrite", would_write: 0 },
      applied: null, dry_run: true }));
    await kbShorthandApi.importDictionary(new File(["ksk = khám sức khoẻ"], "t.csv"), true, "overwrite");
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand/import`);
    const form = lastCall()[1].body as FormData;
    expect(form.get("mode")).toBe("overwrite");
    expect(form.get("dry_run")).toBe("true");
    expect(form.has("conflict")).toBe(false);
  });

  it("suggestSynonymSets dùng cùng endpoint synonyms/mine", async () => {
    await kbShorthandApi.suggestSynonymSets({ document_id: 3 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/shorthand/synonyms/mine`);
    expect(body()).toEqual({ document_id: 3 });
  });
});
