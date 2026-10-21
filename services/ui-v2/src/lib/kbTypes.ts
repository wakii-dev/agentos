/**
 * Hợp đồng FE↔BE của kho văn bản / hỏi đáp quy định (spec kb-policy-chatbot §API).
 *
 * Tên field giữ ĐÚNG snake_case như backend trả về — KHÔNG reshape sang camelCase,
 * để một giá trị chỉ có MỘT shape khi đi qua boundary (rules.md §8.5).
 * Nguồn sự thật: services/runtime/ai/kb_answer_frames.py (done.data),
 * services/api/_kb_db.py (document/scope/job), kb_answer_store.py (hội thoại).
 */

/** done.data.verdict — mirror CHECK constraint của kb_message.verdict. */
export type KbVerdict = "answered" | "abstained" | "verify_failed" | "needs_scope" | "needs_clarify";

/** done.data.scope và scope_options[] — kb_scope.Scope.as_option(). */
export interface KbScopeOption {
  id: number;
  label: string;
}

/**
 * done.data.clarify_options[] — kb_clarify.ClarifyOption.as_option() (R-31).
 * Người dùng bấm một mục ⇒ client gửi lại `section_id` của mục đó.
 */
export interface KbClarifyOption {
  section_id: number;
  /** Tiêu đề mục (vd "Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức"). */
  label: string;
  document_title: string;
}

/** done.data.citations[] — kb_answer_frames.citation_from_hit/_faq (một shape duy nhất). */
export interface KbCitation {
  /** null khi nguồn là FAQ (trích theo mục văn bản, không theo chunk retrieve). */
  chunk_id: number | null;
  document_id: number;
  doc_code: string | null;
  title: string;
  section_path: string;
  page_from: number | null;
  effective_from: string | null;
  snippet: string;
}

/** Frame `done` của POST /kb/chat (DONE_FIELDS ở routes_kb_chat.py). */
export interface KbDone {
  reply: string;
  verdict: KbVerdict;
  tier: string | null;
  intent: string | null;
  scope: KbScopeOption | null;
  scope_options: KbScopeOption[];
  citations: KbCitation[];
  contact: string;
  turn_id: string;
  /**
   * Hội thoại của lượt này — hội thoại mới cũng có ngay (T-23), FE KHÔNG phải tra lại.
   * `null` CHỈ khi lượt bị chặn ở cửa admission (R-13, tier `busy`): lúc đó chưa có
   * hội thoại nào được mở, nên không có id để trả. Hook dựa vào đúng chỗ này để giữ
   * lượt tạm trên màn thay vì điều hướng (`!done.conversation_id`).
   */
  conversation_id: string | null;
  /** Id dòng kb_message của câu trả lời — cần cho feedback. null = ghi DB lỗi ⇒ không đánh giá được. */
  message_id: string | null;
  /** Câu hỏi đã viết lại (R-29); null khi câu hỏi không cần viết lại. */
  standalone_question: string | null;
  /** Lựa chọn đóng khi verdict = needs_clarify (R-31). */
  clarify_options: KbClarifyOption[];
  /**
   * Thẻ của Cổng ý định (spec tax-reconciliation-onboarding R-1) khi lượt KHÔNG phải
   * hỏi đáp: xác nhận chạy / tình hình chạy / mở Dạy việc / hỏi lại. `[]` với câu trả
   * lời KB. Cùng union `chat_card` mà Cowork vẽ (`ai/chat_card_schema.py`).
   */
  cards: KbChatCard[];
}

// ── Thẻ chat của Cổng ý định (tập con của union `chat_card` mà Tím Portal vẽ) ──
// Hợp đồng nguồn: `services/runtime/ai/chat_card_schema.py`. Thẻ lạ ⇒ bỏ qua
// (union đóng — client gặp `card` chưa biết thì vẫn hiện chữ, không vỡ lượt).

export interface KbConfirmRow {
  label: string;
  value: string;
}

export interface KbConfirmCard {
  card: "confirm";
  turn_id: string;
  plan_hash: string;
  title: string;
  effects: "read" | "write" | "irreversible_external";
  delegation_level: string;
  rows: KbConfirmRow[];
  confirm_label: string;
  cancel_label: string;
}

export type KbRunPhase =
  | "pending" | "running" | "awaiting_approval" | "awaiting_login"
  | "degraded" | "succeeded" | "failed" | "cancelled";

export interface KbRunStatusCard {
  card: "run_status";
  run_id: string;
  workflow_id: string;
  phase: KbRunPhase;
  step_index: number;
  steps_total: number;
  step_id: string | null;
  status_text: string;
  degraded_reason: string | null;
  artifacts: string[];
}

export interface KbNextStepOption {
  /** `kind: "link"` ⇒ đường dẫn trong Portal (vd `/workflows/new/ts_…`). */
  id: string;
  label: string;
  kind: "chip" | "link";
}

export interface KbNextStepsCard {
  card: "next_steps";
  turn_id?: string | null;
  options: KbNextStepOption[];
}

export interface KbIntentOption {
  /** Nhãn ý định — gửi lại qua `intent_label` khi người dùng chọn. */
  label: string;
  title: string;
  p: number;
}

export interface KbIntentClarifyCard {
  card: "clarify";
  turn_id: string;
  reason: string;
  question: string;
  allow_free_text: boolean;
  options: KbIntentOption[];
}

export interface KbHeldCard {
  card: "held";
  reason: string;
  text: string;
}

export type KbChatCard =
  | KbConfirmCard | KbRunStatusCard | KbNextStepsCard | KbIntentClarifyCard | KbHeldCard;

/** Body `POST /kb/chat/confirm` (routes_kb_chat_intent.KbConfirmBody). */
export interface KbConfirmRequest {
  turn_id: string;
  plan_hash: string;
  decision: "approve" | "cancel";
}

/** `POST /kb/chat/confirm` → `data`. */
export interface KbConfirmResult {
  cancelled: boolean;
  run_id: string | null;
  workflow_id: string | null;
  run_path: string | null;
  card: KbRunStatusCard | null;
  /**
   * Câu trả lời trích kết quả hệ thống khi việc là MỘT công cụ MCP và chạy xong kịp
   * (mcp-enablement R-7) — đã qua guard đầu ra ở server. Vắng/`null` ⇒ chỉ có thẻ lượt chạy.
   */
  reply?: string | null;
}

/** Frame `delta` — một đoạn chữ đã unredact. */
export interface KbDelta {
  text: string;
}

/** Frame `rewrite` — câu hỏi nối tiếp đã được viết lại thành câu đầy đủ (R-29). */
export interface KbRewrite {
  standalone_question: string;
}

/** Frame `tool_call` — bot đang tra cứu (hiển thị trạng thái, không phải nội dung). */
export interface KbToolCall {
  name: string;
  summary_vi: string;
}

/**
 * Frame `progress` — trạng thái tiến trình khi đang trả lời (T-14, OQ-9 b): đang
 * tìm → tìm thấy N đoạn → đang soạn → đang kiểm chứng. UI chrome (không phải nội
 * dung); dùng để hiện dòng trạng thái tới khi câu đã-kiểm đầu tiên chạy ra.
 */
export interface KbProgress {
  stage: "searching" | "found" | "composing" | "checking";
  count?: number;
}

/** Frame `error` — kết thúc lượt, FE phải bỏ phần chữ đã stream. */
export interface KbStreamError {
  error: string;
  message_vi: string;
}

/** Một dòng kb_message (kb_answer_store.list_messages). */
export interface KbMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: KbCitation[] | null;
  verdict: KbVerdict | null;
  tier: string | null;
  intent: string | null;
  /** Phạm vi áp dụng CỦA CHÍNH câu trả lời này (R-17) — không phải phạm vi hiện
   *  tại của hội thoại, vì lựa chọn đó đổi được theo thời gian. */
  scope_id: number | null;
  scope_label: string | null;
  /** Câu hỏi đã viết lại cho lượt này (R-29) — null khi không cần viết lại. */
  standalone_question: string | null;
  /** Lựa chọn đóng đã đưa ra ở lượt này (R-31) — mở lại hội thoại vẫn bấm được. */
  clarify_options: KbClarifyOption[] | null;
  /** 1 = 👍, -1 = 👎, null = chưa đánh giá. */
  feedback: number | null;
  feedback_note: string | null;
  created_at: string | null;
}

/** GET /kb/conversations — mỗi dòng (kb_answer_store.list_conversations). */
export interface KbConversationBrief {
  id: string;
  title: string;
  scope_id: number | null;
  status: string;
  created_at: string | null;
  updated_at: string | null;
  scope_label: string | null;
  message_count: number;
}

/**
 * GET /kb/conversations — MỘT TRANG của danh sách (api-contract §3: chỉ cursor,
 * không `page`/`offset`). `next_cursor` là con trỏ mờ (base64) trỏ tới vị trí
 * ngay sau dòng cuối trang này; `null` ⇔ hết (`has_more === false`).
 */
export interface KbConversationPage {
  conversations: KbConversationBrief[];
  next_cursor: string | null;
  has_more: boolean;
}

/**
 * GET /kb/conversations/{id} — MỘT TRANG transcript + phạm vi đã ghi vào hội thoại.
 *
 * Trang đầu là các tin MỚI NHẤT (mở hội thoại dài là thấy ngay chỗ đang dở);
 * `messages` luôn theo thứ tự thời gian TĂNG trong một trang, nên FE hiển thị
 * nguyên trang và chèn các trang cũ hơn lên ĐẦU. `older_cursor` trỏ tới trang
 * ngay TRƯỚC trang này (`?before=`), `null` ⇔ đã tới tin đầu tiên
 * (`has_older === false` ⇒ ẩn nút "Xem tin cũ hơn").
 */
export interface KbConversationDetail {
  id: string;
  title: string;
  status: string;
  scope: KbScopeOption | null;
  created_at: string | null;
  updated_at: string | null;
  messages: KbMessage[];
  older_cursor: string | null;
  has_older: boolean;
}

/** GET /kb/scopes/mine — danh sách đóng người hỏi được chọn. */
export interface KbMyScope {
  id: number;
  label: string;
  business_unit: string | null;
  /** Phạm vi ánh xạ từ bộ phận trong SSO (có thể nhiều) — gợi ý hiển thị. */
  is_own: boolean;
}

export interface KbMyScopesResponse {
  scopes: KbMyScope[];
  departments: string[];
  /**
   * Phạm vi DÙNG ĐƯỢC từ tài khoản (R-26): đúng 1 bộ phận ánh xạ ⇒ phạm vi đó,
   * 0 hoặc nhiều ⇒ null (hệ thống hỏi lại, không tự chọn). Quy tắc nằm ở
   * `kb_scope.account_scope` — FE KHÔNG tự suy ra từ `is_own`.
   */
  account_scope: KbScopeOption | null;
}

/** GET/POST/PATCH /kb/scopes — danh mục phạm vi áp dụng (quản trị). */
export interface KbScope {
  id: number;
  tenant_id: string | null;
  business_unit: string | null;
  label: string;
  aliases: string[];
  source_department_codes: string[];
  status: string;
  created_at?: string | null;
  updated_at?: string | null;
}

/** kb_document_audience — quyền xem (tách khỏi phạm vi áp dụng, R-03 vs R-17). */
export interface KbAudienceEntry {
  kind: "all" | "group" | "role";
  value?: string | null;
}

/** GET /kb/documents — mỗi dòng (_kb_db.list_documents). */
export interface KbDocument {
  id: number;
  doc_code: string | null;
  title: string;
  status: string;
  effective_from: string | null;
  effective_to: string | null;
  object_key: string | null;
  mime_type: string | null;
  error_code: string | null;
  owner_contact: string | null;
  supersedes_id: number | null;
  version: number | null;
  created_at: string | null;
  updated_at: string | null;
  collection_name: string | null;
  audience: KbAudienceEntry[];
  scopes: KbScopeOption[];
  chunk_count: number;
}

/** GET /kb/jobs/{id} — _kb_db.sync_ingest_job. */
export interface KbIngestJob {
  job_id: string;
  document_id: number | null;
  status: "processing" | "ready" | "failed" | "duplicate";
  error_code: string | null;
  filename: string | null;
  title: string | null;
  created_at: string | null;
}

/** POST /kb/documents — biên nhận upload (document_id tạo trong activity ⇒ null). */
export interface KbUploadAccepted {
  document_id: number | null;
  job_id: string;
  status: string;
}

/** GET /kb/unanswered — backlog câu hỏi chưa trả lời được (R-07). */
export interface KbUnanswered {
  id: number;
  question_redacted: string;
  reason: string;
  stopped_at_tier: string | null;
  top_score: number | null;
  created_at: string | null;
  resolved_at: string | null;
}

/** GET /kb/documents/{id}/source — presigned ngắn hạn cho link citation. */
export interface KbDocumentSource {
  document_id: number;
  url: string;
  expires_in: number;
  mime_type: string | null;
  title: string | null;
}

/** Body upload văn bản — khớp tên Form field của POST /kb/documents. */
export interface KbUploadInput {
  file: File;
  title: string;
  doc_code: string;
  effective_from: string;
  effective_to: string;
  /** BẮT BUỘC: nội dung không khai phạm vi không bao giờ được ready (ADR-0054 §1). */
  scope_ids: number[];
  audience: KbAudienceEntry[];
  owner_contact: string;
  supersedes_id: string;
}
