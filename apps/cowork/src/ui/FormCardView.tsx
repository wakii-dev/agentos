/** The typed `form` card (plan §2.4) on the ui-v2 primitives. */
import { useState } from "react";

import { Button, ErrorNote, Field, TextInput } from "@/components/ui";

import type { FormCard } from "../cards";
import { type FormField, type FormValues, allFields, validateValues } from "../form";

const CONTROL =
  "w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

function initial(fields: readonly FormField[]): FormValues {
  const values: FormValues = {};
  for (const field of fields) {
    if (field.value !== undefined && field.value !== null) values[field.name] = field.value;
  }
  return values;
}

function Control({ field, value, onChange }: {
  field: FormField;
  value: string;
  onChange: (value: string) => void;
}) {
  const common = { id: `field-${field.name}`, name: field.name, "data-testid": `field-${field.name}`, required: field.required };
  if (field.type === "enum") {
    return (
      <select {...common} className={CONTROL} value={value} onChange={(e) => onChange(e.target.value)}>
        {(field.values ?? []).map((option) => <option key={option} value={option}>{option}</option>)}
      </select>
    );
  }
  if (field.type === "text" && (field.max_length ?? 0) > 120) {
    return (
      <textarea {...common} rows={3} className={CONTROL} value={value}
        maxLength={field.max_length} onChange={(e) => onChange(e.target.value)} />
    );
  }
  return (
    <TextInput {...common}
      type={field.type === "integer" ? "number" : field.type === "date" ? "date" : "text"}
      step={field.type === "integer" ? 1 : undefined}
      min={field.min} max={field.max} maxLength={field.max_length}
      value={value} onChange={(e) => onChange(e.target.value)} />
  );
}

export function FormCardView({ card, disabled, onSubmit }: {
  card: FormCard;
  disabled: boolean;
  onSubmit: (card: FormCard, values: FormValues) => void;
}) {
  const fields = allFields(card);
  const [values, setValues] = useState<FormValues>(() => initial(fields));
  const [problems, setProblems] = useState<string[]>([]);
  const [sent, setSent] = useState(false);

  const row = (field: FormField) => (
    <Field key={field.name} id={`field-${field.name}`}
      label={field.required ? `${field.label} *` : field.label}
      {...(field.note ? { hint: field.note } : {})}>
      <Control field={field} value={values[field.name] === undefined ? "" : String(values[field.name])}
        onChange={(v) => setValues((all) => ({
          ...all,
          [field.name]: field.type === "integer" && v !== "" ? Number(v) : v,
        }))} />
    </Field>
  );

  return (
    <form
      data-testid={`form-${card.form_id}`}
      noValidate
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        const found = validateValues(fields, values);
        setProblems(found);
        if (found.length === 0) {
          setSent(true);
          onSubmit(card, values);
        }
      }}
    >
      <h3 className="text-base font-semibold text-ink">{card.title}</h3>
      <div className="grid gap-4 sm:grid-cols-2">{card.fields.map(row)}</div>
      {card.advanced.length > 0 && (
        <details data-testid="form-advanced" className="rounded-xl border border-line-soft bg-card-2 px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium text-muted">Tuỳ chọn thêm</summary>
          <div className="mt-3 grid gap-4 sm:grid-cols-2">{card.advanced.map(row)}</div>
        </details>
      )}
      {problems.length > 0 && (
        <div data-testid="form-errors"><ErrorNote message={problems.join(" ")} /></div>
      )}
      <div>
        <Button type="submit" data-testid="form-submit" disabled={disabled || sent}>
          {card.submit_label}
        </Button>
      </div>
    </form>
  );
}
