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
export const FORM_FIELD_TYPES = ["date", "integer", "text", "enum"] as const;

export type FormFieldType = (typeof FORM_FIELD_TYPES)[number];

/** One input, exactly as `definition_json.inputs` describes it. */
export interface FormField {
  readonly name: string;
  readonly type: FormFieldType;
  readonly label: string;
  readonly required: boolean;
  /** Pre-filled value. `source: "derived"` means the server computed it. */
  readonly value?: string | number | null;
  readonly min?: number;
  readonly max?: number;
  readonly max_length?: number;
  /** Allowed values, for `type: "enum"`. */
  readonly values?: readonly string[];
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

function asText(value: FormField["value"]): string {
  if (value === undefined || value === null) return "";
  return String(value);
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

function controlFor(field: FormField): HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement {
  const id = `field-${field.name}`;
  if (field.type === "enum") {
    const select = document.createElement("select");
    select.id = id;
    select.name = field.name;
    for (const option of field.values ?? []) {
      const element = document.createElement("option");
      element.value = option;
      element.textContent = option;
      select.append(element);
    }
    select.value = asText(field.value);
    return select;
  }
  if (field.type === "text" && (field.max_length ?? 0) > 120) {
    const area = document.createElement("textarea");
    area.id = id;
    area.name = field.name;
    area.rows = 3;
    area.value = asText(field.value);
    if (field.max_length !== undefined) area.maxLength = field.max_length;
    return area;
  }
  const input = document.createElement("input");
  input.id = id;
  input.name = field.name;
  input.type = field.type === "integer" ? "number" : field.type === "date" ? "date" : "text";
  input.value = asText(field.value);
  if (field.type === "integer") {
    input.step = "1";
    if (field.min !== undefined) input.min = String(field.min);
    if (field.max !== undefined) input.max = String(field.max);
  }
  if (field.max_length !== undefined) input.maxLength = field.max_length;
  return input;
}

function rowFor(field: FormField): HTMLElement {
  const row = document.createElement("div");
  row.className = "field";
  row.dataset.field = field.name;

  const control = controlFor(field);
  control.required = field.required;
  control.dataset.testid = `field-${field.name}`;

  const label = document.createElement("label");
  // Pairing label↔control by id is what makes the control reachable by name for
  // a screen reader and for `getByLabel` in the e2e lane.
  label.htmlFor = control.id;
  label.textContent = field.required ? `${field.label} *` : field.label;

  row.append(label, control);
  if (field.note) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = field.note;
    row.append(note);
  }
  return row;
}

/** Reads the current values out of a rendered form. */
export function collectValues(
  form: HTMLFormElement,
  fields: readonly FormField[],
): FormValues {
  const values: FormValues = {};
  for (const field of fields) {
    const control = form.elements.namedItem(field.name);
    if (!(control instanceof HTMLInputElement
      || control instanceof HTMLSelectElement
      || control instanceof HTMLTextAreaElement)) {
      continue;
    }
    const text = control.value.trim();
    if (field.type === "integer") {
      // Keep the raw text when it is not a number so `validateValues` can say
      // "phải là số nguyên" instead of silently sending NaN.
      const parsed = Number(text);
      values[field.name] = text !== "" && Number.isInteger(parsed) ? parsed : text;
      continue;
    }
    values[field.name] = text;
  }
  return values;
}

/**
 * Renders the form. `onSubmit` fires only when `validateValues` is happy; the
 * problems are shown in the form otherwise, so a bad value never leaves here.
 */
export function renderForm(
  spec: FormSpec,
  onSubmit: (values: FormValues) => void,
): HTMLFormElement {
  const form = document.createElement("form");
  form.className = "card form";
  form.noValidate = true;
  form.dataset.testid = `form-${spec.form_id}`;
  form.dataset.formId = spec.form_id;

  const title = document.createElement("h3");
  title.textContent = spec.title;
  form.append(title);

  for (const field of spec.fields) {
    form.append(rowFor(field));
  }

  if (spec.advanced.length > 0) {
    const details = document.createElement("details");
    details.dataset.testid = "form-advanced";
    const summary = document.createElement("summary");
    summary.textContent = "Tuỳ chọn nâng cao";
    details.append(summary);
    for (const field of spec.advanced) {
      details.append(rowFor(field));
    }
    form.append(details);
  }

  const errors = document.createElement("ul");
  errors.className = "errors";
  errors.dataset.testid = "form-errors";
  errors.hidden = true;
  form.append(errors);

  const submit = document.createElement("button");
  submit.type = "submit";
  submit.dataset.testid = "form-submit";
  submit.textContent = spec.submit_label;
  form.append(submit);

  const fields = allFields(spec);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = collectValues(form, fields);
    const problems = validateValues(fields, values);
    errors.replaceChildren(
      ...problems.map((problem) => {
        const item = document.createElement("li");
        item.textContent = problem;
        return item;
      }),
    );
    errors.hidden = problems.length === 0;
    if (problems.length === 0) onSubmit(values);
  });

  return form;
}
