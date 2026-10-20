/**
 * Typed API layer cho kho văn bản / hỏi đáp quy định (spec kb-policy-chatbot §API).
 *
 * Tách khỏi `lib/api.ts` vì `api.ts` là cửa của BFF `/v2/*` (spec portal-v2 R-2),
 * còn các route KB được đăng ký THẲNG trên API app (`services/api/app.py` →
 * `routes_kb_chat` / `routes_kb_admin`) KHÔNG có prefix `/api` (ingress strip —
 * rules.md §5.6), nên FE gọi `<BASE=/api>` + `/kb/...`.
 *
 * Mọi page/component gọi qua module này (rules.md §3.7: cấm raw fetch bên ngoài lib).
 * Stream của POST /kb/chat đi qua `lib/sse.ts`.
 */
import { call, qs } from "@/lib/http";
import { streamSse, type SseEvent } from "@/lib/sse";
import type {
  KbConfirmRequest, KbConfirmResult,
  KbConversationDetail, KbConversationPage, KbDocument, KbDocumentSource,
  KbIngestJob, KbMyScopesResponse, KbScope, KbUnanswered, KbUploadAccepted,
  KbUploadInput,
} from "@/lib/kbTypes";

/**
 * Số hội thoại mỗi trang ở cột lịch sử. Nhỏ hơn mặc định 50 của server vì cột
 * này là một vùng cuộn có giới hạn — người dùng bấm "Xem thêm" khi cần, thay vì
 * tải cả danh sách (có tài khoản đang có hàng trăm hội thoại).
 */
export const CONVERSATION_PAGE_SIZE = 30;

/**
 * Số tin mỗi trang transcript. Trang đầu là các tin MỚI NHẤT; các trang cũ hơn
 * nạp dần qua nút "Xem tin cũ hơn" (một hội thoại dài có hàng trăm tin, trước
 * đây chỉ trả 50 tin CŨ NHẤT nên lượt mới nhất không bao giờ thấy được).
 */
export const MESSAGE_PAGE_SIZE = 50;

/** Body của POST /kb/chat (routes_kb_chat.ChatBody). */
export interface KbChatRequest {
  conversation_id?: string | null;
  message: string;
  /**
   * Phạm vi người dùng đã chọn — chỉ gửi khi có, backend KHÔNG BAO GIỜ tự đoán.
   * Lượt sau KHÔNG cần gửi lại: server giữ phạm vi của hội thoại (R-30).
   */
  scope_id?: number | null;
  /** Mục người dùng đã chọn khi bot hỏi lại `needs_clarify` (R-31). */
  section_id?: number | null;
  /**
   * Chủ động BỎ phạm vi đang giữ của hội thoại. Cần một cờ riêng vì `scope_id:
   * null` chỉ có nghĩa "câu này không nêu phạm vi" — server vẫn dùng phạm vi đã
   * giữ (R-30), nên nếu không có cờ này người dùng không gỡ được (ADR-0054 §2
   * "đổi được bất kỳ lúc nào").
   */
  clear_scope?: boolean;
  /** Lựa chọn trên thẻ hỏi lại của Cổng ý định — server kiểm lại theo quyền. */
  intent_label?: string | null;
}

export const kbApi = {
  // ── Hỏi đáp (kb.read) ──────────────────────────────────────────────────────

  /** Một lượt hỏi → stream `rewrite` / `delta` / `tool_call` / `done` / `error`. */
  chat(body: KbChatRequest, onEvent: (e: SseEvent) => void, signal?: AbortSignal): Promise<void> {
    return streamSse(`/kb/chat`, { method: "POST", body, signal, onEvent });
  },

  /**
   * "Đồng ý"/"Thôi" trên thẻ xác nhận chạy (spec tax-reconciliation-onboarding R-1).
   * Cùng cửa `plan_hash` với Cowork; `Idempotency-Key` để bấm lại không chạy hai lần.
   */
  async confirmPlan(body: KbConfirmRequest, idempotencyKey: string): Promise<KbConfirmResult> {
    const r = await call<{ ok: boolean; data: KbConfirmResult }>(`/kb/chat/confirm`, {
      method: "POST", body, headers: { "Idempotency-Key": idempotencyKey },
    });
    return r.data;
  },

  /**
   * Một TRANG lịch sử hội thoại (api-contract §3). Không truyền `cursor` ⇒ trang
   * đầu; trang sau truyền `next_cursor` của trang trước. Trả nguyên envelope để
   * `useInfiniteQuery` có `next_cursor`/`has_more` mà quyết định còn trang không.
   */
  listConversations(
    params: { cursor?: string | null; limit?: number } = {},
  ): Promise<KbConversationPage> {
    const { cursor = null, limit = CONVERSATION_PAGE_SIZE } = params;
    return call<KbConversationPage>(`/kb/conversations${qs({ limit, cursor })}`);
  },

  /**
   * Một TRANG transcript (api-contract §3). Không truyền `before` ⇒ trang MỚI
   * NHẤT; trang cũ hơn truyền `older_cursor` của trang cũ nhất đang có. Trả
   * nguyên envelope để `useInfiniteQuery` biết còn tin cũ hơn không.
   */
  getConversation(
    id: string, params: { before?: string | null; limit?: number } = {},
  ): Promise<KbConversationDetail> {
    const { before = null, limit = MESSAGE_PAGE_SIZE } = params;
    return call(`/kb/conversations/${encodeURIComponent(id)}${qs({ limit, before })}`);
  },

  /** 👍 = 1, 👎 = -1 (+ lý do) trên một câu trả lời của chính mình. */
  sendFeedback(messageId: string, value: 1 | -1, note?: string): Promise<{ ok: boolean; message_id: string; value: number }> {
    return call(`/kb/messages/${encodeURIComponent(messageId)}/feedback`, {
      method: "POST", body: { value, note: note || null },
    });
  },

  myScopes(): Promise<KbMyScopesResponse> {
    return call(`/kb/scopes/mine`);
  },

  /** Presigned ngắn hạn cho file gốc — dùng cho link citation (kb.read + audience). */
  documentSource(documentId: number): Promise<KbDocumentSource> {
    return call(`/kb/documents/${encodeURIComponent(String(documentId))}/source`);
  },

  // ── Quản trị kho văn bản (kb.admin) ────────────────────────────────────────

  async listDocuments(params: { status?: string; limit?: number } = {}): Promise<KbDocument[]> {
    const r = await call<{ documents?: KbDocument[] }>(`/kb/documents${qs({ ...params })}`);
    return r.documents ?? [];
  },

  /**
   * Upload bản gốc + metadata → job ingest. `scope_ids`/`audience` đi dưới dạng
   * JSON string vì backend parse bằng `_kb_db.parse_json_field` (multipart Form).
   */
  uploadDocument(input: KbUploadInput): Promise<KbUploadAccepted> {
    const form = new FormData();
    form.append("file", input.file);
    form.append("title", input.title);
    form.append("doc_code", input.doc_code);
    form.append("effective_from", input.effective_from);
    form.append("effective_to", input.effective_to);
    form.append("scope_ids", JSON.stringify(input.scope_ids));
    form.append("audience", JSON.stringify(input.audience));
    form.append("owner_contact", input.owner_contact);
    form.append("supersedes_id", input.supersedes_id);
    return call(`/kb/documents`, { method: "POST", body: form });
  },

  patchDocument(
    documentId: number,
    body: {
      title?: string; effective_from?: string; effective_to?: string;
      clear_effective_to?: boolean; status?: string;
      audience?: { kind: string; value?: string | null }[]; scope_ids?: number[];
    },
  ): Promise<KbDocument> {
    return call(`/kb/documents/${encodeURIComponent(String(documentId))}`, { method: "PATCH", body });
  },

  /** Gỡ văn bản = soft-delete (R-02): vẫn xem được trong màn quản trị. */
  archiveDocument(documentId: number): Promise<KbDocument> {
    return kbApi.patchDocument(documentId, { status: "archived" });
  },

  getJob(jobId: string): Promise<KbIngestJob> {
    return call(`/kb/jobs/${encodeURIComponent(jobId)}`);
  },

  async listScopes(includeArchived = false): Promise<KbScope[]> {
    const r = await call<{ scopes?: KbScope[] }>(`/kb/scopes${qs({ include_archived: includeArchived })}`);
    return r.scopes ?? [];
  },

  createScope(body: {
    label: string; business_unit?: string | null; aliases?: string[];
    source_department_codes?: string[];
  }): Promise<KbScope> {
    return call(`/kb/scopes`, { method: "POST", body });
  },

  patchScope(
    scopeId: number,
    body: { label?: string; aliases?: string[]; source_department_codes?: string[]; status?: string },
  ): Promise<KbScope> {
    return call(`/kb/scopes/${encodeURIComponent(String(scopeId))}`, { method: "PATCH", body });
  },

  async listUnanswered(params: { limit?: number; include_resolved?: boolean } = {}): Promise<KbUnanswered[]> {
    const r = await call<{ unanswered?: KbUnanswered[] }>(`/kb/unanswered${qs({ ...params })}`);
    return r.unanswered ?? [];
  },
};
