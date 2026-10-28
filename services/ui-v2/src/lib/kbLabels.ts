/**
 * Nhãn tiếng Việt + semantic token class cho kho văn bản (zero-jargon).
 * Cùng pattern với `lib/labels.ts` (text + cls, không raw palette — rules.md §3.7).
 */
import {
  TIER_ACTION, TIER_BUSY, TIER_OUT_OF_SCOPE, TIER_PAUSED, type KbDocumentProcessing, type KbVerdict,
} from "@/lib/kbTypes";
import type { KbEffectiveFilter } from "@/lib/kbDocTypes";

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
  name: "Tím",
  /** Nhãn dưới tên trên bóng chat — nói rõ Tím làm gì, tránh kỳ vọng sai. */
  role: "nhân viên số tra quy định",
  greetingTitle: "Hiii, Tím đây 💜",
  greetingHint:
    "Tím tra quy định, quy trình nội bộ giúp anh chị. Anh chị hỏi bằng tiếng Việt thật thoải mái nha — Tím trả lời kèm trích dẫn văn bản, chỗ nào chưa đủ căn cứ thì Tím nói thẳng là chưa biết.",
  suggestionsTitle: "Thử hỏi Tím mấy câu này nhé:",
  /** Gợi ý chung cho mọi đơn vị — không gắn với một tenant hay một văn bản nào. */
  suggestions: [
    "Nghỉ phép năm được mấy ngày?",
    "Thử việc có được nghỉ phép không?",
    "Công tác phí đi tỉnh tính thế nào?",
  ],
  understoodAs: "Tím hiểu câu hỏi là:",
  contactPrefix: "Đầu mối giúp anh chị:",
  composing: "Tím đang soạn câu trả lời…",
  clarifyTitle: "Anh chị đang hỏi về trường hợp nào thế?",
  questionLabel: "Câu hỏi của anh chị",
  questionPlaceholder: "Ví dụ: Thử việc được bao nhiêu ngày phép năm?",
  composerHint:
    "Enter để gửi · Shift+Enter để xuống dòng. Câu nào Tím trả lời cũng kèm căn cứ từ văn bản.",
  pageDesc:
    "Hỏi Tím bằng tiếng Việt về quy định, quy trình nội bộ. Câu nào Tím cũng trả lời kèm căn cứ từ văn bản; chưa đủ căn cứ thì Tím từ chối chứ không đoán.",
} as const;

/**
 * Nhãn phạm vi hội thoại (R-5 phương án B — spec kb-entity-layer). Đây là UI
 * chrome, giọng TRUNG TÍNH (không phải giọng Tím): nói rõ hội thoại đang xem
 * trong phạm vi nào + cách bỏ chọn. Option B KHÔNG mở rộng phạm vi tổ tiên lúc
 * truy xuất, nên người dùng cần biết "ống kính" đang áp để hiểu vì sao không
 * thấy nội dung của phạm vi khác. Một chỗ duy nhất cho chữ — không rải trong
 * component (rules.md §3.7).
 */
export const SCOPE_BANNER = {
  /** Tiền tố nhãn bền vững khi hội thoại đang ghim một phạm vi. */
  viewingPrefix: "Đang xem phạm vi:",
  /** Lời nhắc ngắn vì sao chỉ thấy nội dung trong phạm vi này. */
  hint: "Chỉ hiện nội dung thuộc đúng phạm vi này.",
  /** Nút gỡ phạm vi — lượt hỏi kế sẽ gửi clear_scope (ADR-0054 §2). */
  clear: "Bỏ chọn phạm vi",
  /** aria-label đầy đủ cho nút (chứa nhãn hiển thị — WCAG 2.5.3). */
  clearAria: "Bỏ chọn phạm vi đang xem",
} as const;

/**
 * Lý do KHÔNG trả lời (R-07). `answered` không có nhãn — câu trả lời bình thường
 * không cần gắn cờ.
 */
/**
 * Chữ trên thẻ của Cổng ý định (spec tax-reconciliation-onboarding R-1). Câu dẫn
 * của lượt do BE soạn (`done.reply`); ở đây chỉ là nhãn nút / trạng thái thẻ.
 */
export const INTENT_CARD = {
  openRun: "Xem lượt chạy",
  clarifyGroup: "Chọn việc anh chị muốn làm",
  steps: (done: number, total: number) => (total ? `Bước ${done}/${total}` : ""),
} as const;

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
  abstained: { text: "Không đủ căn cứ", cls: "bg-status-warn-bg text-status-warn" },
  verify_failed: { text: "Không xác minh được", cls: "bg-status-err-bg text-status-err" },
  needs_scope: { text: "Cần chọn phạm vi", cls: "bg-status-info-bg text-status-info" },
  needs_clarify: { text: "Cần làm rõ", cls: "bg-status-info-bg text-status-info" },
  // kb-harness-hardening R-1: một chặng harness lỗi (retrieval/embedding/DB/LLM hết
  // lượt thử). KHÔNG BAO GIỜ nói "thiếu căn cứ" — đó chính là cái nhãn R-1 đi xoá:
  // outage của mình không phải lỗ hổng kho văn bản. Giữ cả ở đây lẫn ở `TIER_BUSY`
  // bên dưới vì `tier` có thể là null (`DONE_DEFAULTS`), và nếu không có dòng này
  // thì nhánh dự phòng in nguyên chuỗi máy đọc `infra_error` cho người dùng.
  infra_error: { text: "Hệ thống đang bận", cls: "bg-status-warn-bg text-status-warn" },
  // v2 R-40: công tắc tạm dừng chatbot đang tắt — không phải "thiếu căn cứ".
  paused: { text: "Chatbot tạm dừng", cls: "bg-status-warn-bg text-status-warn" },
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
  [TIER_OUT_OF_SCOPE]: {
    text: "Ngoài phạm vi kho văn bản",
    cls: "bg-status-info-bg text-status-info",
  },
  // Không khẳng định "hệ thống nhân sự chưa kết nối" hay "chưa hỗ trợ": FE không biết
  // trạng thái kết nối, và lượt xin nghỉ có thẻ đăng ký ngay bên dưới (spec
  // leave-request-direct-inside R-7). Nhãn chỉ nói đây là việc cần thao tác, không
  // phải câu tra cứu thiếu căn cứ.
  [TIER_ACTION]: {
    text: "Việc cần thao tác",
    cls: "bg-status-info-bg text-status-info",
  },
  // kb-harness-hardening R-1 + R-13 (admission): lượt bị chặn vì HỆ THỐNG. Hai nguồn
  // đổ về tier này với verdict KHÁC nhau — cửa admission quá tải (`abstained`) và một
  // chặng harness lỗi (`infra_error`) — nên nhãn đặt trên TIER để cả hai nói đúng một
  // câu. Không có dòng này, lượt quá tải bị dán "Không đủ căn cứ", tức vẫn nói "kho
  // văn bản của mình thiếu" về một câu chưa ai đi tìm.
  [TIER_BUSY]: {
    text: "Hệ thống đang bận",
    cls: "bg-status-warn-bg text-status-warn",
  },
  // v2 R-40: hàng transcript lưu `verdict NULL` + `tier = "paused"` — nhãn đặt cả trên TIER.
  [TIER_PAUSED]: {
    text: "Chatbot tạm dừng",
    cls: "bg-status-warn-bg text-status-warn",
  },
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
export const CLARIFY_ESCAPE_LABEL =
  "Không phải mấy trường hợp trên — Tím trả lời theo mục sát nhất nha";

/**
 * Dòng trạng thái tiến trình khi đang trả lời (frame `progress`, T-14 / OQ-9 b).
 * UI chrome — giọng TRUNG TÍNH (không phải giọng Tím). Một chỗ duy nhất cho chữ,
 * không rải trong component (rules.md §3.7). Stage lạ ⇒ "" (ẩn dòng trạng thái).
 */
export function progressLabel(stage: string | null | undefined, count?: number): string {
  switch (stage) {
    case "searching":
      return "Đang tìm trong kho văn bản…";
    case "found":
      return `Đã tìm thấy ${count ?? 0} đoạn liên quan…`;
    case "composing":
      return "Đang soạn câu trả lời…";
    case "checking":
      return "Đang kiểm chứng với văn bản gốc…";
    default:
      return "";
  }
}

/** Trạng thái vòng đời văn bản (R-02) — ingest sở hữu processing/ready/failed. */
const DOC_STATUS: Record<string, KbLabel> = {
  processing: { text: "Đang xử lý", cls: "bg-status-info-bg text-status-info" },
  ready: { text: "Sẵn dùng", cls: "bg-status-ok-bg text-status-ok" },
  failed: { text: "Lỗi xử lý", cls: "bg-status-err-bg text-status-err" },
  superseded: { text: "Đã bị thay thế", cls: "bg-status-warn-bg text-status-warn" },
  archived: { text: "Đã gỡ", cls: NEUTRAL },
  /**
   * Chữ do OCR sinh, CHƯA được dùng để trả lời tới khi người có `kb.admin` duyệt
   * (spec kb-ocr-scanned-pdf R-7): tông cảnh báo vì đây là hàng chờ cần người xử
   * lý, không phải trạng thái bình thường.
   */
  ocr_review: { text: "Chờ duyệt OCR", cls: "bg-status-warn-bg text-status-warn" },
  /**
   * R-8 · R-12 — ingest ĐỌC được văn bản nhưng nội dung không đủ để làm căn cứ
   * (chỉ dẫn chiếu phụ lục, hoặc chữ vỡ quá ngưỡng). KHÔNG phải `ready`, nên truy
   * xuất không bao giờ lấy nó làm căn cứ; hàng chờ HR nạp tiếp (`docHoldNote` nói
   * rõ vì sao + cần làm gì).
   */
  incomplete: { text: "Chưa đầy đủ", cls: "bg-status-warn-bg text-status-warn" },
  /**
   * R-17 nhánh (b) — chỉ có metadata + liên kết QMS, CHƯA có nội dung. Cũng không
   * phải `ready`: thấy được ở màn quản trị nhưng không bao giờ là căn cứ trả lời.
   */
  link_only: { text: "Chỉ có liên kết", cls: "bg-status-info-bg text-status-info" },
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
  incomplete_attachment_missing: {
    why: "Văn bản chỉ dẫn chiếu phụ lục/biểu mẫu mà không có nội dung chi tiết, nên không trả lời được câu nào.",
    todo: "Nạp bản ĐẦY ĐỦ (kèm phụ lục/biểu mẫu) rồi tải lên lại — bản hiện tại được giữ ngoài phần trả lời.",
  },
  incomplete_broken_text: {
    why: "Chữ trích ra từ tệp bị vỡ quá nhiều (dính/tách sai âm tiết) nên đọc không đúng.",
    todo: "Tải lên bản PDF xuất trực tiếp từ Word, hoặc gửi bản .docx — bản in rồi scan thường cho chữ vỡ.",
  },
  // kb-faq-admin-restore R-7 (RCA F-8): trang ở liên kết chỉ là lời nhắc "bật
  // JavaScript" (trang ứng dụng web render phía trình duyệt) — `doc_quality`
  // `EMPTY_TEXT_ERROR_CODE`. Không có bản dịch thì màn quản trị in nguyên mã.
  incomplete_empty_text: {
    why: "Trang ở liên kết chỉ trả về dòng “cần bật JavaScript” — hệ thống không đọc được nội dung thật nên không trả lời được câu nào.",
    todo: "Tải lên bản PDF/DOCX của văn bản, hoặc dùng liên kết tải trực tiếp tệp thay vì liên kết tới trang web ứng dụng.",
  },
  broken_text: {
    why: "Chữ trích ra từ tệp bị vỡ quá nhiều nên hệ thống từ chối nạp.",
    todo: "Tải lên bản PDF xuất trực tiếp từ Word, hoặc gửi bản .docx.",
  },
  // kb-harness-hardening R-4: lượt nạp bị kết thúc TỪ BÊN NGOÀI (worker hết bộ nhớ /
  // quá hạn heartbeat) nên chính nó không kịp ghi lý do; workflow ghi hộ
  // (`activities/kb_ingest.INGEST_INTERRUPTED_ERROR_CODE`). Trước đây dòng này đứng
  // `processing` mãi; không có bản dịch thì màn quản trị in nguyên mã máy đọc.
  ingest_interrupted: {
    why: "Lượt nạp bị dừng giữa đường (hết bộ nhớ hoặc quá thời gian) nên tệp chưa được đọc xong.",
    todo: "Nạp lại tệp này — nếu lặp lại, tải lên ít tệp hơn một lượt và báo vận hành.",
  },
  link_only_requested: {
    why: "Chỉ lưu liên kết theo yêu cầu — chưa có nội dung để trả lời.",
    todo: "Bỏ chọn “Chỉ lưu liên kết” và tạo lại nếu muốn hệ thống đọc nội dung từ liên kết.",
  },
  link_fetch_auth_required: {
    why: "Liên kết yêu cầu đăng nhập nên hệ thống không đọc được nội dung.",
    todo: "Tải tệp lên trực tiếp, hoặc nhờ vận hành mở quyền đọc cho hệ thống (host vào danh sách tin cậy).",
  },
  link_fetch_redirected: {
    why: "Liên kết chuyển hướng (thường là trang đăng nhập) — hệ thống KHÔNG nạp trang chuyển hướng để tránh lấy trang đăng nhập làm nội dung quy định.",
    todo: "Dùng liên kết tải trực tiếp tệp, hoặc tải tệp lên.",
  },
  link_fetch_unreachable: {
    why: "Không lấy được nội dung từ liên kết (không truy cập được hoặc trả về rỗng).",
    todo: "Kiểm tra lại liên kết rồi tạo lại, hoặc tải tệp lên trực tiếp.",
  },
  link_fetch_oversize: {
    why: "Tệp ở liên kết quá lớn so với giới hạn nạp.",
    todo: "Tách bớt hoặc tải lên bản gọn hơn.",
  },
  link_fetch_not_a_document: {
    why: "Nội dung ở liên kết không phải văn bản đọc được (ảnh, tệp nén…).",
    todo: "Tải lên bản PDF/DOCX/XLSX của văn bản.",
  },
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
    return { text: "Chưa trích được chữ", cls: "bg-status-err-bg text-status-err" };
  }
  if (!doc.processing) return null;
  if ((doc.processing.faq_published ?? 0) === 0) {
    return { text: "Xử lý một phần", cls: "bg-status-warn-bg text-status-warn" };
  }
  return { text: "Hoàn tất", cls: "bg-status-ok-bg text-status-ok" };
}

/**
 * Bộ lọc hiệu lực của kho văn bản (R-10). Giá trị là từ vựng backend
 * (`?effective=`, sai giá trị ⇒ 422) — so với `CURRENT_DATE` của DB, không phải
 * giờ máy người dùng, nên kết quả khớp đúng cái retrieval coi là còn hiệu lực.
 */
export const EFFECTIVE_FILTERS: { id: KbEffectiveFilter; label: string }[] = [
  { id: "current", label: "Đang hiệu lực" },
  { id: "expired", label: "Đã hết hiệu lực" },
  { id: "future", label: "Hiệu lực sau" },
];

/**
 * Nguồn chữ của văn bản (`kb_document.provenance` — spec kb-ocr-scanned-pdf R-7).
 * CHỈ OCR có nhãn: chữ đọc từ lớp text của PDF là đường bình thường, không cần
 * gắn cờ. `null` ⇒ không hiện gì (một chỗ duy nhất cho chữ — rules.md §3.7).
 */
export function docProvenanceLabel(provenance: string | null | undefined): string | null {
  return provenance === "ocr" ? "chữ do OCR" : null;
}

/**
 * Lý do câu hỏi vào backlog — khóa lấy từ `kb_answer.REASON_*` và
 * `kb_answer_verify.REASON_*` (không tự đặt tên khác).
 */
const UNANSWERED_REASON: Record<string, string> = {
  no_retrieval_hits: "Không tìm thấy văn bản liên quan",
  evidence_below_threshold: "Đoạn trích không đủ căn cứ",
  router_out_of_scope: "Ngoài phạm vi kho văn bản",
  no_citation_marker: "Câu trả lời thiếu trích dẫn",
  citation_not_retrieved: "Trích dẫn không thuộc tập tìm được",
  claim_not_in_cited_chunk: "Con số/dữ kiện không có trong đoạn được trích",
  redaction_sentinel_leftover: "Lỗi khôi phục dữ liệu đã che",
  no_lexical_support: "Không có đoạn nào khớp từ khoá",
  kb_conflict_open: "Hai văn bản đang hiệu lực nói khác nhau",
  composer_no_answer: "Đoạn trích không trả lời được câu hỏi",
  section_no_evidence: "Mục được chọn không còn căn cứ",
  ask_back_limit: "Hỏi lại quá nhiều lần mà vẫn chưa rõ",
};

export function unansweredReasonLabel(reason: string | null | undefined): string {
  if (!reason) return "—";
  return UNANSWERED_REASON[reason] ?? reason;
}

/** Khoảng hiệu lực, dạng người đọc được. */
export function effectiveWindow(from: string | null, to: string | null): string {
  if (!from && !to) return "Không khai hiệu lực";
  if (from && to) return `${from} → ${to}`;
  if (from) return `Từ ${from}`;
  return `Đến ${to}`;
}

/** Nhãn quyền xem (audience) — tách biệt với phạm vi áp dụng (R-03 vs R-17). */
export function audienceLabel(audience: { kind: string; value?: string | null }[] | null | undefined): string {
  const rows = audience ?? [];
  if (rows.length === 0) return "Chưa khai (không ai đọc được)";
  if (rows.some((a) => a.kind === "all")) return "Tất cả trong tenant";
  return rows.map((a) => `${a.kind === "group" ? "Nhóm" : "Vai trò"}: ${a.value ?? ""}`).join(", ");
}

// ── Vòng đời văn bản (spec kb-doc-faq-lifecycle R-1 · R-15) ─────────────────────
// Khoá là giá trị máy đọc của backend (`kb_document.lifecycle_status`,
// `kb_warnings.WARNING_KINDS`); chữ tiếng Việt chỉ ở đây, không rải trong component.

const DOC_LIFECYCLE: Record<string, KbLabel> = {
  ocr_review: { text: "Chờ duyệt OCR", cls: "bg-status-warn-bg text-status-warn" },
  ocr_rejected: { text: "Từ chối duyệt OCR", cls: NEUTRAL },
  pending_effective: { text: "Chờ hiệu lực", cls: "bg-status-info-bg text-status-info" },
  effective: { text: "Hiệu lực", cls: "bg-status-ok-bg text-status-ok" },
  removed: { text: "Đã gỡ", cls: NEUTRAL },
  expired: { text: "Hết hiệu lực", cls: NEUTRAL },
  superseded: { text: "Bị thay thế", cls: NEUTRAL },
  replace_rejected: { text: "Từ chối thay thế", cls: NEUTRAL },
};

/** Nhãn trạng thái NGHIỆP VỤ của văn bản; `null` = văn bản trước vòng đời ⇒ "—". */
export function docLifecycleLabel(status: string | null | undefined): KbLabel {
  if (!status) return { text: "—", cls: NEUTRAL };
  return DOC_LIFECYCLE[status] ?? { text: status, cls: NEUTRAL };
}

/** Loại cảnh báo (R-15 / BR-06 / BR-15) — nhãn + câu giải thích ngắn + nhãn mốc `since`. */
export const WARNING_KIND_LABELS: Record<string, { text: string; hint: string; since: string }> = {
  empty_faq_serving: {
    text: "Đang tra cứu nhưng 0 FAQ",
    hint: "Văn bản đang được dùng để trả lời nhưng không còn FAQ Đã duyệt nào.",
    since: "Thiếu FAQ từ",
  },
  empty_faq_not_serving: {
    text: "Thiếu FAQ",
    hint: "Văn bản còn hiệu lực nhưng chưa có FAQ hoạt động (gồm lần AI không sinh được FAQ).",
    since: "Thiếu FAQ từ",
  },
  cutover_overdue: {
    text: "Cutover hoãn quá hạn",
    hint: "Bản thay thế đã tới ngày hiệu lực nhưng còn FAQ chưa duyệt — bản cũ vẫn đang phục vụ.",
    since: "Hiệu lực từ",
  },
  ocr_over_sla: {
    text: "OCR quá hạn duyệt",
    hint: "Văn bản chờ duyệt OCR lâu hơn số ngày làm việc cho phép.",
    since: "Chờ từ",
  },
  expiring_soon: {
    text: "Sắp hết hiệu lực",
    hint: "Văn bản sẽ hết hiệu lực trong vài ngày tới — cân nhắc tải bản thay thế.",
    since: "Hết hiệu lực ngày",
  },
  // v2 R-32.
  faq_over_sla: {
    text: "FAQ quá hạn duyệt",
    hint: "Có FAQ chờ trong chuỗi duyệt lâu hơn số ngày làm việc cho phép của phòng ban.",
    since: "Chờ từ",
  },
};

export function warningKindLabel(kind: string): { text: string; hint: string; since: string } {
  return WARNING_KIND_LABELS[kind] ?? { text: kind, hint: "", since: "Từ" };
}

/** Kết quả xác nhận thay thế (UC8) — nói trước và nói lại sau khi làm. */
export const REPLACEMENT_OUTCOME_LABELS: Record<string, string> = {
  cut_over: "Đã cutover: bản cũ chuyển sang “Bị thay thế”, FAQ của bản cũ được gỡ.",
  deferred: "Đã xác nhận. Cutover đang hoãn: bản cũ tiếp tục phục vụ, hệ thống tự cutover khi bản mới đủ điều kiện tra cứu.",
  independent: "Đã xác nhận. Bản cũ đã kết thúc từ trước nên văn bản này là văn bản độc lập.",
};
