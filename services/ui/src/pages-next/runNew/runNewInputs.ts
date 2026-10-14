/**
 * RunNew input label/hint + facet normalization helpers (MR !394 Package 2A.3 split).
 *
 * Moved verbatim out of the pre-split RunNew.tsx owner; the added `export` keyword is
 * the only edit, so the tolerant-consumer contracts (`accept`, enum `values`) are intact.
 */
import { humanizeName } from "@/lib/utils";

// ── Label / hint helpers ──────────────────────────────────────────────────
// A run input may have NO `runNew.label.<name>` / `runNew.hint.<name>` i18n key —
// e.g. a recording's runtime param (from_Date/to_Date, BUG #2) or any LLM-derived
// input. react-intl returns the message `id` itself when the key is missing AND the
// defaultMessage is empty, so the UI would print the raw "runNew.hint.from_Date".
// These resolve the key, but fall back to the input's `description` and finally to a
// HUMANIZED name (never the raw id / message key) so the user always sees a readable
// label + hint.

export type IntlShape = { formatMessage: (d: { id: string; defaultMessage?: string }) => string };

export function inputLabel(intl: IntlShape, name: string): string {
  return intl.formatMessage({ id: `runNew.label.${name}`, defaultMessage: humanizeName(name) });
}

export function inputHint(intl: IntlShape, name: string, description?: string): string {
  // Prefer an explicit i18n hint; else the input's own description; else a humanized
  // name so we never leak the raw `runNew.hint.<name>` key to the user.
  return intl.formatMessage({
    id: `runNew.hint.${name}`,
    defaultMessage: (description && description.trim()) || humanizeName(name),
  });
}

// A run input is a FILE UPLOAD when it is typed ``file``/``file[]`` OR carries the
// ``source: "upload"`` marker. The latter is a defense: the intake builder types a
// single-file upload source ``table`` (its runtime frame shape), which the backend
// now normalizes to a file type — but should a stored definition slip through with
// ``table`` yet keep ``source: "upload"``, the run form still renders a FileDrop
// instead of a text field. A folder/multi upload stays ``file[]`` (multiple).
export function isUploadInput(i: { type: string; source?: string }): boolean {
  return i.type === "file" || i.type === "file[]" || i.source === "upload";
}

// Normalize a run input's ``accept`` facet into a comma-separated string for the
// HTML file input's ``accept`` attribute. The backend supplies ``accept`` as a
// STRING glob (e.g. "*.xlsx,*.csv" from the source's match pattern), while some
// callers/tests may pass a string[] — tolerate BOTH (a bare ``.join`` on the
// string form threw "accept.join is not a function", crashing the run page).
// Glob tokens ("*.xlsx") are normalized to input-accept extensions (".xlsx").
export function acceptAttr(accept: string | string[] | undefined): string {
  const raw = Array.isArray(accept) ? accept.join(",") : (accept ?? "");
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
    .map((s) => s.replace(/^\*(?=\.)/, "")) // "*.xlsx" → ".xlsx"
    .join(",");
}

// Normalize an enum input's ``values`` into a de-duped list of NON-EMPTY strings for
// the option list. The agent_spec schema types ``values`` as an array with UNCONSTRAINED
// items, so a producer may emit numbers/booleans (or, defensively, objects) — rendering
// a non-string as a React child (or using it as a key) would throw. Coerce every item to
// a string (objects via their ``value``/``id``/``label`` field when present, else JSON),
// mirroring acceptAttr's tolerant-consumer contract. A non-array ``values`` yields [].
export function enumOptions(values: unknown): string[] {
  if (!Array.isArray(values)) return [];
  const out: string[] = [];
  const seen = new Set<string>();
  for (const v of values) {
    let s: string;
    if (v == null) continue;
    if (typeof v === "object") {
      const o = v as Record<string, unknown>;
      s = String(o.value ?? o.id ?? o.key ?? o.label ?? o.name ?? JSON.stringify(o));
    } else {
      s = String(v);
    }
    s = s.trim();
    if (!s || seen.has(s)) continue;
    seen.add(s);
    out.push(s);
  }
  return out;
}
