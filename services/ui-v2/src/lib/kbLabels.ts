/**
 * Nhãn tiếng Việt + semantic token class cho kho văn bản (zero-jargon).
 * Cùng pattern với `lib/labels.ts` (text + cls, không raw palette — rules.md §3.7).
 */
import {
  TIER_ACTION, TIER_BUSY, TIER_OUT_OF_SCOPE, TIER_PAUSED, type KbDocumentProcessing, type KbVerdict,
} from "@/lib/kbTypes";
import type { KbEffectiveFilter } from "@/lib/kbDocTypes";
import { kbLabel, translatedTable } from "@/lib/kbI18n";
import { KBL } from "@/lib/kbLabels.messages";
import { t } from "@/lib/i18n";

export interface KbLabel {
  text: string;
  cls: string;
}

const NEUTRAL = "bg-line-soft text-muted";

/**
 * Giọng "Tím" trên FE (R-32, T-25) — MỘT chỗ duy nhất cho mọi chữ của persona,
 * đối xứng với `services/runtime/ai/kb_persona.py` ở BE. Sửa giọng thì sửa ở đây
 * và ở kb_persona, không rải chữ trong component.
 *
 * `understoodAs` và `contactPrefix` PHẢI trùng với `kb_persona.UNDERSTOOD_AS_PREFIX`
 * / `kb_persona.CONTACT_PREFIX` — cùng một câu, hai đầu hiển thị.
 */
export const TIM = {
  name: "Tím", // i18n-ignore: tên persona, giống nhau ở mọi ngôn ngữ (kb_persona.PERSONA_NAME)
  get role(): string { return t(KBL.timRole); },
  get greetingTitle(): string { return t(KBL.timGreetingTitle); },
  get greetingHint(): string { return t(KBL.timGreetingHint); },
  get suggestionsTitle(): string { return t(KBL.timSuggestionsTitle); },
  get understoodAs(): string { return t(KBL.timUnderstoodAs); },
  get contactPrefix(): string { return t(KBL.timContactPrefix); },
  get composing(): string { return t(KBL.timComposing); },
  get clarifyTitle(): string { return t(KBL.timClarifyTitle); },
  get questionLabel(): string { return t(KBL.timQuestionLabel); },
  get questionPlaceholder(): string { return t(KBL.timQuestionPlaceholder); },
  get composerHint(): string { return t(KBL.timComposerHint); },
  get pageDesc(): string { return t(KBL.timPageDesc); },
  /** Gợi ý chung cho mọi đơn vị — không gắn với một tenant hay một văn bản nào. */
  get suggestions(): readonly string[] { return [t(KBL.timSuggestion1), t(KBL.timSuggestion2), t(KBL.timSuggestion3)]; },
};

/**
 * Nhãn phạm vi hội thoại (R-5 phương án B — spec kb-entity-layer). Đây là UI
 * chrome, giọng TRUNG TÍNH (không phải giọng Tím): nói rõ hội thoại đang xem
 * trong phạm vi nào + cách bỏ chọn. Option B KHÔNG mở rộng phạm vi tổ tiên lúc
 * truy xuất, nên người dùng cần biết "ống kính" đang áp để hiểu vì sao không
 * thấy nội dung của phạm vi khác. Một chỗ duy nhất cho chữ — không rải trong
 * component (rules.md §3.7).
 */
export const SCOPE_BANNER = {
  get viewingPrefix(): string { return t(KBL.scopeViewingPrefix); },
  get hint(): string { return t(KBL.scopeHint); },
  get clear(): string { return t(KBL.scopeClear); },
  get clearAria(): string { return t(KBL.scopeClearAria); },
};

/**
 * Lý do KHÔNG trả lời (R-07). `answered` không có nhãn — câu trả lời bình thường
 * không cần gắn cờ.
 */
/**
 * Chữ trên thẻ của Cổng ý định (spec tax-reconciliation-onboarding R-1). Câu dẫn
 * của lượt do BE soạn (`done.reply`); ở đây chỉ là nhãn nút / trạng thái thẻ.
 */
export const INTENT_CARD = {
  get openRun(): string { return t(KBL.intentOpenRun); },
  get sessionWait(): string { return t(KBL.intentSessionWait); },
  get edit(): string { return t(KBL.intentEdit); },
  get editBack(): string { return t(KBL.intentEditBack); },
  get clarifyGroup(): string { return t(KBL.intentClarifyGroup); },
  get autoConfirm(): string { return t(KBL.intentAutoConfirm); },
  get autoConfirmRetry(): string { return t(KBL.intentAutoConfirmRetry); },
  steps: (done: number, total: number) => (total ? t(KBL.intentSteps, { done, total }) : ""),
};

/** Màu thẻ tình hình chạy theo `runs.status` (semantic token, không raw palette). */
export function runPhaseCls(phase: string): string {
  if (phase === "succeeded") return "bg-status-ok-bg text-status-ok";
  if (phase === "failed" || phase === "degraded") return "bg-status-err-bg text-status-err";
  // `partially_failed`: xong, có dòng lỗi kèm lý do ⇒ cảnh báo, không phải lỗi.
  if (phase === "awaiting_approval" || phase === "awaiting_login" || phase === "partially_failed") {
    return "bg-status-warn-bg text-status-warn";
  }
  return "bg-status-info-bg text-status-info";
}

const VERDICT: Record<string, KbLabel> = {
  abstained: kbLabel(KBL.verdictAbstained, "bg-status-warn-bg text-status-warn"),
  verify_failed: kbLabel(KBL.verdictVerifyFailed, "bg-status-err-bg text-status-err"),
  needs_scope: kbLabel(KBL.verdictNeedsScope, "bg-status-info-bg text-status-info"),
  needs_clarify: kbLabel(KBL.verdictNeedsClarify, "bg-status-info-bg text-status-info"),
  // kb-harness-hardening R-1: một chặng harness lỗi (retrieval/embedding/DB/LLM hết
  // lượt thử). KHÔNG BAO GIỜ nói "thiếu căn cứ" — đó chính là cái nhãn R-1 đi xoá:
  // outage của mình không phải lỗ hổng kho văn bản. Giữ cả ở đây lẫn ở `TIER_BUSY`
  // bên dưới vì `tier` có thể là null (`DONE_DEFAULTS`), và nếu không có dòng này
  // thì nhánh dự phòng in nguyên chuỗi máy đọc `infra_error` cho người dùng.
  infra_error: kbLabel(KBL.verdictInfraError, "bg-status-warn-bg text-status-warn"),
  // v2 R-40: công tắc tạm dừng chatbot đang tắt — không phải "thiếu căn cứ".
  paused: kbLabel(KBL.verdictPaused, "bg-status-warn-bg text-status-warn"),
};

/**
 * R-15 (`kb-quality-wave-2`): "ngoài phạm vi" KHÁC "thiếu căn cứ".
 *
 * Hai lớp này cũng về `verdict="abstained"`, nên nếu chỉ đọc verdict thì câu
 * "giá cổ phiếu FRT hôm nay" bị dán nhãn **"Không đủ căn cứ"** — đúng cái cách
 * nói "kho văn bản của mình thiếu" mà R-15 đi xoá, và là nhãn HR đọc trong tab
 * Đánh giá khi phán "Tím sai" hay "văn bản sai". Phân biệt bằng `tier`, vì
 * backend để kết cục "rời" trên TIER chứ không đổi verdict/intent (lý do: metric
 * đọc `intent` — `kb_answer_frames._not_a_gap`).
 *
 * Giọng TRUNG TÍNH như mọi nhãn ở đây (chữ của Tím nằm trong `reply` do backend
 * soạn, FE không viết lại). "Ngoài phạm vi kho văn bản" dùng ĐÚNG chữ đã có ở
 * `UNANSWERED_REASON.router_out_of_scope` để hai màn không gọi khác tên.
 */
const TIER_VERDICT: Record<string, KbLabel> = {
  [TIER_OUT_OF_SCOPE]: kbLabel(KBL.tierOutOfScope, "bg-status-info-bg text-status-info"),
  // Không khẳng định "hệ thống nhân sự chưa kết nối" hay "chưa hỗ trợ": FE không biết
  // trạng thái kết nối, và lượt xin nghỉ có thẻ đăng ký ngay bên dưới (spec
  // leave-request-direct-inside R-7). Nhãn chỉ nói đây là việc cần thao tác, không
  // phải câu tra cứu thiếu căn cứ.
  [TIER_ACTION]: kbLabel(KBL.tierAction, "bg-status-info-bg text-status-info"),
  // kb-harness-hardening R-1 + R-13 (admission): lượt bị chặn vì HỆ THỐNG. Hai nguồn
  // đổ về tier này với verdict KHÁC nhau — cửa admission quá tải (`abstained`) và một
  // chặng harness lỗi (`infra_error`) — nên nhãn đặt trên TIER để cả hai nói đúng một
  // câu. Không có dòng này, lượt quá tải bị dán "Không đủ căn cứ", tức vẫn nói "kho
  // văn bản của mình thiếu" về một câu chưa ai đi tìm.
  [TIER_BUSY]: kbLabel(KBL.tierBusy, "bg-status-warn-bg text-status-warn"),
  // v2 R-40: hàng transcript lưu `verdict NULL` + `tier = "paused"` — nhãn đặt cả trên TIER.
  [TIER_PAUSED]: kbLabel(KBL.tierPaused, "bg-status-warn-bg text-status-warn"),
};

/**
 * Một lượt bị công tắc tạm dừng chặn (v2 R-40/R-41): frame `done` mang `verdict="paused"`;
 * hàng transcript mở lại mang `verdict NULL` + `tier="paused"`.
 */
export function isPausedTurn(verdict: KbVerdict | null | undefined, tier: string | null | undefined): boolean {
  return verdict === "paused" || tier === TIER_PAUSED;
}

/**
 * Lượt của Cổng ý định (`services/api/_intent_chat.py :: TIER_INTENT`, tin về lượt chạy
 * `kb_run_message.TIER`). `verdict="abstained"` ở đây là tin bị guard giữ lại, câu "anh chị
 * chưa có quyền", hay thẻ chờ thao tác — KHÔNG phải câu tra cứu thiếu căn cứ. Chữ của lượt
 * (`reply`) + thẻ đã nói đủ chuyện gì xảy ra, nên KHÔNG gắn nhãn (access-request-chat-self-service
 * R-8/R-12): "Không đủ căn cứ" trên tin kết quả lượt chạy là nói sai.
 */
export const TIER_INTENT = "intent";

export function verdictLabel(
  verdict: KbVerdict | null | undefined, tier?: string | null,
): KbLabel | null {
  // Lượt tạm dừng có nhãn cả khi `verdict` NULL (hàng transcript mở lại).
  if (isPausedTurn(verdict, tier)) return TIER_VERDICT[TIER_PAUSED];
  if (!verdict || verdict === "answered" || tier === TIER_INTENT) return null;
  // `tier` là tham số THÊM: chỗ gọi cũ (một đối số) giữ nguyên hành vi.
  if (tier && TIER_VERDICT[tier]) return TIER_VERDICT[tier];
  return VERDICT[verdict] ?? { text: verdict, cls: NEUTRAL };
}

/**
 * Nhãn lối thoát "không phải mấy trường hợp trên" (R-4) — PHẢI trùng
 * `kb_persona_copy.CLARIFY_ESCAPE_LABEL`. Ở đây vì `ClarifyOptions` phải dựng
 * lại nút này khi danh sách nhận được thiếu nó (R-7, xem docstring component),
 * và chữ của persona chỉ sống một chỗ trên FE.
 */
// eslint-disable-next-line no-restricted-syntax -- test-only Vietnamese reference (undefined in the prod build, never rendered)
export const CLARIFY_ESCAPE_LABEL = KBL.clarifyEscape.defaultMessage as string;

/** Nhãn lối thoát theo ngôn ngữ hiện hành (giao diện dùng hàm này; hằng ở trên là bản vi để so với backend). */
export function clarifyEscapeLabel(): string {
  return t(KBL.clarifyEscape);
}

/**
 * Dòng trạng thái tiến trình khi đang trả lời (frame `progress`, T-14 / OQ-9 b).
 * UI chrome — giọng TRUNG TÍNH (không phải giọng Tím). Một chỗ duy nhất cho chữ,
 * không rải trong component (rules.md §3.7). Stage lạ ⇒ "" (ẩn dòng trạng thái).
 */
export function progressLabel(stage: string | null | undefined, count?: number): string {
  switch (stage) {
    case "searching":
      return t(KBL.progressSearching);
    case "found":
      return t(KBL.progressFound, { n: count ?? 0 });
    case "composing":
      return t(KBL.progressComposing);
    case "checking":
      return t(KBL.progressChecking);
    default:
      return "";
  }
}

/** Trạng thái vòng đời văn bản (R-02) — ingest sở hữu processing/ready/failed. */
const DOC_STATUS: Record<string, KbLabel> = {
  processing: kbLabel(KBL.docStatusProcessing, "bg-status-info-bg text-status-info"),
  ready: kbLabel(KBL.docStatusReady, "bg-status-ok-bg text-status-ok"),
  failed: kbLabel(KBL.docStatusFailed, "bg-status-err-bg text-status-err"),
  superseded: kbLabel(KBL.docStatusSuperseded, "bg-status-warn-bg text-status-warn"),
  archived: kbLabel(KBL.docStatusArchived, NEUTRAL),
  /**
   * Chữ do OCR sinh, CHƯA được dùng để trả lời tới khi người có `kb.admin` duyệt
   * (spec kb-ocr-scanned-pdf R-7): tông cảnh báo vì đây là hàng chờ cần người xử
   * lý, không phải trạng thái bình thường.
   */
  ocr_review: kbLabel(KBL.docStatusOcrReview, "bg-status-warn-bg text-status-warn"),
  /**
   * R-8 · R-12 — ingest ĐỌC được văn bản nhưng nội dung không đủ để làm căn cứ
   * (chỉ dẫn chiếu phụ lục, hoặc chữ vỡ quá ngưỡng). KHÔNG phải `ready`, nên truy
   * xuất không bao giờ lấy nó làm căn cứ; hàng chờ HR nạp tiếp (`docHoldNote` nói
   * rõ vì sao + cần làm gì).
   */
  incomplete: kbLabel(KBL.docStatusIncomplete, "bg-status-warn-bg text-status-warn"),
  /**
   * R-17 nhánh (b) — chỉ có metadata + liên kết QMS, CHƯA có nội dung. Cũng không
   * phải `ready`: thấy được ở màn quản trị nhưng không bao giờ là căn cứ trả lời.
   */
  link_only: kbLabel(KBL.docStatusLinkOnly, "bg-status-info-bg text-status-info"),
};

export function docStatusLabel(status: string | null | undefined): KbLabel {
  if (!status) return { text: "—", cls: NEUTRAL };
  return DOC_STATUS[status] ?? { text: status, cls: NEUTRAL };
}

/** Trạng thái văn bản bị GIỮ ngoài pool căn cứ nhưng cần HR xử lý tiếp (R-8 · R-17). */
const DOC_HELD_STATUSES = ["incomplete", "link_only", "failed"];

/**
 * Văn bản đã ở trạng thái CUỐI nhưng bị GIỮ ngoài mọi câu trả lời — mirror
 * `services/runtime/knowledge/ingest_job_status.py :: HELD_STATUSES`.
 *
 * `failed` CỐ Ý không nằm trong danh sách này (khác `DOC_HELD_STATUSES` ở trên,
 * vốn dùng cho `docHoldNote`): một bản sụp lúc ingest và một bản nạp xong nhưng
 * nội dung không dùng được là HAI câu khác nhau trên màn ("Xử lý thất bại" vs
 * "Chưa đầy đủ" / "Chỉ có liên kết"), nên chỗ gọi phải phân biệt được.
 *
 * Dùng cho `GET /kb/jobs/{id}.document_status`: job chỉ có 4 trạng thái nên văn
 * bản bị giữ về `status="failed"` — chỉ trường của VĂN BẢN nói được sự thật đó.
 */
export function isDocOnHold(status: string | null | undefined): boolean {
  return !!status && status !== "failed" && DOC_HELD_STATUSES.includes(status);
}

/**
 * Vì sao một văn bản bị GIỮ + việc HR cần làm (R-8 · R-12 · R-17).
 *
 * Khoá là **mã máy đọc của backend** (`kb_document.error_code`), không phải chữ tự
 * đặt: `incomplete_*` từ `knowledge/doc_quality.py`
 * (`HOLLOW_ERROR_CODE`/`BROKEN_TEXT_ERROR_CODE`), `broken_text` từ
 * `knowledge/text_repair` qua `SourceParseError`, `link_*` từ
 * `api/_kb_upload.LINK_REASON_TEXT`.
 *
 * `why` là câu tiếng Việt cho người đọc — danh sách văn bản CHỈ trả `error_code`
 * (không có `reason_text` như response lúc tạo), nên bản dịch phải sống ở FE, cùng
 * khuôn với `UNANSWERED_REASON`/`verdictLabel` phía trên. Mã lạ ⇒ `null` (bảng vẫn
 * hiện nguyên mã, không ẩn đi). `todo` là hướng dẫn thao tác — chữ của màn quản
 * trị, không có bản nào ở backend để lệch.
 */
const DOC_HOLD_REASON: Record<string, { why: string; todo: string }> = {
  incomplete_attachment_missing: translatedTable({ why: KBL.holdWhyIncompleteAttachmentMissing, todo: KBL.holdTodoIncompleteAttachmentMissing }),
  incomplete_broken_text: translatedTable({ why: KBL.holdWhyIncompleteBrokenText, todo: KBL.holdTodoIncompleteBrokenText }),
  // kb-faq-admin-restore R-7 (RCA F-8): trang ở liên kết chỉ là lời nhắc "bật
  // JavaScript" (trang ứng dụng web render phía trình duyệt) — `doc_quality`
  // `EMPTY_TEXT_ERROR_CODE`. Không có bản dịch thì màn quản trị in nguyên mã.
  incomplete_empty_text: translatedTable({ why: KBL.holdWhyIncompleteEmptyText, todo: KBL.holdTodoIncompleteEmptyText }),
  broken_text: translatedTable({ why: KBL.holdWhyBrokenText, todo: KBL.holdTodoBrokenText }),
  // kb-harness-hardening R-4: lượt nạp bị kết thúc TỪ BÊN NGOÀI (worker hết bộ nhớ /
  // quá hạn heartbeat) nên chính nó không kịp ghi lý do; workflow ghi hộ
  // (`activities/kb_ingest.INGEST_INTERRUPTED_ERROR_CODE`). Trước đây dòng này đứng
  // `processing` mãi; không có bản dịch thì màn quản trị in nguyên mã máy đọc.
  ingest_interrupted: translatedTable({ why: KBL.holdWhyIngestInterrupted, todo: KBL.holdTodoIngestInterrupted }),
  link_only_requested: translatedTable({ why: KBL.holdWhyLinkOnlyRequested, todo: KBL.holdTodoLinkOnlyRequested }),
  link_fetch_auth_required: translatedTable({ why: KBL.holdWhyLinkFetchAuthRequired, todo: KBL.holdTodoLinkFetchAuthRequired }),
  link_fetch_redirected: translatedTable({ why: KBL.holdWhyLinkFetchRedirected, todo: KBL.holdTodoLinkFetchRedirected }),
  link_fetch_unreachable: translatedTable({ why: KBL.holdWhyLinkFetchUnreachable, todo: KBL.holdTodoLinkFetchUnreachable }),
  link_fetch_oversize: translatedTable({ why: KBL.holdWhyLinkFetchOversize, todo: KBL.holdTodoLinkFetchOversize }),
  link_fetch_not_a_document: translatedTable({ why: KBL.holdWhyLinkFetchNotADocument, todo: KBL.holdTodoLinkFetchNotADocument }),
};

export function docHoldNote(doc: {
  status?: string | null; error_code?: string | null;
}): { why: string; todo: string } | null {
  if (!doc.status || !DOC_HELD_STATUSES.includes(doc.status)) return null;
  return DOC_HOLD_REASON[doc.error_code ?? ""] ?? null;
}

/**
 * R-10 (#6) — mức độ XỬ LÝ của một văn bản đã `ready`, suy từ số thô backend trả
 * (nó cố ý không trả verdict: chữ ở đây đổi được mà không cần release BE).
 *
 * Ba trạng thái phân biệt được điều mà "Sẵn dùng" che mất:
 *  - **Chưa trích được chữ** — `chunk_count = 0`: văn bản "sẵn dùng" nhưng không
 *    trả lời được câu nào (parse ra rỗng / PDF scan chưa OCR).
 *  - **Xử lý một phần** — có chữ nhưng CHƯA có câu hỏi đáp nào được duyệt: Tím trả
 *    lời được từ văn bản (T2) nhưng chưa có câu trả lời nhanh (T1).
 *  - **Hoàn tất** — có chữ và có ít nhất một FAQ đã duyệt.
 *
 * `processing` CHỈ có ở `GET /kb/documents/{id}` (không có trong danh sách), nên ở
 * bảng danh sách hàm này chỉ kết luận được tới mức "chưa trích được chữ" (từ
 * `chunk_count`) rồi trả `null` — KHÔNG đoán "hoàn tất" từ dữ liệu không có.
 * Văn bản chưa `ready` ⇒ `null` (nhãn vòng đời `docStatusLabel` đã nói đủ).
 */
export function processingLabel(doc: {
  status?: string | null; chunk_count?: number; processing?: KbDocumentProcessing | null;
}): KbLabel | null {
  if (doc.status !== "ready") return null;
  const chunks = doc.processing?.chunk_count ?? doc.chunk_count ?? 0;
  if (chunks === 0) {
    return kbLabel(KBL.procNoText, "bg-status-err-bg text-status-err");
  }
  if (!doc.processing) return null;
  if ((doc.processing.faq_published ?? 0) === 0) {
    return kbLabel(KBL.procPartial, "bg-status-warn-bg text-status-warn");
  }
  return kbLabel(KBL.procDone, "bg-status-ok-bg text-status-ok");
}

/**
 * Bộ lọc hiệu lực của kho văn bản (R-10). Giá trị là từ vựng backend
 * (`?effective=`, sai giá trị ⇒ 422) — so với `CURRENT_DATE` của DB, không phải
 * giờ máy người dùng, nên kết quả khớp đúng cái retrieval coi là còn hiệu lực.
 */
export const EFFECTIVE_FILTERS: { id: KbEffectiveFilter; label: string }[] = [
  { id: "current", get label() { return t(KBL.effCurrent); } },
  { id: "expired", get label() { return t(KBL.effExpired); } },
  { id: "future", get label() { return t(KBL.effFuture); } },
];

/**
 * Nguồn chữ của văn bản (`kb_document.provenance` — spec kb-ocr-scanned-pdf R-7).
 * CHỈ OCR có nhãn: chữ đọc từ lớp text của PDF là đường bình thường, không cần
 * gắn cờ. `null` ⇒ không hiện gì (một chỗ duy nhất cho chữ — rules.md §3.7).
 */
export function docProvenanceLabel(provenance: string | null | undefined): string | null {
  return provenance === "ocr" ? t(KBL.ocrProvenance) : null;
}

/**
 * Lý do câu hỏi vào backlog — khóa lấy từ `kb_answer.REASON_*` và
 * `kb_answer_verify.REASON_*` / `kb_evidence_admit.REASON_*` (không tự đặt tên khác).
 */
const UNANSWERED_REASON: Record<string, string> = translatedTable({
  no_retrieval_hits: KBL.unansweredNoRetrievalHits,
  evidence_below_threshold: KBL.unansweredEvidenceBelowThreshold,
  router_out_of_scope: KBL.unansweredRouterOutOfScope,
  no_citation_marker: KBL.unansweredNoCitationMarker,
  citation_not_retrieved: KBL.unansweredCitationNotRetrieved,
  claim_not_in_cited_chunk: KBL.unansweredClaimNotInCitedChunk,
  redaction_sentinel_leftover: KBL.unansweredRedactionSentinelLeftover,
  no_lexical_support: KBL.unansweredNoLexicalSupport,
  kb_conflict_open: KBL.unansweredKbConflictOpen,
  composer_no_answer: KBL.unansweredComposerNoAnswer,
  section_no_evidence: KBL.unansweredSectionNoEvidence,
  ask_back_limit: KBL.unansweredAskBackLimit,
  uncited_content_sentence: KBL.unansweredUncitedContentSentence,
  followup_off_topic: KBL.unansweredFollowupOffTopic,
  subject_mismatch: KBL.unansweredSubjectMismatch,
  no_valid_citation: KBL.unansweredNoValidCitation,
});

export function unansweredReasonLabel(reason: string | null | undefined): string {
  if (!reason) return "—";
  return UNANSWERED_REASON[reason] ?? reason;
}

/** Khoảng hiệu lực, dạng người đọc được. */
export function effectiveWindow(from: string | null, to: string | null): string {
  if (!from && !to) return t(KBL.noWindow);
  if (from && to) return `${from} → ${to}`;
  if (from) return t(KBL.windowFrom, { from });
  return t(KBL.windowTo, { to });
}

/** Nhãn quyền xem (audience) — tách biệt với phạm vi áp dụng (R-03 vs R-17). */
export function audienceLabel(audience: { kind: string; value?: string | null }[] | null | undefined): string {
  const rows = audience ?? [];
  if (rows.length === 0) return t(KBL.audNone);
  if (rows.some((a) => a.kind === "all")) return t(KBL.audAll);
  return rows.map((a) => t(a.kind === "group" ? KBL.audGroup : KBL.audRole, { v: a.value ?? "" })).join(", ");
}

// ── Vòng đời văn bản (spec kb-doc-faq-lifecycle R-1 · R-15) ─────────────────────
// Khoá là giá trị máy đọc của backend (`kb_document.lifecycle_status`,
// `kb_warnings.WARNING_KINDS`); chữ tiếng Việt chỉ ở đây, không rải trong component.

const DOC_LIFECYCLE: Record<string, KbLabel> = {
  ocr_review: kbLabel(KBL.docLifeOcrReview, "bg-status-warn-bg text-status-warn"),
  ocr_rejected: kbLabel(KBL.docLifeOcrRejected, NEUTRAL),
  pending_effective: kbLabel(KBL.docLifePendingEffective, "bg-status-info-bg text-status-info"),
  effective: kbLabel(KBL.docLifeEffective, "bg-status-ok-bg text-status-ok"),
  removed: kbLabel(KBL.docLifeRemoved, NEUTRAL),
  expired: kbLabel(KBL.docLifeExpired, NEUTRAL),
  superseded: kbLabel(KBL.docLifeSuperseded, NEUTRAL),
  replace_rejected: kbLabel(KBL.docLifeReplaceRejected, NEUTRAL),
};

/** Nhãn trạng thái NGHIỆP VỤ của văn bản; `null` = văn bản trước vòng đời ⇒ "—". */
export function docLifecycleLabel(status: string | null | undefined): KbLabel {
  if (!status) return { text: "—", cls: NEUTRAL };
  return DOC_LIFECYCLE[status] ?? { text: status, cls: NEUTRAL };
}

/** Loại cảnh báo (R-15 / BR-06 / BR-15) — nhãn + câu giải thích ngắn + nhãn mốc `since`. */
export const WARNING_KIND_LABELS: Record<string, { text: string; hint: string; since: string }> = {
  empty_faq_serving: translatedTable({ text: KBL.warnTextEmptyFaqServing, hint: KBL.warnHintEmptyFaqServing, since: KBL.warnSinceEmptyFaqServing }),
  empty_faq_not_serving: translatedTable({ text: KBL.warnTextEmptyFaqNotServing, hint: KBL.warnHintEmptyFaqNotServing, since: KBL.warnSinceEmptyFaqNotServing }),
  cutover_overdue: translatedTable({ text: KBL.warnTextCutoverOverdue, hint: KBL.warnHintCutoverOverdue, since: KBL.warnSinceCutoverOverdue }),
  ocr_over_sla: translatedTable({ text: KBL.warnTextOcrOverSla, hint: KBL.warnHintOcrOverSla, since: KBL.warnSinceOcrOverSla }),
  expiring_soon: translatedTable({ text: KBL.warnTextExpiringSoon, hint: KBL.warnHintExpiringSoon, since: KBL.warnSinceExpiringSoon }),
  // v2 R-32.
  faq_over_sla: translatedTable({ text: KBL.warnTextFaqOverSla, hint: KBL.warnHintFaqOverSla, since: KBL.warnSinceFaqOverSla }),
  // #2737 R-7 — quyền xem có nhóm / vai trò không có trong danh bạ (`since` luôn null ⇒ "—").
  audience_unmatched: translatedTable({ text: KBL.warnTextAudienceUnmatched, hint: KBL.warnHintAudienceUnmatched, since: KBL.warnSinceAudienceUnmatched }),
};

export function warningKindLabel(kind: string): { text: string; hint: string; since: string } {
  return WARNING_KIND_LABELS[kind] ?? { text: kind, hint: "", since: t(KBL.warnSinceDefault) };
}

/** Kết quả xác nhận thay thế (UC8) — nói trước và nói lại sau khi làm. */
export const REPLACEMENT_OUTCOME_LABELS: Record<string, string> = translatedTable({
  cut_over: KBL.outcomeCutOver,
  deferred: KBL.outcomeDeferred,
  independent: KBL.outcomeIndependent,
});
