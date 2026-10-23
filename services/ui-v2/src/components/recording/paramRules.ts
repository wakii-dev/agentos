/**
 * Kiểm tham số có kiểu PHÍA FORM — bản phản chiếu của validator duy nhất ở server
 * (`services/runtime/recording_param_checks.py::_coerce` + `validate_schema`, spec D-5).
 *
 * Vai trò: báo lỗi sớm ngay tại ô (UX). KHÔNG phải nguồn sự thật — server vẫn kiểm lại
 * và trả `422 param_invalid{key, reason}`; form hiện lỗi đó đúng ô theo `key`
 * (`PARAM_REASON_LABELS` dùng chung cho cả hai nguồn lỗi). Mọi hằng số dưới đây mang
 * đúng giá trị của server (đổi server ⇒ đổi ở đây, test `paramRules.test.ts` ghim).
 */
import type { RecordingParam, RecordingParamType } from "@/lib/recordingStepsApi";

export const MAX_TEXT = 512;
export const MAX_LABEL = 120;
export const KEY_RE = /^[A-Za-z][A-Za-z0-9_]{0,63}$/;
/** `relative_date._ALLOWED_FORMATS` — định dạng ngày được phép. */
export const DATE_FORMATS = [
  "dd/MM/yyyy", "dd-MM-yyyy", "dd.MM.yyyy", "yyyy-MM-dd", "yyyy/MM/dd", "MM/dd/yyyy", "M/d/yyyy", "d/M/yyyy",
] as const;
/** `recording_param_checks.TIME_FORMATS` — phần giờ của `datetime`. */
export const TIME_FORMATS = ["HH:mm", "HH:mm:ss"] as const;
/** Q2 (B 2026-10-21): "tháng trước" = `M-1:SOM` … `M-1:EOM` (`LAST_MONTH_START/END`). */
export const LAST_MONTH_START = "M-1:SOM";
export const LAST_MONTH_END = "M-1:EOM";

/** Mốc tương đối hay dùng (ngữ pháp `relative_date.py`). */
export const RELATIVE_PRESETS: { token: string; label: string }[] = [
  { token: LAST_MONTH_START, label: "Đầu tháng trước" },
  { token: LAST_MONTH_END, label: "Cuối tháng trước" },
  { token: "M0:SOM", label: "Đầu tháng này" },
  { token: "D0", label: "Hôm nay" },
  { token: "D-1", label: "Hôm qua" },
  { token: "W-1:SOW", label: "Đầu tuần trước" },
  { token: "W-1:EOW", label: "Cuối tuần trước" },
];

/** Nhãn của một mốc tương đối (mốc lạ ⇒ chính chuỗi mốc). */
export function relativeLabel(token: string): string {
  return RELATIVE_PRESETS.find((p) => p.token === token)?.label ?? token;
}

// eslint-disable-next-line no-control-regex
const CONTROL_RE = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/;
const INT_RE = /^[+-]?\d+$/;
const NUM_RE = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;
const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const ISO_DATETIME_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/;

/** Lý do (`reason`) của server → câu tiếng Việt cho người dùng. */
export const PARAM_REASON_LABELS: Record<string, string> = {
  required: "Bắt buộc nhập.",
  type: "Sai kiểu dữ liệu.",
  enum: "Giá trị không nằm trong danh sách cho phép.",
  min: "Nhỏ hơn giá trị nhỏ nhất cho phép.",
  max: "Vượt giá trị / độ dài lớn nhất cho phép.",
  format: "Sai định dạng.",
  relative: "Ngày tương đối không hợp lệ.",
  duplicate: "Trùng khoá tham số.",
  bind: "Gắn vào một bước không còn trong bản ghi.",
  check: "Kiểm tài khoản trỏ vào một bước không còn trong bản ghi.",
};

export const PARAM_TYPE_LABELS: Record<RecordingParamType, string> = {
  text: "Chữ", number: "Số", integer: "Số nguyên", date: "Ngày", datetime: "Ngày giờ", enum: "Danh sách chọn",
  boolean: "Có / không",
};

/**
 * Ô nhập HTML cho một kiểu tham số — MỘT chỗ cho mọi form (bảng danh sách lặp, form chạy,
 * giá trị mặc định ở trình sửa tham số). Giá trị picker là ISO 8601, đúng dạng `checkParamValue` nhận.
 */
export function htmlInputType(type: RecordingParamType): "text" | "number" | "date" | "datetime-local" {
  if (type === "number" || type === "integer") return "number";
  if (type === "date") return "date";
  if (type === "datetime") return "datetime-local";
  return "text";
}

/** Mô tả tối thiểu một ô cần kiểm (tham số bản ghi hoặc ô của form chạy). */
export interface ValueRule {
  type: RecordingParamType;
  required?: boolean;
  enum_values?: string[] | null;
  min?: number | null;
  max?: number | null;
}

export type ValueCheck = { ok: true; value: string | number | boolean | null } | { ok: false; reason: string; message: string };

function fail(reason: string, message?: string): ValueCheck {
  return { ok: false, reason, message: message ?? PARAM_REASON_LABELS[reason] ?? "Không hợp lệ." };
}

function validCalendar(y: number, m: number, d: number): boolean {
  const at = new Date(Date.UTC(y, m - 1, d));
  return at.getUTCFullYear() === y && at.getUTCMonth() === m - 1 && at.getUTCDate() === d;
}

function bounded(rule: ValueRule, value: number): ValueCheck {
  if (rule.min != null && value < rule.min) return fail("min", `Nhỏ nhất là ${rule.min}.`);
  if (rule.max != null && value > rule.max) return fail("max", `Lớn nhất là ${rule.max}.`);
  return { ok: true, value };
}

/**
 * Kiểm + đổi kiểu một giá trị nhập từ form. Ô trống ⇒ `null` (hợp lệ khi không bắt
 * buộc). Ngày/ngày giờ nhận dạng ISO 8601 của date/datetime picker (server nhận ISO).
 */
export function checkParamValue(rule: ValueRule, raw: string | boolean | null | undefined): ValueCheck {
  if (raw === null || raw === undefined || (typeof raw === "string" && raw.trim() === "")) {
    return rule.required ? fail("required") : { ok: true, value: null };
  }
  if (rule.type === "boolean") {
    if (typeof raw === "boolean") return { ok: true, value: raw };
    const text = raw.trim().toLowerCase();
    return text === "true" || text === "false" ? { ok: true, value: text === "true" } : fail("type", "Chọn có hoặc không.");
  }
  const text = String(raw).trim();
  if (rule.type === "integer") {
    if (!INT_RE.test(text)) return fail("type", "Cần là số nguyên.");
    return bounded(rule, Number.parseInt(text, 10));
  }
  if (rule.type === "number") {
    if (!NUM_RE.test(text) || !Number.isFinite(Number(text))) return fail("type", "Cần là một số.");
    return bounded(rule, Number(text));
  }
  if (rule.type === "date") {
    const m = ISO_DATE_RE.exec(text);
    if (!m || !validCalendar(+m[1], +m[2], +m[3])) return fail("format", "Ngày không hợp lệ.");
    return { ok: true, value: text };
  }
  if (rule.type === "datetime") {
    const m = ISO_DATETIME_RE.exec(text);
    if (!m || !validCalendar(+m[1], +m[2], +m[3]) || +m[4] > 23 || +m[5] > 59 || (m[6] !== undefined && +m[6] > 59)) {
      return fail("format", "Ngày giờ không hợp lệ.");
    }
    return { ok: true, value: m[6] === undefined ? `${text}:00` : text };
  }
  if (rule.type === "enum") {
    return (rule.enum_values ?? []).includes(text) ? { ok: true, value: text } : fail("enum");
  }
  if (text.length > MAX_TEXT) return fail("max", `Dài quá ${MAX_TEXT} ký tự.`);
  if (CONTROL_RE.test(text)) return fail("format", "Có ký tự điều khiển không hợp lệ.");
  return { ok: true, value: text };
}

/** Một lỗi của schema (trước khi PUT) — `key` là khoá tham số (hoặc "" cho kỳ vọng). */
export interface SchemaIssue {
  index: number;
  key: string;
  reason: string;
  message: string;
}

function isRelative(value: unknown): value is { relative: string } {
  return !!value && typeof value === "object" && typeof (value as { relative?: unknown }).relative === "string";
}

/** Kiểm schema phía form — các luật `validate_schema` mà form có thể sai. */
export function schemaIssues(params: RecordingParam[]): SchemaIssue[] {
  const issues: SchemaIssue[] = [];
  const seen = new Set<string>();
  params.forEach((p, index) => {
    const add = (reason: string, message: string) => issues.push({ index, key: p.key, reason, message });
    if (!KEY_RE.test(p.key)) add("format", "Khoá chỉ gồm chữ không dấu, số, gạch dưới; bắt đầu bằng chữ.");
    else if (seen.has(p.key)) add("duplicate", PARAM_REASON_LABELS.duplicate);
    seen.add(p.key);
    if (!p.label.trim() || p.label.length > MAX_LABEL) add("required", `Cần nhãn (tối đa ${MAX_LABEL} ký tự).`);
    if (p.type === "enum" && !(p.enum_values ?? []).some((v) => v.trim())) add("enum", "Danh sách chọn cần ít nhất một giá trị.");
    if (p.type === "date" && p.format && !(DATE_FORMATS as readonly string[]).includes(p.format)) add("format", "Định dạng ngày không được hỗ trợ.");
    if (p.type === "datetime" && p.format) {
      const [day, clock] = [p.format.split(" ")[0], p.format.split(" ").slice(1).join(" ")];
      if (!(DATE_FORMATS as readonly string[]).includes(day) || (clock && !(TIME_FORMATS as readonly string[]).includes(clock))) {
        add("format", "Định dạng ngày giờ không được hỗ trợ.");
      }
    }
    if (!p.bind && !p.check) add("bind", "Tham số phải gắn vào một bước (hoặc dùng để kiểm tài khoản).");
    if (p.mode === "relative") {
      if (p.type !== "date" && p.type !== "datetime") add("relative", "Chỉ ngày / ngày giờ mới tính tương đối được.");
      else if (!isRelative(p.default) || !p.default.relative.trim()) add("relative", "Chọn mốc tương đối (vd tháng trước).");
    } else if (p.mode === "iterate") {
      if (p.default !== null && p.default !== undefined && p.default !== "") add("type", "Tham số lặp theo danh sách không có giá trị mặc định.");
    } else if (p.default !== null && p.default !== undefined && p.default !== "" && !isRelative(p.default)) {
      const check = checkParamValue({ ...p, required: false }, typeof p.default === "boolean" ? p.default : String(p.default));
      if (!check.ok) add(check.reason, `Giá trị mặc định: ${check.message}`);
    }
    if (p.mode === "fixed" && (p.default === null || p.default === undefined || p.default === "")) {
      add("required", "Tham số cố định cần giá trị mặc định.");
    }
  });
  return issues;
}
