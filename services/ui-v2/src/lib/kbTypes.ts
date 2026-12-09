/**
 * Hợp đồng FE↔BE của kho văn bản / hỏi đáp quy định (spec kb-policy-chatbot §API).
 *
 * Tên field giữ ĐÚNG snake_case như backend trả về — KHÔNG reshape sang camelCase,
 * để một giá trị chỉ có MỘT shape khi đi qua boundary (rules.md §8.5).
 * Nguồn sự thật: services/runtime/ai/kb_answer_frames.py (done.data),
 * services/api/_kb_db.py (document/scope/job), kb_answer_store.py (hội thoại).
 */

/**
 * Từ vựng `verdict` / `tier` của frame `done` sống trong `kbVerdict.ts` (tệp này ở
 * đúng trần 500 LOC — rules.md §6.2) và được RE-EXPORT ở đây, nên `@/lib/kbTypes`
 * vẫn là một bề mặt import duy nhất cho cả hợp đồng.
 */
export type { KbVerdict } from "@/lib/kbVerdict";
export { TIER_ACTION, TIER_BUSY, TIER_OUT_OF_SCOPE, TIER_PAUSED } from "@/lib/kbVerdict";
import type { KbVerdict } from "@/lib/kbVerdict";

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
  /**
   * Nhãn nút = TỪ PHÂN BIỆT của trường hợp (vd "nhân sự chính thức"), do backend
   * rút ra từ tiêu đề mục (spec kb-clarify-intent-first R-3) — KHÔNG phải tiêu đề
   * kỹ thuật ("Điều 4…", "<sheet> · dòng N"). FE chỉ hiển thị, không tự rút gọn.
   */
  label: string;
  document_title: string;
}

/**
 * `section_id` của lối thoát "không phải mấy trường hợp trên" (R-4) — mục CUỐI
 * của mọi `clarify_options`. Gửi lại qua ĐÚNG field `section_id` như một lựa chọn
 * thật: backend (`kb_clarify.restrict`) hiểu sentinel này là "đừng thu hẹp", nên
 * lượt đó trả lời theo mục sát nhất của cả phạm vi thay vì một trường hợp.
 *
 * Giá trị = `Number.MAX_SAFE_INTEGER` (2^53 − 1) — nguồn sự thật
 * `services/runtime/ai/kb_clarify.py :: ESCAPE_SECTION_ID`; chọn số này để
 * round-trip JSON/JS không mất chính xác và không bao giờ trùng id thật của
 * `kb_section`. Sửa thì sửa CẢ HAI phía.
 */
export const CLARIFY_ESCAPE_SECTION_ID = Number.MAX_SAFE_INTEGER;

/** Lựa chọn này là lối thoát R-4, không phải một trường hợp quy định. */
export function isClarifyEscape(option: KbClarifyOption): boolean {
  return option.section_id === CLARIFY_ESCAPE_SECTION_ID;
}

/**
 * Chữ bong bóng của một tin trong transcript (#2966 B02). Tin người dùng TRẢ LỜI thẻ hỏi
 * lại mang đúng mục đã chọn trong `clarify_options` (server lấy từ chính thẻ hỏi lại của
 * hội thoại, `kb_answer._picked_option`) ⇒ hiện nhãn mục đó; `content` vẫn là câu hỏi gốc
 * (dùng để hỏi lại khi bấm thẻ cũ). Mọi tin khác: `content`.
 */
export function messageText(m: Pick<KbMessage, "role" | "content" | "clarify_options">): string {
  return (m.role === "user" && m.clarify_options?.[0]?.label) || m.content;
}

/** done.data.citations[] — kb_answer_frames.citation_from_hit/_faq (một shape duy nhất). */
export interface KbCitation {
  /** null khi nguồn là FAQ (trích theo mục văn bản, không theo chunk retrieve). */
  chunk_id: number | null;
  /** CHỈ có ở citation của FAQ (R-25 attribution) — thiếu/null với citation chunk. */
  faq_id?: number | null;
  document_id: number;
  doc_code: string | null;
  title: string;
  section_path: string;
  /**
   * Lá đọc được của thang mục (R-4): "Phụ cấp · Trực đêm" thay cho cả
   * `section_path` ("Phụ cấp › Phụ cấp · Trực đêm"), ≤ 140 ký tự. Nguồn sự thật
   * `services/runtime/ai/kb_citation_compact.py :: section_label`.
   *
   * OPTIONAL có chủ đích: `kb_answer_cache` replay bản ghi ghi TRƯỚC R-4 KHÔNG có
   * khoá này, nên chỗ hiển thị phải tự rơi về `section_path` thay vì hiện trống.
   */
  section_label?: string | null;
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
  /**
   * #2863: các lượt `kb_calc` đã chứng minh đứng sau khối "Phần tính toán" — chỉ để bộ
   * chấm golden kiểm lại khối tính; FE KHÔNG đọc. Tuỳ chọn có chủ đích: frame cũ / fixture
   * không có khoá này (`DONE_DEFAULTS` của BE luôn gửi `[]`).
   */
  calc_runs?: unknown[];
}

// Thẻ chat của Cổng ý định: tách sang `kbCardTypes.ts` (budget 500 LOC, rules §6.2);
// re-export để mọi nơi gọi vẫn import từ `@/lib/kbTypes`.
export type * from "@/lib/kbCardTypes";
import type { KbChatCard, KbRunNextStep } from "@/lib/kbCardTypes";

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
  /**
   * Tin về lượt chạy do chat khởi chạy (access-request-chat-self-service R-12,
   * `kb_run_message.envelope`): thẻ của lượt đó — mở lại hội thoại vẫn thấy kết quả +
   * chip "kiểm lại". `null`/vắng với mọi câu trả lời KB.
   */
  next_step?: KbRunNextStep | null;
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
  /** Hàng dùng chung (không thuộc chuỗi nào, chỉ đọc). R-21: API không trả `tenant_id`. */
  shared: boolean;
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
  /**
   * `kb_document.provenance` — `'ocr'` = chữ do OCR sinh từ PDF scan
   * (spec kb-ocr-scanned-pdf R-7). Optional vì cột là additive (T-5): bản backend
   * chưa có migration KHÔNG trả field này, và FE coi "thiếu ⇒ không phải OCR"
   * thay vì suy diễn thêm.
   */
  provenance?: string | null;
  /**
   * R-5 (#4) — cho tải bản gốc về hay chỉ xem trong trình duyệt. Mặc định của
   * backend là **false**; optional ở đây cùng lý do với `provenance` (additive),
   * và "thiếu ⇒ không cho tải" là mặc định AN TOÀN đúng chiều của R-5.
   *
   * ⚠️ Quyền tải THỰC SỰ không đọc từ field này mà từ
   * `KbDocumentSource.download_url !== null` (backend không cấp presign thứ hai
   * khi không được tải) — cờ này chỉ để hiển thị/sửa ở màn quản trị.
   */
  allow_download?: boolean;
  /** AD-2 — link bản gốc trên hệ thống ngoài (QMS). Backend CHECK `^https?://`. */
  external_url?: string | null;
  /** R-12 — danh mục nghiệp vụ (`kb_category.id`); null ⇒ chưa gán. */
  category_id?: number | null;
  /** R-12 — slug máy đọc của danh mục (đi trên `?category_id=`/filter đã lưu). */
  category_slug?: string | null;
  /** R-12 — nhãn tiếng Việt của danh mục, backend join sẵn (không gọi thêm). */
  category_label?: string | null;
  /**
   * R-10 — số thô về mức độ đã xử lý, CHỈ có ở `GET /kb/documents/{id}` (không có
   * trong danh sách). Backend cố tình KHÔNG trả verdict: chữ "Xử lý một phần" /
   * "Hoàn tất" là của FE (`kbLabels.processingLabel`), đổi được không cần release BE.
   */
  processing?: KbDocumentProcessing | null;
}

/**
 * `GET /kb/documents/{id}.processing` — số thô của một văn bản đã ingest (R-10).
 *
 * Ở cùng file với `KbDocument` (chứ không nằm cùng các shape quản trị trong
 * `kbDocTypes`) vì nó là MỘT PHẦN của chính dòng văn bản; để nơi khác thì hai file
 * phải import vòng lẫn nhau.
 *
 * `status='ready'` + `chunk_count=0` = parse ra rỗng (một "sẵn dùng" không trả lời
 * được câu nào) — đây là chỗ duy nhất màn quản trị thấy được việc đó.
 */
export interface KbDocumentProcessing {
  chunk_count: number;
  section_count: number;
  provenance: string | null;
  status: string;
  faq_total: number;
  faq_published: number;
  faq_candidate: number;
}

/**
 * Quyết định của người duyệt văn bản đang `ocr_review` (spec kb-ocr-scanned-pdf
 * R-8) = **status đích**, không phải động từ: `ready` ⇒ chữ được dùng để trả lời,
 * `archived` ⇒ soft-delete.
 *
 * Từ vựng ĐÓNG, nguồn sự thật là `services/runtime/knowledge/doc_ingest.py ::
 * OCR_REVIEW_DECISIONS = ("ready", "archived")` — backend raise 422 với giá trị
 * khác. FE giữ ĐÚNG hai chuỗi này, không tự dịch sang approve/reject (nhãn tiếng
 * Việt "Duyệt"/"Bỏ" chỉ là chữ trên nút).
 */
export type KbOcrReviewDecision = "ready" | "archived";

/**
 * POST /kb/documents/{id}/ocr-review — envelope của `routes_kb_ocr.review_ocr_document`.
 * Giữ nguyên shape backend trả (không bóc `document` ra ngoài): `gate_log_id` là
 * vết trong `kb_gate_log` của chính quyết định này (R-8).
 *
 * `superseded_ids` = các bản TRƯỚC bị quyết định này cho nghỉ (TD-0374): văn bản
 * OCR chưa duyệt KHÔNG được retire bản `ready` đang sống, nên việc thay thế dồn
 * sang đúng lúc người duyệt bấm `ready`. Gộp CẢ BA căn cứ: `supersedes_id`, cùng
 * `source_id`+`external_id`, và ngày trong văn bản (TD-0375) — nên sau khi duyệt mỗi
 * `doc_code` chỉ còn ĐÚNG 1 dòng `ready`. `decision="archived"` ⇒ luôn rỗng.
 * Backend LUÔN trả khoá này (rỗng khi không retire gì) — không optional, để consumer
 * không thể nhầm "thiếu khoá" với "không thay thế bản nào".
 *
 * `self_superseded` = bản vừa duyệt lại CŨ HƠN bản đang sống (so theo ngày trong văn
 * bản, ADR-0054) ⇒ nó bị cho nghỉ ngay khi duyệt và `document.status` trả về là
 * `superseded`, KHÔNG phải `ready`. Cũng không optional, vì "không có khoá" và
 * "duyệt xong vẫn không sống" là hai việc khác nhau.
 */
export interface KbOcrReviewResult {
  document: KbDocument;
  decision: string;
  gate_log_id: number | null;
  superseded_ids: number[];
  self_superseded: boolean;
}

/** GET /kb/jobs/{id} — _kb_db.sync_ingest_job. */
export interface KbIngestJob {
  job_id: string;
  document_id: number | null;
  /**
   * ⚠ `failed` KHÔNG còn nghĩa "ingest sụp": 4 giá trị của `INGEST_JOB_STATUSES`
   * không nói được "có văn bản nhưng bị GIỮ" (R-8/R-12 `incomplete` · R-17b
   * `link_only`), nên cả hai ca về đây — phân biệt bằng `document_status`.
   */
  status: "processing" | "ready" | "failed" | "duplicate";
  error_code: string | null;
  filename: string | null;
  title: string | null;
  created_at: string | null;
  /** `kb_document.status`/`error_code` NGUYÊN VĂN (`_kb_jobs_db._reported`); `null` khi không có dòng văn bản. Optional: backend trước đợt này không trả. Cách màn nạp đọc hai trường: `DocumentIngestOutcome.heldStatus` + `kbLabels.isDocOnHold`. */
  document_status?: string | null;
  document_error_code?: string | null;
}

/**
 * POST /kb/documents — biên nhận upload (document_id tạo trong activity ⇒ null).
 *
 * `category_id` là ECHO của giá trị đã được KIỂM (khác tenant/đã lưu trữ ⇒ 422 ngay
 * lúc bấm Tải lên), **chưa phải đã ghi**: dòng `kb_document` được tạo bên trong
 * ingest activity, nên FE phải PATCH danh mục sau khi job xong (xem `KbUploadInput`).
 */
export interface KbUploadAccepted {
  document_id: number | null;
  job_id: string;
  status: string;
  category_id?: number | null;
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

/**
 * `GET /kb/documents/{id}/source` — presigned ngắn hạn cho link citation
 * (R-1 · R-4 · R-5).
 *
 * `url` GIỮ NGUYÊN làm alias của `view_url` (trước R-5 nó là link tải) nên màn
 * trích dẫn cũ không vỡ.
 */
export interface KbDocumentSource {
  document_id: number;
  /** = `view_url`. Alias lịch sử, vẫn được backend trả. */
  url: string;
  /** `Content-Disposition: inline` ⇒ mở tab để XEM, không tải (R-4). */
  view_url: string;
  /**
   * `null` ⇔ KHÔNG được tải (R-5). Đây CHÍNH LÀ cơ chế enforce: backend không cấp
   * presign thứ hai, nên FE chỉ hiện nút "Tải về" khi field này có giá trị — không
   * cần hỏi `/auth/me`, cũng không suy từ `KbDocument.allow_download`.
   */
  download_url: string | null;
  expires_in: number;
  mime_type: string | null;
  title: string | null;
  /** R-4: trích dẫn = mã hiệu + tên văn bản. */
  doc_code: string | null;
  /** AD-2: link bản gốc trên hệ thống ngoài (QMS) nếu đã khai. */
  external_url: string | null;
}

/**
 * Lý do nhanh của 👎 (R-9) — từ vựng ĐÓNG, nguồn sự thật
 * `services/runtime/ai/kb_feedback_store.py :: FEEDBACK_REASONS` (+ CHECK trong DB).
 * Nhãn tiếng Việt sống ở `lib/kbFeedbackTypes.ts` (một chỗ cho cả màn chat và màn
 * quản trị); chuỗi ở đây là giá trị gửi lên API, KHÔNG dịch.
 */
export type KbFeedbackReason =
  | "wrong_info"
  | "missing_info"
  | "irrelevant"
  | "hard_to_understand"
  | "other";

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
  /**
   * R-12 — danh mục nghiệp vụ, chuỗi số (Form field). Backend KIỂM ngay ở bước
   * upload (sai ⇒ 422 `fields.category_id`) nhưng **không ghi** vào `kb_document`:
   * dòng đó được tạo trong ingest activity. Màn Tải lên vì thế làm 2 bước — upload
   * rồi `PATCH /kb/documents/{id}` với `category_id` khi job trả `document_id`
   * (handoff stage-1-E §2.8 + OQ-3). Bỏ bước 2 = danh mục bị drop lặng lẽ.
   */
  category_id?: string;
}
