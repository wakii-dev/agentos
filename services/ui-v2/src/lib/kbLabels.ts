/**
 * Nhãn tiếng Việt + semantic token class cho kho văn bản (zero-jargon).
 * Cùng pattern với `lib/labels.ts` (text + cls, không raw palette — rules.md §3.7).
 */
import type { KbVerdict } from "@/lib/kbTypes";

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
  confirming: "Đang gửi việc…",
  started: "Đã gửi việc. Theo dõi kết quả ở trang lượt chạy.",
  cancelled: "Đã bỏ qua việc này.",
  openRun: "Xem lượt chạy",
  confirmFailed: "Chưa gửi được việc — anh chị thử lại giúp em.",
  clarifyGroup: "Chọn việc anh chị muốn làm",
  steps: (done: number, total: number) => (total ? `Bước ${done}/${total}` : ""),
} as const;

/** Màu thẻ tình hình chạy theo `runs.status` (semantic token, không raw palette). */
export function runPhaseCls(phase: string): string {
  if (phase === "succeeded") return "bg-status-ok-bg text-status-ok";
  if (phase === "failed" || phase === "degraded") return "bg-status-err-bg text-status-err";
  if (phase === "awaiting_approval" || phase === "awaiting_login") return "bg-status-warn-bg text-status-warn";
  return "bg-status-info-bg text-status-info";
}

const VERDICT: Record<string, KbLabel> = {
  abstained: { text: "Không đủ căn cứ", cls: "bg-status-warn-bg text-status-warn" },
  verify_failed: { text: "Không xác minh được", cls: "bg-status-err-bg text-status-err" },
  needs_scope: { text: "Cần chọn phạm vi", cls: "bg-status-info-bg text-status-info" },
  needs_clarify: { text: "Cần làm rõ", cls: "bg-status-info-bg text-status-info" },
};

export function verdictLabel(verdict: KbVerdict | null | undefined): KbLabel | null {
  if (!verdict || verdict === "answered") return null;
  return VERDICT[verdict] ?? { text: verdict, cls: NEUTRAL };
}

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
};

export function docStatusLabel(status: string | null | undefined): KbLabel {
  if (!status) return { text: "—", cls: NEUTRAL };
  return DOC_STATUS[status] ?? { text: status, cls: NEUTRAL };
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
