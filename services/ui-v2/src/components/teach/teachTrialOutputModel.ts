/**
 * Đầu ra của lần chạy thử (spec teach-unpivot-honest-build R-4): chiếu `output_check` +
 * `output_preview` của phán quyết (BE `trial_output_check`) sang thứ người dùng đọc.
 * Thuần, đọc phòng thủ (thiếu/sai kiểu → rỗng, KHÔNG bịa). Câu chữ cùng Cowork
 * `apps/cowork/src/teachTrialModel.ts::trialOutputCheckLabel`.
 */
import type { TrialOutputWire } from "@/lib/types";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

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

const OUTPUT_LABELS: Record<string, MessageDescriptor> = defineMessages({
  match: { id: "teach.trial-output-model.match", defaultMessage: "Đầu ra có đủ các cột mong muốn.", description: "Kiểm đầu ra chạy thử: đủ cột" },
  unknown: { id: "teach.trial-output-model.unknown", defaultMessage: "Chưa có mẫu đầu ra để so — anh chị xem bảng bên dưới có đúng ý không.", description: "Kiểm đầu ra: chưa có mẫu để so" },
  mismatch: { id: "teach.trial-output-model.mismatch", defaultMessage: "Đầu ra thiếu cột: {missing}.", description: "Kiểm đầu ra: thiếu cột; {missing} = danh sách cột" },
});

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
    label: status === "mismatch"
      ? t(OUTPUT_LABELS.mismatch, { missing: missing.join(", ") })
      : (status === "match" || status === "unknown" ? t(OUTPUT_LABELS[status]) : ""),
    expected: stringList(check?.expected_columns),
    actual: stringList(check?.actual_columns),
    missing,
    preview,
  };
}
