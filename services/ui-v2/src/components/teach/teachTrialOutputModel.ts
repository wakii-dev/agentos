/**
 * Đầu ra của lần chạy thử (spec teach-unpivot-honest-build R-4): chiếu `output_check` +
 * `output_preview` của phán quyết (BE `trial_output_check`) sang thứ người dùng đọc.
 * Thuần, đọc phòng thủ (thiếu/sai kiểu → rỗng, KHÔNG bịa). Câu chữ cùng Cowork
 * `apps/cowork/src/teachTrialModel.ts::trialOutputCheckLabel`.
 */
import type { TrialOutputWire } from "@/lib/types";

/** Đầu ra của lần chạy thử: câu so + cột mong muốn/thật + bảng xem trước. */
export interface TeachTrialOutputView {
  /** `match` | `mismatch` | `unknown` | `` (BE không gửi kết quả so). */
  status: string;
  /** Câu tiếng Việt cho kết quả so, `""` khi không có. */
  label: string;
  expected: string[];
  actual: string[];
  missing: string[];
  preview: { columns: string[]; rows: string[][] } | null;
}

function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string" && item !== "")
    : [];
}

const OUTPUT_LABELS: Record<string, string> = {
  match: "Đầu ra có đủ các cột mong muốn.",
  unknown: "Chưa có mẫu đầu ra để so — anh chị xem bảng bên dưới có đúng ý không.",
};

/** `output_check` + `output_preview` → view; `null` khi BE không gửi phần nào. */
export function trialOutputView(verdict: TrialOutputWire | null): TeachTrialOutputView | null {
  const check = verdict?.output_check;
  const rawPreview = verdict?.output_preview;
  const columns = Array.isArray(rawPreview?.columns)
    ? rawPreview.columns.map((c) => (typeof c === "string" ? c : ""))
    : [];
  const preview = columns.length > 0
    ? {
        columns,
        rows: (Array.isArray(rawPreview?.rows) ? rawPreview.rows : []).map((row) =>
          (Array.isArray(row) ? row : []).map((cell) => (typeof cell === "string" ? cell : ""))),
      }
    : null;
  const status = typeof check?.status === "string" ? check.status : "";
  if (status === "" && preview === null) return null;
  const missing = stringList(check?.missing);
  return {
    status,
    label: status === "mismatch" ? `Đầu ra thiếu cột: ${missing.join(", ")}.` : (OUTPUT_LABELS[status] ?? ""),
    expected: stringList(check?.expected_columns),
    actual: stringList(check?.actual_columns),
    missing,
    preview,
  };
}
