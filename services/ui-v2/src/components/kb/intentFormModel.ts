/**
 * Mô hình thuần của thẻ `form` trong chat Portal (spec access-request-chat-self-service R-1).
 *
 * Thẻ do server dựng (`chat_cards.missing_form`, cùng hàm Cowork dùng) và chỉ chứa ô còn
 * thiếu (R-2). FE KHÔNG dựng lại luật: mỗi ô được đổi sang `WorkflowInput` để dùng lại
 * ĐÚNG ô có kiểu + bộ kiểm của form chạy (`components/runs/runFormModel.ts`) — một cách
 * kiểm giá trị cho cả trang "Chạy quy trình" lẫn thẻ trong chat. Kiểm ở đây là tiện cho
 * người dùng; server kiểm lại mọi giá trị theo hợp đồng đầu vào (`value_problems`, slot).
 */
import type { KbChatForm, KbFormCard, KbFormField } from "@/lib/kbTypes";
import type { InputChoice, WorkflowInput } from "@/lib/types";
import { typedRunPayload, type RunFieldValue } from "@/components/runs/runFormModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  derived: { id: "kb.intent-form-model.derived", defaultMessage: "Em suy ra từ link anh chị đã dán — anh chị sửa được.", description: "Ghi chú ô suy ra từ link" },
  tooLong: { id: "kb.intent-form-model.too-long", defaultMessage: "Dài quá {max} ký tự.", description: "Lỗi quá dài" },
  needFile: { id: "kb.intent-form-model.need-file", defaultMessage: "Anh chị chọn tệp giúp em.", description: "Lỗi thiếu tệp" },
});

/** Câu dưới ô server đã suy ra mà không kèm `note` riêng. */
/** Bản tiếng Việt gốc — để test so; màn dùng `derivedNote()`. */
// eslint-disable-next-line no-restricted-syntax -- test-only Vietnamese reference (undefined in the prod build, never rendered)
export const DERIVED_NOTE = MSG.derived.defaultMessage as string;
export const derivedNote = (): string => t(MSG.derived);

/** Mọi ô của thẻ, ô chính trước — đúng thứ tự thu giá trị. */
export function cardFields(card: KbFormCard): KbFormField[] {
  return [...card.fields, ...card.advanced];
}

export function isFileField(field: KbFormField): boolean {
  return field.type === "file";
}

/**
 * `values` + `value_hints` của thẻ → lựa chọn tĩnh đã nạp (R-2). Chat gửi NHÃN làm giá trị
 * nên `value === label`; `value_hints` lệch độ dài ⇒ bỏ hint (vẫn vẽ danh sách), không có
 * `value_hints` ⇒ `null` (ô `enum` thuần, nhánh `enum_values` như cũ).
 */
export function fieldChoices(field: KbFormField): InputChoice[] | null {
  const values = field.values ?? [];
  const hints = field.value_hints;
  if (values.length === 0 || !Array.isArray(hints)) return null;
  return values.map((v, i) => ({ value: v, label: v, hint: hints.length === values.length ? hints[i] ?? null : null }));
}

/** Ô của thẻ → `WorkflowInput` mà `TypedRunField`/`typedRunPayload` hiểu (không đoán theo tên). */
export function fieldInput(field: KbFormField): WorkflowInput {
  const choices = fieldChoices(field);
  return {
    name: field.name,
    label: field.label,
    type: field.type,
    required: field.required,
    ...(field.values?.length ? { values: field.values } : {}),
    ...(choices ? { choices } : {}),
    ...(field.min != null ? { min: field.min } : {}),
    ...(field.max != null ? { max: field.max } : {}),
  };
}

/** Giá trị điền sẵn của server (`value`) → giá trị của ô; công tắc luôn có giá trị. */
export function initialFormValues(card: KbFormCard): Record<string, RunFieldValue> {
  const out: Record<string, RunFieldValue> = {};
  for (const field of cardFields(card)) {
    if (isFileField(field)) continue;
    if (field.type === "boolean") out[field.name] = field.value === true || field.value === "true";
    else if (field.value !== null && field.value !== undefined) out[field.name] = String(field.value);
  }
  return out;
}

/** Ô tệp đã có khoá kho từ server (điền lại sau một lần hỏi lại). */
export function initialUploads(card: KbFormCard): Record<string, string> {
  const out: Record<string, string> = {};
  for (const field of cardFields(card)) {
    if (isFileField(field) && typeof field.value === "string" && field.value) out[field.name] = field.value;
  }
  return out;
}

/** Câu dưới ô: `note` của server; ô suy ra mà không có `note` ⇒ câu "em suy ra". */
export function fieldNote(field: KbFormField): string | null {
  const note = (field.note ?? "").trim();
  if (note) return note;
  return field.source === "derived" ? derivedNote() : null;
}

function lengthErrors(card: KbFormCard, values: Record<string, RunFieldValue>): Record<string, string> {
  const errors: Record<string, string> = {};
  for (const field of cardFields(card)) {
    const raw = values[field.name];
    if (field.max_length != null && typeof raw === "string" && raw.trim().length > field.max_length) {
      errors[field.name] = t(MSG.tooLong, { max: field.max_length });
    }
  }
  return errors;
}

/**
 * `KbChatRequest.form` cho thẻ này, hoặc lỗi theo ô (khi còn lỗi thì không gửi).
 * Giá trị đã đổi kiểu (số là số, có/không là boolean); ô tuỳ chọn để trống bị bỏ;
 * ô bắt buộc trống là lỗi — cùng luật với form chạy.
 */
export function formSubmission(
  card: KbFormCard, values: Record<string, RunFieldValue>, uploads: Record<string, string>,
): { form: KbChatForm | null; errors: Record<string, string> } {
  const fields = cardFields(card);
  const { payload, errors } = typedRunPayload(
    fields.map(fieldInput), values, uploads, (input) => input.type === "file",
  );
  for (const field of fields) {
    if (isFileField(field) && field.required && !uploads[field.name]) errors[field.name] = t(MSG.needFile);
  }
  Object.assign(errors, lengthErrors(card, values));
  if (Object.keys(errors).length > 0) return { form: null, errors };
  return { form: { of_turn: card.turn_id, form_id: card.form_id, values: payload }, errors };
}
