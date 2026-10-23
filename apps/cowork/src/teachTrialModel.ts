/**
 * Chiếu phán quyết "chạy thử" (envelope `POST /teach/{id}/trial`) sang thứ người
 * dùng đọc được — **thuần**, test được bằng dữ liệu cố định (spec
 * cowork-teach-trial-preview). Là chỗ DUY NHẤT ở webview Cowork biết hình dạng
 * verdict của `trial_runner`; mọi field đọc phòng thủ (thiếu → rỗng, KHÔNG bịa).
 * Khuôn tham chiếu: Portal `services/ui-v2/src/lib/teachApi.ts` (`TeachTrialVerdict`).
 */

/** Một bước trong kết quả chạy thử. */
export type TrialRowView = {
  readonly name: string;
  readonly status: string;
  /** Tóm tắt kết quả bước (nếu có). */
  readonly summary: string;
  /** Lỗi của bước (nếu có). */
  readonly error: string;
};

/** Phán quyết chạy thử đã chiếu — cái `TrialResultView` render. */
export type TrialResultView = {
  /** `pass` | `simulated` | `error` | `partial` | `not_ready` | `` (chưa đọc được). */
  readonly overall: string;
  /** Có bước nào bị giả lập (không có bản ghi/nguồn thật) — cảnh báo nhẹ. */
  readonly anySimulated: boolean;
  /** Chưa sẵn sàng (thiếu cột/nguồn) — kèm lý do chặn. */
  readonly notReady: boolean;
  readonly rows: readonly TrialRowView[];
  /** Lý do chặn (khi not_ready) — câu người đọc được từ BE. */
  readonly blocking: readonly string[];
};

function asRecord(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
}
function asArray(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}
function asString(v: unknown): string {
  return typeof v === "string" ? v : "";
}

/** Bóc `data` khỏi envelope `{ok, data}`; một số route trả phẳng. */
function unwrap(envelope: unknown): Record<string, unknown> {
  const root = asRecord(envelope);
  return "data" in root ? asRecord(root.data) : root;
}

/** Chiếu verdict trial từ envelope — rỗng khi chưa đọc được (không bịa). */
export function teachTrialView(envelope: unknown): TrialResultView {
  const data = unwrap(envelope);
  const rows = asArray(data.results).map((raw): TrialRowView => {
    const r = asRecord(raw);
    return {
      name: asString(r.skill_name).trim() || asString(r.skill_id).trim(),
      status: asString(r.status).trim(),
      summary: asString(r.output_summary).trim(),
      error: asString(r.error).trim(),
    };
  });
  const blocking = asArray(data.blocking)
    .map((raw) => asString(asRecord(raw).message).trim())
    .filter((text) => text !== "");
  return {
    overall: asString(data.overall_status).trim(),
    anySimulated: data.any_simulated === true,
    notReady: data.not_ready === true,
    rows,
    blocking,
  };
}

/** Câu trạng thái tổng tiếng Việt cho phán quyết (không dùng từ kỹ thuật). */
export function trialOverallLabel(view: TrialResultView): string {
  if (view.notReady) return "Chưa chạy thử được — còn thiếu thông tin.";
  switch (view.overall) {
    case "pass":
      return view.anySimulated
        ? "Chạy thử xong (một vài bước là giả lập vì chưa có bản ghi thật)."
        : "Chạy thử xong — các bước đều chạy được.";
    case "simulated":
      return "Chạy thử xong nhưng một số bước chỉ giả lập — cần bản ghi thật để chắc.";
    case "fail":
    case "error":
      return "Chạy thử có bước chưa đạt — xem chi tiết bên dưới.";
    case "partial":
      return "Chạy thử dở dang — có bước chưa chạy được.";
    case "":
      return "Chưa đọc được kết quả chạy thử.";
    default:
      return `Kết quả chạy thử: ${view.overall}.`;
  }
}
