/**
 * Mô hình thuần (không React) cho phần **tham số có kiểu + kỳ vọng chạy thử** của một
 * bản ghi (spec D-5 / D-6). Component chỉ hiển thị + phát sự kiện; mọi biến đổi ở đây.
 *
 * Luật giữ ở tầng này (test `paramSchemaModel.test.ts` đỏ khi gỡ):
 *   1. Đánh dấu một bước là tham số ⇒ `bind {step_seq: seq GỐC, field}` — `url` cho bước
 *      mở trang, `value` cho bước nhập; không bao giờ đoán seq theo vị trí.
 *   2. Đề xuất kiểu từ HÌNH DẠNG giá trị đã ghi (tất định, không theo tên): chuỗi ngày
 *      ⇒ `date` + định dạng đúng dấu phân cách; ngày đầu/cuối ⇒ `date_from`/`date_to`
 *      mặc định "tháng trước" (Q2). Người dùng sửa được mọi thứ — chỉ là điểm khởi đầu.
 *   3. Payload PUT đúng hợp đồng đóng (`RecordingParam` không thừa field): mặc định đổi
 *      về đúng kiểu, field không áp dụng cho kiểu ⇒ `null`.
 */
import type {
  RecordingExpectations, RecordingParam, RecordingParamSchema, StoredStep,
} from "@/lib/recordingStepsApi";
import { LAST_MONTH_END, LAST_MONTH_START } from "@/components/recording/paramRules";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  stepN: { id: "teach.param-schema-model.step-n", defaultMessage: "Bước {n}", description: "Nhãn mặc định của tham số tạo từ bước không có mô tả; {n} = số thứ tự bước (seq)" },
  dateFrom: { id: "teach.param-schema-model.date-from", defaultMessage: "Từ ngày", description: "Nhãn mặc định của tham số ngày đầu tiên" },
  dateTo: { id: "teach.param-schema-model.date-to", defaultMessage: "Đến ngày", description: "Nhãn mặc định của tham số ngày thứ hai" },
});

const DATE_SHAPES: { re: RegExp; format: string }[] = [
  { re: /^\d{4}-\d{2}-\d{2}$/, format: "yyyy-MM-dd" },
  { re: /^\d{4}\/\d{2}\/\d{2}$/, format: "yyyy/MM/dd" },
  { re: /^\d{2}\/\d{2}\/\d{4}$/, format: "dd/MM/yyyy" },
  { re: /^\d{2}-\d{2}-\d{4}$/, format: "dd-MM-yyyy" },
  { re: /^\d{2}\.\d{2}\.\d{4}$/, format: "dd.MM.yyyy" },
  { re: /^\d{1,2}\/\d{1,2}\/\d{4}$/, format: "d/M/yyyy" },
];

/** Định dạng ngày suy từ hình dạng giá trị đã ghi, hoặc `null` nếu không phải ngày. */
export function dateFormatOf(value: string | null | undefined): string | null {
  const text = (value ?? "").trim();
  return DATE_SHAPES.find((shape) => shape.re.test(text))?.format ?? null;
}

function freeKey(base: string, taken: Set<string>): string {
  if (!taken.has(base)) return base;
  for (let n = 2; ; n += 1) if (!taken.has(`${base}_${n}`)) return `${base}_${n}`;
}

/** Bước này đã có tham số gắn vào chưa (theo `bind.step_seq`). */
export function boundParamOf(params: RecordingParam[], seq: number): RecordingParam | undefined {
  return params.find((p) => p.bind?.step_seq === seq);
}

/** Đề xuất một tham số cho bước đã ghi (luật 1 + 2). */
export function paramFromStep(step: StoredStep, params: RecordingParam[]): RecordingParam {
  const field: "value" | "url" = step.action === "navigate" || step.action === "goto" ? "url" : "value";
  const literal = field === "url" ? step.url ?? "" : step.value ?? "";
  const taken = new Set(params.map((p) => p.key));
  const label = (step.description_auto || t(MSG.stepN, { n: String(step.seq) })).slice(0, 120);
  const format = field === "value" ? dateFormatOf(literal) : null;
  if (format) {
    const dates = params.filter((p) => p.type === "date").length;
    const key = freeKey(dates === 0 ? "date_from" : "date_to", taken);
    return {
      key, label: t(dates === 0 ? MSG.dateFrom : MSG.dateTo), type: "date", format, required: true, mode: "relative",
      default: { relative: dates === 0 ? LAST_MONTH_START : LAST_MONTH_END }, enum_values: null, min: null, max: null,
      bind: { step_seq: step.seq, field }, check: null,
    };
  }
  return {
    key: freeKey(`param_${step.seq}`, taken), label, type: "text", format: null, required: true, mode: "runtime",
    default: literal || null, enum_values: null, min: null, max: null, bind: { step_seq: step.seq, field }, check: null,
  };
}

export function updateParam(params: RecordingParam[], index: number, patch: Partial<RecordingParam>): RecordingParam[] {
  return params.map((p, i) => (i === index ? { ...p, ...patch } : p));
}

export function removeParam(params: RecordingParam[], index: number): RecordingParam[] {
  return params.filter((_, i) => i !== index);
}

function typedDefault(p: RecordingParam): RecordingParam["default"] {
  const d = p.default;
  if (d === null || d === undefined || d === "") return null;
  if (typeof d === "object") return p.mode === "relative" ? { relative: d.relative.trim() } : null;
  if (p.mode === "iterate") return null;
  if (p.type === "number" || p.type === "integer") {
    const n = Number(String(d).trim());
    return Number.isFinite(n) ? n : String(d);
  }
  if (p.type === "boolean") return typeof d === "boolean" ? d : String(d).trim().toLowerCase() === "true";
  return String(d);
}

/** Payload `PUT /recordings/{id}/params` (luật 3). */
export function toSchemaPayload(params: RecordingParam[], expectations: RecordingExpectations | null): RecordingParamSchema {
  return {
    schema_version: 2,
    params: params.map((p) => {
      const isDate = p.type === "date" || p.type === "datetime";
      const isNumber = p.type === "number" || p.type === "integer";
      return {
        key: p.key.trim(), label: p.label.trim(), type: p.type, mode: p.mode, required: p.required,
        format: isDate && p.format ? p.format : null,
        enum_values: p.type === "enum" ? (p.enum_values ?? []).map((v) => v.trim()).filter(Boolean) : null,
        default: typedDefault(p),
        min: isNumber ? p.min ?? null : null,
        max: isNumber ? p.max ?? null : null,
        bind: p.bind ?? null,
        check: p.check ?? null,
      };
    }),
    expectations: normalizeExpectations(expectations),
  };
}

/** Kỳ vọng rỗng ⇒ `null` (không khai = không kiểm); cột trống bị bỏ. */
export function normalizeExpectations(exp: RecordingExpectations | null): RecordingExpectations | null {
  if (!exp) return null;
  const columns = (exp.required_columns ?? []).map((c) => c.trim()).filter(Boolean);
  const range = exp.row_range && (exp.row_range.min != null || exp.row_range.max != null)
    ? { min: exp.row_range.min ?? null, max: exp.row_range.max ?? null } : null;
  const out: RecordingExpectations = {
    file_kind: exp.file_kind ?? null, required_columns: columns, row_range: range, account_check: !!exp.account_check,
  };
  return !out.file_kind && columns.length === 0 && !range && !out.account_check ? null : out;
}

/**
 * Gom lỗi theo dòng tham số: lỗi phía form (theo vị trí) + lỗi `422` của server — theo
 * `loc = ["body","params",i,…]` nếu có, không thì theo `key`. Câu = lý do đã dịch
 * (`PARAM_REASON_LABELS`) + thông điệp gốc của server cho dễ tra.
 */
export function errorsByIndex(
  params: RecordingParam[],
  issues: { index: number; message: string }[],
  coded: { loc: (string | number)[]; msg: string; key?: string | null; reason?: string | null }[],
  reasonLabel: (reason: string | null | undefined) => string,
): Map<number, string[]> {
  const out = new Map<number, string[]>();
  const push = (i: number, text: string) => out.set(i, [...(out.get(i) ?? []), text]);
  issues.forEach((issue) => push(issue.index, issue.message));
  coded.forEach((err) => {
    const at = err.loc[0] === "body" && err.loc[1] === "params" && typeof err.loc[2] === "number" ? err.loc[2]
      : params.findIndex((p) => p.key === err.key);
    if (at >= 0) push(at, `${reasonLabel(err.reason)} (${err.msg})`);
  });
  return out;
}
