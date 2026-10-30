/**
 * Nhãn tiếng Việt cho từ vựng ĐÓNG của vòng tự học KB (spec kb-learning-loop). Nhãn NHÓM
 * nguyên nhân KHÔNG ở đây — chúng là dữ liệu của bộ luật (`GET /kb/unanswered/groups` →
 * `groups[].label`), màn tra qua `groupLabel`. Mã lạ ⇒ hiện nguyên mã (không bịa nhãn).
 * `kbLearningLabels.test.ts` so các bảng enum với `contracts/generated/ts/openapi.ts`.
 */
import { ApiError } from "@/lib/http";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type {
  KbComponentStatus, KbRegressionExpectedKind, KbRegressionRunStatus, KbUnansweredGroupDef,
} from "@/lib/kbLearningTypes";

const lookup = (table: Readonly<Record<string, string>>, v: string | null | undefined): string =>
  (v ? table[v] ?? v : "—");

// ── R-2 ──────────────────────────────────────────────────────────────────────

export const UNDIAGNOSED = "undiagnosed";
/** Nhóm "thiếu nội dung" (R-5) — mã của bộ luật `kb_unanswered_groups.fixture.json`. */
export const CONTENT_GAP_GROUP = "content_gap";

/** Nhãn nhóm theo từ vựng API trả kèm; `null` = dòng cũ chưa chẩn đoán. */
export function groupLabel(code: string | null | undefined, vocab: readonly KbUnansweredGroupDef[]): string {
  if (!code || code === UNDIAGNOSED) return "Chưa chẩn đoán";
  return vocab.find((g) => g.code === code)?.label ?? code;
}

/** Trạng thái bộ xếp hạng lại ghi trong trace (`backends.rerank` / `rerank_status`). */
export const TRACE_RERANK_LABELS: Readonly<Record<string, string>> = {
  applied: "Đã xếp hạng lại",
  not_applied: "Không xếp hạng lại (tắt hoặc lỗi)",
  skipped: "Bỏ qua (ít kết quả)",
  off: "Đang tắt",
  degraded: "Đang lỗi tạm thời",
  misconfigured: "Cấu hình sai",
};
export const traceRerankLabel = (v: string | null | undefined) => lookup(TRACE_RERANK_LABELS, v);

// ── R-3 ──────────────────────────────────────────────────────────────────────

export const EXPECTED_KIND_LABELS: Readonly<Record<KbRegressionExpectedKind, string>> = {
  answer_from_document: "Trả lời từ văn bản",
  ask_back: "Hỏi lại",
  refuse_correctly: "Từ chối đúng",
};
export const expectedKindLabel = (v: string) => lookup(EXPECTED_KIND_LABELS, v);

export const RUN_STATUS_LABELS: Readonly<Record<KbRegressionRunStatus, string>> = {
  queued: "Đang chờ",
  running: "Đang chạy",
  completed: "Hoàn tất",
  stopped: "Đã dừng",
  failed: "Lỗi",
};
export const runStatusLabel = (v: string) => lookup(RUN_STATUS_LABELS, v);

export const RUN_STATUS_TONE: Readonly<Record<string, string>> = {
  queued: "bg-card-2 text-muted",
  running: "bg-status-info-bg text-status-info",
  completed: "bg-status-ok-bg text-status-ok",
  stopped: "bg-status-warn-bg text-status-warn",
  failed: "bg-status-err-bg text-status-err",
};

export const RUN_TRIGGER_LABELS: Readonly<Record<string, string>> = {
  nightly: "Hằng đêm",
  manual: "Chạy ngay",
};
export const runTriggerLabel = (v: string) => lookup(RUN_TRIGGER_LABELS, v);

export const STOP_REASON_LABELS: Readonly<Record<string, string>> = {
  kill_switch: "Chatbot đang tắt (kill switch)",
  time_budget: "Hết thời gian cho phép",
  dispatch_failed: "Không gửi được việc vào hàng đợi",
  ReplayIdentityUnavailable: "Chưa cấp danh tính chạy lại cho đơn vị",
};
export const stopReasonLabel = (v: string | null) => lookup(STOP_REASON_LABELS, v);

export const RESULT_OUTCOME_LABELS: Readonly<Record<string, string>> = {
  pass: "Đạt",
  fail: "Không đạt",
  error: "Lỗi",
};

/** `reason` của một kết quả — mã có hậu tố verdict (`expected_answer_got_<verdict>`). */
const RESULT_REASON_LABELS: Readonly<Record<string, string>> = {
  answered: "Đã trả lời đúng văn bản",
  answered_without_expected_document: "Trả lời nhưng không trích văn bản kỳ vọng",
  asked_back: "Đã hỏi lại",
  refused: "Đã từ chối",
  infra_error: "Lỗi hạ tầng",
};
const RESULT_REASON_PREFIX: readonly [string, string][] = [
  ["expected_answer_got_", "Kỳ vọng trả lời, nhận"],
  ["expected_ask_back_got_", "Kỳ vọng hỏi lại, nhận"],
  ["expected_refusal_got_", "Kỳ vọng từ chối, nhận"],
  ["transport_", "Lỗi kết nối"],
];
export function resultReasonLabel(v: string): string {
  if (RESULT_REASON_LABELS[v]) return RESULT_REASON_LABELS[v];
  for (const [prefix, label] of RESULT_REASON_PREFIX) {
    if (v.startsWith(prefix)) return `${label} ${v.slice(prefix.length)}`;
  }
  return v;
}

/** Tỉ lệ 0..1 → "87,5 %"; `null` ⇒ "—" (chưa có ca nào được chấm). */
export function passRateText(rate: number | null | undefined): string {
  if (rate === null || rate === undefined) return "—";
  return `${(Math.round(rate * 1000) / 10).toLocaleString("vi-VN")} %`;
}

// ── R-4 ──────────────────────────────────────────────────────────────────────

export const FAKE_REASON_LABELS: Readonly<Record<string, string>> = {
  junk_attribute: "Thuộc tính rác",
  unmapped_attribute: "Thuộc tính chưa có trong danh mục",
  different_subject: "Khác đối tượng",
  same_value_normalised: "Cùng giá trị sau chuẩn hoá",
};
export const fakeReasonLabel = (v: string) => lookup(FAKE_REASON_LABELS, v);

export const RECONCILE_OUTCOME_LABELS: Readonly<Record<string, string>> = {
  closed: "Đóng cờ",
  rolled_back_new_keyed_conflict: "Hoàn tác (sẽ tạo mâu thuẫn mới)",
  conflict_not_open: "Cờ đã được đóng trước đó",
  no_longer_fake: "Nay là mâu thuẫn thật",
  failed: "Lỗi",
};
export const reconcileOutcomeLabel = (v: string) => lookup(RECONCILE_OUTCOME_LABELS, v);

export const RECONCILE_SKIP_LABELS: Readonly<Record<string, string>> = {
  document_not_live: "Văn bản không còn hiệu lực",
  section_retired: "Mục đã gỡ",
  other_open_conflict: "Còn mâu thuẫn khác đang mở",
  no_scope: "Không xác định phạm vi",
  would_conflict_with_published: "Sẽ mâu thuẫn với dữ kiện đã xuất bản",
  sides_really_conflict: "Hai bên mâu thuẫn thật",
  already_published: "Đã xuất bản",
  rival_fact_missing: "Thiếu dữ kiện đối chiếu",
  rival_not_retracted_by_gate: "Dữ kiện đối chiếu không do cổng gỡ",
  new_fact_not_rejected_by_gate: "Dữ kiện mới không do cổng từ chối",
  unresolvable_subject: "Không xác định được đối tượng",
};
export const reconcileSkipLabel = (v: string) => lookup(RECONCILE_SKIP_LABELS, v);

// ── R-6 ──────────────────────────────────────────────────────────────────────

export const COMPONENT_LABELS: Readonly<Record<string, string>> = {
  rerank: "Bộ xếp hạng lại",
  embedding: "Mô hình nhúng (embedding)",
};
export const componentLabel = (v: string) => lookup(COMPONENT_LABELS, v);

export const COMPONENT_STATUS_LABELS: Readonly<Record<KbComponentStatus, string>> = {
  ok: "Hoạt động",
  degraded: "Lỗi tạm thời",
  misconfigured: "Cấu hình sai",
  off: "Đang tắt",
  unknown: "Chưa có quan sát",
};
export const componentStatusLabel = (v: string) => lookup(COMPONENT_STATUS_LABELS, v);

export const COMPONENT_STATUS_TONE: Readonly<Record<string, string>> = {
  ok: "bg-status-ok-bg text-status-ok",
  degraded: "bg-status-err-bg text-status-err",
  misconfigured: "bg-status-err-bg text-status-err",
  off: "bg-card-2 text-muted",
  unknown: "bg-card-2 text-muted",
};

/** Câu theo `reason` (handoff stage-1 rerank). Mã `http_<n>` khác ⇒ "Máy chủ trả lỗi n". */
const HEALTH_REASON_LABELS: Readonly<Record<string, string>> = {
  ok: "Bình thường",
  config: "Cấu hình máy chủ xếp hạng sai (thiếu URL hoặc URL có /rerank)",
  http_404: "Sai đường dẫn hoặc model",
  http_400: "Thiếu model",
  http_422: "Sai kiểu máy chủ (tei/vllm)",
  shape: "Máy chủ trả dữ liệu sai dạng",
  dimension: "Số chiều vector không khớp",
  timeout: "Quá thời gian chờ",
  connection: "Không kết nối được máy chủ",
  status: "Máy chủ trả mã lỗi",
  blocked: "Lời gọi bị chặn bởi cổng mạng",
  body: "Phản hồi không đọc được",
  error: "Lỗi không xác định",
  backend_off: "Đã tắt trong cấu hình",
  not_probed_local: "Chưa kiểm trên máy này",
  not_observed: "Chưa có lượt nào dùng tới",
  probe_error: "Kiểm thử lỗi",
};
export function healthReasonLabel(v: string): string {
  if (HEALTH_REASON_LABELS[v]) return HEALTH_REASON_LABELS[v];
  const http = /^http_(\d{3})$/.exec(v);
  return http ? `Máy chủ trả lỗi ${http[1]}` : v;
}

// ── Lỗi ──────────────────────────────────────────────────────────────────────

const ERROR_MESSAGES: Readonly<Record<string, string>> = {
  REGRESSION_CASE_EXISTS: "Câu này đã là ca kiểm.",
  REDACTION_FAILED: "Không che được dữ liệu cá nhân của câu hỏi — chưa lưu ca kiểm. Thử lại sau.",
  REGRESSION_RUN_ACTIVE: "Đang có một lần chạy chờ hoặc đang chạy — đợi lần đó xong.",
  REGRESSION_QUEUE_UNAVAILABLE: "Không gửi được việc chạy vào hàng đợi — lần chạy được ghi là lỗi.",
  RECONCILE_PLAN_STALE: "Kế hoạch đã cũ (luật hoặc dữ liệu đã đổi) — hãy lập kế hoạch lại.",
  RECONCILE_PLAN_NOT_FOUND: "Không tìm thấy kế hoạch — hãy lập kế hoạch lại.",
};

/**
 * Mã lỗi của các route này. FastAPI bọc `{detail:{error}}`; riêng 503 của "Chạy ngay" trả
 * thẳng `{error}` (JSONResponse) — đọc cả hai dạng, KHÔNG đọc câu chữ.
 */
export function learningErrorCode(err: unknown): string | null {
  if (!(err instanceof ApiError) || !err.body) return null;
  try {
    const parsed = JSON.parse(err.body) as { error?: unknown; detail?: { error?: unknown } };
    const code = typeof parsed.detail === "object" && parsed.detail ? parsed.detail.error : parsed.error;
    return typeof code === "string" ? code : null;
  } catch {
    return null;
  }
}

export function learningErrorMessage(err: unknown, fallback: string): string {
  const code = learningErrorCode(err);
  if (code && ERROR_MESSAGES[code]) return ERROR_MESSAGES[code];
  return faqErrorMessage(err, fallback);
}
