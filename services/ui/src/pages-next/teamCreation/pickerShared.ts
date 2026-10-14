// Shared types + param coercers for the op-chain step pickers (spec R-03a). Split out
// so OpChainPickers / OpChainPickers2 stay under the 500-LOC guardrail and share one
// definition of PickerProps + the params helpers.
import type { IntakeTransform } from '@/lib/api';

export interface PickerProps {
  index: number;
  op: IntakeTransform;
  /** R-3 column suggestions for this step (sampled ∪ upstream dry-run outputs). */
  columns: string[];
  onPatch: (params: Record<string, unknown>) => void;
  /** R-4: open the step's per-source uploader from an empty-picker CTA. */
  onUploadHint?: () => void;
  /** spec intake-column-provenance-picker R-3: map column → provenance label shown in the
   *  ColumnCombobox datalist option (e.g. "bước 9 · từ An Khánh (aggregate)").
   *  Backward-compatible; absent = no label. */
  columnLabels?: Record<string, string>;
  /** spec derive-date-format R-6: which columns are a REAL date (Excel datetime). Used by the
   *  derive picker to auto-fill + disable that column's date-format input. Absent = unknown →
   *  treated as text (the input stays editable/required). */
  columnMeta?: Record<string, { is_datetime?: boolean }>;
}

// ── Date columns read by a free expression (spec derive-date-format R-5) ─────────────
// FE MIRROR of the backend rule (`operations/_derive_dates.date_columns_in_expr`): a column
// passed to a `dt_*` primitive IS a date column, by definition of what the expression does.
// Mirroring it here means the format input appears the moment the user writes the formula —
// no round-trip, and no dependency on the LLM having flagged the column (spec OQ-1).
const DT_CALL = /\bdt_[a-z_]+\s*\(/g;

/** Column names passed to a `dt_*` call in *expr* (order-stable, deduped). */
export function dateColumnsInExpr(expr: unknown): string[] {
  if (typeof expr !== 'string' || expr.trim() === '') return [];
  const out: string[] = [];
  const seen = new Set<string>();
  const add = (name: string) => {
    const trimmed = name.trim();
    if (trimmed && !seen.has(trimmed) && !['null', 'true', 'false'].includes(trimmed)) {
      seen.add(trimmed);
      out.push(trimmed);
    }
  };
  DT_CALL.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = DT_CALL.exec(expr)) !== null) {
    // Walk from the '(' to its matching ')' so nested dt_* calls are covered.
    let depth = 0;
    let end = match.index + match[0].length - 1;
    for (let i = end; i < expr.length; i += 1) {
      if (expr[i] === '(') depth += 1;
      else if (expr[i] === ')') { depth -= 1; if (depth === 0) { end = i; break; } }
    }
    const args = expr.slice(match.index + match[0].length, end);
    // col['Header'] / col["Header"] — the spaced/accented-safe reference.
    for (const m of args.matchAll(/\w+\s*\[\s*(['"])(.*?)\1\s*\]/g)) add(m[2]);
    // Bare identifiers, minus function calls and quoted literals.
    const bare = args
      .replace(/(['"]).*?\1/g, ' ')
      .replace(/\w+\s*\[[^\]]*\]/g, ' ')
      .replace(/\b[A-Za-z_]\w*\s*\(/g, ' ');
    for (const m of bare.matchAll(/\b[A-Za-z_]\w*\b/g)) add(m[0]);
  }
  return out;
}

// The aggregation functions the engine supports (group-by-agg). Kept small + explicit
// so the func picker offers only real choices (no free text → wrong agg → silent fail).
export const AGG_FUNCS = ['sum', 'count', 'mean', 'min', 'max', 'first', 'last'] as const;
// The pivot aggfuncs the `pivot` op supports (a superset of AGG_FUNCS — adds median).
export const PIVOT_AGG_FUNCS = ['sum', 'count', 'mean', 'min', 'max', 'median', 'first', 'last'] as const;
// The filter comparators the predicate builder offers. The raw escape-hatch covers
// anything beyond these (accountants live in Excel — `expr: …`).
export const FILTER_OPS = ['==', '!=', '>', '>=', '<', '<=', 'contains', 'startswith', 'in'] as const;

// Coerce an unknown params value to a string[] (join `on`, group `by`, reconcile `key`).
export function asStringList(v: unknown): string[] {
  if (Array.isArray(v)) return v.filter((x) => typeof x === 'string') as string[];
  if (typeof v === 'string' && v.trim()) return [v.trim()];
  return [];
}

// Coerce an unknown params value to an {col: func} agg map. Accepts BOTH the canonical
// MAP {col: func} AND the array shape [{column|field, func}] the live extractor sometimes
// emits (RC-3) — so the GroupPicker renders a populated agg either way instead of showing
// empty (the old array→{} drop that hid the user's aggregations).
export function asAggMap(v: unknown): Record<string, string> {
  if (Array.isArray(v)) {
    const out: Record<string, string> = {};
    for (const item of v) {
      if (item && typeof item === 'object') {
        const o = item as Record<string, unknown>;
        const col = typeof o.column === 'string' ? o.column : typeof o.field === 'string' ? o.field : '';
        const func = typeof o.func === 'string' ? o.func : 'sum';
        if (col) out[col] = func;
      }
    }
    return out;
  }
  if (v && typeof v === 'object') {
    const out: Record<string, string> = {};
    for (const [k, val] of Object.entries(v as Record<string, unknown>)) {
      out[k] = typeof val === 'string' ? val : String(val ?? 'sum');
    }
    return out;
  }
  return {};
}

// One {as, expr} derivation — the derive_column op's canonical list element.
export interface Derivation { as: string; expr: string }

// Read the PRIMARY derivation the derive picker edits, tolerant of every shape the
// backend `_normalize_derivations` accepts (most→least explicit): a canonical
// `derivations:[{as,expr}]` list, the `rules:[{as,expr}]` alias (with a `field`→`as`
// alias inside each entry), or the legacy single `{field, expr}` the older picker
// stored. The picker is single-derivation (one new column per op row) — it edits the
// FIRST element and writes back the canonical `derivations` shape.
export function firstDerivation(params: Record<string, unknown>): Derivation {
  const list = Array.isArray(params.derivations)
    ? params.derivations
    : Array.isArray(params.rules)
      ? params.rules
      : null;
  if (list && list.length > 0 && list[0] && typeof list[0] === 'object') {
    const d = list[0] as Record<string, unknown>;
    const as = typeof d.as === 'string' ? d.as : typeof d.field === 'string' ? d.field : '';
    const expr = typeof d.expr === 'string' ? d.expr : '';
    return { as, expr };
  }
  // Legacy single-derivation picker shape: {field, expr}.
  const as = typeof params.field === 'string' ? params.field : '';
  const expr = typeof params.expr === 'string' ? params.expr : '';
  return { as, expr };
}

// Write the primary derivation back as the canonical `derivations:[{as,expr}]` shape,
// dropping the legacy scalar `field`/`expr` (and the `rules` alias) so the op-chain
// carries exactly ONE unambiguous spelling the builder + op consume (the op rejects a
// frame carrying both `derivations` and `rules`).
export function withDerivation(params: Record<string, unknown>, next: Derivation): Record<string, unknown> {
  const { field: _field, expr: _expr, rules: _rules, ...rest } = params;
  void _field; void _expr; void _rules;
  return { ...rest, derivations: [{ as: next.as, expr: next.expr }] };
}
