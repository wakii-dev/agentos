/** The typed `form` card (plan §2.4) on the ui-v2 primitives. */
import { useState } from "react";

import { Button, DatePicker, ErrorNote, Field, TextInput } from "@/components/ui";

import type { FormCard } from "../cards";
import { type FormField, type FormValues, allFields, validateValues } from "../form";
import { runPickUpload } from "../ipc";

const CONTROL =
  "w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

function initial(fields: readonly FormField[]): FormValues {
  const values: FormValues = {};
  for (const field of fields) {
    if (field.value !== undefined && field.value !== null) values[field.name] = field.value;
  }
  return values;
}

/** The uploaded file's display name, from its object key (the last path segment). */
function fileNameOf(key: string): string {
  const trimmed = key.replace(/[\\/]+$/, "");
  const cut = Math.max(trimmed.lastIndexOf("/"), trimmed.lastIndexOf("\\"));
  return cut >= 0 ? trimmed.slice(cut + 1) : trimmed;
}

/**
 * A run-form upload field (spec cowork-run-form-file-upload). The host opens the
 * picker and uploads the file; we store the returned object key as the field
 * value and show the file name as a chip. The webview never sees a path.
 */
function FileControl({ field, value, onChange }: {
  field: FormField;
  value: string;
  onChange: (value: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState<string>(value ? fileNameOf(value) : "");

  async function pick() {
    setBusy(true);
    setError(null);
    try {
      const upload = await runPickUpload();
      setName(upload.filename);
      onChange(upload.key);
    } catch (err) {
      const code = String((err as { message?: unknown })?.message ?? err ?? "");
      if (code.includes("cancel")) {
        // The person closed the picker — not an error, say nothing.
      } else if (code.includes("too_large")) {
        setError("Tệp quá lớn. Anh chị chọn tệp nhỏ hơn giúp em.");
      } else if (code.includes("not_durable") || code.includes("OBJECT_STORE")) {
        setError("Kho lưu trữ chưa sẵn sàng nên chưa tải được tệp. Anh chị thử lại sau giúp em.");
      } else {
        setError("Chưa tải được tệp. Anh chị thử chọn lại giúp em.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <input type="hidden" name={field.name} value={value} data-testid={`field-${field.name}`} />
      <Button
        type="button"
        variant="ghost"
        onClick={() => void pick()}
        disabled={busy}
        aria-label={`Chọn tệp cho ${field.label}`}
        data-testid={`field-${field.name}-pick`}
      >
        {busy ? "Đang tải lên…" : name ? "Chọn tệp khác" : "Chọn tệp"}
      </Button>
      {name && (
        <span className="text-xs text-muted" data-testid={`field-${field.name}-name`}>
          Đã chọn: {name}
        </span>
      )}
      {error && <ErrorNote message={error} />}
    </div>
  );
}

function Control({ field, value, onChange }: {
  field: FormField;
  value: string;
  onChange: (value: string) => void;
}) {
  const common = { id: `field-${field.name}`, name: field.name, "data-testid": `field-${field.name}`, required: field.required };
  if (field.type === "file") {
    return <FileControl field={field} value={value} onChange={onChange} />;
  }
  if (field.type === "enum") {
    // `value_hints` is display-only (R-2): the option VALUE stays the bare label.
    const hints = field.value_hints ?? [];
    return (
      <select {...common} className={CONTROL} value={value} onChange={(e) => onChange(e.target.value)}>
        {(field.values ?? []).map((option, i) => (
          <option key={option} value={option}>{hints[i] ? `${option} · ${hints[i]}` : option}</option>
        ))}
      </select>
    );
  }
  if (field.type === "date") {
    // Design-system DatePicker (R-4): shows dd/MM/yyyy, emits ISO. The hidden
    // input keeps `name`/`data-testid` carrying the ISO value, as the file field does.
    return (
      <>
        <input type="hidden" name={field.name} value={value} data-testid={`field-${field.name}`} />
        <DatePicker id={common.id} value={value} onChange={onChange} required={field.required} />
      </>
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
      type={field.type === "integer" ? "number" : "text"}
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
