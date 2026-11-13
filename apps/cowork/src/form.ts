/**
 * The typed form of a `form` card (plan §2.4).
 *
 * Two rules from the plan shape this module:
 *
 * 1. **Friendly first.** `fields` are rendered inline; `advanced` goes behind a
 *    disclosure, because a technical field (`leave_type`) must never be the main
 *    surface for an end user (rules §3.5).
 * 2. **The form is data, not code.** Every field — its label, type, bounds and
 *    pre-filled value — comes from `definition_json.inputs` via the server. This
 *    module knows the four field *types*, never a business field name: there is
 *    no `start_date` or `leave_request` branch anywhere below (rules §3.2).
 *
 * Client-side validation is a convenience, not the gate: the server re-validates
 * and a missing required input comes back as `clarify(missing_params)`. It exists
 * so the user is told in Vietnamese before a round trip, not so the server can
 * trust the client.
 */

/** Field types the server may send. */
export const FORM_FIELD_TYPES = ["date", "integer", "text", "enum", "file"] as const;

export type FormFieldType = (typeof FORM_FIELD_TYPES)[number];

/** One input, exactly as `definition_json.inputs` describes it. */
export interface FormField {
  readonly name: string;
  readonly type: FormFieldType;
  readonly label: string;
  readonly required: boolean;
  /**
   * Pre-filled value. `source: "derived"` means the server computed it.
   * For `type: "file"` the value is the uploaded file's object key (a string),
   * empty until the user has picked and the host has uploaded it.
   */
  readonly value?: string | number | null;
  readonly min?: number;
  readonly max?: number;
  readonly max_length?: number;
  /** Allowed values, for `type: "enum"`. */
  readonly values?: readonly string[];
  /**
   * Display-only hint per entry of `values`, same length (spec
   * run-form-options-datepicker R-2, e.g. "tối đa 12 ngày"). `null` = no hint
   * for that entry; absent = no hints at all. Never part of the submitted value.
   */
  readonly value_hints?: readonly (string | null)[];
  /** `"derived"` when the value was computed by code (a date, a count). */
  readonly source?: string;
  readonly note?: string;
}

/** The part of a `form` card this module needs. */
export interface FormSpec {
  readonly form_id: string;
  readonly title: string;
  readonly submit_label: string;
  readonly fields: readonly FormField[];
  readonly advanced: readonly FormField[];
}

/** Values collected from the form, keyed by field name. */
export type FormValues = Record<string, string | number>;

/** `true` when `value` is a field shape we can render. */
export function isFormField(value: unknown): value is FormField {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.name === "string" &&
    candidate.name.length > 0 &&
    typeof candidate.label === "string" &&
    typeof candidate.required === "boolean" &&
    FORM_FIELD_TYPES.includes(candidate.type as FormFieldType)
  );
}

/** Every field, inline ones first — the order values are collected in. */
export function allFields(spec: FormSpec): readonly FormField[] {
  return [...spec.fields, ...spec.advanced];
}

/**
 * Checks the values against the field spec. Returns Vietnamese messages; an
 * empty array means "nothing to complain about".
 */
export function validateValues(
  fields: readonly FormField[],
  values: FormValues,
): string[] {
  const problems: string[] = [];
  for (const field of fields) {
    const raw = values[field.name];
    const text = raw === undefined ? "" : String(raw).trim();

    if (text === "") {
      if (field.required) problems.push(`Thiếu ${field.label.toLowerCase()}.`);
      continue;
    }
    if (field.type === "integer") {
      // `Number("12abc")` is NaN, but `Number("")` is 0 — the empty case is
      // already handled above, so this only rejects real non-numbers.
      const parsed = Number(text);
      if (!Number.isInteger(parsed)) {
        problems.push(`${field.label} phải là số nguyên.`);
        continue;
      }
      if (field.min !== undefined && parsed < field.min) {
        problems.push(`${field.label} phải từ ${field.min} trở lên.`);
      }
      if (field.max !== undefined && parsed > field.max) {
        problems.push(`${field.label} không được vượt ${field.max}.`);
      }
      continue;
    }
    if (field.type === "date" && !/^\d{4}-\d{2}-\d{2}$/.test(text)) {
      problems.push(`${field.label} phải theo dạng ngày (YYYY-MM-DD).`);
      continue;
    }
    if (field.type === "enum" && field.values && !field.values.includes(text)) {
      problems.push(`${field.label} không nằm trong danh sách cho phép.`);
      continue;
    }
    if (field.max_length !== undefined && text.length > field.max_length) {
      problems.push(`${field.label} dài quá ${field.max_length} ký tự.`);
    }
  }
  return problems;
}
