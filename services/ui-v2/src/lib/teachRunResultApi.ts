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
  artifacts?: { name: string; object_key: string }[];
  created_at?: string;
}

/** Nhãn tiếng Việt của các số đếm đã biết; khoá lạ hiện nguyên tên (không bịa nghĩa). */
const COUNT_LABELS: Record<string, string> = {
  matched: "Khớp",
  mismatched: "Lệch",
  only_left: "Chỉ có ở nguồn thứ nhất",
  only_right: "Chỉ có ở nguồn thứ hai",
  unclassified: "Chưa phân loại",
  result_rows: "Số dòng kết quả",
};

export function countLabel(key: string): string {
  return COUNT_LABELS[key] ?? key;
}

/** Câu kể được phép hiện — CHỈ khi đã qua verifier (fail-closed). */
export function verifiedNarrative(summary: Pick<RunSummary, "narrative" | "narrative_status">): string | null {
  if (summary.narrative_status !== "verified") return null;
  const text = (summary.narrative ?? "").trim();
  return text === "" ? null : text;
}

/** Mã lượt chạy từ `turn_id` của lượt `run_result` (`run_result:<run_id>:<status>`). */
export function runIdFromTurnId(turnId: string | null | undefined): string | null {
  const match = /^run_result:([^:]+):/.exec(turnId ?? "");
  return match ? match[1] : null;
}

interface ArtifactRow {
  id: number | string;
  name: string;
  path?: string | null;
}

export const teachRunResultApi = {
  summary(runId: string): Promise<RunSummary> {
    return call(`/runs/${encodeURIComponent(runId)}/summary`);
  },

  /**
   * Link tải ký sẵn (ngắn hạn) cho một file kết quả: tìm artifact của lượt chạy theo
   * `object_key` (rồi theo tên), xin link qua `/artifacts/{id}/download-url` (kiểm chủ +
   * audit `artifact.downloaded`). Không tìm thấy ⇒ ném lỗi (không đoán file khác).
   */
  async downloadUrl(runId: string, artifact: { name: string; object_key: string }): Promise<string> {
    const rows = await call<ArtifactRow[]>(`/runs/${encodeURIComponent(runId)}/artifacts`);
    const list = Array.isArray(rows) ? rows : [];
    const row = list.find((item) => item.path === artifact.object_key)
      ?? list.find((item) => item.name === artifact.name);
    if (!row) throw new Error("artifact_not_found");
    const response = await call<{ url?: string }>(
      `/artifacts/${encodeURIComponent(String(row.id))}/download-url`,
    );
    if (!response.url) throw new Error("download_url_missing");
    return response.url;
  },
};
