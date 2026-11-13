/**
 * Bảng "danh sách tham số" của một bước lặp (map) — hàm THUẦN (spec
 * `teach-recorded-workflow-e2e` R-7 · R-20 · D-7). Không I/O, test được bằng dữ liệu cố định.
 *
 * Bản nháp các dòng sống trong `teachReducer.state.form.paramSets[<id node map>]` (writer
 * duy nhất, INV-1), bền qua `form_draft.paramSets` (`teachFormDraft`) và được CỬA KÍCH HOẠT
 * của server lưu thành danh sách của quy trình. Ô nhập giữ CHUỖI (đúng thứ người dùng gõ); đổi
 * sang giá trị có kiểu bằng `components/recording/paramRules.ts::checkParamValue` (bản phản
 * chiếu DUY NHẤT phía client của validator server) — server vẫn là nơi kiểm cuối
 * (`param_invalid` có tên khoá).
 */
import { checkParamValue } from "@/components/recording/paramRules";
import type { LoginPolicy, ParamScalar, RecordingParam } from "@/lib/teachParamSetApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  noRows: { id: "teach.param-set-model.no-rows", defaultMessage: "Chưa có dòng nào — thêm ít nhất một dòng (mỗi dòng là một lượt chạy).", description: "Lỗi bảng tham số bước lặp: chưa có dòng" },
  labelRequired: { id: "teach.param-set-model.label-required", defaultMessage: "Mỗi dòng cần một nhãn (vd tên chi nhánh).", description: "Lỗi bảng tham số: dòng thiếu nhãn" },
  duplicateLabel: { id: "teach.param-set-model.duplicate-label", defaultMessage: "Hai dòng trùng nhãn — đặt nhãn khác nhau.", description: "Lỗi bảng tham số: trùng nhãn" },
  columnRequired: { id: "teach.param-set-model.column-required", defaultMessage: "Cột “{column}” bắt buộc ở mọi dòng.", description: "Lỗi bảng tham số: cột bắt buộc bị trống" },
  cellInvalid: { id: "teach.param-set-model.cell-invalid", defaultMessage: "Dòng {row}, cột “{column}”: {problem}", description: "Lỗi bảng tham số: ô sai; {problem} = lý do từ bộ kiểm giá trị" },
});

export interface TeachParamSetRowDraft {
  /** Mã dòng server đã cấp (`wpr_…`) — giữ khi sửa sau kích hoạt để hồ sơ trình duyệt của
   *  dòng (khoá băm theo `row_key`) không đổi. Dòng mới / lúc dạy: không có. */
  rowKey?: string;
  label: string;
  /** Giá trị đang gõ theo khoá tham số `iterate`. */
  values: Record<string, string>;
}

export interface TeachParamSetDraft {
  loginPolicy: LoginPolicy;
  rows: TeachParamSetRowDraft[];
}

export const EMPTY_PARAM_SET: TeachParamSetDraft = { loginPolicy: "fresh", rows: [] };

export function addRow(set: TeachParamSetDraft): TeachParamSetDraft {
  return { ...set, rows: [...set.rows, { label: "", values: {} }] };
}

export function removeRow(set: TeachParamSetDraft, index: number): TeachParamSetDraft {
  return { ...set, rows: set.rows.filter((_, i) => i !== index) };
}

export function setRowLabel(set: TeachParamSetDraft, index: number, label: string): TeachParamSetDraft {
  return { ...set, rows: set.rows.map((row, i) => (i === index ? { ...row, label } : row)) };
}

export function setRowValue(
  set: TeachParamSetDraft, index: number, key: string, value: string,
): TeachParamSetDraft {
  return {
    ...set,
    rows: set.rows.map((row, i) => (i === index ? { ...row, values: { ...row.values, [key]: value } } : row)),
  };
}

/**
 * Giá trị có kiểu của một dòng. Ô trống bị bỏ (server báo `param_missing` nếu bắt buộc);
 * ô sai kiểu gửi NGUYÊN chữ để server từ chối có tên khoá (không âm thầm bỏ).
 */
export function typedValues(
  row: TeachParamSetRowDraft, params: RecordingParam[],
): Record<string, ParamScalar> {
  const out: Record<string, ParamScalar> = {};
  for (const param of params) {
    const raw = row.values[param.key] ?? "";
    const check = checkParamValue({ ...param, required: false }, raw);
    if (check.ok && check.value !== null) out[param.key] = check.value;
    else if (!check.ok) out[param.key] = raw.trim();
  }
  return out;
}

/** Lý do bảng chưa lưu được (chữ cho người dùng); `""` = hợp lệ ở phía FE. */
export function paramSetProblem(set: TeachParamSetDraft, params: RecordingParam[]): string {
  if (set.rows.length === 0) return t(MSG.noRows);
  const labels = set.rows.map((row) => row.label.trim());
  if (labels.some((label) => label === "")) return t(MSG.labelRequired);
  if (new Set(labels).size !== labels.length) return t(MSG.duplicateLabel);
  const missing = params.find((param) => param.required
    && set.rows.some((row) => (row.values[param.key] ?? "").trim() === ""));
  if (missing) return t(MSG.columnRequired, { column: missing.label || missing.key });
  for (const [index, row] of set.rows.entries()) {
    for (const param of params) {
      const check = checkParamValue({ ...param, required: false }, row.values[param.key] ?? "");
      if (!check.ok) return t(MSG.cellInvalid, { row: index + 1, column: param.label || param.key, problem: check.message });
    }
  }
  return "";
}
