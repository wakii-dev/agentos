/**
 * Tóm tắt cuối lượt chạy (thẻ `run_result` trong hội thoại dạy việc) — `GET /runs/{id}/summary`
 * + link tải file kết quả qua route có kiểm quyền (spec `teach-recorded-workflow-e2e` R-14 ·
 * D-12; hợp đồng `RunSummary`; BE `services/api/routes_run_summary.py`,
 * `routes_runs_views.py::get_artifact_download_url`).
 *
 * Luật: số liệu là SỐ TẤT ĐỊNH do server tính; câu kể chỉ hiện khi `narrative_status ===
 * "verified"` (server đã chặn ở `validate_card`, FE chặn lần nữa — fail-closed hai phía).
 * Link tải = presign ngắn hạn do API cấp sau khi kiểm chủ lượt chạy — không có URL công khai.
 *
 * Mọi request qua `lib/http.ts::call` (rules §3.7).
 */
import { call } from "@/lib/http";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

export interface RunSummaryRule {
  rule_id: string;
  label: string;
  rows_before: number;
  rows_after: number;
}

export interface RunSummary {
  run_id: string;
  numbers: { counts: Record<string, number>; rules?: RunSummaryRule[] };
  narrative?: string | null;
  narrative_status: "verified" | "held" | "none";
  artifacts?: RunSummaryArtifact[];
  /** Bảng "Kết quả" — chỉ có khi định nghĩa quy trình khai `result_steps` (spec ams-inc-08-1-aegis T-15). */
  results?: RunSummaryResultTable[];
  /**
   * Lưu ý các bước để lại (`outputs._warnings`: bước bỏ qua vì bảng đầu vào không có dòng, tách file
   * không ra file…) — server đọc lúc yêu cầu, chữ của chính bước (spec hr-16 AD-13, #1931).
   */
  notes?: string[];
  created_at?: string;
}

/**
 * Một bước kết quả đã khai (hợp đồng `RunSummaryResultTable`): bảng output của chính bước đó,
 * đọc nguyên giá trị (server không làm tròn, không đổi chữ). `rows` thẳng hàng với `columns`
 * (`null` = ô vắng), tối đa 200 dòng; `row_count` là tổng số dòng, `truncated` = đã cắt.
 * `status`: trạng thái bước (`succeeded`, `skipped`, `failed` …) hoặc `not_run` / `no_table` /
 * `unreadable` — chỉ `succeeded` có dòng.
 */
export interface RunSummaryResultTable {
  step_id: string;
  title: string;
  status: string;
  columns: string[];
  rows: unknown[][];
  row_count: number;
  truncated: boolean;
  /**
   * Nhãn cột khai ở `result_steps[].labels` (spec chat-run-result-tables §2) — thẳng hàng
   * `columns`; `null` / vắng = hiện tên cột gốc.
   */
  column_labels?: (string | null)[];
  /**
   * Nguồn của từng cột, server đặt (spec cowork-untrusted-page-content R-5) — thẳng hàng
   * `columns`; `"page"` = đọc từ trang web trên máy người dùng, `null` = nguồn khác. Vắng = không
   * biết, vẽ như cũ.
   */
  column_sources?: (string | null)[];
  /** `{cột: {giá trị thô: nhãn}}` (vd `check_id.paid` → "Đã thu đủ"); `rows` vẫn giữ giá trị thô. */
  value_labels?: Record<string, Record<string, string>>;
  /** Cột câu kết luận (chỉ bảng đầu) — chat hiện "Kết luận: <ô>". */
  headline_column?: string;
  /** Trường chính đi kèm câu kết luận (chỉ bảng đầu, ≤ 8, đúng thứ tự khai). */
  key_columns?: string[];
}

/**
 * Một file kết quả trong tóm tắt (hợp đồng `RunSummary.artifacts`): mã artifact để xin link
 * qua route có kiểm quyền — khoá lưu trữ không bao giờ tới trình duyệt (review UI-9).
 */
export interface RunSummaryArtifact {
  artifact_id: number;
  name: string;
}

/** Đủ để xin link tải: mã artifact (số từ tóm tắt, chữ từ `RunDetail.artifacts[].id`). */
export interface ArtifactRef {
  artifact_id: number | string;
  /** Tên hiển thị (không dùng để tìm file — chỉ mã artifact quyết định). */
  name?: string;
}

/** Nhãn tiếng Việt của các số đếm đã biết; khoá lạ hiện nguyên tên (không bịa nghĩa). */
const COUNT_LABELS: Record<string, MessageDescriptor> = defineMessages({
  matched: { id: "teach.teach-run-result-api.count.matched", defaultMessage: "Khớp", description: "Số đếm kết quả ca làm: dòng khớp" },
  mismatched: { id: "teach.teach-run-result-api.count.mismatched", defaultMessage: "Lệch", description: "Số đếm kết quả: dòng lệch" },
  only_left: { id: "teach.teach-run-result-api.count.only-left", defaultMessage: "Chỉ có ở nguồn thứ nhất", description: "Số đếm kết quả: dòng chỉ có ở nguồn 1" },
  only_right: { id: "teach.teach-run-result-api.count.only-right", defaultMessage: "Chỉ có ở nguồn thứ hai", description: "Số đếm kết quả: dòng chỉ có ở nguồn 2" },
  unclassified: { id: "teach.teach-run-result-api.count.unclassified", defaultMessage: "Chưa phân loại", description: "Số đếm kết quả: chưa phân loại" },
  result_rows: { id: "teach.teach-run-result-api.count.result-rows", defaultMessage: "Số dòng kết quả", description: "Số đếm kết quả: tổng số dòng" },
});

export function countLabel(key: string): string {
  return Object.prototype.hasOwnProperty.call(COUNT_LABELS, key) ? t(COUNT_LABELS[key]) : key;
}

/** Câu kể được phép hiện — CHỈ khi đã qua verifier (fail-closed). */
export function verifiedNarrative(summary: Pick<RunSummary, "narrative" | "narrative_status">): string | null {
  if (summary.narrative_status !== "verified") return null;
  const text = (summary.narrative ?? "").trim();
  return text === "" ? null : text;
}

/**
 * Tóm tắt có gì để hiện không: câu kể đã kiểm, thông báo câu kể bị giữ, bảng số hoặc tác
 * động quy tắc. Quy trình không đếm dòng (vd phân quyền Jira/Confluence) trả tóm tắt rỗng
 * (`counts: {}`, `narrative_status: "none"`) — vẽ nó ra là một thẻ trống.
 */
export function summaryHasContent(summary: RunSummary): boolean {
  return verifiedNarrative(summary) !== null
    || summary.narrative_status === "held"
    || Object.keys(summary.numbers?.counts ?? {}).length > 0
    || (summary.numbers?.rules ?? []).length > 0
    || (summary.notes ?? []).length > 0;
}

/** Mã lượt chạy từ `turn_id` của lượt `run_result` (`run_result:<run_id>:<status>`). */
export function runIdFromTurnId(turnId: string | null | undefined): string | null {
  const match = /^run_result:([^:]+):/.exec(turnId ?? "");
  return match ? match[1] : null;
}

export const teachRunResultApi = {
  summary(runId: string): Promise<RunSummary> {
    return call(`/runs/${encodeURIComponent(runId)}/summary`);
  },

  /**
   * Link tải ký sẵn (ngắn hạn) cho một file kết quả: xin qua `/artifacts/{id}/download-url`
   * bằng ĐÚNG mã artifact của tóm tắt (kiểm chủ lượt chạy + audit `artifact.downloaded`) —
   * không tìm theo tên hay đường dẫn (review UI-9).
   */
  async downloadUrl(artifact: ArtifactRef): Promise<string> {
    const response = await call<{ url?: string }>(
      `/artifacts/${encodeURIComponent(String(artifact.artifact_id))}/download-url`,
    );
    if (!response.url) throw new Error("download_url_missing");
    return response.url;
  },
};
