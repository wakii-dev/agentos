/**
 * Cài đặt sau kích hoạt của một quy trình (spec `teach-recorded-workflow-e2e` R-7 · R-15,
 * review UI-3): danh sách tham số của bước lặp và người nhận tin FPT Chat — hàm THUẦN.
 *
 * Danh sách tham số dùng lại mô hình bảng lúc dạy (`teachParamSetModel`) — một bảng, hai chỗ
 * dùng. Cột = tham số `iterate` có kiểu mà server trả kèm (`WorkflowParamSet.iterate_params`);
 * server vẫn kiểm cuối (`param_invalid` nêu khoá). `row_key` của dòng cũ được GIỮ khi lưu: hồ
 * sơ trình duyệt của dòng băm theo nó.
 */
import type { RecordingParam, WorkflowParamSet, WorkflowParamSetRow } from "@/lib/teachParamSetApi";
import { typedValues, type TeachParamSetDraft } from "@/components/teach/teachParamSetModel";

/**
 * Các cột của bảng: tham số `iterate` có kiểu của bản ghi mà server trả kèm danh sách
 * (review UI-3: ngày có bộ chọn ngày, enum có danh sách). Server không đọc được bản ghi ⇒
 * dự phòng: mỗi khoá giá trị đang có, kiểu suy từ giá trị (server vẫn kiểm khi lưu).
 */
export function paramSetColumns(set: WorkflowParamSet): RecordingParam[] {
  if (set.iterate_params && set.iterate_params.length > 0) return set.iterate_params;
  const columns = new Map<string, RecordingParam>();
  for (const row of set.rows) {
    for (const [key, value] of Object.entries(row.values)) {
      if (columns.has(key)) continue;
      const type = typeof value === "number" ? "number" : typeof value === "boolean" ? "boolean" : "text";
      columns.set(key, { key, label: key, type, mode: "iterate", required: false });
    }
  }
  return [...columns.values()];
}

export function paramSetDraft(set: WorkflowParamSet): TeachParamSetDraft {
  return {
    loginPolicy: set.login_policy,
    rows: set.rows.map((row) => ({
      ...(row.row_key ? { rowKey: row.row_key } : {}),
      label: row.label,
      values: Object.fromEntries(Object.entries(row.values).map(([k, v]) => [k, String(v)])),
    })),
  };
}

/** Thân PUT: dòng cũ giữ `row_key`, dòng mới để server cấp. */
export function paramSetBody(draft: TeachParamSetDraft, params: RecordingParam[]): {
  login_policy: TeachParamSetDraft["loginPolicy"]; rows: WorkflowParamSetRow[];
} {
  return {
    login_policy: draft.loginPolicy,
    rows: draft.rows.map((row) => ({
      ...(row.rowKey ? { row_key: row.rowKey } : {}),
      label: row.label.trim(),
      values: typedValues(row, params),
    })),
  };
}

/** Người nhận THÊM (không kể chủ) của một bước notify, đang hoạt động. */
export function extraEmails(items: { step_id: string; email: string; role: string; status: string }[], stepId: string): string[] {
  return items.filter((i) => i.step_id === stepId && i.role === "extra" && i.status === "active").map((i) => i.email);
}
