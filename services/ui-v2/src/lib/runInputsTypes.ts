/** Kiểu dữ liệu đầu vào của ca cũ dùng để chạy lại (spec run-rerun D-2) — tách khỏi `types.ts` (ngân sách 500 LOC). */
/** Một tệp đã tải lên của ca cũ (`GET /v2/runs/{id}/inputs`, spec run-rerun D-2). */
export interface RunInputFile {
  key: string;
  filename: string;
}

/**
 * Dữ liệu đầu vào của một ca đã kết thúc, đã lọc theo bản mới nhất của quy trình (spec
 * run-rerun D-2): `inputs` = giá trị các ô thường, `files` = khoá kho + tên tệp theo ô tệp,
 * `dropped_inputs` = ô của ca cũ không còn trong bản mới, `has_clock` = ca cũ có mốc thời gian.
 */
export interface RunInputs {
  workflow_id: string;
  has_clock: boolean;
  inputs: Record<string, unknown>;
  files: Record<string, RunInputFile[]>;
  dropped_inputs: string[];
}
