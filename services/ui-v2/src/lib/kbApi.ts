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
import type { KbChatForm, KbConfirmRequest, KbConversationDetail, KbConversationPage, KbDocumentSource, KbFeedbackReason, KbIngestJob, KbMyScopesResponse, KbOcrReviewDecision, KbRecheckRequest, KbScope, KbUploadAccepted, KbUploadInput } from "@/lib/kbTypes";
import type { KbCategory, KbCategoryListResponse, KbDocumentContentPage, KbDocumentDependents, KbDocumentFilters, KbDocumentLinkInput, KbDocumentLinkResult, KbDocumentPage, KbDocumentPatch, KbDocumentPatchResult, KbLifecycleDocumentDetail, KbOcrReviewLifecycleResult } from "@/lib/kbDocTypes";

/**
 * Hai trường **đầu mối bàn giao** mà một danh mục SỞ HỮU (R-30, đóng TD-0560):
 * nhánh `ai/kb_contact` giải trên basis `category` đọc đúng chúng. Cột DB + cửa
 * ghi đã có từ R-14; wave-4 chỉ mở đường HTTP/UI, nên trước đó mọi câu rơi
 * `tenant_default` và case feedback `refusal_contact_comes_from_the_consulted_scope`
 * đỏ vì thiếu dữ liệu (ADR-0073 Decision 5).
 *
 * Ngữ nghĩa (khớp `CategoryBody`/`CategoryPatch` của backend):
 *  - **bỏ / `undefined`** ⇒ không gửi ⇒ backend giữ nguyên giá trị đang lưu;
 *  - **`""`** ⇒ XOÁ (backend gấp về NULL) — nên đổi nhãn không vô tình rơi đầu mối.
 * `owner_department_slug` phải là ASCII kebab-case (CHECK của R-14) ⇒ sai = 422;
 * `owner_contact` tối đa 200 ký tự ⇒ dài hơn = 422.
 */
export interface KbCategoryOwnerFields {
  owner_contact?: string;
  owner_department_slug?: string;
}

/**
 * Dòng danh mục kèm đầu mối (R-30). Response của GET/POST/PATCH `/kb/categories`
 * đã mang `owner_contact`/`owner_department_slug` trong `_COLS` (T-11 handoff),
 * nhưng `KbCategory` ở `kbDocTypes.ts` (bề mặt wave trước) chưa khai — widen ở
 * đây, nơi bề mặt R-30 dùng, thay vì sửa hợp đồng của bề mặt khác.
 */
export interface KbCategoryWithOwner extends KbCategory {
  owner_contact: string | null;
  owner_department_slug: string | null;
}

/**
 * Đề xuất danh mục do LLM sinh (R-30, ADR-0073) — là **dữ liệu để người quyết**,
 * KHÔNG phải một lần ghi. `slug` luôn là một danh mục ĐANG HOẠT ĐỘNG của tenant
 * (backend chốt); `reason` là câu giải thích tiếng Việt, `model` để hiện xuất xứ.
 * `null` cho mọi kết cục không-đề-xuất (không có ứng viên, model lỗi, slug ngoài
 * tập) — fail-closed, luồng nạp không bị chặn.
 */
export interface KbCategorySuggestion {
  slug: string;
  reason: string;
  model: string;
}

export interface KbCategorySuggestResponse {
  suggestion: KbCategorySuggestion | null;
}

/** Ngữ cảnh gửi cho bộ phân loại — chính chữ của văn bản (chưa có `document_id`). */
export interface KbCategorySuggestInput {
  title?: string;
  text?: string;
  document_id?: number;
}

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
  /**
   * Giá trị của thẻ form trong chat (spec access-request-chat-self-service R-1). Khi có,
   * `message` chỉ là nhãn của lượt (tiêu đề thẻ); server kiểm lại từng giá trị theo
   * hợp đồng đầu vào của quy trình và trả lượt kế (thẻ xác nhận, form lại kèm lý do, hoặc giữ lại).
   */
  form?: KbChatForm;
}

export const kbApi = {
  // ── Hỏi đáp (kb.read) ──────────────────────────────────────────────────────

  /** Một lượt hỏi → stream `rewrite` / `delta` / `tool_call` / `done` / `error`. */
  chat(body: KbChatRequest, onEvent: (e: SseEvent) => void, signal?: AbortSignal): Promise<void> {
    return streamSse(`/kb/chat`, { method: "POST", body, signal, onEvent });
  },

  /**
   * "Đồng ý"/"Thôi" trên thẻ xác nhận chạy (spec tax-reconciliation-onboarding R-1), có
   * theo dõi lượt chạy ngay trong hội thoại (access-request-chat-self-service R-8/R-12):
   * `follow: true` ⇒ stream `card` (thẻ `run_status` mỗi lần đổi) → `done` (tin về lượt
   * chạy, đã ghi vào hội thoại) | `error`. Cùng cửa `plan_hash` với Cowork;
   * `Idempotency-Key` để bấm lại không chạy hai lần (server phát lại đúng lượt đã chạy).
   * Lỗi trước stream (404/409/403) là problem+json ⇒ `ApiError`.
   */
  confirmFollow(
    body: KbConfirmRequest, idempotencyKey: string, onEvent: (e: SseEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    return streamSse(`/kb/chat/confirm`, {
      method: "POST", body, signal, onEvent, headers: { "Idempotency-Key": idempotencyKey },
    });
  },

  /**
   * Chip "Em đăng nhập rồi, kiểm lại" (`recheck:<run_id>`, R-8): chạy lại đúng yêu cầu
   * của lượt chạy cũ, trả cùng stream như `confirmFollow`. Bị từ chối TRƯỚC stream
   * (problem+json ⇒ `ApiError`): 422 chip sai, 404 không phải lượt của mình, 409 lượt
   * trước còn chạy/chờ duyệt hoặc yêu cầu không còn khớp.
   */
  recheck(
    body: KbRecheckRequest, idempotencyKey: string, onEvent: (e: SseEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    return streamSse(`/kb/chat/recheck`, {
      method: "POST", body, signal, onEvent, headers: { "Idempotency-Key": idempotencyKey },
    });
  },

  /**
   * Một TRANG lịch sử hội thoại (api-contract §3). Không truyền `cursor` ⇒ trang
   * đầu; trang sau truyền `next_cursor` của trang trước. Trả nguyên envelope để
   * `useInfiniteQuery` có `next_cursor`/`has_more` mà quyết định còn trang không.
   *
   * `q` (R-28) lọc theo tiêu đề hội thoại HOẶC chữ trong câu hỏi của chính người
   * dùng, KHÔNG phân biệt dấu và chữ hoa/thường (`kb_unaccent` ở backend — FE
   * KHÔNG tự bỏ dấu). Đây là điều kiện WHERE nên envelope không đổi, nhưng `q`
   * **không nằm trong cursor** ⇒ phải gửi LẠI cùng mọi trang (handoff 2-I §3.3);
   * chuỗi rỗng bị `qs` bỏ khỏi URL ⇒ không lọc.
   */
  listConversations(
    params: { cursor?: string | null; limit?: number; q?: string | null } = {},
  ): Promise<KbConversationPage> {
    const { cursor = null, limit = CONVERSATION_PAGE_SIZE, q = null } = params;
    return call<KbConversationPage>(`/kb/conversations${qs({ limit, cursor, q })}`);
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

  /**
   * 👍 = 1, 👎 = -1 trên một câu trả lời của chính mình (R-9).
   *
   * `reason` BẮT BUỘC khi `value === -1`: backend trả **422** (`fields.reason` +
   * `message_vi`) nếu thiếu — "không hữu ích" mà không nói vì sao thì màn quản trị
   * không làm được gì với nó. Với 👍 thì `reason` là tuỳ chọn (thường không gửi).
   */
  sendFeedback(
    messageId: string, value: 1 | -1,
    opts: { reason?: KbFeedbackReason | null; note?: string } = {},
  ): Promise<{
    ok: boolean; message_id: string; value: number;
    reason: KbFeedbackReason | null; faq_retracted: boolean;
  }> {
    return call(`/kb/messages/${encodeURIComponent(messageId)}/feedback`, {
      method: "POST",
      body: { value, reason: opts.reason || null, note: opts.note || null },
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

  /**
   * MỘT TRANG kho văn bản + tìm/lọc (R-7 · R-10).
   *
   * Trả nguyên envelope (`documents`/`count`/`total`/`limit`/`offset`) chứ không
   * bóc mảng: `total` là số dòng theo ĐÚNG bộ lọc đang áp, không có nó thì thanh
   * phân trang phải đoán. Cũng là đường DUY NHẤT cho ô "tìm văn bản thay thế"
   * (R-7) — `{ q, limit }` thay cho ô nhập ID.
   */
  listDocuments(filters: KbDocumentFilters = {}): Promise<KbDocumentPage> {
    return call<KbDocumentPage>(`/kb/documents${qs({ ...filters })}`);
  },

  /**
   * Chi tiết một văn bản — khác danh sách ở chỗ có `processing` (R-10), và
   * `duplicate_warnings` (R-22 lớp 1). Cột vòng đời (`lifecycle_status`, `serving`,
   * `row_version`, `display_code`…) có ở cả list lẫn detail — xem `KbDocumentLifecycleFields`.
   */
  getDocument(documentId: number): Promise<KbLifecycleDocumentDetail> {
    return call(`/kb/documents/${encodeURIComponent(String(documentId))}`);
  },

  /**
   * Nội dung đã TRÍCH XUẤT theo mục, phân trang (R-10 #6/#7) — chữ mà retrieval
   * thật sự trích dẫn được (sau parse + redaction).
   */
  documentContent(
    documentId: number, params: { limit?: number; offset?: number } = {},
  ): Promise<KbDocumentContentPage> {
    return call(`/kb/documents/${encodeURIComponent(String(documentId))}/content${qs({ ...params })}`);
  },

  /**
   * Sẽ rút bao nhiêu FAQ/fact nếu gỡ hoặc ngừng hiệu lực văn bản này (R-2 #14).
   * Read-only, gọi TRƯỚC khi hiện hộp xác nhận — `faq_published` khớp đúng số mà
   * PATCH sẽ rút, nên câu "sẽ rút N câu hỏi đáp" không phải lời hứa suông.
   */
  documentDependents(documentId: number): Promise<KbDocumentDependents> {
    return call(`/kb/documents/${encodeURIComponent(String(documentId))}/dependents`);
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
    // Kiểm ngay lúc upload (422 nếu khác tenant/đã lưu trữ), nhưng GHI thật phải
    // qua PATCH sau khi job xong — xem `KbUploadInput.category_id`.
    form.append("category_id", input.category_id ?? "");
    return call(`/kb/documents`, { method: "POST", body: form });
  },

  /**
   * Tạo văn bản bằng **liên kết QMS** thay vì tệp (R-17) — `POST /kb/documents/link`.
   *
   * Trả về nhánh nào đã đi (xem `KbDocumentLinkResult`): `ingest` ⇒ poll
   * `getJob(job_id)` y như upload; `link_only` ⇒ dòng văn bản có ngay, kèm
   * `reason_text` tiếng Việt để hiện cạnh nó. KHÔNG có nhánh thứ ba: địa chỉ nội bộ
   * bị chặn là **422 `LINK_ADDRESS_BLOCKED`** (không tạo dòng) — muốn giữ link thì
   * gọi lại với `mode:"link_only"`.
   */
  createDocumentFromLink(input: KbDocumentLinkInput): Promise<KbDocumentLinkResult> {
    return call(`/kb/documents/link`, { method: "POST", body: input });
  },

  /**
   * Sửa metadata văn bản (R-2 · R-5 · R-12 · AD-2).
   *
   * Văn bản theo vòng đời (`lifecycle_status != null`): đổi ngày / `status` ⇒ **409
   * `USE_LIFECYCLE_ROUTE`** (`isUseLifecycleRoute`) — dùng `kbLifecycleApi.editDates` /
   * `removeDocument`. Metadata khác (tiêu đề, phạm vi, danh mục…) vẫn qua đây.
   *
   * Kết quả kèm `retracted_faq_ids` — các FAQ bị RÚT do chính lần sửa này (gỡ /
   * cho hết hiệu lực). Màn quản trị hiện đúng số đó, không tự đếm lại.
   */
  patchDocument(documentId: number, body: KbDocumentPatch): Promise<KbDocumentPatchResult> {
    return call(`/kb/documents/${encodeURIComponent(String(documentId))}`, { method: "PATCH", body });
  },

  /**
   * Gỡ văn bản = soft-delete (R-02): vẫn xem được trong màn quản trị. CHỈ cho văn bản
   * trước vòng đời — văn bản theo vòng đời gỡ bằng `kbLifecycleApi.removeDocument`
   * (lý do + Cấp 2), đường này trả 409 `USE_LIFECYCLE_ROUTE`.
   */
  archiveDocument(documentId: number): Promise<KbDocumentPatchResult> {
    return kbApi.patchDocument(documentId, { status: "archived" });
  },

  // ── Danh mục nghiệp vụ (R-12) ──────────────────────────────────────────────

  /**
   * Danh mục nghiệp vụ. Đọc là **kb.read** (nhãn danh mục hiện cả trên văn bản mà
   * người dùng thường thấy), ghi vẫn kb.admin. Trả nguyên envelope để màn quản trị
   * đọc `statuses` từ backend thay vì tự đánh lại từ vựng.
   */
  listCategories(includeArchived = false): Promise<KbCategoryListResponse> {
    return call(`/kb/categories${qs({ include_archived: includeArchived })}`);
  },

  /**
   * Thêm — hoặc đổi nhãn — danh mục của TENANT mình. POST lại cùng `slug` của một
   * hàng dùng chung = tạo bản riêng (đây là cách duy nhất đổi nhãn hàng dùng chung
   * cho riêng chuỗi mình, vì PATCH hàng đó trả 409).
   *
   * `owner_contact`/`owner_department_slug` (R-30) tuỳ chọn — xem `KbCategoryOwnerFields`.
   */
  createCategory(
    body: { slug: string; label: string; ord?: number; status?: string } & KbCategoryOwnerFields,
  ): Promise<KbCategoryWithOwner> {
    return call(`/kb/categories`, { method: "POST", body });
  },

  /**
   * Đổi nhãn / thứ tự / lưu trữ / đầu mối danh mục của tenant mình.
   * Hàng dùng chung ⇒ **409 `CATEGORY_IS_SHARED`** kèm câu hướng dẫn (hiện nguyên
   * văn). `slug` KHÔNG sửa được — nó đi trên filter đã lưu.
   * Không có DELETE: `status:"archived"` là soft-delete.
   *
   * `owner_contact`/`owner_department_slug` (R-30): `""` XOÁ, bỏ qua = giữ nguyên.
   */
  patchCategory(
    categoryId: number,
    body: { label?: string; ord?: number; status?: string } & KbCategoryOwnerFields,
  ): Promise<KbCategoryWithOwner> {
    return call(`/kb/categories/${encodeURIComponent(String(categoryId))}`, { method: "PATCH", body });
  },

  /**
   * R-30 — XIN đề xuất danh mục cho một văn bản (ADR-0073). Endpoint này **không
   * ghi gì**: nó trả một đề xuất để người xem / sửa / bỏ, rồi mới áp qua đường
   * PATCH danh mục / `category_id` lúc upload do CHÍNH người lái (HITL, 0 auto-apply).
   *
   * Gọi lúc upload nên truyền `title`+`text` (chưa có `document_id`); fail-closed:
   * mọi kết cục không chắc trả `{ suggestion: null }`, không ném, không chặn nạp.
   */
  suggestCategory(input: KbCategorySuggestInput): Promise<KbCategorySuggestResponse> {
    return call(`/kb/categories/suggest`, { method: "POST", body: input });
  },

  /**
   * Duyệt văn bản đang `ocr_review` (spec kb-ocr-scanned-pdf R-8 · T-7):
   * `decision="ready"` ⇒ chữ OCR được dùng để trả lời, `"archived"` ⇒ bỏ.
   *
   * KHÔNG dùng `patchDocument({status})` cho chuyển trạng thái này: cổng duyệt là
   * endpoint riêng vì nó còn ghi `kb_gate_log` (vết ai duyệt, lúc nào) — đi đường
   * PATCH là mở đường thứ hai, bỏ qua cổng và mất vết. Backend fail-loud: 409
   * `DOCUMENT_NOT_IN_OCR_REVIEW` khi văn bản không còn ở hàng chờ (chống double-click
   * ghi hai dòng nhật ký), 422 khi `decision` ngoài từ vựng.
   *
   * Văn bản theo vòng đời (R-12, UC3/UC4): Cấp 1 / Cấp 2 của phòng ban, `row_version`
   * BẮT BUỘC (thiếu ⇒ 422), quá ngày hết hiệu lực ⇒ 409 `EXPIRY_PASSED`; kết quả có
   * thêm `lifecycle`. `note` chỉ gửi khi có (backend default `""`).
   */
  reviewOcrDocument(
    documentId: number, decision: KbOcrReviewDecision,
    opts: { row_version?: number; note?: string } = {},
  ): Promise<KbOcrReviewLifecycleResult> {
    return call(`/kb/documents/${encodeURIComponent(String(documentId))}/ocr-review`, {
      method: "POST", body: { decision, ...opts },
    });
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
};
