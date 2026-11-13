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
  /** So cột đầu ra cuối với đầu ra mong muốn (R-4) — `null` khi BE không gửi. */
  readonly outputCheck: TrialOutputCheckView | null;
  /** Vài dòng đầu của đầu ra cuối (≤ 5 dòng, BE đã cắt) — `null` khi BE không gửi. */
  readonly outputPreview: TrialOutputPreviewView | null;
};

/** `output_check` của `trial_output_check.check` (BE). */
export type TrialOutputCheckView = {
  /** `match` | `mismatch` | `unknown`. */
  readonly status: string;
  readonly expected: readonly string[];
  readonly actual: readonly string[];
  readonly missing: readonly string[];
  readonly extra: readonly string[];
};

/** `output_preview` = `{columns, rows}` (mọi ô đã là chuỗi). */
export type TrialOutputPreviewView = {
  readonly columns: readonly string[];
  readonly rows: readonly (readonly string[])[];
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
    outputCheck: outputCheckView(data.output_check),
    outputPreview: outputPreviewView(data.output_preview),
  };
}

function strings(v: unknown): string[] {
  return asArray(v).map((x) => asString(x)).filter((s) => s !== "");
}

function outputCheckView(raw: unknown): TrialOutputCheckView | null {
  const c = asRecord(raw);
  const status = asString(c.status).trim();
  if (status === "") return null;
  return {
    status,
    expected: strings(c.expected_columns),
    actual: strings(c.actual_columns),
    missing: strings(c.missing),
    extra: strings(c.extra),
  };
}

function outputPreviewView(raw: unknown): TrialOutputPreviewView | null {
  const p = asRecord(raw);
  const columns = asArray(p.columns).map((x) => asString(x));
  if (columns.length === 0) return null;
  const rows = asArray(p.rows).map((r) => asArray(r).map((cell) => asString(cell)));
  return { columns, rows };
}

/** Câu so đầu ra (R-4) — `""` khi BE không gửi kết quả so. */
export function trialOutputCheckLabel(check: TrialOutputCheckView | null): string {
  if (check === null) return "";
  switch (check.status) {
    case "match":
      return "Đầu ra có đủ các cột mong muốn.";
    case "mismatch":
      return `Đầu ra thiếu cột: ${check.missing.join(", ")}.`;
    case "unknown":
      return "Chưa có mẫu đầu ra để so — anh chị xem bảng bên dưới có đúng ý không.";
    default:
      return "";
  }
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
