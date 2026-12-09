/**
 * Mô hình thuần của **form chạy có kiểu** (spec teach-recorded-workflow-e2e R-5).
 *
 * Nguồn: `WorkflowInput` do server sinh từ schema tham số của bản ghi
 * (`recording_params.workflow_inputs`): `{name, type, label, required, format?,
 * values? (enum), min?, max?, default? (scalar | {relative, format})}`. Kiểu ô lấy từ
 * `type` — KHÔNG đoán theo tên ô (đã gỡ luật đoán `date_from`/`to_date` cũ).
 *
 * Kiểm phía form = `checkParamValue` (bản phản chiếu validator server); server vẫn là
 * nguồn sự thật và lỗi `422 param_invalid{key, reason}` được đặt về đúng ô.
 */
import type { InputChoice, WorkflowInput, WorkflowInputOptions } from "@/lib/types";
import type { RunInputs } from "@/lib/runInputsTypes";
import type { CodedFieldError, RecordingParamType } from "@/lib/recordingStepsApi";
import { checkParamValue, PARAM_REASON_LABELS, relativeLabel, type ValueRule } from "@/components/recording/paramRules";
import { addDays, todayIso } from "@/components/datePickerModel";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  noChoices: { id: "work.runs.form.no-choices", defaultMessage: "Chưa có danh sách để chọn.", description: "Lỗi ô chọn: chưa có danh sách lựa chọn" },
  missingOptions: { id: "work.runs.form.missing-options", defaultMessage: "Máy chủ không trả danh sách cho ô này.", description: "Lỗi ô chọn: server không trả danh sách cho ô" },
  optionsUnavailable: { id: "work.runs.form.options-unavailable", defaultMessage: "Chưa lấy được danh sách «{label}»: hệ thống cung cấp danh sách này chưa sẵn sàng cho quy trình. Anh chị báo quản trị viên để kiểm tra kết nối.", description: "Lỗi ô chọn: nguồn danh sách tắt/chưa cấu hình/bị từ chối (thử lại không giúp); {label} = nhãn ô" },
  optionsDenied: { id: "work.runs.form.options-denied", defaultMessage: "Chưa lấy được danh sách «{label}»: tài khoản của anh chị chưa được phép đọc danh sách này từ hệ thống. Anh chị báo quản trị viên để được cấp quyền.", description: "Lỗi ô chọn: tài khoản không đủ quyền đọc nguồn danh sách (thử lại không giúp); {label} = nhãn ô" },
  optionsTransient: { id: "work.runs.form.options-transient", defaultMessage: "Chưa lấy được danh sách «{label}»: hệ thống phản hồi chậm hoặc đang lỗi tạm thời. Anh chị thử lại sau ít phút.", description: "Lỗi ô chọn: lỗi tạm thời khi lấy danh sách (thử lại có thể giúp); {label} = nhãn ô" },
  required: { id: "work.runs.form.required", defaultMessage: "Bắt buộc nhập.", description: "Lỗi ô bắt buộc bị bỏ trống" },
  badJsonList: { id: "work.runs.form.bad-json-list", defaultMessage: "Danh sách JSON không hợp lệ.", description: "Lỗi ô kiểu danh sách: JSON sai" },
  needJsonObject: { id: "work.runs.form.need-json-object", defaultMessage: "Cần là một đối tượng JSON, ví dụ '{\"key\": \"…\"}'.", description: "Lỗi ô kiểu đối tượng: phải là JSON object (ngoặc nhọn được escape theo ICU)" },
  hintRelative: { id: "work.runs.form.hint-relative", defaultMessage: "Để trống = {when} (tính lúc chạy)", description: "Gợi ý ô có mốc ngày tương đối; {when} = nhãn mốc (vd hôm qua)" },
  hintFormat: { id: "work.runs.form.hint-format", defaultMessage: "Điền vào trang theo dạng {format}", description: "Gợi ý định dạng điền vào trang; {format} = mẫu định dạng" },
  hintArray: { id: "work.runs.form.hint-array", defaultMessage: "Nhiều giá trị cách nhau dấu phẩy", description: "Gợi ý ô kiểu danh sách" },
  hintObject: { id: "work.runs.form.hint-object", defaultMessage: "Nhập dạng JSON, ví dụ '{\"key\": \"…\"}'", description: "Gợi ý ô kiểu đối tượng JSON (ngoặc nhọn được escape theo ICU)" },
  hintRange: { id: "work.runs.form.hint-range", defaultMessage: "Khoảng {min} – {max}", description: "Gợi ý khoảng giá trị; {min}/{max} = giới hạn hoặc …" },
  deriveFailed: { id: "work.workflows.run.derive-failed", defaultMessage: "Không tự lấy được giá trị cho ô này — nhập tay rồi chạy lại.", description: "Lỗi dưới ô khi server không tự suy được giá trị (thiếu câu chi tiết của server)" },
  fileMissing: { id: "work.runs.form.file-missing", defaultMessage: "Tệp của ca trước không còn — chọn lại tệp.", description: "Lỗi dưới ô tệp (reason file_missing, spec run-rerun R-7): tệp đã lưu của ca cũ không còn trong kho" },
});

const TYPE_ALIASES: Record<string, RecordingParamType> = {
  "": "text", string: "text", text: "text", number: "number", integer: "integer", date: "date",
  datetime: "datetime", enum: "enum", boolean: "boolean",
};

export type RunFieldValue = string | boolean;

/** Kiểu tham số của một ô form chạy; `text` cho kiểu lạ (không đoán theo tên). */
export function fieldType(input: WorkflowInput): RecordingParamType {
  return TYPE_ALIASES[(input.type ?? "").toLowerCase()] ?? "text";
}

function numberOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** Mốc ngày tương đối mặc định (server tính lúc chạy), hoặc `null`. */
export function relativeDefaultOf(input: WorkflowInput): string | null {
  const d = input.default as unknown;
  return d && typeof d === "object" && typeof (d as { relative?: unknown }).relative === "string"
    ? (d as { relative: string }).relative : null;
}

export function ruleOf(input: WorkflowInput): ValueRule {
  const values = Array.isArray(input.values) ? input.values.filter((v): v is string => typeof v === "string") : null;
  const rel = relativeDefaultOf(input);
  return {
    type: fieldType(input),
    // Ô có mặc định tương đối được phép để trống — server tự tính mốc lúc chạy. Mốc `D±N`
    // form đã điền sẵn (`initialValues`) thì ô vẫn bắt buộc: xoá trống là lỗi ngay ở form.
    required: !!input.required && (rel === null || relativeDayIso(rel, todayIso()) !== null),
    enum_values: values,
    min: numberOrNull(input.min),
    max: numberOrNull(input.max),
  };
}

/**
 * Ngày của mốc tương đối không neo `D±N` (ngữ pháp `relative_date.py`) tính theo hôm nay
 * của máy, hoặc `null` (mốc khác — tuần/tháng/năm, có neo — không điền sẵn: server tính).
 */
function relativeDayIso(token: string, today: string): string | null {
  const m = /^D([+-]?\d+)?$/.exec(token.trim());
  return m ? addDays(today, m[1] ? Number(m[1]) : 0) : null;
}

/**
 * Giá trị ban đầu: mặc định cố định của server; ô ngày có mốc `D±N` điền sẵn ngày đó (người
 * dùng thấy và sửa được, lượt chạy gửi ngày cụ thể); công tắc có/không luôn có giá trị.
 */
export function initialValues(inputs: WorkflowInput[], today: string = todayIso()): Record<string, RunFieldValue> {
  const out: Record<string, RunFieldValue> = {};
  for (const input of inputs) {
    const type = fieldType(input);
    const d = input.default as unknown;
    const rel = relativeDefaultOf(input);
    if (type === "boolean") out[input.name] = d === true || d === "true";
    else if (typeof d === "string" || typeof d === "number") out[input.name] = String(d);
    else if (rel && type === "date") {
      const day = relativeDayIso(rel, today);
      if (day) out[input.name] = day;
    }
  }
  return out;
}

/** Ô có nguồn lựa chọn ngoài (`x-agentos-options-from`, R-1) — vẽ dropdown nạp từ server. */
export function hasOptionsSource(input: WorkflowInput): boolean {
  return input["x-agentos-options-from"] != null;
}

/** Trạng thái danh sách lựa chọn của MỘT ô: đang nạp / lỗi (câu tiếng Việt) / đã có. */
export type FieldChoices = {
  choices: InputChoice[]; error: string | null; loading: boolean;
  /** `false` ⇒ thử lại không giúp được (nguyên nhân không tự hết): ẩn nút Thử lại. Vắng = có. */
  retryable?: boolean;
};

/**
 * Lý do server không nạp được danh sách (`reason` của `input-options`) → câu của FORM và có nên
 * Thử lại không. Câu của server chèn chữ kỹ thuật (mã máy chủ, ngoại lệ gốc) nên với lý do đã
 * biết form dùng câu riêng nêu tên ô (không lộ mã); `sso_required`, `sso_relogin` giữ câu của
 * server vì nó đã nêu tên hiển thị của hệ thống và cách đăng nhập. Lý do vắng/lạ ⇒ giữ câu server, cho Thử lại.
 */
const OPTIONS_REASONS: Record<string, { message: MessageDescriptor | null; retryable: boolean }> = {
  table_unavailable: { message: MSG.optionsUnavailable, retryable: false },
  source_invalid: { message: MSG.optionsUnavailable, retryable: false },
  policy: { message: MSG.optionsUnavailable, retryable: false },
  schema: { message: MSG.optionsUnavailable, retryable: false },
  ssrf: { message: MSG.optionsUnavailable, retryable: false },
  auth: { message: MSG.optionsDenied, retryable: false },
  not_permitted: { message: MSG.optionsDenied, retryable: false },
  timeout: { message: MSG.optionsTransient, retryable: true },
  http: { message: MSG.optionsTransient, retryable: true },
  sso_required: { message: null, retryable: false },
  sso_relogin: { message: null, retryable: false },
};

/** Câu lỗi khi ô chưa có danh sách để chọn (dịch tại lúc gọi). */
export const NO_CHOICES_MESSAGE = MSG.noChoices;
/** Câu lỗi khi server không trả danh sách cho ô có nguồn (dịch tại lúc gọi). */
export const MISSING_OPTIONS_MESSAGE = MSG.missingOptions;

/**
 * Lựa chọn tĩnh đã nạp sẵn của ô (`input.choices` — thẻ form chat), hoặc `null` khi ô không
 * có. Ô `enum` thuần (`values`) không đi đường này — nhánh select dựng từ `enum_values`.
 */
export function staticChoices(input: WorkflowInput): FieldChoices | null {
  return Array.isArray(input.choices) ? { choices: input.choices, error: null, loading: false } : null;
}

/**
 * Danh sách cho một ô có nguồn, từ kết quả `GET /v2/workflows/{id}/input-options` (R-3):
 * đang nạp ⇒ `loading`; request lỗi ⇒ `error` chung; ô vắng trong `options` ⇒ lỗi (server
 * phải trả mọi ô có nguồn — không âm thầm coi là rỗng); còn lại ⇒ đúng entry của ô.
 */
export function fieldChoices(
  input: WorkflowInput, state: { data?: WorkflowInputOptions; error: string | null; loading: boolean },
): FieldChoices {
  if (state.loading) return { choices: [], error: null, loading: true };
  if (state.error) return { choices: [], error: state.error, loading: false };
  const entry = state.data?.options[input.name];
  if (!entry) return { choices: [], error: t(MISSING_OPTIONS_MESSAGE), loading: false };
  const known = entry.error && entry.reason ? OPTIONS_REASONS[entry.reason] : undefined;
  if (!known) return { choices: entry.choices, error: entry.error, loading: false };
  const error = known.message ? t(known.message, { label: input.label || input.name }) : entry.error;
  return { choices: entry.choices, error, loading: false, retryable: known.retryable };
}

/** Danh sách dùng được để chọn (không nạp dở, không lỗi, có ít nhất một lựa chọn). */
export function choicesReady(state: FieldChoices): boolean {
  return !state.loading && state.error === null && state.choices.length > 0;
}

type Checked = { ok: true; value: unknown } | { ok: false; message: string };

/**
 * Kiểm ô có danh sách lựa chọn (nguồn ngoài hoặc tĩnh): giá trị phải nằm trong `choices` đã
 * nạp. Chưa có danh sách ⇒ ô bắt buộc (hoặc đã có giá trị) báo "chưa có danh sách", không
 * tự chấp nhận chữ tự do. `null` ⇒ ô không thuộc nhóm này.
 */
function choiceValue(input: WorkflowInput, raw: RunFieldValue | undefined, loaded?: FieldChoices): Checked | null {
  const state = loaded ?? staticChoices(input) ?? (hasOptionsSource(input) ? { choices: [], error: null, loading: false } : null);
  if (!state) return null;
  const required = !!input.required;
  const text = typeof raw === "string" ? raw.trim() : "";
  if (state.choices.length === 0) {
    return required || text ? { ok: false, message: t(NO_CHOICES_MESSAGE) } : { ok: true, value: null };
  }
  const check = checkParamValue({ type: "enum", required, enum_values: state.choices.map((c) => c.value) }, raw);
  return check.ok ? { ok: true, value: check.value } : { ok: false, message: check.message };
}

/**
 * A declared `array` / `object` input (pack workflows: W6 `sku`, W1-02 `labels`, W1-01 /
 * WF-HR-08 `ticket`, `shop_info`). The form is a text box, so the value is typed HERE:
 * an array is comma-separated (or a JSON list); an object is JSON. Before, the raw string went to
 * the run and the step's tool refused it (E2E-4: `'SKU-MOCK-1001' is not of type 'array'`).
 * `null` ⇒ not a structured input (the ordinary rules apply).
 */
function structuredValue(input: WorkflowInput, raw: RunFieldValue | undefined): Checked | null {
  const kind = (input.type ?? "").toLowerCase();
  if (kind !== "array" && kind !== "object") return null;
  const text = typeof raw === "string" ? raw.trim() : "";
  if (!text) return input.required ? { ok: false, message: t(MSG.required) } : { ok: true, value: null };
  if (kind === "array") {
    if (text.startsWith("[")) {
      try {
        const parsed: unknown = JSON.parse(text);
        if (Array.isArray(parsed)) return { ok: true, value: parsed };
      } catch { /* fall through to the error below */ }
      return { ok: false, message: t(MSG.badJsonList) };
    }
    return { ok: true, value: text.split(/[\n,]/).map((v) => v.trim()).filter(Boolean) };
  }
  try {
    const parsed: unknown = JSON.parse(text);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) return { ok: true, value: parsed };
  } catch { /* fall through */ }
  return { ok: false, message: t(MSG.needJsonObject) };
}

/**
 * Lỗi của một ô (chữ tiếng Việt) hoặc `null`. `choices` = danh sách đã nạp của ô có nguồn
 * (trang chạy truyền vào); vắng ⇒ dùng lựa chọn tĩnh của ô (thẻ chat).
 */
export function fieldError(input: WorkflowInput, raw: RunFieldValue | undefined, choices?: FieldChoices): string | null {
  const chosen = choiceValue(input, raw, choices);
  if (chosen) return chosen.ok ? null : chosen.message;
  const structured = structuredValue(input, raw);
  if (structured) return structured.ok ? null : structured.message;
  const check = checkParamValue(ruleOf(input), raw);
  return check.ok ? null : check.message;
}

/** Gợi ý dưới ô: định dạng trên trang + mốc tương đối mặc định. */
export function fieldHint(input: WorkflowInput): string | undefined {
  const parts: string[] = [];
  const rel = relativeDefaultOf(input);
  // Mốc `D±N` đã điền sẵn ngày cụ thể (`initialValues`) và không được để trống ⇒ không gợi ý.
  if (rel && relativeDayIso(rel, todayIso()) === null) parts.push(t(MSG.hintRelative, { when: relativeLabel(rel) }));
  if (typeof input.format === "string" && input.format) parts.push(t(MSG.hintFormat, { format: input.format }));
  const kind = (input.type ?? "").toLowerCase();
  if (kind === "array") parts.push(t(MSG.hintArray));
  if (kind === "object") parts.push(t(MSG.hintObject));
  const rule = ruleOf(input);
  if (rule.min != null || rule.max != null) parts.push(t(MSG.hintRange, { min: rule.min ?? "…", max: rule.max ?? "…" }));
  return parts.length > 0 ? parts.join(" · ") : undefined;
}

/**
 * Payload gửi `POST /workflows/{id}/run`: giá trị ĐÃ đổi kiểu (số là số, có/không là
 * boolean, ngày là ISO), bỏ ô trống không bắt buộc (để server dùng mặc định / mốc
 * tương đối). Trả lỗi theo ô nếu còn ô sai — khi đó không gửi.
 */
export function typedRunPayload(
  inputs: WorkflowInput[], values: Record<string, RunFieldValue>, uploads: Record<string, string | string[]>,
  isFile: (input: WorkflowInput) => boolean,
  /** Danh sách đã nạp của ô có nguồn (trang chạy); vắng ⇒ lựa chọn tĩnh của ô (thẻ chat). */
  choicesOf?: (input: WorkflowInput) => FieldChoices | undefined,
): { payload: Record<string, unknown>; errors: Record<string, string> } {
  const payload: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  for (const input of inputs) {
    if (isFile(input)) {
      if (uploads[input.name] !== undefined) payload[input.name] = uploads[input.name];
      continue;
    }
    // Ô có danh sách: giá trị gửi đi PHẢI là một lựa chọn đã nạp (Validation), không chỉ
    // là thứ select đang hiện — cùng luật `fieldError` dùng (review độc lập MR !95).
    const check = choiceValue(input, values[input.name], choicesOf?.(input))
      ?? structuredValue(input, values[input.name])
      ?? checkParamValue(ruleOf(input), values[input.name]);
    if (!check.ok) errors[input.name] = check.message;
    else if (check.value !== null) payload[input.name] = check.value;
  }
  return { payload, errors };
}

/** Mã lỗi của server khi không tự suy được ô `x-agentos-derive` lúc khởi chạy (R-3). */
const DERIVE_FAILED = "derive_failed";
/** Mã lỗi của server khi khoá tệp trỏ tới object không còn trong kho (spec run-rerun R-7). */
const FILE_MISSING = "file_missing";

/** Tên ô của một lỗi có tên: `key` của server, không có thì phần cuối `loc`. */
export function codedErrorKey(item: CodedFieldError): string {
  const last = item.loc[item.loc.length - 1];
  return item.key ?? (typeof last === "string" ? last : "");
}

/** Lỗi `422` có tên của server → `{ô: câu}`; ô không khớp khoá nào ⇒ bỏ (hiện ở lỗi chung). */
export function fieldErrorsFromCoded(items: CodedFieldError[], inputs: WorkflowInput[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const item of items) {
    const key = codedErrorKey(item);
    if (!inputs.some((input) => input.name === key)) continue;
    // Không suy được: câu của server nêu nguồn + lý do (vd "Không tự lấy được Loại ticket từ Jira: …").
    if (item.reason === DERIVE_FAILED) out[key] = item.msg || t(MSG.deriveFailed);
    else if (item.reason === FILE_MISSING) out[key] = t(MSG.fileMissing);
    else out[key] = PARAM_REASON_LABELS[item.reason ?? ""] ?? item.msg;
  }
  return out;
}

/** Giá trị đã lưu của ca cũ → giá trị của ô form (ô form là chữ, trừ công tắc), hoặc `undefined`. */
function storedToField(input: WorkflowInput, raw: unknown): RunFieldValue | undefined {
  if (raw === null || raw === undefined) return undefined;
  if (fieldType(input) === "boolean") return raw === true || raw === "true";
  if (typeof raw === "string") return raw;
  if (typeof raw === "number" || typeof raw === "boolean") return String(raw);
  // Ô danh sách: chữ cách dấu phẩy khi đọc lại được đúng như cũ, không thì JSON (`structuredValue`).
  if (Array.isArray(raw) && raw.every((v) => typeof v === "string" && v.trim() === v && v !== "" && !/[,\n]/.test(v))) {
    return raw.join(", ");
  }
  return JSON.stringify(raw);
}

/** Form điền sẵn từ ca cũ: giá trị ô, khoá tệp theo ô (như `uploads` của form) và tên tệp để hiện. */
export interface RunPrefill {
  values: Record<string, RunFieldValue>;
  uploads: Record<string, string | string[]>;
  fileNames: Record<string, string[]>;
}

/**
 * Dựng giá trị ban đầu của form chạy từ dữ liệu của ca cũ (spec run-rerun R-2, D-8): chỉ các ô
 * đang HIỆN (`inputs` = ô hiện của bản mới nhất); ô ẩn / lạ không bao giờ vào form. Ô không có
 * giá trị cũ giữ mặc định (`initialValues`). Ô tệp: một tệp ⇒ khoá (chuỗi), nhiều tệp ⇒ mảng —
 * đúng dạng `uploads` mà form gửi đi.
 */
export function prefillFromRun(
  inputs: WorkflowInput[], source: RunInputs, isFile: (input: WorkflowInput) => boolean,
  isMultiFile: (input: WorkflowInput) => boolean, today: string = todayIso(),
): RunPrefill {
  const values = initialValues(inputs.filter((input) => !isFile(input)), today);
  const uploads: Record<string, string | string[]> = {};
  const fileNames: Record<string, string[]> = {};
  for (const input of inputs) {
    if (isFile(input)) {
      const files = (source.files[input.name] ?? []).filter((f) => typeof f.key === "string" && f.key);
      if (files.length === 0) continue;
      uploads[input.name] = isMultiFile(input) ? files.map((f) => f.key) : files[0].key;
      fileNames[input.name] = (isMultiFile(input) ? files : files.slice(0, 1)).map((f) => f.filename || f.key);
      continue;
    }
    const value = storedToField(input, source.inputs[input.name]);
    if (value !== undefined) values[input.name] = value;
  }
  return { values, uploads, fileNames };
}

/**
 * Payload "Chạy lại" giữ nguyên dữ liệu (spec run-rerun R-1): giá trị đã lưu của ca cũ (server đã
 * lọc theo bản mới nhất) + khoá tệp theo ô — ô nhiều tệp gửi mảng, ô một tệp gửi chuỗi (như form).
 * Ô tệp không có trong định nghĩa ⇒ nhiều tệp là mảng, một tệp là chuỗi.
 */
export function rerunPayload(
  source: RunInputs, definitions: WorkflowInput[], isMultiFile: (input: WorkflowInput) => boolean,
): Record<string, unknown> {
  const payload: Record<string, unknown> = { ...source.inputs };
  for (const [name, files] of Object.entries(source.files)) {
    const keys = files.map((f) => f.key).filter((k): k is string => typeof k === "string" && k !== "");
    if (keys.length === 0) continue;
    const input = definitions.find((d) => d.name === name);
    const multi = input ? isMultiFile(input) : keys.length > 1;
    payload[name] = multi ? keys : keys[0];
  }
  return payload;
}

/**
 * Ô bắt buộc của bản mới nhất mà dữ liệu ca cũ không có (spec run-rerun R-3): cùng luật `required`
 * của form (`ruleOf`; ô tệp mẫu cố định `stored` không bắt buộc chọn tệp). Trả lỗi dạng lỗi có tên
 * của server để form sửa hiện đúng ô; rỗng ⇒ "Chạy lại" gửi được.
 */
export function rerunMissingRequired(
  inputs: WorkflowInput[], prefill: RunPrefill, isFile: (input: WorkflowInput) => boolean,
  isStored: (input: WorkflowInput) => boolean,
): CodedFieldError[] {
  const missing: CodedFieldError[] = [];
  for (const input of inputs) {
    if (!input.required) continue;
    if (isFile(input)) {
      const files = prefill.uploads[input.name];
      const empty = !files || (Array.isArray(files) && files.length === 0);
      if (!empty || isStored(input)) continue;
    } else {
      if (!ruleOf(input).required) continue;
      const value = prefill.values[input.name];
      if (typeof value === "boolean" || (value ?? "").trim()) continue;
    }
    missing.push({ loc: ["body", "inputs", input.name], msg: "", type: "param_missing", key: input.name, reason: "required" });
  }
  return missing;
}
